#!/usr/bin/env python3
"""Generate every version of the CV. Run it through ./generate-cv.sh

Sources (edit these):
  _cv/design.yml    the Design CV: the CV page and its A4 PDF
  _cv/classic.yml   the Classic CV: one text, printed in A4 and in US Letter

Published (commit them):
  cv/index.html                               the CV page: the designed CV, and a preview of
                                              the Classic one in A4 and US Letter
  cv/cv-nicolas-bailliet.pdf                  designed CV, A4
  cv/cv-nicolas-bailliet-classic-a4.pdf       Classic CV (sober, one column), A4
  cv/cv-nicolas-bailliet-classic-letter.pdf   Classic CV, US Letter
  figures/og-cv.jpg                           the share image (loads its fonts from Google Fonts)

Every PDF must fit on one page. The Classic text is written for A4, which must fit as is; the
US Letter page is shorter, so the same text is scaled down there, step by step, until it fits
(LETTER_MIN_FIT at most). After generating, the outputs are checked: the summary reads back
word for word from each PDF, words the site must not use are absent, and the contact details
and languages are the same in both sources.
"""
import re
import subprocess
import sys
from pathlib import Path

import yaml
from jinja2 import Environment, FileSystemLoader
from markupsafe import Markup, escape
from playwright.sync_api import sync_playwright

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
LOCAL = HERE / "local"  # git-ignored: intermediate files

SOURCES = {"design": HERE / "design.yml", "classic": HERE / "classic.yml"}
PDFS = {
    "design-a4": ROOT / "cv" / "cv-nicolas-bailliet.pdf",
    "classic-a4": ROOT / "cv" / "cv-nicolas-bailliet-classic-a4.pdf",
    "classic-letter": ROOT / "cv" / "cv-nicolas-bailliet-classic-letter.pdf",
}
MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]

# How far the US Letter Classic CV may be scaled down to fit its page, and by which steps.
LETTER_MIN_FIT = 0.90
FIT_STEP = 0.01

# Words the published site must not contain: the sober CV is called Classic, and "abroad" is
# relative to the reader's country (the search is written "outside France" instead).
FORBIDDEN = {"ATS": r"\bATS\b", "abroad": r"(?i)\babroad\b", "third-year": r"(?i)third-year"}

# Screen-mode styles for the CV thumbnail of the share image.
OG_THUMBNAIL_STYLES = """
() => {
  for (const sel of ['.btn-container', '.btn-container-right']) document.querySelector(sel).style.display = 'none';
  document.documentElement.style.overflow = 'hidden';
  Object.assign(document.body.style, { padding: '0', margin: '0', overflow: 'hidden' });
  Object.assign(document.querySelector('.cv-container').style, { boxShadow: 'none', margin: '0', maxWidth: '210mm',
    height: '297mm', overflow: 'hidden', gridTemplateColumns: '175px 1fr' });
}
"""


# ── Content ──

def load(name):
    path = SOURCES[name]
    if not path.exists():
        sys.exit(f"Error: {path.relative_to(ROOT)} is missing.")
    return yaml.safe_load(path.read_text())


# ── Template helpers ──

def inline(text):
    """Escape text, turn **bold** into <strong>, set typographic apostrophes, and keep
    hyphenated words whole (see keep_hyphenated_words_whole)."""
    html = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", str(escape(text.replace("'", "’"))))
    return Markup(keep_hyphenated_words_whole(html))


def plain(text):
    """Text without inline markup, with typographic apostrophes (as LaTeX would set them)."""
    return text.replace("**", "").replace("'", "’")


def bare_url(url):
    """'https://github.com/baillietn' -> 'github.com/baillietn'."""
    return re.sub(r"^https?://", "", url)


def parse_date(value):
    """'2025-06' -> (2025, 6); 'present' -> None."""
    if value == "present":
        return None
    year, _, month = str(value).partition("-")
    return int(year), int(month) if month else None


