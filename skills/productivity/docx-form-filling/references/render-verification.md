# Verifying an Office deliverable's render (no poppler needed)

Goal: prove the file opens, paginates, and shows every column/row before the user opens it on a phone. LibreOffice plus stdlib only — never `pip install` a PDF stack for this.

## 1. Cheap path: page-1 PNG + vision

```bash
soffice --headless --convert-to png "file.docx" --outdir /tmp/chk    # A4 portrait = 795x1124
```

Then `vision_analyze(path, question)`. Ask for the failure modes that text checks miss: 文字溢出单元格 / 右侧被切到页外 / 标题或表头不完整 / 空列 / 错误值(#NAME? #VALUE! #REF!) / 大片畸形空白。

The `javaldx` warning is noise. PNG export is always **page 1 only**, and for a workbook it is the **first tab**, not the active one (`wb.active=` does not change it).

## 2. Page count

```python
d = open(pdf_path, "rb").read()
pages = d.count(b"/Type/Page") - d.count(b"/Type/Pages")
```

Works on LibreOffice output. If it returns 0, the page dicts are inside compressed object streams — fall back to `zlib.decompress` per `stream` and count there (`pdf_pages()` in `docx-form-filling/templates/fill_docx_table.py`).

Use page count as a hard assertion: a two-page-per-record form must yield `2 x N` pages. If it drifts, a row grew.

## 3. Render a page other than the first

Copy the file, delete the body that precedes the page break, convert the copy:

```python
from docx import Document
W = '{http://schemas.openxmlformats.org/wordprocessingml/2006/main}'
doc = Document(src); body = doc.element.body
idx = next(i for i, el in enumerate(body)
           if el.tag == W+'p' and 'w:type="page"' in el.xml)
for el in list(body)[:idx+1]:
    if el.tag != W+'sectPr':
        body.remove(el)
doc.save(tmp)
```

Two artifacts to ignore in that render: the footer restarts at 第 1 页, and the section still carries the original page size. Judge only layout and clipping.

## 4. Render a specific worksheet

`wb.move_sheet(name, offset=-index)` then save a temp copy. **That save strips every cached formula value**, and LibreOffice may not recompute on load, so the render shows blanks and `#NAME?` on cells that are fine — do not report that as a defect.

Rule: judge formulas on the ORIGINAL file.

```python
load_workbook(path, data_only=True)   # cached values after recalc.py
```

Assert the arithmetic instead of eyeballing it: totals equal the sum of their buckets, a rate equals `n/d`, an ID count equals the rows you wrote. Only then report.

## 5. What a green `recalc.py` does and does not prove

It proves every formula parsed and evaluated **in LibreOffice**. It does not prove Excel will agree: LibreOffice coerces text that looks like a date/number, Excel raises `#VALUE!`. Anything type-sensitive (date subtraction, `AVERAGE` over a column) must be verified as real `datetime.date` / numeric cells, not strings, before delivery.
