"""Starter: fill a .docx table template with records supplied as JSON.

Adapt CONFIG, keep the rest. The boilerplate already handles the two things
that silently break Chinese form templates:
  * tblPr children must stay in schema order or LibreOffice/Word ignore them
  * column widths must be measured and fitted to the page text area

Requires python-docx + Pillow (present on this host).
"""
import copy
import json
import os
import re
import zlib

from PIL import ImageFont
from docx import Document
from docx.enum.table import WD_ALIGN_VERTICAL
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Pt

# ---------------------------------------------------------------- CONFIG
SRC = "/path/to/template.docx"          # untouched input
OUT = "/path/to/out（已填写）.docx"       # new file, never SRC
DATA = "/path/to/entries.json"           # {"entries": [...], "defaults": {...}}
# cell content per row; "@<key>" pulls from the entry, defaults, or generated 序号
ROW_TEMPLATE = ["@{序号}", "@{系部}", "@{班级}", "@{宿舍}",
                "@{姓名}", "@{性别}", "@{手机号}", "@{基本情况}"]
FONT_FILE = "/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc"  # any CJK sans, for measuring
DATA_PT, HEADER_PT = 10.0, 12.0
ROW_TWIPS = 320                          # exact row height for a one-page table
# ------------------------------------------------------------ END CONFIG

TOP = ["w:tblStyle", "w:tblpPr", "w:tblOverlap", "w:bidiVisual",
       "w:tblStyleRowBandSize", "w:tblStyleColBandSize", "w:tblW", "w:jc",
       "w:tblCellSpacing", "w:tblInd", "w:tblBorders", "w:shd",
       "w:tblLayout", "w:tblCellMar", "w:tblLook"]


def _tag(el):
    return next(t for t in TOP if qn(t) == el.tag)


def insert_ordered(parent, el):
    """Insert into tblPr at its schema position; appending breaks the layout."""
    later = set(qn(t) for t in TOP[TOP.index(_tag(el)) + 1:])
    for child in list(parent):
        if child.tag in later:
            child.addprevious(el)
            return
    parent.append(el)


def width_pt(text, size_pt):
    return ImageFont.truetype(FONT_FILE, int(size_pt * 4)).getlength(str(text)) / 4.0


def plan_widths(headers, rows, margin_tw=50):
    """Column widths in twips, each fitting its widest cell."""
    out = []
    for i, h in enumerate(headers):
        need = max(width_pt(h, HEADER_PT),
                   max((width_pt(r[i], DATA_PT) for r in rows), default=0))
        out.append(need * 20 + 2 * margin_tw)
    return out


def shrink_to_fit(widths, limit):
    """Trim the widest columns until the total fits the text area."""
    w = list(widths)
    while sum(w) > limit:
        i = w.index(max(w))
        w[i] -= min(40, sum(w) - limit)
    return w


def apply_layout(table, widths):
    tblPr = table._tbl.tblPr
    for tag in ("w:tblW", "w:tblLayout", "w:tblCellMar"):
        for el in tblPr.findall(qn(tag)):
            tblPr.remove(el)
    tblW = OxmlElement("w:tblW")
    tblW.set(qn("w:type"), "dxa")
    tblW.set(qn("w:w"), str(sum(widths)))
    insert_ordered(tblPr, tblW)
    lay = OxmlElement("w:tblLayout")
    lay.set(qn("w:type"), "fixed")
    insert_ordered(tblPr, lay)
    mar = OxmlElement("w:tblCellMar")
    for side, v in (("w:top", "0"), ("w:left", "50"), ("w:bottom", "0"), ("w:right", "50")):
        e = OxmlElement(side)
        e.set(qn("w:w"), v)
        e.set(qn("w:type"), "dxa")
        mar.append(e)
    insert_ordered(tblPr, mar)
    for gc, w in zip(table._tbl.tblGrid.findall(qn("w:gridCol")), widths):
        gc.set(qn("w:w"), str(w))
    for row in table.rows:
        for cell, w in zip(row.cells, widths):
            tcPr = cell._tc.tcPr
            tcW = tcPr.find(qn("w:tcW"))
            if tcW is None:
                tcW = OxmlElement("w:tcW")
                tcPr.insert(0, tcW)
            tcW.set(qn("w:type"), "dxa")
            tcW.set(qn("w:w"), str(w))


