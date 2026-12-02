---
name: chinese-coursework-docx
description: "Use when writing a Chinese coursework .docx report."
version: 1.0.0
author: Hermes Agent
license: MIT
metadata:
  hermes:
    tags: [docx, coursework, chinese, python-docx, academic-writing]
    related_skills: [docx, humanizer]
---

# 中文课程作业 / 学术报告（.docx 交付）

用户发来一份任务书（要求 + 模板 + 评分表）说"帮我完成作业"时用这个流程。目标：一次交付一份老师能直接收的报告——硬指标全中、格式合规、数据可核、不是拼接稿。

## When to Use

- 中文课程作业、战略分析、调研报告、读书报告，要交 Word 报告。
- 用户已有格式规范（字体/字号/行距/页码/字数/引用条数）或给了模板文件。
- 纯 docx 机械操作（改 XML、加批注、.doc 转换）走 `docx` 技能；这里是"内容 + 中文排版规范 + 验收"。

## Hard Rules

1. **先建验收表再动笔。** 从任务书里抽出可核对的硬指标：正文字数、字体/字号/行距、标题层级、页码规则、图表编号、参考文献条数与类型（几条必须为年报/行业报告）、文件名规则、截止时间。写作和交付都对着这张表打勾，不凭印象。
2. **参考文献只能用真实读到的来源。** 每条都要能指回实际页面（作者/机构 + 标题 + 日期）。为凑数量编机构报告名或文章标题是学术不端，且老师一搜就露。数据来自二次报道时：句子里说原始数据方，随文标注写那篇报道（如"窄门餐眼数据显示…（某媒体，2025）"），参考文献列那篇报道。
3. **数字要交叉一致。** 同一指标至少两个来源一致才算核过；只有单一来源的写进正文前先标注不确定性，交付说明里明说"未核公告原件"。
4. **字数按老师的口径算汉字数。** 正文汉字计数排除封面、表格、参考文献；不够就补一段有信息量的机制分析，不注水重复。
5. **机制优先于罗列。** PEST 每个维度写"因素 → 影响机制 → 谁被削弱/抬高"，不是列名词；SWOT 只把前两部分结论归类，不新增判断；工具联动写成箭头链：`PEST 因素 → 五力某力 → SWOT 某条 → 对应策略`。
6. **交付即验收。** 报告结尾给：选题与理由 / 字数 / 格式核对结果 / 数据来源 / 风险（哪些数字没核原件、复制比建议）。附 MEDIA 绝对路径，文件名按规范（如 `姓名-学号-选题.docx`）。
7. **人物信息取自用户给的材料，不取自记忆档案。** 封面上的姓名/学校/专业/学号一律以用户发来的简历、学籍信息或任务书为准；与记忆里的用户画像冲突时按材料写，并在交付时用一句话点明冲突。填错学校是没法挽回的第一印象，事后改封面也改不掉通篇的专业口径。

## Procedure

### 0. 收到文件的第一次检查

用户发来的 .docx 可能不是 docx（微信/IM 文件消息缺密钥时存的是密文）：

```bash
file <path>; python3 -c "import sys;d=open(sys.argv[1],'rb').read();print(d[:4].hex(), len(d))" <path>
```

`504b0304` = 正常 zip/docx；高熵且非 PK 头 = 密文，解不开。**先看 `~/.hermes/cache/documents/` 有没有同一文件的旧副本**——用户常发过两次，早的那份往往完好，直接读它，不要让用户重发。都坏了才请用户贴文字或发截图（图片走另一条解码路径）。

### 1. 选题

必须"具体细分行业 + 真实企业 + 有可公开查证的数据"。优先选上市公司：年报/中报 + 行业报告就能撑起 PEST/五力/SWOT 的全部论据。避开"互联网行业"这类综述式主题。

### 2. 检索（2–3 次调用，别铺开）

`web_search` 找最新年度/中期业绩与行业数据 → `web_extract` 读两篇最权威的（公告摘要转载、主流财经媒体）。港交所公告 PDF 常是扫描件，读不出文本：改用媒体对公告的复述，并注明来源是公告摘要。

### 3. 生成 docx

用 `templates/cn_report_builder.py`（python-docx 脚手架：字体、行距、首行缩进、封面独立节、正文页码从 1、表题、表格、参考文献）。改 CONFIG / CONTENT / TABLES / REFS 即可。仓库 venv 里已有 python-docx：

```bash
/home/ubuntu/.hermes/hermes-agent/venv/bin/python build_report.py
```

