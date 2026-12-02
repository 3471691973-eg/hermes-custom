---
name: cjk-slide-authoring
description: Author CJK slide decks from scratch with python-pptx.
version: 1.0.0
author: curator
license: MIT
platforms: [linux, macos, windows]
metadata:
  hermes:
    tags: [pptx, chinese, cjk, slides, courseware, python-pptx]
    category: productivity
    related_skills: [powerpoint, docx]
---

# CJK slide authoring (python-pptx, built by code)

For decks whose layout is **composed in code** (positioned cards, dot groups,
big equations, courseware pages) and whose text is **Chinese**. The bundled
`powerpoint` skill covers spec-JSON create/read/edit and its own helper
scripts — use it when a JSON spec is enough. Use this skill when you need
node-level control, correct CJK fonts, or visual QA on a host without
poppler.

## When to Use

- The user asks for a Chinese deck / 幻灯片 / 课件 / 汇报 whose layout must be
  composed page by page (cards, diagrams, big equations, dot groups) rather
  than filled into a title-and-bullets spec.
- An existing python-pptx deck looks wrong on the user's machine — Chinese
  reverting to a default font; see *CJK fonts*.
- You must see the slides before shipping them: render plus `vision_analyze`,
  including when poppler is unavailable.
- Not for template filling or text replacement — the bundled `powerpoint`
  skill's spec / `pptx_edit.py` path is faster and safer there.

## Procedure

1. **Probe once, then commit.** `python3 -c "import pptx; print(pptx.__version__)"`,
   `which soffice pdftoppm pdftocairo`. python-pptx + soffice alone is
   enough to author, render, and QA a deck — do not stop just because
   `pptxgenjs` / `pdftoppm` / `markitdown` are absent.
2. **Write a generator script, never hand-edited XML.** One Python file that
   emits the whole deck from helper functions (`textbox`, `card`, `circle`,
   `header`) plus a palette at the top. Keep it in the scratch dir so each
   fix is a one-line patch + rerun.
3. **Set 16:9 explicitly** — python-pptx defaults to 4:3:
   `prs.slide_width = Inches(13.333); prs.slide_height = Inches(7.5)`.
4. **Every run gets `a:ea` + `a:cs`** (see *CJK fonts* below). Use one font
   for the whole deck (微软雅黑) so the file matches Chinese Office.
5. **Zero out textbox insets and drive `line_spacing` per box.** A 54pt line
   at the default 1.25 spacing needs 0.94in of height; give the box that or
   set `line=1.0`. This is the single most common cause of clipping.
6. **Center composite rows from computed widths**, never from constants:
   sum parts + gaps, then `x = container_x + (container_w - total) / 2`.
7. **QA in three passes**: `pptx_textfit.py` (text geometry),
   `scripts/pptx_overlap_check.py` (bbox overlap + off-slide, free, no
   rendering), then render to PNG and `vision_analyze` on 2x2 montages. Fix,
   regenerate, re-check only the slides that changed.
8. **Ship `.pptx` + `.pdf`.** The PDF is what the recipient can open on a
   phone; both go out as `MEDIA:` paths.

## CJK fonts — the part that silently breaks

`run.font.name = "微软雅黑"` writes only `<a:latin>`. Chinese glyphs resolve
through the **East Asian** font, so the deck renders in the theme default on
the user's machine while a local render can still look fine.

```python
from pptx.oxml.ns import qn

def set_cjk_font(run, name="微软雅黑"):
    run.font.name = name                      # <a:latin>
    rPr = run._r.get_or_add_rPr()
    for tag in ("a:ea", "a:cs"):
        el = rPr.find(qn(tag))
        if el is None:
            el = rPr.makeelement(qn(tag), {"typeface": name})
            rPr.insert_element_before(el, "a:sym", "a:hlinkClick",
                                      "a:hlinkMouseOver", "a:rtl", "a:extLst")
        else:
            el.set("typeface", name)
```

Call it on every run you create (a `textbox()` helper that loops runs is the
cheap way to guarantee it).

## Native vector charts — no matplotlib needed

When a chart must match the deck palette (radar, gap bars, donut), build it
from freeforms instead of embedding an image: `shapes.build_freeform(...)` +
`add_line_segments([(Cm(x), Cm(y)), ...], close=True)` + `convert_to_shape()`,
then set `fill` / `line` on the returned shape. Alpha and dashes need raw XML:

```python
from lxml import etree
from pptx.oxml.ns import qn

srgb = shape.fill.fore_color._xFill.find(qn("a:srgbClr"))
etree.SubElement(srgb, qn("a:alpha")).set("val", "12000")      # val = percent*1000
etree.SubElement(shape.line._get_or_add_ln(), qn("a:prstDash")).set("val", "dash")
```

