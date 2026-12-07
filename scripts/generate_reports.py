#!/usr/bin/env python3
"""Regenerate reports/: compilation and test results plus one report per model.

Author: Rajib Dash

Usage:  python scripts/generate_reports.py   (from any directory)

The script runs, as separate processes of the interpreter that started it:
byte-compilation of all sources, the unit tests in verbose mode, every model
of the package, and the path-loss sweep.  It writes each output to a file in
reports/ and an index, reports/README.md, with the environment, a summary and
one row per test.  It exits with status 1 if compilation, a test or a model
fails, so CI can use it as a gate.
"""

from __future__ import annotations

import platform
import re
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REPORTS = ROOT / "reports"

# module: (report file, description)
SIMULATIONS = {
    "pucch_symbol_reduction": (
        "pucch-symbol-occupancy.txt", "PUCCH symbol occupancy in the mirrored edge regions"),
    "pucch_energy_optimization_sim": (
        "pucch-link-energy.txt", "PUCCH link budget and energy (basic)"),
    "pucch_energy_optimization_sim_tdd": (
        "pucch-carrier-tdd.txt", "PUCCH link budget and energy by carrier and TDD pattern"),
    "lean_signaling": (
        "lean-signalling.txt", "Idle-mode signalling energy versus periodicity"),
    "energy_domains": (
        "energy-domains.txt", "Four-domain taxonomy and layered what-if"),
    "app_energy": (
        "application-energy.txt", "Application-level energy and carbon attribution"),
    "ue_power": (
        "ue-power.txt", "UE power with DRX, wake-up signal and BWP adaptation"),
    "simulation": (
        "traffic-q-learning.txt", "Traffic-aware sleep control (Q-learning)"),
}
SWEEP_FILE = "path-loss-sweep.csv"
SWEEP_CODE = (
    "from green_6g_ran.autocsvexport import run_path_loss_sweep; "
    f"run_path_loss_sweep(output_dir='reports', filename='{SWEEP_FILE}')"
)
TEST_LINE = re.compile(r"^(\w+) \(([\w.]+)\)(?: \.\.\. (.+))?$")
OUTCOME_LINE = re.compile(r"^(.*) \.\.\. (\w[\w ]*)$")


def run(*arguments: str) -> subprocess.CompletedProcess:
    """Run a command in the repository root and capture its combined output.

    Args:
        arguments: Program and its arguments.

    Returns:
        The completed process; ``stdout`` holds standard output and error.
    """
    return subprocess.run(
        arguments, cwd=ROOT, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT
    )


def revision() -> str:
    """Describe the source revision the reports were generated from.

    Returns:
        The short commit hash, with a note when files outside reports/ have
        uncommitted changes, or "unknown" outside a git checkout.
    """
    commit = run("git", "rev-parse", "--short", "HEAD")
    if commit.returncode:
        return "unknown"
    dirty = run("git", "status", "--porcelain", "--", ".", ":(exclude)reports").stdout.strip()
    return commit.stdout.strip() + (" plus uncommitted changes" if dirty else "")


def test_cases(output: str) -> list[tuple[str, str, str]]:
    """Extract one entry per test from verbose unittest output.

    unittest prints ``name (owner) ... outcome`` on one line for a test
    without a docstring, and the name line followed by
    ``first docstring line ... outcome`` for a test with one.

    Args:
        output: Output of ``python -m unittest -v``.

    Returns:
        ``(test identifier, description, result)`` per test, where the result
        is "PASS" or the upper-cased unittest outcome.
    """
    cases = []
    pending = None
    for line in output.splitlines():
        match = TEST_LINE.match(line)
        if match:
            name, owner, outcome = match.groups()
            # Python 3.11+ prints module.Class.test; older versions module.Class.
            identifier = owner if owner.endswith("." + name) else f"{owner}.{name}"
            if outcome is None:
                pending = identifier
                continue
            cases.append((identifier, "", outcome))
        elif pending and (described := OUTCOME_LINE.match(line)):
            cases.append((pending, described.group(1), described.group(2)))
        pending = None
    return [
        (identifier, description, "PASS" if outcome == "ok" else outcome.upper())
        for identifier, description, outcome in cases
    ]


