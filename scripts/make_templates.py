"""Build the default template library in templates/.

Run: python scripts/make_templates.py
To add a template, copy a function below and change fonts, sizes, colors, margins.
Users can also upload their own .docx in the UI.
"""
from pathlib import Path

import docx
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Pt, RGBColor

OUT = Path(__file__).resolve().parent.parent / "templates"


def _bottom_border(style, color="808080"):
    pPr = style.element.get_or_add_pPr()
    bdr = OxmlElement("w:pBdr")
    b = OxmlElement("w:bottom")
    for k, v in {"w:val": "single", "w:sz": "6", "w:space": "1", "w:color": color}.items():
        b.set(qn(k), v)
    bdr.append(b)
    pPr.append(bdr)


def _base(font, body_pt, margin_in, accent, center_header, ruled):
    d = docx.Document()
    for s in d.sections:
        s.left_margin = s.right_margin = Inches(margin_in)
        s.top_margin = s.bottom_margin = Inches(margin_in * 0.8)
    st = d.styles
    normal = st["Normal"]
    normal.font.name, normal.font.size = font, Pt(body_pt)
    normal.element.rPr.rFonts.set(qn("w:eastAsia"), font)
    normal.paragraph_format.space_after = Pt(3)

    title = st["Title"]
    title.font.name, title.font.size, title.font.bold = font, Pt(22), True
    title.font.color.rgb = RGBColor.from_string(accent)
    title.paragraph_format.space_after = Pt(0)
    # The default Title style has a border; remove it for a cleaner look.
    for el in title.element.findall(".//" + qn("w:pBdr")):
        el.getparent().remove(el)

    sub = st["Subtitle"]
    sub.font.name, sub.font.size, sub.font.italic = font, Pt(body_pt), False
    sub.font.color.rgb = RGBColor(0x55, 0x55, 0x55)
    sub.paragraph_format.space_after = Pt(8)

    if center_header:
        title.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.CENTER
        sub.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.CENTER

    h1 = st["Heading 1"]
    h1.font.name, h1.font.size, h1.font.bold = font, Pt(body_pt + 2), True
    h1.font.color.rgb = RGBColor.from_string(accent)
    h1.paragraph_format.space_before, h1.paragraph_format.space_after = Pt(10), Pt(3)
    if ruled:
        _bottom_border(h1, accent)

    h2 = st["Heading 2"]
    h2.font.name, h2.font.size, h2.font.bold = font, Pt(body_pt), True
    h2.font.color.rgb = RGBColor(0x22, 0x22, 0x22)
    h2.paragraph_format.space_before, h2.paragraph_format.space_after = Pt(6), Pt(1)

    lb = st["List Bullet"]
    lb.font.name, lb.font.size = font, Pt(body_pt)
    lb.paragraph_format.space_after = Pt(1)

    for name in ("Title", "Subtitle", "Heading 1", "Heading 2", "List Bullet"):
        rpr = st[name].element.get_or_add_rPr()
        rpr.get_or_add_rFonts().set(qn("w:ascii"), font)
        rpr.get_or_add_rFonts().set(qn("w:hAnsi"), font)
    return d


TEMPLATES = {
    "resume_classic.docx": dict(font="Georgia", body_pt=10.5, margin_in=0.8, accent="1F3864", center_header=True, ruled=True),
    "resume_modern.docx": dict(font="Calibri", body_pt=10.5, margin_in=0.7, accent="0F766E", center_header=False, ruled=False),
    "resume_compact.docx": dict(font="Arial", body_pt=9.5, margin_in=0.6, accent="333333", center_header=False, ruled=True),
    "cover_classic.docx": dict(font="Georgia", body_pt=11, margin_in=1.0, accent="1F3864", center_header=False, ruled=False),
    "cover_modern.docx": dict(font="Calibri", body_pt=11, margin_in=1.0, accent="0F766E", center_header=False, ruled=False),
}

if __name__ == "__main__":
    OUT.mkdir(exist_ok=True)
    for fname, opts in TEMPLATES.items():
        _base(**opts).save(OUT / fname)
        print("wrote", OUT / fname)
