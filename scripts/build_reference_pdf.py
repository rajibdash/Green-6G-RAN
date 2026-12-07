#!/usr/bin/env python3
"""Build docs/Green-6G-RAN-reference.pdf, the reference manual of the repository.

Author: Rajib Dash

Usage:  python scripts/build_reference_pdf.py

The manual is assembled from files that already exist in the repository, so
it cannot drift from them:

    Part I    README.md                          overview, results, how to run
    Part II   docs/technical-design.md           architecture and model design
    Part III  docs/pucch-energy-efficiency.md    Section 11, mechanism catalogue
    Part IV   reports/README.md                  test results and report index
    Part V    API reference                      generated from the docstrings

Requirements, used only by this script: the ``markdown`` package
(``pip install ".[docs]"``) and Google Chrome or Chromium, which prints the
HTML to PDF.  The diagrams are drawn by the Mermaid library, which the page
loads from a public CDN, so the build needs network access.
"""

from __future__ import annotations

import ast
import html
import re
import shutil
import subprocess
import sys
import tempfile
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "docs" / "Green-6G-RAN-reference.pdf"
REPOSITORY_URL = "https://github.com/rajibdash/Green-6G-RAN/blob/main/"
MERMAID_URL = "https://cdn.jsdelivr.net/npm/mermaid@11/dist/mermaid.esm.min.mjs"
BROWSERS = (
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    "/Applications/Chromium.app/Contents/MacOS/Chromium",
    "google-chrome",
    "chromium",
    "chromium-browser",
)

STYLE = """
@page { size: A4; margin: 18mm 15mm 18mm 15mm; @bottom-center { content: counter(page); font-size: 8pt; } }
body { font-family: -apple-system, "Helvetica Neue", Arial, sans-serif; font-size: 9.5pt; line-height: 1.4; color: #111; }
h1 { font-size: 20pt; page-break-before: always; border-bottom: 2px solid #1f4e79; padding-bottom: 4px; color: #1f4e79; }
h2 { font-size: 14pt; margin-top: 18px; color: #1f4e79; }
h3 { font-size: 11.5pt; margin-top: 14px; }
h4 { font-size: 10pt; }
h2, h3, h4 { break-after: avoid-page; page-break-after: avoid; }
table { border-collapse: collapse; width: 100%; margin: 8px 0; font-size: 8pt; }
th, td { border: 1px solid #999; padding: 3px 5px; vertical-align: top; overflow-wrap: anywhere; }
th { background: #e8eef5; text-align: left; }
tr { page-break-inside: avoid; }
code { font-family: Menlo, Consolas, monospace; font-size: 8pt; background: #f3f3f3; padding: 0 2px; }
pre { background: #f3f3f3; padding: 6px 8px; font-size: 7.5pt; white-space: pre-wrap; overflow-wrap: anywhere; page-break-inside: avoid; }
pre code { background: none; padding: 0; }
div.mermaid { text-align: center; margin: 10px 0; page-break-inside: avoid; color: transparent; font-size: 1px; }
div.mermaid img { max-width: 100%; }
blockquote { border-left: 3px solid #1f4e79; margin-left: 0; padding-left: 10px; color: #333; }
a { color: #1f4e79; text-decoration: none; }
.title { text-align: center; margin-top: 70mm; }
.title h1 { page-break-before: avoid; border: none; font-size: 30pt; }
.title p { font-size: 12pt; }
.toc ul { list-style: none; padding-left: 14px; }
.api h3 { font-family: Menlo, Consolas, monospace; font-size: 9pt; background: #e8eef5; padding: 3px 6px; }
.api h4 { font-family: Menlo, Consolas, monospace; font-size: 8.5pt; margin: 10px 0 2px 10px; }
.api pre { margin-left: 10px; }
"""


def find_browser() -> str:
    """Locate a Chrome or Chromium executable.

    Returns:
        Path of the first browser found in ``BROWSERS``.

    Raises:
        SystemExit: If none is installed.
    """
    for candidate in BROWSERS:
        path = candidate if Path(candidate).exists() else shutil.which(candidate)
        if path:
            return path
    raise SystemExit("Google Chrome or Chromium is required to print the PDF.")


