"""Build a guide's PDF from its markdown source (30 Nov 2026, the owner: "yes create it as pdf").

    python scripts/build_guide_pdf.py                       # the WhatsApp migration guide
    python scripts/build_guide_pdf.py docs/reference/X.md   # any other guide written the same way

The markdown is the source and lives in the repo; the PDF is built from it into local/guides/ (gitignored) and
is rebuilt after every change, never edited. It looks like the 23 Nov Meta setup guide (local/meta-guide/): a
dark cover, a contents page with page numbers, one chapter per page, coloured callouts, the same palette, and
its Inter/Heebo fonts when local/meta-guide/fonts/ is there (else Segoe UI).

How the markdown is read (`pip install markdown`):
- The first lines are `key: value` (Python-Markdown's meta): title, title2 (the cover's orange line), subtitle,
  byline, footer, intro (on the contents page). A value goes on over lines indented by four spaces.
- `## Title` starts a chapter on a new page, numbered in order. `### 4.1 Title` is a section; its number is coloured.
- A blockquote opening with **Trap.**, **Watch out.**, **Tip.** or **Note.** is a red, amber, green or blue callout.
- Contents page numbers come from a first print: each chapter carries an invisible marker, found with pypdf.

Microsoft Edge (or Chrome) prints it headless, which lays Hebrew out right to left. Needs no network.
"""
import html
import os
import re
import subprocess
import sys

import markdown
from pypdf import PdfReader

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT = os.path.join(ROOT, "docs", "reference", "WhatsApp-Bot-Migration-Guide.md")
OUT_DIR = os.path.join(ROOT, "local", "guides")
FONTS = os.path.join(ROOT, "local", "meta-guide", "fonts", "fonts.css")
BROWSERS = [
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
]
CALLOUTS = {"trap": "trap", "watch out": "warn", "tip": "tip", "note": "note"}