def main() -> int:
    """Generate every report and the index.

    Returns:
        0 when compilation, all tests and all models succeeded, otherwise 1.
    """
    REPORTS.mkdir(exist_ok=True)
    python = sys.executable
    failed = False
    source_revision = revision()

    compiled = run(python, "-m", "compileall", "-q", "green_6g_ran", "tests", "scripts")
    (REPORTS / "compile-results.txt").write_text(
        compiled.stdout or "All Python sources compiled without errors.\n"
    )
    failed |= compiled.returncode != 0

    tests = run(python, "-m", "unittest", "discover", "-s", "tests", "-v")
    (REPORTS / "test-results.txt").write_text(tests.stdout)
    failed |= tests.returncode != 0
    cases = test_cases(tests.stdout)
    not_passed = sum(result != "PASS" for _, _, result in cases)

    simulation_rows = []
    for module, (filename, description) in SIMULATIONS.items():
        result = run(python, "-m", f"green_6g_ran.{module}")
        (REPORTS / filename).write_text(result.stdout)
        failed |= result.returncode != 0
        simulation_rows.append(
            f"| {description} | `python -m green_6g_ran.{module}` | "
            f"{'PASS' if result.returncode == 0 else 'FAIL'} | [{filename}]({filename}) |"
        )

    sweep = run(python, "-c", SWEEP_CODE)
    if sweep.returncode == 0:
        sweep_result, sweep_link = "PASS", f"[{SWEEP_FILE}]({SWEEP_FILE})"
    elif "ModuleNotFoundError" in sweep.stdout:
        sweep_result, sweep_link = "SKIPPED (NumPy or pandas not installed)", "not generated"
    else:
        sweep_result, sweep_link = "FAIL", "not generated"
        failed = True
    simulation_rows.append(
        f"| Path-loss sweep | `python -m green_6g_ran.autocsvexport` | "
        f"{sweep_result} | {sweep_link} |"
    )

    lines = [
        "# Test results and simulation reports",
        "",
        "Generated by `python scripts/generate_reports.py`; do not edit by hand.",
        "The simulation outputs are illustrative model results, not measurements.",
        "",
        "| Item | Value |",
        "| --- | --- |",
        f"| Generated (UTC) | {datetime.now(timezone.utc):%Y-%m-%d %H:%M} |",
        f"| Python | {platform.python_version()} |",
        f"| Platform | {platform.system()} {platform.machine()} |",
        f"| Source revision | {source_revision} |",
        "",
        "## Summary",
        "",
        "| Check | Result | Output |",
        "| --- | --- | --- |",
        f"| Byte-compilation of `green_6g_ran`, `tests`, `scripts` | "
        f"{'PASS' if compiled.returncode == 0 else 'FAIL'} | "
        "[compile-results.txt](compile-results.txt) |",
        f"| Unit tests | {'PASS' if tests.returncode == 0 else 'FAIL'}: "
        f"{len(cases)} run, {not_passed} not passed | [test-results.txt](test-results.txt) |",
        "",
        "## Simulation reports",
        "",
        "| Report | Command | Result | Output |",
        "| --- | --- | --- | --- |",
        *simulation_rows,
        "",
        "## Test cases",
        "",
        "| Test | What it verifies | Result |",
        "| --- | --- | --- |",
        *(
            f"| `{identifier}` | {description} | {result} |"
            for identifier, description, result in cases
        ),
        "",
    ]
    (REPORTS / "README.md").write_text("\n".join(lines))
    print(f"Reports written to {REPORTS.relative_to(ROOT)}/ ({len(cases)} tests, "
          f"{'FAILED' if failed else 'all checks passed'}).")
    return int(failed)


if __name__ == "__main__":
    sys.exit(main())
