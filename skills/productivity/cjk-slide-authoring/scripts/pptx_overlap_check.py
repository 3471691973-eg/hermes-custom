#!/usr/bin/env python3
"""Bbox overlap / off-slide checker for .pptx — no rendering, no OCR.

Only shapes carrying non-empty text are compared, so cards / rectangles used
as containers (empty text frame) never raise false hits. Overlaps smaller than
--min-cm on either axis are ignored (shared edges, intentionally tight rows).

    python pptx_overlap_check.py deck.pptx [--min-cm 0.25] [--skip-slide 1,3]

Exits 1 when anything is reported, so it can gate a render/vision pass.
"""
import argparse
import sys

from pptx import Presentation

EMU_CM = 360000.0


def bbox(sh):
    return (sh.left / EMU_CM, sh.top / EMU_CM,
            (sh.left + sh.width) / EMU_CM, (sh.top + sh.height) / EMU_CM)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("deck")
    ap.add_argument("--min-cm", type=float, default=0.25,
                    help="ignore overlaps thinner than this on either axis")
    ap.add_argument("--skip-slide", default="",
                    help="comma-separated 1-based slide numbers to ignore")
    args = ap.parse_args()
    skip = {int(x) for x in args.skip_slide.split(",") if x.strip()}

    prs = Presentation(args.deck)
    W = prs.slide_width / EMU_CM
    H = prs.slide_height / EMU_CM
    hits = 0

    for idx, slide in enumerate(prs.slides, 1):
        if idx in skip:
            continue
        items = []
        for sh in slide.shapes:
            if not sh.has_text_frame:
                continue
            text = sh.text_frame.text.strip()
            if not text:
                continue
            box = bbox(sh)
            items.append((text.replace("\n", " / "), box))
            x0, y0, x1, y1 = box
            if x0 < -0.05 or y0 < -0.05 or x1 > W + 0.05 or y1 > H + 0.05:
                print(f"S{idx} off_slide :: {text[:24]!r} "
                      f"({x0:.1f},{y0:.1f})-({x1:.1f},{y1:.1f}) slide {W:.1f}x{H:.1f}")
                hits += 1
        for i in range(len(items)):
            for j in range(i + 1, len(items)):
                (ta, ba), (tb, bb) = items[i], items[j]
                ox = min(ba[2], bb[2]) - max(ba[0], bb[0])
                oy = min(ba[3], bb[3]) - max(ba[1], bb[1])
                if ox > args.min_cm and oy > args.min_cm:
                    print(f"S{idx} overlap {ox:.1f}x{oy:.1f}cm :: "
                          f"{ta[:22]!r} <> {tb[:22]!r}")
                    hits += 1

    print(f"# {len(prs.slides)} slides, {hits} suspected defect(s)")
    return 1 if hits else 0


if __name__ == "__main__":
    sys.exit(main())
