# -*- coding: utf-8 -*-
"""中文课程作业报告脚手架（python-docx）。

复制到 scratch 目录，改 CONFIG / CONTENT / TABLES / REFS 后运行：
    /home/ubuntu/.hermes/hermes-agent/venv/bin/python build_report.py
已内置：宋体小四正文 + 1.5 倍行距 + 首行缩进 2 字、黑体小三/四号标题、
封面独立成节不编页码、正文页码从 1 起、表题居中、表格、参考文献。
"""
import re

from docx import Document
from docx.enum.section import WD_SECTION
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_LINE_SPACING
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt

SONG, HEI = "宋体", "黑体"
BODY_PT, H1_PT, H2_PT, SMALL_PT = 12, 15, 14, 10.5  # 小四 / 小三 / 四号 / 五号

CONFIG = {
    "course": "《跟着影视剧学管理》",
    "title": "现制茶饮行业某某公司成本领先战略分析",
    "name": "姓名",
    "sid": "学号",
    "class_name": "班级",
    "major": "专业",
    "teacher": "任课教师",
    "date": "2026 年 10 月 27 日",
    "out": "/home/ubuntu/姓名-学号-选题.docx",
}

# ("h1"|"h2"|"p"|"caption"|"ref", text) —— 表格用 TABLES，在 CONTENT 里写 ("table", 序号)
CONTENT = [
    ("h1", "第一部分　企业与行业概况"),
    ("p", "一段正文。每个自然段一个观点，结论先行，数据后随文标注来源（机构，年份）。"),
    ("h1", "参考文献"),
]

TABLES = [
    {
        "caption": "表 1　示例矩阵",
        "header": ["", "有利因素", "不利因素"],
        "rows": [
            ["内部条件", "S 优势\nS1 …\nS2 …", "W 劣势\nW1 …"],
            ["外部环境", "O 机会\nO1 …", "T 威胁\nT1 …"],
        ],
        "bold_first_col": True,
    }
]

REFS = [
    "[1] 机构. 标题[R]. 年份.",
    "[2] 机构. 标题[EB/OL]. 日期.",
]


def set_run(run, font_name, size_pt, bold=False):
    run.font.name = font_name
    run.font.size = Pt(size_pt)
    run.bold = bold
    rpr = run._element.get_or_add_rPr().get_or_add_rFonts()
    for attr in ("w:eastAsia", "w:ascii", "w:hAnsi"):
        rpr.set(qn(attr), font_name)


def body(doc, text, indent_chars=2):
    p = doc.add_paragraph()
    pf = p.paragraph_format
    pf.line_spacing_rule = WD_LINE_SPACING.ONE_POINT_FIVE
    pf.space_before = Pt(0)
    pf.space_after = Pt(0)
    if indent_chars:
        pf.first_line_indent = Pt(BODY_PT * indent_chars)
    set_run(p.add_run(text), SONG, BODY_PT)


def heading(doc, text, level):
    p = doc.add_paragraph()
    pf = p.paragraph_format
    pf.line_spacing_rule = WD_LINE_SPACING.ONE_POINT_FIVE
    pf.space_before = Pt(12 if level == 1 else 6)
    pf.space_after = Pt(6 if level == 1 else 3)
    set_run(p.add_run(text), HEI, H1_PT if level == 1 else H2_PT, bold=True)


def caption(doc, text):
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.space_before = Pt(6)
    p.paragraph_format.space_after = Pt(3)
    set_run(p.add_run(text), SONG, SMALL_PT)


def fill_cell(cell, text, bold=False, align=WD_ALIGN_PARAGRAPH.LEFT):
    cell.text = ""
    p = cell.paragraphs[0]
    p.alignment = align
    pf = p.paragraph_format
    pf.line_spacing_rule = WD_LINE_SPACING.SINGLE
    pf.space_before = Pt(2)
    pf.space_after = Pt(2)
    for i, line in enumerate(str(text).split("\n")):
        if i:
            p.add_run().add_break()
        set_run(p.add_run(line), SONG, SMALL_PT, bold=bold)