def design_dates(start, end, expected=False):
    """Date range on the designed CV: months within one year ('Jun–Aug 2025'), months and years
    for a range shorter than a year across two years ('Sep 2026–Feb 2027'), years otherwise
    ('2023–Present', '2023–2027 (expected)')."""
    s, e = parse_date(start), parse_date(end)
    if e and s[0] == e[0] and s[1] and e[1]:
        text = f"{MONTHS[s[1] - 1]}–{MONTHS[e[1] - 1]} {s[0]}"
    elif e and s[1] and e[1] and (e[0] - s[0]) * 12 + e[1] - s[1] < 12:
        text = f"{MONTHS[s[1] - 1]} {s[0]}–{MONTHS[e[1] - 1]} {e[0]}"
    else:
        text = f"{s[0]}–{e[0] if e else 'Present'}"
    return f"{text} (expected)" if expected else text


def classic_dates(start, end, expected=False):
    """Date range on the Classic CV, one format everywhere: 'Jun 2025 – Aug 2025',
    'Sep 2023 – Sep 2027 (expected)'."""
    def fmt(value):
        date = parse_date(value)
        if date is None:
            return "Present"
        return f"{MONTHS[date[1] - 1]} {date[0]}" if date[1] else str(date[0])

    text = f"{fmt(start)} – {fmt(end)}"
    return f"{text} (expected)" if expected else text


def keep_hyphenated_words_whole(html):
    """Wrap words like 'pre-training' so that no line breaks inside them.

    A word split after its hyphen at a line end is glued back without the hyphen
    by text extractors ('Cosmopedia-v2' -> 'Cosmopediav2'), which corrupts keywords.
    """
    parts = re.split(r"(<[^>]+>)", html)  # tags at odd indexes, text at even ones
    parts[::2] = [re.sub(r"(?<![\w-])(\w+(?:-\w+)+)(?![\w-])", r'<span class="nobreak">\1</span>', text)
                  for text in parts[::2]]
    return "".join(parts)


def lower_tildes(html):
    """In CMU Serif, '~' is the raised TeX accent ('˜70 h'), and the font has no centred tilde
    (U+223C): wrap it so that the Classic CSS draws it from another serif, where it sits
    mid-line. The extracted text keeps '~'."""
    parts = re.split(r"(<[^>]+>)", html)  # tags at odd indexes, text at even ones
    parts[::2] = [text.replace("~", '<span class="tilde">~</span>') for text in parts[::2]]
    return "".join(parts)


# ── Output ──

def write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    return path


def without_dates(pdf_bytes):
    return re.sub(rb"/(CreationDate|ModDate) \(D:[^)]*\)", b"", pdf_bytes)


def page_count(pdf_bytes):
    return len(re.findall(rb"/Type\s*/Page\b", pdf_bytes))


# How far the content of the designed CV runs past the bottom of its fixed A4 page, in pixels.
DESIGN_OVERFLOW = """
() => {
  const pageBottom = document.querySelector('.cv-container').getBoundingClientRect().bottom;
  return Math.max(...[...document.querySelectorAll('.sidebar, .main-content')].map(column =>
    column.lastElementChild.getBoundingClientRect().bottom + parseFloat(getComputedStyle(column).paddingBottom) - pageBottom));
}
"""


def render_pdf(browser, html_path, fixed_page=False, fonts=()):
    """Print a page to PDF bytes; paper size and margins come from the page's own CSS.

    `fonts` lists CSS font shorthands that must be loaded, so that a font that failed
    to download (Google Fonts needs the network) stops the build instead of being replaced.
    """
    # Scale factor 2, as the former Puppeteer script used: with system fonts, Chromium
    # places text baselines one pixel differently at scale factor 1.
    context = browser.new_context(color_scheme="light", device_scale_factor=2)
    page = context.new_page()
    page.goto(html_path.as_uri(), wait_until="networkidle")
    page.evaluate("() => document.fonts.ready.then(() => true)")
    missing = [font for font in fonts if not page.evaluate("f => document.fonts.check(f)", font)]
    if missing:
        sys.exit(f"\nError: {html_path.name}: font(s) not loaded: {', '.join(missing)}. Check the network connection.")
    if fixed_page:
        # The designed CV is one fixed A4 page: content past its bottom edge would be cut off silently.
        page.emulate_media(media="print")
        overflow = page.evaluate(DESIGN_OVERFLOW)
        if overflow > 0.5:
            sys.exit(f"\nError: the designed CV does not fit on its A4 page: its content is {overflow:.0f} px "
                     f"(about {overflow / 14:.0f} lines) too long.\nShorten _cv/design.yml.")
    data = page.pdf(prefer_css_page_size=True, print_background=True, tagged=True)
    context.close()
    return data


