#!/usr/bin/env python3

"""End-to-end tests: every command prints its report and every file runs directly.

Author: Rajib Dash
"""

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class EntryPointTests(unittest.TestCase):
    """Run the package the ways a user does: as modules and as plain files."""

    def test_simulation_reports(self):
        """Each model runs with ``python -m`` and prints the headings of its report."""
        modules = {
            "simulation": ("Always on:", "Q-learning:"),
            "pucch_energy_optimization_sim": ("PUCCH LINK-BUDGET", "KEY ENERGY SAVINGS"),
            "pucch_energy_optimization_sim_tdd": ("CARRIER-PARAMETERIZED", "SAVINGS SUMMARY"),
            "pucch_symbol_reduction": ("MIRRORED BAND-EDGE", "Combined profiles"),
            "lean_signaling": ("IDLE-MODE SIGNALLING", "deep sleep"),
            "energy_domains": ("FOUR-DOMAIN", "Layered what-if"),
            "app_energy": ("APPLICATION-LEVEL", "IOAM"),
            "ue_power": ("UE POWER", "wake-up signal"),
        }
        for module, expected in modules.items():
            with self.subTest(module=module):
                result = subprocess.run(
                    [sys.executable, "-B", "-m", f"green_6g_ran.{module}"],
                    check=True, capture_output=True, text=True, cwd=ROOT,
                )
                for text in expected:
                    self.assertIn(text, result.stdout)

    def test_every_source_file_runs_directly(self):
        """Each package file runs as ``python path/to/file.py`` from another directory.

        This is how an editor's "Run Python File" starts a file.  It fails for
        a module that relies on relative imports or on the working directory.
        The sweep writes its CSV into the temporary directory.
        """
        sources = sorted(p for p in (ROOT / "green_6g_ran").glob("*.py") if p.name != "__init__.py")
        with tempfile.TemporaryDirectory() as workdir:
            for source in sources:
                with self.subTest(source=source.name):
                    result = subprocess.run(
                        [sys.executable, "-B", str(source)],
                        capture_output=True, text=True, cwd=workdir,
                    )
                    self.assertEqual(result.returncode, 0, result.stderr[-500:])

    def test_every_test_file_imports_directly(self):
        """Each test file can be loaded by path from another directory.

        Loading by path, without running the tests, checks that a test file
        finds the package even when the repository root is not on the path.
        """
        loader = "import runpy, sys; runpy.run_path(sys.argv[1], run_name='loaded')"
        with tempfile.TemporaryDirectory() as workdir:
            for test_file in sorted((ROOT / "tests").glob("test_*.py")):
                with self.subTest(test_file=test_file.name):
                    result = subprocess.run(
                        [sys.executable, "-B", "-c", loader, str(test_file)],
                        capture_output=True, text=True, cwd=workdir,
                    )
                    self.assertEqual(result.returncode, 0, result.stderr[-500:])


if __name__ == "__main__":
    unittest.main()
