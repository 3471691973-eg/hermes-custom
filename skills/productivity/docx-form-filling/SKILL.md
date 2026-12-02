---
name: docx-form-filling
description: "Use when authoring or filling Word/Excel table templates."
version: 1.0.0
author: hermes-curator
license: MIT
metadata:
  hermes:
    tags: [docx, office, forms, tables, chinese]
    related_skills: [docx, xlsx, chinese-coursework-docx]
---

# Authoring and filling Word/Excel table templates

## When to Use

- The user sends a `.docx`/`.xlsx` containing an empty or partly empty table (统计表、报名表、名单、汇总表、签到表) and says the data is coming.
- Records arrive in several chat messages — one group/宿舍/class per message — possibly with a "wait until I say 开始" instruction.
- The ask is "把信息填进去": the template's structure and formatting must survive, only the cells change.

Skip this skill for prose documents from scratch (that is `docx`) or for computing on an existing spreadsheet (that is `xlsx`).

**模版 vs project-specific.** A request phrased 模版/模板, or naming a generic artifact (测试表、BUG记录表、周报模板、报名表), wants a project-agnostic template: generic module names, dropdowns pre-set, 2–3 grey 示例行 the user deletes, and a 填写说明 sheet. Do not burn a clarification round on "which project" — that is a sign you read 模版 as an instance. Ask only when the artifact's content is genuinely unknowable without the project (that system's real 模块清单).

**Word or Excel?** Word for anything that needs 截图/证据 ("方便插入图片") or per-record narrative; Excel for registers you sort, count and filter. A bug artefact is usually BOTH: a Word form per defect plus an Excel tracker, joined by a shared ID column.

## Authoring the template from scratch

Shape: one workbook per register (说明 / 分工 / 明细 / 统计看板 sheets), one Word form per record type, and a fixed ID scheme shared across the files.

**Excel register (openpyxl)**
- Row 1 merged title, row 2 grey hint line, row 3 header, row 4+ data; freeze below the header and `auto_filter` the header row.
- Data validation on every enumerated column (状态/严重程度/优先级/类型) so the dashboard's `COUNTIF` actually matches. `DataValidation(type="list", formula1='"通过,失败"', showDropDown=False)` — the flag is inverted in OOXML, `False` SHOWS the dropdown.
- Conditional formatting on the status column only, one colour per terminal state; keep it to that column or the sheet turns into confetti.
- 统计看板: every figure a `COUNTIF/COUNTIFS/AVERAGE` over the data range, never a typed total; state on the sheet that the range is sized for N rows and must be widened when exceeded.
- **Dates must be real `datetime.date` cells** with `number_format="yyyy-mm-dd"`. A `"2026-11-03"` string subtracts to `#VALUE!` in Excel — LibreOffice silently coerces it during `recalc.py`, so a green recalc does NOT prove the workbook is Excel-safe. This is the easiest way to ship a broken template.
- Leave data-row heights unset (auto-fit) or generous; a fixed height clips whatever wraps in the long-text columns.

**Word form (python-docx)**
- Write `build_form(doc, data)` and call it twice — blank 模板 then `add_page_break()` then a filled 示例 — so layout can never drift between the two.
- Put the 截图 cell in early and make it big: one bordered row, 6–8 cm, text `【在此处粘贴截图：界面/报错/日志/修复后验证】…`, not image placeholders.
- Decide the page split yourself (`add_page_break()` before 证据/处理/验证) and repeat `编号 xxx（续） 问题摘要：…` at the top of the continuation page; left to the renderer it lands mid-table.
- `cantSplit` on every row, `tblHeader` on header rows, label cells shaded `DEEAF6`.
- Set both `run.font.name` and `w:rFonts/@w:eastAsia`; a name-only font leaves CJK in the default 等线.
- Placeholders must fit their cell (`＿＿＿＿-＿＿-＿＿`, not `＿＿＿＿年＿＿月＿＿日`) or the last glyph wraps and reads as broken.

**Print setup** — every sheet gets `orientation="landscape"`, `fitToWidth=1`, `fitToHeight=0`, `pageSetUpPr.fitToPage=True`. Two traps:
- A merged title wider than the printable width puts its centred text OFF the page: the render shows an empty coloured bar, no truncation, no error. Fix by narrowing columns, not by shrinking the font.
- A 20+ column register does print into one page width, at ~6 pt. Say so in 说明 (建议 A3 横向或只打印关键列) instead of pretending it is readable.

Class of task: the user hands over a blank or half-blank Office table (统计表、报名表、名单、汇总表) and feeds the records in chat — usually over several messages, sometimes one dorm/group per message — then says 开始. The deliverable is a filled file that opens, prints, and matches the input cell for cell.

`references/test-artifacts.md` carries the full column set, status machine and ID linkage for the 项目测试表 / BUG记录表 / BUG修改情况追踪表 set — start there instead of re-deriving the columns.

## Workflow