def prepare(text: str, source: Path) -> str:
    """Make a Markdown document safe to embed in the combined manual.

    Mermaid code blocks become ``<div class="mermaid">`` elements, which the
    page script replaces by drawings.  Relative links become links to the file on
    GitHub, because the files are not next to the PDF.  Badge images are
    removed.

    Args:
        text: Markdown source.
        source: Path of the file the text came from, to resolve relative links.

    Returns:
        The adjusted Markdown.
    """
    text = re.sub(r"^\[!\[.*?\]\(.*?\)\]\(.*?\)\n", "", text, flags=re.M)
    text = re.sub(
        r"```mermaid\n(.*?)```",
        lambda m: f'\n<div class="mermaid">{html.escape(m.group(1))}</div>\n',
        text, flags=re.S,
    )

    def absolute(match: re.Match) -> str:
        target = match.group(1)
        if target.startswith(("http://", "https://", "#", "mailto:")):
            return match.group(0)
        path, _, anchor = target.partition("#")
        resolved = (source.parent / path).resolve().relative_to(ROOT).as_posix()
        return f"]({REPOSITORY_URL}{resolved}{'#' + anchor if anchor else ''})"

    return re.sub(r"\]\(([^)\s]+)\)", absolute, text)


def signature(node: ast.FunctionDef | ast.ClassDef, source: str) -> str:
    """Source text of a definition's header, without the trailing colon.

    Args:
        node: Function or class definition.
        source: Source of the module that contains it.

    Returns:
        For example ``def idle_power(period_ms: float, ...) -> IdleResult``.
    """
    lines = source.splitlines()[node.lineno - 1 : node.body[0].lineno - 1]
    header = " ".join(line.strip() for line in lines) or source.splitlines()[node.lineno - 1].strip()
    return header.rsplit(":", 1)[0] if header.endswith(":") else header.split(":  ")[0]


def api_reference() -> str:
    """Build the API reference from the docstrings of the package.

    The modules are parsed, not imported, so nothing is executed and optional
    dependencies are not needed.  Private names (leading underscore) other
    than ``__post_init__`` are left out.

    Returns:
        An HTML fragment with one section per module.
    """
    parts = ['<div class="api">']
    for path in sorted((ROOT / "green_6g_ran").glob("*.py")):
        if path.name == "__init__.py":
            continue
        source = path.read_text()
        tree = ast.parse(source)
        summary = (ast.get_docstring(tree) or "").split("\n\n")[0].replace("\n", " ")
        parts.append(f"<h2>green_6g_ran.{path.stem}</h2><p>{html.escape(summary)}</p>")
        for node in tree.body:
            if not isinstance(node, (ast.FunctionDef, ast.ClassDef)) or node.name.startswith("_"):
                continue
            parts.append(f"<h3>{html.escape(signature(node, source))}</h3>")
            parts.append(f"<pre>{html.escape(ast.get_docstring(node) or '')}</pre>")
            for member in getattr(node, "body", []) if isinstance(node, ast.ClassDef) else []:
                public = not member.name.startswith("_") if isinstance(member, ast.FunctionDef) else False
                if public and ast.get_docstring(member):
                    parts.append(f"<h4>{html.escape(signature(member, source))}</h4>")
                    parts.append(f"<pre>{html.escape(ast.get_docstring(member))}</pre>")
    parts.append("</div>")
    return "\n".join(parts)


def revision() -> str:
    """Short hash of the current commit, or "unknown" outside a git checkout."""
    result = subprocess.run(
        ["git", "rev-parse", "--short", "HEAD"], cwd=ROOT, capture_output=True, text=True
    )
    return result.stdout.strip() if result.returncode == 0 else "unknown"