def add_table(doc, spec):
    caption(doc, spec["caption"])
    header, rows = spec["header"], spec["rows"]
    table = doc.add_table(rows=len(rows) + 1, cols=len(header))
    table.style = "Table Grid"
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    for j, h in enumerate(header):
        fill_cell(table.cell(0, j), h, bold=True, align=WD_ALIGN_PARAGRAPH.CENTER)
    for i, row in enumerate(rows, start=1):
        for j, value in enumerate(row):
            fill_cell(
                table.cell(i, j),
                value,
                bold=bool(spec.get("bold_first_col")) and j == 0,
                align=WD_ALIGN_PARAGRAPH.CENTER if j == 0 else WD_ALIGN_PARAGRAPH.LEFT,
            )
    return table


def page_number_footer(section):
    """页脚居中 PAGE 域（配合新节 pgNumType start=1 才会从 1 起编）。"""
    footer = section.footer
    p = footer.paragraphs[0] if footer.paragraphs else footer.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    fld = OxmlElement("w:fldSimple")
    fld.set(qn("w:instr"), "PAGE")
    run = OxmlElement("w:r")
    text = OxmlElement("w:t")
    text.text = "1"
    run.append(text)
    fld.append(run)
    p._p.append(fld)


def build():
    doc = Document()
    style = doc.styles["Normal"]
    style.font.name = SONG
    style.font.size = Pt(BODY_PT)
    style.element.rPr.rFonts.set(qn("w:eastAsia"), SONG)

    sec = doc.sections[0]
    for s in (sec,):
        s.top_margin = s.bottom_margin = Cm(2.54)
        s.left_margin = s.right_margin = Cm(3.0)

    # ---- 封面（本节不放页码）----
    for _ in range(4):
        doc.add_paragraph()
    cover = [
        (f"课程名称：　{CONFIG['course']}", 16, True),
        (f"选题名称：　{CONFIG['title']}", 16, True),
        (f"姓　　名：　{CONFIG['name']}", 14, False),
        (f"学　　号：　{CONFIG['sid']}", 14, False),
        (f"班　　级：　{CONFIG['class_name']}", 14, False),
        (f"专　　业：　{CONFIG['major']}", 14, False),
        (f"任课教师：　{CONFIG['teacher']}", 14, False),
        (f"提交日期：　{CONFIG['date']}", 14, False),
    ]
    for text, size, bold in cover:
        p = doc.add_paragraph()
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p.paragraph_format.line_spacing = 2.0
        set_run(p.add_run(text), SONG, size, bold=bold)

    # ---- 正文新节：页码从 1 起 ----
    body_sec = doc.add_section(WD_SECTION.NEW_PAGE)
    body_sec.top_margin = body_sec.bottom_margin = Cm(2.54)
    body_sec.left_margin = body_sec.right_margin = Cm(3.0)
    pg = OxmlElement("w:pgNumType")
    pg.set(qn("w:start"), "1")
    body_sec._sectPr.append(pg)
    body_sec.footer.is_linked_to_previous = False
    page_number_footer(body_sec)

    table_idx = 0
    for kind, payload in CONTENT:
        if kind == "h1":
            heading(doc, payload, 1)
        elif kind == "h2":
            heading(doc, payload, 2)
        elif kind == "p":
            body(doc, payload)
        elif kind == "caption":
            caption(doc, payload)
        elif kind == "table":
            add_table(doc, TABLES[payload if isinstance(payload, int) else table_idx])
            table_idx += 1
        elif kind == "ref":
            p = doc.add_paragraph()
            pf = p.paragraph_format
            pf.line_spacing_rule = WD_LINE_SPACING.ONE_POINT_FIVE
            pf.space_before = Pt(0)
            pf.space_after = Pt(0)
            set_run(p.add_run(payload), SONG, SMALL_PT)

    for ref in REFS:
        p = doc.add_paragraph()
        pf = p.paragraph_format
        pf.line_spacing_rule = WD_LINE_SPACING.ONE_POINT_FIVE
        pf.space_before = Pt(0)
        pf.space_after = Pt(0)
        set_run(p.add_run(ref), SONG, SMALL_PT)

    doc.save(CONFIG["out"])

    # 验收：正文汉字数（排除封面、表格、参考文献）
    chars, started = 0, False
    for p in doc.paragraphs:
        t = p.text.strip()
        if t.startswith("第一部分"):
            started = True
        if t.startswith("参考文献"):
            started = False
        if started:
            chars += len(re.findall(r"[\u4e00-\u9fff]", t))
    print("saved:", CONFIG["out"])
    print("body_chinese_chars:", chars, "| sections:", len(doc.sections), "| tables:", len(doc.tables))


if __name__ == "__main__":
    build()