CSS = """
:root { --ink:#1D2433; --ink2:#3F4856; --muted:#667080; --line:#E2E6EB; --line2:#CDD4DC;
        --accent:#E8590C; --green:#2B8A3E; --green-soft:#EBF7EE; --blue:#1C6FC4; --blue-soft:#EAF3FC;
        --red:#D9363E; --red-soft:#FFF0F0; --amber:#E07B00; --amber-soft:#FFF7E8; }
@page { size: A4; margin: 22mm 19mm 20mm 19mm;
        @bottom-left { content: "__FOOTER__"; font: 7.6pt 'Inter','Segoe UI',Arial,sans-serif; color: #8A93A0; }
        @bottom-right { content: counter(page); font: 600 7.6pt 'Inter','Segoe UI',Arial,sans-serif; color: #8A93A0; } }
@page cover { margin: 0; @bottom-left { content: none; } @bottom-right { content: none; } }
html { -webkit-print-color-adjust: exact; print-color-adjust: exact; }
body { margin: 0; font-family: 'Inter','Heebo','Segoe UI',Arial,sans-serif; font-size: 9.6pt; line-height: 1.5;
       color: var(--ink); orphans: 2; widows: 2; }
p { margin: 0 0 6px; }
strong { font-weight: 650; color: #111723; }
code { font-family: 'JetBrains Mono',Consolas,monospace; font-size: .84em; background: #F3F4F6; border: .6pt solid #E3E6EA;
       border-radius: 3px; padding: .2px 3px; color: #24303F; overflow-wrap: anywhere; }
a { color: inherit; text-decoration: none; }
.marker { font-size: 1pt; line-height: 1pt; color: #FFFFFF; margin: 0; }

.cover { page: cover; width: 210mm; height: 296.6mm; position: relative; overflow: hidden; break-after: page; }
.cover .top { position: absolute; left: 0; top: 0; right: 0; height: 196mm; background: #121A26; overflow: hidden; }
.cover .glow { position: absolute; right: -40mm; top: -30mm; width: 170mm; height: 170mm; border-radius: 50%;
               background: radial-gradient(circle, rgba(232,89,12,.42) 0%, rgba(232,89,12,0) 68%); }
.cover .glow2 { position: absolute; left: -50mm; top: 70mm; width: 150mm; height: 150mm; border-radius: 50%;
                background: radial-gradient(circle, rgba(28,111,196,.30) 0%, rgba(28,111,196,0) 70%); }
.cover .titles { position: absolute; left: 22mm; right: 22mm; bottom: 20mm; color: #fff; }
.cover .kicker { width: 18mm; height: 2.2mm; background: var(--accent); border-radius: 2mm; margin-bottom: 9mm; }
.cover h1 { margin: 0; font-size: 31pt; line-height: 1.12; font-weight: 800; letter-spacing: -.02em; }
.cover h1 .l2 { color: #FF8A4C; display: block; }
.cover .subtitle { margin-top: 7mm; font-size: 13pt; line-height: 1.45; color: #C9D2DE; max-width: 150mm; }
.cover .bottom { position: absolute; left: 22mm; right: 22mm; top: 214mm; }
.cover .byline { font-size: 10.5pt; color: var(--ink2); font-style: italic; margin: 0; }
.cover .mark { position: absolute; left: 22mm; bottom: 18mm; font-size: 11pt; font-weight: 700; color: var(--ink);
               display: flex; align-items: center; gap: 3mm; }
.cover .mark .dot { width: 3mm; height: 3mm; border-radius: 50%; background: var(--accent); }

.contents h2.ct { font-size: 22pt; font-weight: 800; letter-spacing: -.015em; margin: 0 0 7mm; }
ol.toc { list-style: none; margin: 0 0 11mm; padding: 0; border-top: .8pt solid var(--line2); }
ol.toc li { border-bottom: .6pt solid var(--line); display: flex; align-items: baseline; gap: 4mm; padding: 2.5mm 0; }
ol.toc .tn { width: 7mm; flex: none; font-weight: 800; color: var(--accent); }
ol.toc .tt { flex: 1; font-weight: 600; font-size: 10.5pt; }
ol.toc .tp { flex: none; font-weight: 600; color: var(--muted); min-width: 8mm; text-align: right; }
.intro { background: #F7F8FA; border-radius: 3mm; padding: 6mm 7mm 4mm; }
.intro h3 { margin-top: 0; }

section.chapter { break-before: page; }
h2.chap { display: flex; align-items: center; gap: 4mm; font-size: 19pt; line-height: 1.18; font-weight: 800;
          letter-spacing: -.015em; margin: 0 0 4mm; padding-bottom: 3.6mm; border-bottom: 1.4pt solid var(--ink); }
h2.chap .num { flex: none; display: inline-flex; align-items: center; justify-content: center; width: 10.4mm;
               height: 10.4mm; border-radius: 2.6mm; background: var(--accent); color: #fff; font-size: 17pt; }
h3 { font-size: 12.2pt; font-weight: 750; margin: 6.5mm 0 2.4mm; line-height: 1.3; break-after: avoid; }
h3 .num { color: var(--accent); font-weight: 800; margin-right: 2.4mm; }
h4 { font-size: 9.8pt; font-weight: 750; margin: 4mm 0 1.6mm; break-after: avoid; display: flex; align-items: center; gap: 2mm; }
h4::before { content: ""; width: 1.4mm; height: 4mm; background: var(--accent); border-radius: 1mm; }
ul, ol { margin: 0 0 6px; padding-left: 5.2mm; }
ol { padding-left: 6.8mm; }
li { margin: 0 0 2.4px; }
li::marker { color: var(--accent); font-weight: 700; }
table { border-collapse: collapse; width: 100%; margin: 2mm 0 5mm; font-size: 8.7pt; line-height: 1.42; }
th { background: #1D2433; color: #fff; font-weight: 650; text-align: left; padding: 2mm 2.4mm; }
td { border-bottom: .6pt solid var(--line); padding: 2mm 2.4mm; vertical-align: top; }
tr:nth-child(even) td { background: #FAFBFC; }
tr { break-inside: avoid; }
blockquote { margin: 2mm 0 4.5mm; padding: 2.4mm 4mm; border-left: 1.3mm solid #9AA4B1; background: #F3F5F7;
             border-radius: 0 2.2mm 2.2mm 0; break-inside: avoid; }
blockquote p { margin: 0 0 3px; } blockquote p:last-child { margin: 0; }
blockquote.trap { background: var(--red-soft); border-color: var(--red); }
blockquote.warn { background: var(--amber-soft); border-color: var(--amber); }
blockquote.tip { background: var(--green-soft); border-color: var(--green); }
blockquote.note { background: var(--blue-soft); border-color: var(--blue); }
hr { border: 0; border-top: .8pt solid var(--line2); margin: 5mm 0; }
"""


def browser():
    for path in BROWSERS:
        if os.path.exists(path):
            return path
    sys.exit("No Edge or Chrome found to print the PDF.")


def meta_value(meta, key, default=""):
    return " ".join(meta.get(key, [default])).strip()


def chapters(body):
    """Split the HTML at each <h2>: (text before the first chapter, [(title, chapter html), ...])."""
    parts = re.split(r"<h2>(.*?)</h2>", body, flags=re.S)
    return parts[0], [(parts[i], parts[i + 1]) for i in range(1, len(parts), 2)]