def build_html() -> str:
    """Assemble the manual as one HTML document.

    Returns:
        The complete HTML, with a title page, a table of contents, the four
        document parts and the generated API reference.
    """
    import markdown

    pucch = (ROOT / "docs" / "pucch-energy-efficiency.md").read_text()
    sources = [
        ("Part I: Overview, results and how to run", ROOT / "README.md", None),
        ("Part II: Technical design", ROOT / "docs" / "technical-design.md", None),
        ("Part III: PUCCH symbol-reduction mechanisms",
         ROOT / "docs" / "pucch-energy-efficiency.md", pucch[pucch.index("## 11."):]),
        ("Part IV: Verification results", ROOT / "reports" / "README.md", None),
    ]
    combined = ["[TOC]\n"]
    for title, path, text in sources:
        body = prepare(text if text is not None else path.read_text(), path)
        # Demote the document's own headings one level below the part title.
        body = re.sub(r"^(#{1,5}) ", lambda m: "#" + m.group(1) + " ", body, flags=re.M)
        combined.append(f"# {title}\n\n{body}\n")
    converter = markdown.Markdown(
        extensions=["tables", "fenced_code", "toc", "sane_lists"],
        extension_configs={"toc": {"toc_depth": "1-2"}},
    )
    content = converter.convert("\n".join(combined))
    return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<title>Green 6G RAN: Reference Manual</title>
<style>{STYLE}</style>
<script type="module">
import mermaid from "{MERMAID_URL}";
// Each diagram is drawn on its own and embedded as an image, so that the
// element identifiers of one diagram cannot disturb the layout of another.
mermaid.initialize({{ startOnLoad: false, theme: "neutral", htmlLabels: false,
                     flowchart: {{ htmlLabels: false, nodeSpacing: 28, rankSpacing: 30, padding: 10 }},
                     securityLevel: "loose" }});
for (const [index, element] of [...document.querySelectorAll("div.mermaid")].entries()) {{
  try {{
    const {{ svg }} = await mermaid.render("diagram" + index, element.textContent);
    const box = /viewBox="[-\\d.]+ [-\\d.]+ ([\\d.]+) ([\\d.]+)"/.exec(svg);
    const image = document.createElement("img");
    image.src = "data:image/svg+xml;charset=utf-8," + encodeURIComponent(svg);
    if (box) {{
      // One scale for all diagrams, so their text is close to the body text;
      // reduced only for a diagram wider than the page or taller than 140 mm.
      const width = Number(box[1]), height = Number(box[2]);
      const scale = Math.min(0.62, 690 / width, 530 / height);
      image.width = Math.round(width * scale);
      image.height = Math.round(height * scale);
      image.dataset.scale = scale.toFixed(2);
    }}
    element.replaceChildren(image);
  }} catch (error) {{
    element.style.color = "#b00";
    element.style.fontSize = "8pt";
    element.textContent = "DIAGRAM ERROR: " + error.message;
  }}
}}
</script></head><body>
<div class="title">
<h1>Green 6G RAN</h1>
<p><strong>Reference Manual</strong></p>
<p>Energy-efficiency models for radio access networks:<br>functionality, design, execution and verification</p>
<p>Author: Rajib Dash</p>
<p>Package green_6g_ran 0.1.0 &middot; source revision {revision()} &middot; {date.today():%d %B %Y}</p>
<p style="font-size:9pt;margin-top:20mm">Research prototype. The models are simplified and their outputs are illustrative,<br>
not measurements. 3GPP has not published 6G specifications.</p>
</div>
{content}
<h1 id="api-reference">Part V: API reference</h1>
<p>Generated from the docstrings of the source files.</p>
{api_reference()}
</body></html>"""


def main() -> int:
    """Write the HTML to a temporary file and print it to PDF.

    Returns:
        0 on success, 1 if the browser did not produce the PDF.
    """
    browser = find_browser()
    with tempfile.TemporaryDirectory() as folder:
        page = Path(folder) / "manual.html"
        page.write_text(build_html(), encoding="utf-8")
        subprocess.run(
            [browser, "--headless=new", "--disable-gpu", "--no-pdf-header-footer",
             "--run-all-compositor-stages-before-draw", "--virtual-time-budget=30000",
             f"--print-to-pdf={OUTPUT}", page.as_uri()],
            capture_output=True, text=True, timeout=180,
        )
    if not OUTPUT.exists():
        print("The browser did not produce a PDF.", file=sys.stderr)
        return 1
    print(f"Wrote {OUTPUT.relative_to(ROOT)} ({OUTPUT.stat().st_size // 1024} kB).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
