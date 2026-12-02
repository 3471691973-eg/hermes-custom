#!/usr/bin/env python3
"""Render every slide of a .pptx to PNG without poppler.

LibreOffice's impress_png_Export filter writes ONLY the first slide of a
deck, so this splits the deck into single-slide copies, converts them in
ONE soffice batch, and reports the resulting PNG paths (s01.png, s02.png,
... in --outdir). Use when soffice exists but pdftoppm/pdftocairo do not.

usage: python pptx_png_nopoppler.py deck.pptx --outdir ./render

Prints JSON {rendered, count, slides, pngs[], stderr}. Exit 0 only when at
least one PNG was produced.
"""
import argparse
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from pptx import Presentation


def split_single_slide(src, workdir):
    """Save one .pptx per slide (all other entries dropped from sldIdLst)."""
    n = len(Presentation(src).slides)
    files = []
    for keep in range(n):
        prs = Presentation(src)
        lst = prs.slides._sldIdLst
        for i, sid in enumerate(list(lst)):
            if i != keep:
                lst.remove(sid)
        p = workdir / "s{:02d}.pptx".format(keep + 1)
        prs.save(p)
        files.append(p)
    return files


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("deck")
    ap.add_argument("--outdir", default="./render")
    ap.add_argument("--timeout", type=int, default=900,
                    help="seconds for the whole soffice batch (default 900)")
    a = ap.parse_args()

    src = Path(a.deck).expanduser().resolve()
    out = Path(a.outdir).expanduser().resolve()
    out.mkdir(parents=True, exist_ok=True)

    if not shutil.which("soffice"):
        print(json.dumps({"rendered": False, "missing": ["soffice"]}))
        return 0

    tmp = Path(tempfile.mkdtemp(prefix="pptx_single_"))
    try:
        files = split_single_slide(src, tmp)
        cmd = ["soffice", "--headless",
               "-env:UserInstallation=file://{}".format(tmp / "lo-profile"),
               "--convert-to", "png:impress_png_Export",
               "--outdir", str(out)] + [str(f) for f in files]
        r = subprocess.run(cmd, capture_output=True, text=True,
                           timeout=a.timeout)
        pngs = sorted(str(p) for p in out.glob("s*.png"))
        print(json.dumps({
            "rendered": bool(pngs),
            "count": len(pngs),
            "slides": len(files),
            "pngs": pngs,
            "stderr": "" if pngs else (r.stderr or r.stdout)[-400:],
        }, ensure_ascii=False, indent=1))
        return 0 if pngs else 1
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