- Compute every point from the centre: `cx + r*cos(-pi/2 + 2*pi*i/n)`; hand-placed
  coordinates drift the moment one label changes.
- Budget the footer before sizing. On a 19.05cm-tall slide the footer band starts
  at y≈17.75cm, so a radar with centre `cy`, radius `R` and label offset `R+1.5`
  must satisfy `cy + R + 1.5 + 0.6 < 17.7`. Fix those numbers in the layout
  function; nudging after a render always breaks the next edit.
- Same trick draws KPI bars, stairs and flow chips — one geometry function beats
  three chart libraries.

## Visual QA without poppler

LibreOffice's `impress_png_Export` writes **only the first slide** of a deck.
To get every slide: split the deck into single-slide copies (drop the other
entries from `prs.slides._sldIdLst`) and convert them in one soffice batch.
`python scripts/pptx_png_nopoppler.py deck.pptx --outdir ./render` does this
and prints the PNG paths.

- Review with `vision_analyze`, one slide at a time for layout-critical
  pages, or paste 4 slides into a 2x2 Pillow montage and ask for defects
  only — one vision call per 4 slides instead of per slide.
- Ask **"defects only: overflow, wrong wrapping, overlap, crowding,
  misalignment — OK if none"**. Open-ended questions come back as long
  descriptions that cost context and tell you nothing you needed.
- Montage images can be downscaled by the vision pipeline; at 2560x1440 for
  4 slides, layout defects are still visible, fine print is not. Inspect any
  flagged slide full-resolution before changing code.

`python scripts/pptx_textfit.py deck.pptx` measures every text frame with
PIL at each run's point size (CJK via a CJK font, ASCII via a deliberately
wide Latin font) and reports wrapped-height/width overflow plus off-slide
shapes. Run it before rendering: it is free and catches most fixes.

## Pitfalls

- **`pptx_textfit.py` over-reports short labels.** A 0.6cm-tall box holding one
  11pt line comes back as `height_overflow need=0.3 avail=0.24` — the glyphs just
  spill into empty space below and look fine on the PNG. Take `width_overflow`
  and multi-line frames as real signals, then confirm everything else with the
  bbox overlap check plus the render. Chasing every printed line costs an hour
  and changes nothing the viewer can see.

- **Metric fit ≠ rendered fit.** The render host substitutes a missing deck
  font with whatever it has (微软雅黑 → 文泉驿正黑), and the substitute's Latin
  digits are *narrower* than real YaHei. A line that measures as fitting can
  still wrap in the render. Keep ≥10% width slack on ASCII/digit-heavy text
  (`2 + 3 = 5`) and re-check those on the PNG — a wrap there is a real defect
  the user will see, even if PowerPoint would fit it.
- **Composed rows drift.** Hardcoded x for dots/operators/labels looks fine
  in code and off-center on screen; recompute from part widths whenever the
  parts change.
- **`pres.layout` / slide size before shapes**: coordinates past the edge are
  written, not clamped — the shape just is not on the slide. `pptx_textfit.py`
  reports these as `off_slide`.
- **Hex colors, no `#`**: `RGBColor(0xF9, 0x61, 0x67)`, never `"#F96167"`.
- **Don't grade the deck on the outline alone.** Text extraction proves
  content and order, never that a 54pt equation stayed on one line.
- **Keep the generator, not just the output.** The user always comes back
  with 「题量/范围/配色改一下」; a checked-in script makes that a rerun.

## Delivery (this user)

- Lead with the artifact, then a ≤5-line summary: 结构 / 设计 / 验证 / 可调.
  Never replay the generation steps.
- State what was verified and with what (`python-pptx 重开正常`、
  `zip 结构完整`、`soffice 导出 PDF 成功`) and name anything skipped *and why*
  (e.g. a bundled validator script that cannot import its helpers) — do not
  imply an unrun check passed.
- Offer the adjustment axes explicitly: 题量、数字/难度范围、教材版本话术、
  动画、答案页。

## Files

- `scripts/pptx_png_nopoppler.py` — per-slide PNG export via soffice only.
- `scripts/pptx_textfit.py` — PIL-based text-fit / off-slide checker.
- `scripts/pptx_overlap_check.py` — bbox overlap + off-slide report; exits 1 on
  hits, so it works as a gate before rendering.
- `references/k12-courseware-deck.md` — 课件 layout recipe: page sequence,
  type sizes for a classroom projector, palette, practice-slide pattern.

Run each script once on a known-good deck before trusting it: they are thin
wrappers over verified python-pptx/Pillow logic, and a version bump can break
a flag. Fix the script in place — never skip the QA pass because a flag
errored.
