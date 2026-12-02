"""OOXML 瘦身：去嵌入字体 + 图片降采样/重编码，保持其余 part 不变。

用法:
    python shrink_pptx.py IN.pptx [-o OUT.pptx] [--keep-fonts] [--max-edge 1920]
                        [--jpeg-quality 82] [--json]

只在图片确实变小时替换，且不改扩展名（rels 按文件名引用）。
"""
from __future__ import annotations

import argparse
import io
import json
import re
import shutil
import sys
import tempfile
import zipfile
from pathlib import Path

from PIL import Image


def strip_embedded_fonts(work: Path) -> dict:
    fonts_dir = work / "ppt/fonts"
    if not fonts_dir.exists():
        return {"fonts_removed": 0, "font_bytes": 0, "rels_removed": 0}
    files = [p for p in fonts_dir.rglob("*") if p.is_file()]
    font_bytes = sum(p.stat().st_size for p in files)

    pres = work / "ppt/presentation.xml"
    x = pres.read_text(encoding="utf-8")
    x = re.sub(r"<p:embeddedFontLst>.*?</p:embeddedFontLst>", "", x, flags=re.S)
    x = x.replace('embedTrueTypeFonts="1"', 'embedTrueTypeFonts="0"')
    pres.write_text(x, encoding="utf-8")

    rels = work / "ppt/_rels/presentation.xml.rels"
    r = rels.read_text(encoding="utf-8")
    r2 = re.sub(r'<Relationship[^>]*Target="fonts/[^"]*"[^>]*/>', "", r)
    rels.write_text(r2, encoding="utf-8")
    rels_removed = len(re.findall(r'Target="fonts/', r)) - len(re.findall(r'Target="fonts/', r2))

    ct = work / "[Content_Types].xml"
    c = ct.read_text(encoding="utf-8")
    ct.write_text(re.sub(r'<Default Extension="fntdata"[^>]*/>', "", c), encoding="utf-8")

    shutil.rmtree(fonts_dir)
    return {"fonts_removed": len(files), "font_bytes": font_bytes, "rels_removed": rels_removed}


def compress_images(work: Path, max_edge: int, jpeg_q: int) -> list[dict]:
    media = work / "ppt/media"
    rows: list[dict] = []
    if not media.exists():
        return rows
    for f in sorted(media.iterdir()):
        before = f.stat().st_size
        if f.suffix.lower() not in {".png", ".jpg", ".jpeg"}:
            continue
        try:
            im = Image.open(f)
        except Exception:
            rows.append({"file": f.name, "before": before, "after": before, "note": "unreadable"})
            continue
        has_alpha = im.mode in ("RGBA", "LA") or (im.mode == "P" and "transparency" in im.info)
        if max(im.size) > max_edge:
            im = im.copy()
            im.thumbnail((max_edge, max_edge), Image.LANCZOS)

        if has_alpha:
            rgba = im.convert("RGBA")
            cand = []
            b = io.BytesIO()
            rgba.save(b, "PNG", optimize=True)
            cand.append(b.getvalue())
            try:
                q = rgba.quantize(colors=256, method=Image.FASTOCTREE)
                bq = io.BytesIO()
                q.save(bq, "PNG", optimize=True)
                cand.append(bq.getvalue())
            except Exception:
                pass
            data = min(cand, key=len)
        else:
            b = io.BytesIO()
            im.convert("RGB").save(b, "JPEG", quality=jpeg_q, optimize=True, progressive=True)
            data = b.getvalue()

        if len(data) < before:
            f.write_bytes(data)
            rows.append({"file": f.name, "before": before, "after": len(data), "note": "compressed"})
        else:
            rows.append({"file": f.name, "before": before, "after": before, "note": "kept"})
    return rows


def repack(work: Path, out: Path) -> None:
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for p in sorted(work.rglob("*")):
            if p.is_file():
                z.write(p, p.relative_to(work).as_posix())


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("src")
    ap.add_argument("-o", "--out")
    ap.add_argument("--keep-fonts", action="store_true", help="保留嵌入字体（体积收益基本消失）")
    ap.add_argument("--max-edge", type=int, default=1920, help="图片长边上限（16:9 幻灯片 1920≈144dpi）")
    ap.add_argument("--jpeg-quality", type=int, default=82)
    ap.add_argument("--json", action="store_true", help="只输出 JSON 摘要")
    a = ap.parse_args()

    src = Path(a.src).expanduser().resolve()
    if not src.exists():
        print(f"missing: {src}", file=sys.stderr)
        return 2
    out = Path(a.out).expanduser().resolve() if a.out else src.with_name(src.stem + "-轻量版" + src.suffix)

    with tempfile.TemporaryDirectory() as td:
        work = Path(td)
        with zipfile.ZipFile(src) as z:
            z.extractall(work)
        fonts = {"fonts_removed": 0, "font_bytes": 0, "rels_removed": 0} if a.keep_fonts else strip_embedded_fonts(work)
        images = compress_images(work, a.max_edge, a.jpeg_quality)
        repack(work, out)

    summary = {
        "src": str(src),
        "src_mb": round(src.stat().st_size / 1048576, 2),
        "out": str(out),
        "out_mb": round(out.stat().st_size / 1048576, 2),
        **{k: (round(v / 1048576, 2) if k == "font_bytes" else v) for k, v in fonts.items()},
        "images_before_mb": round(sum(r["before"] for r in images) / 1048576, 2),
        "images_after_mb": round(sum(r["after"] for r in images) / 1048576, 2),
    }
    if a.json:
        print(json.dumps(summary, ensure_ascii=False, indent=2))
    else:
        print(f'{summary["src_mb"]}MB -> {summary["out_mb"]}MB')
        print(f'字体: {fonts["fonts_removed"]} 个 / {summary["font_bytes"]}MB, rels 清理 {fonts["rels_removed"]} 条' if not a.keep_fonts else "字体: 已保留")
        print(f'图片: {summary["images_before_mb"]}MB -> {summary["images_after_mb"]}MB')
        print(f'输出: {out}')
        print("提醒: 去字体后换机器放映可能发生字体替换；务必做逐页图片数比对与 soffice 转 PDF 验证。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