1. **Read the template's structure before touching it.** With `python-docx`: paragraphs, `len(doc.tables)`, `len(rows) x len(columns)`, header cells, how many blank data rows exist, per-cell `w:tcW` and `gridCol` widths. Report back the column list, the blank-row capacity, and any inconsistency you can see (filename says 2026级 but the in-table title says 26级; 学院 in filename vs 学校 in title). Those become questions, not silent edits.
2. **Persist every batch immediately** to a workspace JSON (`{"entries": [...], "defaults": {...}, "open_questions": [...]}`) and echo a compact parsed table back. Records arrive across many messages; context alone cannot survive, and the echo is how the user catches a misread name or phone number cheaply. Edit that file with `patch`, not `write_file` (write_file refuses stale overwrites).
3. **Do not write to the document until the user says go.** While collecting, keep replies to 1–3 lines: what landed, running total, group tally.
4. **At go-ahead, ask all still-open fields in ONE `clarify` call** (choices, recommended first) — e.g. 系部/班级/性别 defaults and the one free-text column's wording (留空 vs a fixed phrase). Never fabricate a column's content because it is unspecified, and never ask one question per field.
5. **Write a new file** (`原名（已填写）.docx`) next to the output dir; leave the original untouched.
6. **Add rows by cloning a formatted blank row** (`copy.deepcopy(table.rows[-1]._tr)` then `table._tbl.append(...)`). Never construct rows/cells from scratch — you lose borders, shading, row height and cell margins.
7. **Fill cells**: clear existing runs, set `w:rFonts` for ascii/hAnsi/eastAsia/cs + `w:hint="eastAsia"`, explicit `Pt(size)`, centered paragraph, `space_before/after = 0`, `cell.vertical_alignment = CENTER`.
8. **Verify by reopening the saved file** and comparing every cell against the source list: row count = title + header + N, no empty cells, phone/id columns match their regex and are unique, per-group tally equals the input. Report the counts, not adjectives.

`templates/fill_docx_table.py` is a working starter for steps 6–8 plus all the layout code below — copy it and change the CONFIG block.

## Fit the table to the page

Chinese form templates routinely carry column widths wider than the printable text area (grid total 6.8in against a 5.8in text column), so a phone-number column wraps on every row.

- Text width in twips: `(section.page_width - section.left_margin - section.right_margin) / 635`.
- Measure, don't guess: `ImageFont.truetype(font_path, int(pt*4)).getlength(s) / 4` gives points. CJK ≈ 0.8em per char, digits ≈ 0.5–0.6em — budget 11 digits at 10pt as ~66pt, i.e. ~1450 twips including margins.
- Column width = `max(header width at its size, longest data cell width) + 2 * cell margin`, converted with `pt * 20 = twips`. Size the header at its own larger size or it wraps even when the data fits.
- Apply deterministically: `w:tblW` type `dxa` = sum of widths, `w:tblLayout` type `fixed`, `w:tblCellMar` left/right 40–50 twips, then rewrite every `w:gridCol/@w:w` and every cell's `w:tcW`.
- **Pitfall — silent ignore:** `tblPr` children are schema-ordered (`tblStyle, tblpPr, ... tblW, jc, tblCellSpacing, tblInd, tblBorders, shd, tblLayout, tblCellMar, tblLook`). Appending `tblLayout`/`tblCellMar` at the end makes LibreOffice drop them and keep the template's original widths; you see no error, only an unchanged layout. Insert with an order-aware helper (in the template).

## Pagination

- `w:trHeight hRule="atLeast"` lets the renderer expand each row to its own line height, so a table whose arithmetic fits one page still spills onto a second. For a fixed look use `hRule="exact"` at about 1.35–1.6× the font size (≈320 twips for 10pt text): uniform single-line rows, one page. Keep exact height above the font's line height (~1.3em) or glyphs clip in Word.
- Put `w:tblHeader` on the header row's `trPr` as insurance for multi-page output.

## Verify the render without poppler

`pdftotext`, `pdfinfo`, `pdftoppm`, `pypdf` and `fitz` may all be absent; the check needs no installs — LibreOffice plus stdlib `zlib` is enough. Do not `pip install` into the user's environment for a verification step.

Fastest eye check on any Office file: `soffice --headless --convert-to png <file> --outdir <dir>` renders page 1 at 795×1124, then open that PNG with `vision_analyze` and ask specifically about 裁切/溢出/缺失标题/空列/错误值. Text-only assertions pass happily on a page that is 60% clipped — look at it before delivering. `references/render-verification.md` has the page-2, per-sheet, and false-alarm caveats.

- Convert: `soffice --headless --convert-to pdf --outdir <dir> out.docx` (the `javaldx` warning is noise).
- Page count: `zlib.decompress` each `stream` in the PDF and count `/Type /Page`; a regex over the raw bytes returns 0 because the page dicts sit in compressed object streams. `pdf_pages()` in the template script does this.
- Row geometry: pull `1 0 0 1 x y Tm` (fallback `Td`) from the decompressed content stream, take distinct `y`. One repeated gap ≈ row height; N-1 identical gaps prove N uniform single-line rows, and a gap below the font size means clipped or overlapping text.
- LibreOffice's own computed layout: `--convert-to fodt`, then read `style:column-width` on `table-column` styles and `style:row-height` / `style:min-row-height` on `table-row` styles. This is the authoritative check that your width edits were applied.

## Delivery

- Send the `.docx` and the rendered `.pdf` preview (the user is on WeChat, often on a phone). Confirm the page count with `pdf_pages()` before claiming it fits on one page.
- Report in ≤5 lines: 改动 / 验证 / 风险 / 下一步 — counts and the verification numbers, not adjectives.
- Then state explicitly what you did **not** change and offer the fix: an in-table title that disagrees with the filename, a 舍长 marker that has no column, ordering (as received vs sorted by 宿舍).
- Flag layout edits as edits. "改了列宽使手机号不换行" earns trust; an unexplained visual change to their template does not.
