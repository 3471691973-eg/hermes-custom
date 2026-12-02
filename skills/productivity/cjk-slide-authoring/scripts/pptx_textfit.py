#!/usr/bin/env python3
"""Report .pptx text frames whose text does not fit its box.

Measures with PIL using real font files: CJK glyphs with a CJK font, ASCII
with a Latin font (DejaVu by default) as a deliberately WIDE upper bound —
render hosts substitute a missing deck font with something narrower, so an
optimistic metric check silently misses wrapping that the render shows.
Treat any WARN here as real and fix it before rendering.

usage: python pptx_textfit.py deck.pptx [--cjk-font PATH] [--font PATH]
                                       [--slack 0.02] [--json]

Exit 0 = clean, 1 = issues found, 2 = could not measure (no font).
"""
import argparse
import json
import sys
from pathlib import Path

from PIL import ImageFont
from pptx import Presentation

DPI = 96.0
CJK_CANDIDATES = [
    "/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc",
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/truetype/arphic/uming.ttc",
    "/System/Library/Fonts/PingFang.ttc",
]
LATIN = {
    False: "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    True: "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
}

_fonts = {}


def _font(path, pt):
    key = (path, pt)
    if key not in _fonts:
        _fonts[key] = ImageFont.truetype(
            path, max(1, int(round(pt * DPI / 72.0))))
    return _fonts[key]


def measure(text, pt, cjk_path, latin_path):
    """Width in inches; CJK chars via the CJK font, ASCII via the Latin font."""
    w = 0.0
    for ch in text:
        path = latin_path if ord(ch) < 128 else cjk_path
        w += _font(path, pt).getlength(ch) / DPI
    return w


def wrap_lines(text, pt, avail_w, cjk_path, latin_path):
    lines, cur = 1, 0.0
    for ch in text:
        if ch == "\n":
            lines, cur = lines + 1, 0.0
            continue
        cw = measure(ch, pt, cjk_path, latin_path)
        if cur + cw > avail_w and cur > 0:
            lines, cur = lines + 1, cw
        else:
            cur += cw
    return lines


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("deck")
    ap.add_argument("--cjk-font", default=None)
    ap.add_argument("--font", default=None, help="Latin font (wide upper bound)")
    ap.add_argument("--slack", type=float, default=0.02,
                    help="tolerance in inches (default 0.02)")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args()

    cjk = a.cjk_font or next(
        (p for p in CJK_CANDIDATES if Path(p).exists()), None)
    if not cjk:
        print("no CJK font found; pass --cjk-font (tried: {})".format(
            ", ".join(CJK_CANDIDATES)), file=sys.stderr)
        return 2

    prs = Presentation(str(Path(a.deck).expanduser()))
    SW, SH = prs.slide_width / 914400.0, prs.slide_height / 914400.0
    issues = []

    for idx, slide in enumerate(prs.slides, 1):
        for sh in slide.shapes:
            if sh.left is None:
                continue
            l, t = sh.left / 914400.0, sh.top / 914400.0
            w, h = sh.width / 914400.0, sh.height / 914400.0
            if (l < -0.01 or t < -0.01
                    or l + w > SW + 0.01 or t + h > SH + 0.01):
                issues.append({"slide": idx, "kind": "off_slide",
                               "detail": "{:.2f},{:.2f} {:.2f}x{:.2f}in".format(
                                   l, t, w, h)})
            if not sh.has_text_frame or not sh.text_frame.text.strip():
                continue
            tf = sh.text_frame
            avail_w = w - ((tf.margin_left or 0)
                           + (tf.margin_right or 0)) / 914400.0
            avail_h = h - ((tf.margin_top or 0)
                           + (tf.margin_bottom or 0)) / 914400.0
            need_h, worst_w = 0.0, 0.0
            for p in tf.paragraphs:
                txt = "".join(r.text for r in p.runs)
                if not txt:
                    continue
                pt = max((r.font.size.pt if r.font.size else 18)
                         for r in p.runs)
                bold = any(r.font.bold for r in p.runs)
                latin = a.font or LATIN[bold]
                if not Path(latin).exists():
                    latin = a.font or LATIN[False]
                ls = p.line_spacing if isinstance(p.line_spacing, float) else 1.2
                need_h += wrap_lines(txt, pt, avail_w, cjk, latin) * pt * ls / 72.0
                if p.space_after:
                    need_h += p.space_after.pt / 72.0
                worst_w = max(worst_w, measure(txt, pt, cjk, latin))
            if need_h > avail_h + a.slack:
                issues.append({"slide": idx, "kind": "height_overflow",
                               "need": round(need_h, 2),
                               "avail": round(avail_h, 2),
                               "text": tf.text[:40]})
            if worst_w > avail_w + a.slack:
                issues.append({"slide": idx, "kind": "width_overflow",
                               "need": round(worst_w, 2),
                               "avail": round(avail_w, 2),
                               "text": tf.text[:40]})

    if a.json:
        print(json.dumps({"issues": issues, "count": len(issues)},
                         ensure_ascii=False, indent=1))
    elif not issues:
        print("OK: no text overflow, no off-slide shapes ({} slides)".format(
            len(prs.slides)))
    else:
        for i in issues:
            print("[S{}] {} :: {}".format(
                i["slide"], i["kind"],
                i.get("detail") or "need={} avail={} {!r}".format(
                    i.get("need"), i.get("avail"), i.get("text"))))
    return 0 if not issues else 1


if __name__ == "__main__":
    sys.exit(main())