def put(cell, text, size=DATA_PT):
    cell.vertical_alignment = WD_ALIGN_VERTICAL.CENTER
    p = cell.paragraphs[0]
    for r in list(p.runs):
        r._element.getparent().remove(r._element)
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.space_before = Pt(0)
    p.paragraph_format.space_after = Pt(0)
    p.paragraph_format.line_spacing = 1.0
    run = p.add_run(str(text))
    run.font.size = Pt(size)
    rPr = run._element.get_or_add_rPr()
    rf = rPr.find(qn("w:rFonts"))
    if rf is None:
        rf = OxmlElement("w:rFonts")
        rPr.insert(0, rf)
    for a in ("w:ascii", "w:hAnsi", "w:eastAsia", "w:cs"):
        rf.set(qn(a), "微软雅黑")
    rf.set(qn("w:hint"), "eastAsia")


def main():
    payload = json.load(open(DATA, encoding="utf-8"))
    entries, defaults = payload["entries"], payload.get("defaults", {})
    doc = Document(SRC)
    table = doc.tables[0]
    # row 0 is the merged title row, row 1 the column headers, rows 2.. are data.
    # Confirm both indices after inspecting the template.
    headers = [c.text.strip() for c in table.rows[1].cells]

    keys = [t.strip("@{} ") for t in ROW_TEMPLATE]
    rows = []
    for i, e in enumerate(entries, 1):
        scope = dict(defaults, **e, 序号=str(i))
        rows.append([scope.get(k, "") for k in keys])

    sec = doc.sections[0]
    limit = (sec.page_width - sec.left_margin - sec.right_margin) / 635
    widths = shrink_to_fit(plan_widths(headers, rows), int(limit))
    print("text area twips:", int(limit), "| table twips:", sum(widths))
    apply_layout(table, widths)

    # grow the table by cloning the template's formatted blank row
    template_tr = copy.deepcopy(table.rows[-1]._tr)
    while len(table.rows) - 2 < len(rows):
        table._tbl.append(copy.deepcopy(template_tr))
    for i, vals in enumerate(rows):
        for cell, v in zip(table.rows[2 + i].cells, vals):
            put(cell, v)
    for row in table.rows[2:]:
        trPr = row._tr.get_or_add_trPr()
        h = trPr.find(qn("w:trHeight"))
        if h is None:
            h = OxmlElement("w:trHeight")
            trPr.append(h)
        h.set(qn("w:val"), str(ROW_TWIPS))
        h.set(qn("w:hRule"), "exact")
    hdr = table.rows[1]._tr.get_or_add_trPr()
    if hdr.find(qn("w:tblHeader")) is None:
        hdr.append(OxmlElement("w:tblHeader"))

    doc.save(OUT)

    # verify content by reopening the saved file
    tc = Document(OUT).tables[0]
    bad = sum(1 for i, vals in enumerate(rows)
              if [c.text.strip() for c in tc.rows[2 + i].cells] != [str(v) for v in vals])
    empties = sum(1 for r in tc.rows[2:] for c in r.cells if not c.text.strip())
    print("data rows:", len(tc.rows) - 2, "| mismatches:", bad, "| empty cells:", empties)
    print("saved:", OUT, os.path.getsize(OUT), "bytes")


def pdf_pages(pdf_path):
    """Page count without pypdf/poppler: decompress object streams first."""
    raw = open(pdf_path, "rb").read()
    blob = b""
    for m in re.finditer(rb"stream\r?\n", raw):
        try:
            blob += zlib.decompress(raw[m.end():m.end() + 500000])
        except Exception:
            pass
    return len(re.findall(rb"/Type\s*/Page[^s]", raw + blob))


if __name__ == "__main__":
    main()
