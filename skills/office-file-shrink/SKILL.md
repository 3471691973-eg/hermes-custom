---
name: office-file-shrink
description: "Use when an Office or PDF file must be made smaller."
version: 0.1.0
author: Hermes Agent
license: MIT
platforms: [linux, macos]
metadata:
  hermes:
    tags: [pptx, docx, office, compression, fonts, delivery]
    category: productivity
    related_skills: [powerpoint, docx, xlsx]
---

# OOXML 文件瘦身

用户发来一个几十上百 MB 的 .pptx/.docx，说「太大了，发不出去 / 压缩一下」。**先量再动手**：这类文件的体积真凶通常不是图片，而是整字库嵌入的字体。本 skill 是「诊断 → 去字体 → 压图 → 重打包 → 四步验证」的完整流程，脚本在 `scripts/shrink_pptx.py`。

## When to Use

- 「文件太大」「压缩一下」「发不出去 / 上传失败」而对象是 .pptx / .docx / .xlsx
- 交付前要控制体积（邮件附件、教学平台上传、社群发送）

Don't use for: 从零做 PPT（用 powerpoint / cjk-slide-authoring）；PDF 瘦身走 `gs -sDEVICE=pdfwrite`，本流程不覆盖。

## 步骤

### 1. 诊断：先拆包量各部分

```bash
mkdir -p /tmp/shrink && cd /tmp/shrink && unzip -o -q "$FILE"
find . -type f -printf "%s %p\n" | sort -nr | head -12 | awk '{printf "%.1f MB  %s\n", $1/1048576, $2}'
du -sh * | sort -hr
```

经验分布（一份 105MB 的班级风采 PPT）：`ppt/fonts/*.fntdata` 21 个共 **88.9MB**，`ppt/media` 36 个共 16.3MB，其余 XML <1MB。**先看 `ppt/fonts` 或 `word/fonts`**——不先看这里就会白压一轮图。

### 2. 去嵌入字体（收益最大）

四处必须同时改，缺一处 PowerPoint 会报文件损坏：

1. 删除 `ppt/fonts/`（或 `word/fonts/`）整个目录
2. `ppt/presentation.xml`：删 `<p:embeddedFontLst>…</p:embeddedFontLst>`，并把 `embedTrueTypeFonts="1"` 改成 `"0"`
3. `ppt/_rels/presentation.xml.rels`：删 `Target="fonts/…"` 的 `<Relationship>`
4. `[Content_Types].xml`：删 `<Default Extension="fntdata" …/>`

**副作用必须当时讲清**：字体不再随文件走，换一台没装该字体的电脑放映时会被替换——手书体标题最明显。给三选一：① 本机放映即可；② 换系统自带字体（微软雅黑/楷体/华文行楷）再压；③ 字体子集化保观感（需 `fonttools` 与安装授权）。

合规侧面：汉仪/方正/字魂/兰米等都是商业字体，嵌进文件对外分发本身超出授权范围，删掉反而更稳——这句话要主动说。

### 3. 压图（次收益，按幻灯片分辨率定量）

13.33in × 7.5in 的 16:9 幻灯片，**1920px 长边 ≈ 144dpi**，投影足够；原图常见 2667×1500、4724×2136，纯浪费。

- 无 alpha → JPEG `quality=82, progressive, optimize`
- 有 alpha → 降采样后 PNG 调色板量化（`quantize(colors=256, method=FASTOCTREE)`）+ `optimize`，与直接 RGBA 保存取较小者
- **只在确实变小时替换，且不改扩展名**——rels 按文件名引用，`image3.png` 改名成 `.jpg` 会断链

### 4. 重打包

`zipfile.ZipFile(out, "w", ZIP_DEFLATED, compresslevel=9)`，按原相对路径逐文件写入；未触碰的 part 原样保留（含 `docProps/`、`[Content_Types].xml`）。

### 5. 四步验证（缺一步就可能交出一个打不开的文件）

1. `python-pptx` 打开：页数一致，且**逐页图片数**与原件相同（`shape_type == 13` 计数逐页比对，不只是总数）
2. `unzip -t` → `No errors detected`
3. `soffice --headless --convert-to pdf` 成功产出 PDF（转换失败通常意味着 part 关系断了）
4. 渲染一页复核：本机常有 `soffice` 但**没有 `pdftoppm`**，直接用 PyMuPDF：`page.get_pixmap(dpi=70).save(...)` 再 `vision_analyze`

## Pitfalls

- **先压图后看字体**：字体占 80%+ 时，压图只是零头，还白降了画质。
- **只删 fonts 目录不改 rels/Content_Types**：文件打不开。四处一个都不能漏。
- **用整图 RGB 均值判断画质损伤**：透明区域的 RGB 是垃圾值，均值会从 199 跳到 73。只在 `alpha > 40` 的可见像素上算 MAE，<8 即可接受。
- **量化后 `ImageStat` 读 RGB** 同样会因为 P 模式 + 透明索引而误报；判断一律走 alpha 加权的可见像素误差。
- **改扩展名省体积**：PNG 转 JPEG 更小，但 rels 里写死了文件名，改名即断链；要转就必须同步改 rels。
- 想「不装 fontTools 也保住观感」= 不存在。子集化要装依赖，先要授权；不能装就如实给「会变字体」的结论。
- 删 `docProps/thumbnail.jpeg` 换来的体积可忽略，部分查看器还会报错——别动。
- 交付时把「原大小 → 新大小 / 字体数 / 图片收益」列成表，并说明放映环境对字体的影响；只给文件不说代价，用户到教室才发现标题变形。

## Verification

- 逐页图片数与原件一致；`unzip -t` 通过；`soffice` 转 PDF 成功。
- 至少渲染一页看图像正常（全黑/全白/色块错乱是量化的典型事故形态）。
- 体积前后对比可复算，且写清「省下来的是字体还是图片」。