### 3.5 图表：手写 SVG + rsvg-convert，不要装 matplotlib

本机没有 matplotlib，但有 `rsvg-convert`、PIL、numpy。手算坐标写 SVG 比配环境快，配色还能和正文/幻灯片对齐。

```bash
rsvg-convert -w 2080 -o fig1.png fig1.svg
```

- 中文用 `font-family="Noto Sans CJK SC"`；网格、多边形、坐标点全用三角函数算（`cx + R*cos(-π/2 + 2πi/n)`），不手填。
- 卡片内文字按「CJK 字宽 = 字号，ASCII ≈ 0.56×字号」估宽度，超了循环减字号；固定字号一定溢出。
- 图形最外标签之外再留 ~40px 给「图 N 标题」，否则图题与最外侧标签压字。
- 张数按任务书上限；图题在图下方、表题在表上方，编号与正文提到的编号一致。

### 3.6 插图位置

把图插在正文**引用它的那一段之后**，不要集中成一个图表页：三张 13—15cm 宽的图放不满一页（A4 正文区高约 24.6cm），必然裂成「两张 + 一张」两页，末页大片空白，评阅直接看得见。

### 4. 校验（每项都要有输出）

1. 汉字数：正则 `[\u4e00-\u9fff]` 统计"第一部分"到"参考文献"之间，排除表格。
2. 结构：`sections == 2`、`pgNumType w:start == 1`、第二节 `footer.is_linked_to_previous == False` 且 footer XML 含 `PAGE` 域、正文段 `first_line_indent == 24pt`、`line_spacing == 1.5`、各级标题字体字号。
3. 引用自洽：正文随文标注条数、参考文献条数、每一条引用都能对上号。
4. 页数：`soffice --headless --convert-to pdf` 后用 `/Type\s*/Page[^s]` 正则计数，别等 pdfinfo。
5. 逐页看图：`pdftoppm -r 96 -png report.pdf pg`（本机有 pdftoppm）出图 → PIL 拼 2×3 网格 → `vision_analyze` 只问「文字重叠 / 图片被裁切或超页边 / 封面错位 / 页码缺失 / 某页几乎空白」。图题被挤到下一页、末页半页空白只有看图才暴露。
6. 体积：`ls -l` 对上限（如 PDF ≤10MB）。

### 5. 交付

中文五段式摘要 + `MEDIA:/绝对路径`。提醒用户通读并改写两三处措辞（降低复制比、更像本人作业）。

## Pitfalls

- **中文字号换算**：小四=12pt、四号=14pt、小三=15pt、五号=10.5pt。每个 run 都要设 `rPr.rFonts` 的 `w:eastAsia`，否则 Word 里退回西文字体。
- **页码从正文起编号**必须靠"封面 + 新节"两段结构：`add_section(WD_SECTION.NEW_PAGE)` + 新节 `footer.is_linked_to_previous = False` + `pgNumType start=1` + footer 里放 `w:fldSimple instr="PAGE"`。只放页码域、不分节，封面就会被编号。
- **表格题注在表格上方**，编号（表 1、表 2）与正文提到的编号一致；SWOT 这类矩阵表用 3 列（轴标签 / 有利 / 不利）就够，别硬塞四象限图。
- **`patch` 插代码容易插进函数中间**：往脚本里插段落时，选一个唯一且位置安全的锚点，插完读回上下文确认没把已有函数劈开。
- **别让"解不开文件"变成一轮失败的来回**：magic bytes → 旧副本 → 请用户贴文字，三步走完再开口。
- **作业里的定性指标（预期效果、目标占比）可以写，但要写成可检验的动作+主体**（谁做、做什么、看什么指标），不要"加强品牌建设"这种无法执行的话。
- **图题被挤到下一页**：python-docx 插图的段落先在文末 `add_paragraph()` 建好，再用 `anchor._p.addnext(cp._p)`、`anchor._p.addnext(img._p)` 搬过去——两个 addnext 必须**倒序**（先题注后图），否则图与题注顺序翻转；图段还要补 `w:keepNext` + `w:keepLines`，只设 paragraph_format 绑不住。
- **图片宽度别顶满版心**：13—14.5cm 在 A4（左右各 2.8cm）里既有呼吸感，也不会把图题挤到下一页。

## Files

- `templates/cn_report_builder.py` — python-docx 中文报告脚手架：字体/行距/首行缩进、封面独立节、正文页码从 1、表题、表格、参考文献，改数据即可跑。