def save_pdf(data, pdf_path, source):
    """Write a one-page PDF, or stop and say which source to shorten."""
    pages = page_count(data)
    if pages > 1:
        sys.exit(f"\nError: {pdf_path.relative_to(ROOT)} would be {pages} pages long, the limit is 1.\n"
                 f"Shorten {source.relative_to(ROOT)}.")
    # Chromium stamps the time into every PDF: keep the existing file when nothing else
    # changed, so that regenerating does not make git see a new PDF each time.
    if not pdf_path.exists() or without_dates(pdf_path.read_bytes()) != without_dates(data):
        pdf_path.parent.mkdir(parents=True, exist_ok=True)
        pdf_path.write_bytes(data)
    return pdf_path


def make_share_image(browser, env, cv_page, out):
    """A card with a thumbnail of the CV page in its dark theme."""
    context = browser.new_context(viewport={"width": 794, "height": 1123}, device_scale_factor=2, color_scheme="dark")
    page = context.new_page()
    page.goto(cv_page.as_uri(), wait_until="networkidle")
    page.evaluate(OG_THUMBNAIL_STYLES)
    page.wait_for_timeout(300)
    LOCAL.mkdir(exist_ok=True)
    page.locator(".cv-container").screenshot(path=LOCAL / "og-thumb.png")
    context.close()

    card = write(LOCAL / "og-card.html", env.get_template("og.html.j2").render(thumb=(LOCAL / "og-thumb.png").as_uri()))
    # 1200x630 at scale 1, in JPEG: the size Open Graph expects, light enough for link previews
    # (the gradient background compresses badly in PNG).
    context = browser.new_context(viewport={"width": 1200, "height": 630}, device_scale_factor=1)
    page = context.new_page()
    page.goto(card.as_uri(), wait_until="networkidle")
    page.evaluate("() => document.fonts.ready.then(() => true)")
    page.wait_for_timeout(250)
    data = page.screenshot(type="jpeg", quality=85)
    context.close()
    if not out.exists() or out.read_bytes() != data:
        out.write_bytes(data)
    return out


# ── Checks ──

def pdf_text(pdf):
    """Text of a PDF in content-stream order (`pdftotext -raw`), the strictest reading:
    it only separates words that are really separated on the page."""
    try:
        text = subprocess.run(["pdftotext", "-raw", str(pdf), "-"], capture_output=True, text=True, check=True).stdout
    except FileNotFoundError:
        sys.exit("\nError: the checks need pdftotext (package poppler-utils).")
    return re.sub(r"-\n", "-", text)  # a word broken after its hyphen at a line end is one word


def published_files():
    """Files GitHub Pages serves: tracked files outside `_` folders, plus the generated ones."""
    tracked = subprocess.run(["git", "-C", str(ROOT), "ls-files"], capture_output=True, text=True, check=True).stdout
    paths = {ROOT / p for p in tracked.split() if not p.startswith(("_", "."))}
    paths |= set(PDFS.values()) | {ROOT / "cv" / "index.html"}
    return sorted(p for p in paths if p.exists() and p.suffix in {".html", ".css", ".js", ".md", ".txt", ".pdf"})


def contact_differences(design, classic):
    """Contact details and languages that differ between the two sources: the same facts are
    written twice, so a change made in one file only is caught here."""
    differences = []
    for key in ("name", "phone", "email", "location"):
        if design["identity"].get(key) != classic["identity"].get(key):
            differences.append(f"identity.{key}")
    if [link["url"] for link in design["identity"]["links"]] != [link["url"] for link in classic["identity"]["links"]]:
        differences.append("identity.links")
    if design["languages"] != classic["languages"]:
        differences.append("languages")
    return differences


