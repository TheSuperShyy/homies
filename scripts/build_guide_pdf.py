"""Build a guide's PDF from its markdown source (30 Nov 2026, the owner: "yes create it as pdf").

    python scripts/build_guide_pdf.py                       # the WhatsApp migration guide
    python scripts/build_guide_pdf.py docs/reference/X.md   # any other markdown in the repo

The markdown is the source and lives in the repo; the PDF is built from it into local/guides/ (gitignored) and
is rebuilt after every change to the source, never edited. Markdown (`pip install markdown`) becomes HTML with
print styles, and Microsoft Edge (or Chrome) prints it headless, which lays Hebrew out right to left inside
English text. Needs no network.
"""
import os
import re
import subprocess
import sys

import markdown

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT = os.path.join(ROOT, "docs", "reference", "WhatsApp-Bot-Migration-Guide.md")
OUT_DIR = os.path.join(ROOT, "local", "guides")
BROWSERS = [
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
]

CSS = """
@page { size: A4; margin: 16mm 15mm 16mm 15mm; }
* { box-sizing: border-box; }
body { font-family: 'Segoe UI', Arial, sans-serif; font-size: 10.2pt; line-height: 1.45; color: #1c2333; margin: 0; }
h1 { font-size: 21pt; line-height: 1.2; margin: 0 0 4pt; color: #0d2747; }
h1 + p { color: #4a5568; margin-bottom: 12pt; }
h2 { font-size: 14.5pt; margin: 20pt 0 6pt; color: #0d2747; border-bottom: 1.4pt solid #d5dce7; padding-bottom: 3pt;
     break-after: avoid; }
h3 { font-size: 11.6pt; margin: 13pt 0 4pt; color: #163f6b; break-after: avoid; }
h4 { font-size: 10.4pt; margin: 10pt 0 3pt; color: #163f6b; break-after: avoid; }
p { margin: 4pt 0; }
ul, ol { margin: 3pt 0 5pt; padding-left: 17pt; }
li { margin: 2pt 0; }
li > ul, li > ol { margin-top: 1pt; }
table { border-collapse: collapse; width: 100%; margin: 6pt 0 10pt; font-size: 9.2pt; }
th, td { border: 0.7pt solid #c8d1de; padding: 4pt 6pt; vertical-align: top; text-align: left; }
th { background: #edf1f7; color: #0d2747; }
tr { break-inside: avoid; }
code { font-family: Consolas, 'Courier New', monospace; font-size: 8.8pt; background: #f1f3f6; padding: 0 2pt;
       border-radius: 2pt; }
pre { background: #f1f3f6; padding: 6pt 8pt; border-radius: 3pt; font-size: 8.6pt; white-space: pre-wrap; }
blockquote { margin: 8pt 0; padding: 6pt 10pt; background: #fff7e6; border-left: 3pt solid #df9f00; break-inside: avoid; }
blockquote p { margin: 2pt 0; }
hr { border: 0; border-top: 1pt solid #d5dce7; margin: 14pt 0; }
a { color: #1a5fb4; text-decoration: none; }
strong { color: #111827; }
"""


def browser():
    for path in BROWSERS:
        if os.path.exists(path):
            return path
    sys.exit("No Edge or Chrome found to print the PDF.")


def build(src):
    text = open(src, encoding="utf-8").read()
    body = markdown.markdown(text, extensions=["tables", "sane_lists", "fenced_code"])
    title = re.search(r"^#\s+(.+)$", text, re.M)
    page = ("<!doctype html><html lang='en'><head><meta charset='utf-8'><title>%s</title><style>%s</style></head>"
            "<body>%s</body></html>") % (title.group(1) if title else "Guide", CSS, body)
    os.makedirs(OUT_DIR, exist_ok=True)
    name = os.path.splitext(os.path.basename(src))[0]
    html_path = os.path.join(OUT_DIR, name + ".html")
    pdf_path = os.path.join(OUT_DIR, name + ".pdf")
    open(html_path, "w", encoding="utf-8").write(page)
    if os.path.exists(pdf_path):
        os.remove(pdf_path)
    subprocess.run([browser(), "--headless=new", "--disable-gpu", "--no-pdf-header-footer",
                    "--print-to-pdf-no-header", "--print-to-pdf=" + pdf_path,
                    "file:///" + html_path.replace("\\", "/")], check=True, capture_output=True, timeout=120)
    if not os.path.exists(pdf_path):
        sys.exit("The browser printed no PDF.")
    print(pdf_path)
    return pdf_path


if __name__ == "__main__":
    build(os.path.abspath(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT)
