# Delivering the audit report

## Inline first

- Default: **one complete message in chat**. On messaging platforms a file means download, open, select, re-copy — users say so outright. A document is a supplement, never the only copy.
- Shape that works: numbered sections matching what was asked, tables for matrices, a status legend (实测 / 代码证据 / 配置未验证 / 不具备 / 无法确认), a P0–P3 problem table with an evidence column, a phased plan carrying change + files + complexity + risk + rollback + acceptance, a "待确认" list, and a compliance appendix.
- Length is fine when the report *is* the deliverable; padding is not. Every claim keeps its evidence tag.
- If a prior report exists, re-derive its numbers before repeating them and add a corrections section where they were wrong.

## When the user asks for a document ("整理成文档发给我")

Check the box first, do not assume:

```bash
which pandoc libreoffice soffice wkhtmltopdf
python3 -c "import docx" 2>&1 | tail -1
```

A bare server usually has none of them. Install into a throwaway venv, never into the system interpreter (PEP 668 blocks it):

```bash
uv venv /tmp/docvenv -q
uv pip install --python /tmp/docvenv/bin/python python-docx -q
```

Build the document with a script (section titles, `Table Grid` tables, bullet lists), not by hand-editing XML.

### CJK fonts — the one trick that matters

Setting `run.font.name` alone leaves Chinese in a fallback serif. Set both the run font and the East Asian attribute:

```python
rPr = run._element.get_or_add_rPr()
rFonts = rPr.find(qn('w:rFonts')) or OxmlElement('w:rFonts')
rFonts.set(qn('w:eastAsia'), '微软雅黑'); rFonts.set(qn('w:ascii'), 'Calibri')
rPr.append(rFonts)
```

Also: `table.style = 'Table Grid'` exists in the default template (named accent styles may not); shade the first row via a `w:shd` element; set page margins from `doc.sections[0]`.

### Verify, then offer both formats

- Read the generated file back with `read_file` — it extracts `.docx` text. Check that the last section and a mid-document table both appear; a silent table loss is the usual failure.
- Derive a Markdown companion from the finished docx by walking `doc.element.body` (paragraphs by style name → `#` levels, `w:tbl` → GitHub pipe tables). Cheap, portable, and it cannot drift from the docx.
- Deliver with absolute paths (`MEDIA:/abs/path.docx`) and say plainly where the files and the throwaway venv live — audit discipline requires the disclosure even though these are outside the Hermes tree.