def dress(html_part):
    """Coloured section numbers, and callouts from a blockquote's first bold word."""
    html_part = re.sub(r"<h3>(\d+(?:\.\d+)+)\s+", r'<h3><span class="num">\1</span>', html_part)

    def callout(m):
        kind = CALLOUTS.get(m.group(2).strip().rstrip(".:").lower())
        return ('<blockquote class="%s">' % kind if kind else "<blockquote>") + m.group(1)
    return re.sub(r"<blockquote>(\s*<p><strong>([^<]{2,12})</strong>)", callout, html_part)


def page_html(meta, intro, chaps, pages, fonts_href):
    title, title2 = meta_value(meta, "title", "Guide"), meta_value(meta, "title2")
    cover = ('<section class="cover"><div class="top"><div class="glow"></div><div class="glow2"></div>'
             '<div class="titles"><div class="kicker"></div><h1>%s%s</h1><div class="subtitle">%s</div></div></div>'
             '<div class="bottom"><p class="byline">%s</p></div><div class="mark"><span class="dot"></span>Clix</div>'
             '</section>') % (html.escape(title), '<span class="l2">%s</span>' % html.escape(title2) if title2 else "",
                              html.escape(meta_value(meta, "subtitle")), html.escape(meta_value(meta, "byline")))
    toc = "".join('<li><span class="tn">%d</span><span class="tt">%s</span><span class="tp">%s</span></li>'
                  % (i + 1, t, pages.get(i + 1, "")) for i, (t, _) in enumerate(chaps))
    blurb = meta_value(meta, "intro")
    contents = ('<section class="contents"><h2 class="ct">Contents</h2><ol class="toc">%s</ol>%s</section>'
                % (toc, ('<div class="intro">%s%s</div>' % (markdown.markdown(blurb) if blurb else "", dress(intro)))
                   if (blurb or intro.strip()) else ""))
    body = "".join('<section class="chapter"><p class="marker">@@CH%d@@</p><h2 class="chap"><span class="num">%d</span>'
                   '%s</h2>%s</section>' % (i + 1, i + 1, t, dress(c)) for i, (t, c) in enumerate(chaps))
    footer = meta_value(meta, "footer", title + (" " + title2 if title2 else "")).replace('"', "'")
    fonts = '<link rel="stylesheet" href="%s">' % fonts_href if fonts_href else ""
    return ("<!doctype html><html lang='en'><head><meta charset='utf-8'><title>%s</title>%s<style>%s</style></head>"
            "<body>%s%s%s</body></html>") % (html.escape(title + (" " + title2 if title2 else "")), fonts,
                                             CSS.replace("__FOOTER__", footer), cover, contents, body)


def print_pdf(html_path, pdf_path):
    if os.path.exists(pdf_path):
        os.remove(pdf_path)
    subprocess.run([browser(), "--headless=new", "--disable-gpu", "--no-pdf-header-footer",
                    "--print-to-pdf-no-header", "--print-to-pdf=" + pdf_path,
                    "file:///" + html_path.replace("\\", "/")], check=True, capture_output=True, timeout=180)
    if not os.path.exists(pdf_path):
        sys.exit("The browser printed no PDF.")


def build(src):
    md = markdown.Markdown(extensions=["meta", "tables", "sane_lists", "fenced_code"])
    body = md.convert(open(src, encoding="utf-8").read())
    intro, chaps = chapters(body)
    os.makedirs(OUT_DIR, exist_ok=True)
    name = os.path.splitext(os.path.basename(src))[0]
    html_path = os.path.join(OUT_DIR, name + ".html")
    pdf_path = os.path.join(OUT_DIR, name + ".pdf")
    fonts_href = os.path.relpath(FONTS, OUT_DIR).replace("\\", "/") if os.path.exists(FONTS) else ""
    pages = {}
    for _ in range(2):  # the second print carries the page numbers the first one found
        open(html_path, "w", encoding="utf-8").write(page_html(md.Meta, intro, chaps, pages, fonts_href))
        print_pdf(html_path, pdf_path)
        found = {}
        for n, page in enumerate(PdfReader(pdf_path).pages, start=1):
            for m in re.finditer(r"@@CH(\d+)@@", page.extract_text() or ""):
                found.setdefault(int(m.group(1)), n)
        if found == pages:
            break
        pages = found
    print("%s (%d pages, %d chapters)" % (pdf_path, len(PdfReader(pdf_path).pages), len(chaps)))
    return pdf_path


if __name__ == "__main__":
    build(os.path.abspath(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT)