def check_outputs(design, classic):
    failures = []
    differences = contact_differences(design, classic)
    if differences:
        failures.append(f"design.yml and classic.yml differ on: {', '.join(differences)}")
    for version, pdf in PDFS.items():
        source = classic if version.startswith("classic") else design
        summary = plain(next(section for section in source["sections"] if section.get("text"))["text"])
        words = set(pdf_text(pdf).split())
        missing = [word for word in summary.split() if word not in words]
        if missing:
            failures.append(f"{pdf.relative_to(ROOT)}: summary words not found as such in the extracted text: "
                            f"{', '.join(missing)}")
    for path in published_files():
        text = pdf_text(path) if path.suffix == ".pdf" else path.read_text(errors="replace")
        found = [label for label, pattern in FORBIDDEN.items() if re.search(pattern, text)]
        if found:
            failures.append(f"{path.relative_to(ROOT)}: contains {', '.join(found)}")
    if failures:
        sys.exit("\nError: the outputs failed their checks:\n  " + "\n  ".join(failures))
    print(f"  checks: summary readable from the {len(PDFS)} PDFs; "
          f"{', '.join(FORBIDDEN)} absent from {len(published_files())} published files; "
          f"contact details and languages identical in both sources")


def main():
    design, classic = load("design"), load("classic")
    env = Environment(loader=FileSystemLoader(HERE / "templates"), autoescape=True,
                      trim_blocks=True, lstrip_blocks=True, keep_trailing_newline=True)
    env.filters.update(inline=inline, plain=plain, bare_url=bare_url)

    def classic_body(fit=1.0):
        return Markup(lower_tildes(keep_hyphenated_words_whole(
            env.get_template("classic_body.html.j2").render(cv=classic, dates=classic_dates, fit=fit))))

    def classic_page(name, paper, fit=1.0):
        return write(LOCAL / f"{name}.html", env.get_template("classic.html.j2").render(
            cv=classic, paper=paper, body=classic_body(fit), font_dir=(ROOT / "cv" / "fonts").as_uri()))

    cmu = ("400 14px 'CMU Serif'", "700 14px 'CMU Serif'", "italic 400 14px 'CMU Serif'")
    outputs = []
    with sync_playwright() as p:
        browser = p.chromium.launch()

        # Classic A4: the page the Classic text is written for. It must fit as is.
        a4 = render_pdf(browser, classic_page("classic-a4", "A4"), fonts=cmu)
        outputs.append(save_pdf(a4, PDFS["classic-a4"], SOURCES["classic"]))

        # Classic US Letter: the same text on a shorter page, scaled down until it fits.
        fit = 1.0
        letter = render_pdf(browser, classic_page("classic-letter", "Letter", fit), fonts=cmu)
        while page_count(letter) > 1 and fit - FIT_STEP >= LETTER_MIN_FIT - 1e-9:
            fit = round(fit - FIT_STEP, 2)
            letter = render_pdf(browser, classic_page("classic-letter", "Letter", fit), fonts=cmu)
        outputs.append(save_pdf(letter, PDFS["classic-letter"], SOURCES["classic"]))

        # The CV page shows the designed CV and embeds both Classic versions as previews:
        # each preview is exactly the HTML printed into its PDF.
        page = write(ROOT / "cv" / "index.html", env.get_template("design.html.j2").render(
            cv=design, dates=design_dates, font_dir="fonts",
            classic_a4=classic_body(), classic_letter=classic_body(fit),
            pdfs={version: pdf.name for version, pdf in PDFS.items()}))
        outputs.insert(0, page)
        outputs.append(save_pdf(render_pdf(browser, page, fixed_page=True,
                                           fonts=("800 26px 'Schibsted Grotesk'", "500 10px 'IBM Plex Mono'")),
                                PDFS["design-a4"], SOURCES["design"]))
        outputs.append(make_share_image(browser, env, page, ROOT / "figures" / "og-cv.jpg"))
        browser.close()

    for path in outputs:
        print(f"  -> {path.relative_to(ROOT)}")
    if fit < 1:
        print(f"  US Letter: Classic text scaled to {fit:.0%} to fit the page")
    check_outputs(design, classic)


if __name__ == "__main__":
    main()
