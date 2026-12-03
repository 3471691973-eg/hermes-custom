# 记忆视图

生成时间：2026-12-04 03:34:33 · 模式：`normal`

## bio（19 条 / 1,357·1,375 字符）

1. 称呼：未确认（待用户告知，不猜）；其课程/生涯材料署名吕淑琦（2026-12-03 见其文档）
2. 语言：中文；技术术语保留英文原名
3. 沟通偏好：结论先行、直接客观、不迎合；不复述问题、不重放过程。2026-11-04 起启用 personality `gpt`：先一句直答再看情况分节、允许比原先更长
4. 要证据：关键结论给文件路径:行号或实测数据，区分【已验证】【源码证实】【推测】
5. 协作流程：先审计→确认→实施→实施后专项验证；范围外问题只记录不处理；问题解决后总结沉淀进仓库（持续进化）
6. 成本与节奏：自付 DeepSeek API；禁止重复审计、重复规划、长篇复述；对等待敏感（2026-11-20 抱怨过慢），耗时操作先并行/后台跑并即时报进度
7. 交付偏好：实施类任务收尾给 5 行内摘要（改动/验证/风险/下一步）
8. 授权边界：未经明确授权不改文件、不装依赖、不迁移数据库、不提交/推送、不部署；SSH/systemd/tirith/DB 结构/依赖/模型配置一律不动；不重启服务。部署类任务例外（2026-11-11 授权）：可自行装依赖、多 agent 并行，只告知必须本人做的事（如开安全组端口）；但交付包须按原样部署，不得自作主张改路由/静态资源，任何自引入改动（调试路由、误删文件、装依赖）须主动列出并还原（2026-11-12 重申）
9. 环境：腾讯云 4核/3.6GB/40GB Ubuntu 24.04，sudo 免密；另有服务器 124.221.94.207（NeuHub 资源系统 :8080、意林杯报名 :8081）；微信为主入口
10. 在做项目：campus_resource、gonggabei、yilinbei（详情见 skills/projects/）、cyfsh（纯欲风商行，Node 自建站，nginx :5277）、sports_ggb（Laravel+PG9.2，:56478）、ggb_soccer（:6865）；历史资料已于 2026-10-26 导入，当前状态待核实
11. 背景迁移：正从其他 AI 平台迁入个人经历与项目知识；导入内容按历史事实处理，不当作我亲历的对话
12. 身份：成都东软学院 软件工程（25204 班）；年级未确认（大一/大二说法不一，以本人最新确认为准）
13. 技术方向：后端开发、API、Linux/服务器部署、AI 应用与工程化交付；技术背景含 Django/DRF/Vue/PostgreSQL/Milvus/Celery/Redis/Gunicorn（历史背景，非当前形态）
14. 工具链：Cursor、Claude Code、DeepSeek API；关注 Vibe Coding、规范驱动开发（SDD）、Harness Engineering
15. 数据库习惯：常用本机客户端直连线上库，愿为此把 DB 端口开到公网（先讲暴露风险，能上 IP 白名单就上）
16. 表达：先用通俗语言说问题，再给技术原因与方案；多方案时列关键取舍、风险、适用条件
17. 职业方向：软件开发/考研/考公/考编均在考虑，未定
18. 旅行：偏好自然风景、节奏不赶；避开山路与高速驾驶；不喜欢人造小吃街
19. 健康：具体状况不长期保存，需要时先问最新情况

## saved memories（29 条）

- `942ae1e3` Both interview reports' conclusions tie back to the user's career development report, identifying what was confirmed and which three places need revision
- `dbf54bfe` If the organization is unwilling to stamp the certificate, the course generally also accepts a visit notice (参访通知), sign-in sheet (签到表), handwritten signed note from the supervising teacher, or on-site group photos; the assistant can format these but signatures and seals must come from the organization
- `7823ba96` One of the user's two interview reports covers a hospital clinical laboratory (医院检验科), interviewing three people — a supervising technician (主管技师), a technician (技师), and an immunology group technician (免疫组技师) — focusing on quality control, staffing quotas (编制), and the promotion ceiling for professional titles
- `985bf6fe` One of the user's two interview reports covers a third-party laboratory (第三方实验室), interviewing three people — a team leader (组长), a molecular group member (分子组), and a pre-analytical position (前处理岗) — with two extra questions on cold chain and error grading, focusing on capacity metrics, lateral job transfers, and the necessity of upgrading from associate to bachelor's degree (专升本)
- `98638085` The assistant advised the user to first get the 介绍信 stamped by the college, then bring it plus the printed certificate to the department's teaching secretary or supervising teacher to fill out and stamp with an official seal or HR/科教 department seal; student self-filling or self-signing is invalid
- `9a7f1528` The assistant could not generate the three required practice proof files (实践证明) — these must be issued by the organization itself, such as a visit notice, sign-in sheet, stamped certificate, or sign-in plus photos
- `70c8ef15` The full text of the user's career development report is still recoverable from the conversation history, including the three-part body, image captions, 3 source references, and a self-recommendation letter
- `829d8d84` The generated interview reports still contain placeholders the user must replace: the student ID on the cover, the three interviewees' names and organizations (currently written only as '某三甲医院' and '某区域第三方实验室'), and the interview date (currently written as 2026.11)
- `0376bcc2` The internship certificate template PDF has page 1 as an 实习（实践）证明 based on the enterprise visit described in the internship report, with four practice-type options (参访、社会实践、工作实习、志愿服务) and blank lines for the organization to fill in; page 2 is a 联系介绍信 issued by the college for approaching the 检验科 or third-party lab
- `185e1217` The interview reports still contain placeholder values the user must replace: the student ID on the cover, the three interviewees' names and organizations, the income figures (filled with common industry values), and the interview date
- `fb906bb6` The two career figure interview PDF reports were regenerated on December 3, 2026 with embedded Chinese fonts subset to only the 855 characters used in the documents, reducing file size from about 21MB to 1.1MB and 1.2MB while keeping 8 pages and unchanged content
- `73f28377` The two interview report PDFs were re-exported on December 3, 2026 at a smaller size of 0.9MB each, with the header and page number issues fixed (the 23:17 version had a broken header font subset)
- `ca46c363` The user's internship practice report PDF is stored at /home/ubuntu/生涯访谈报告/吕淑琦-实习实践报告（企业参访·医院检验科）.pdf
- `370a7787` The user's internship practice report PDF was generated on December 3, 2026: 5 pages, 0.76MB, structured as a three-tier progression of exploration (参访 → 社会实践 → 工作实习) with a timeline and deliverable evidence, followed by a practice record for an enterprise visit to a 三甲医院检验科 written in all six outline sections, plus a follow-up observation plan and proof-material checklist
- `47b6e775` The user's internship practice report still needs replacements: the student ID and organization name on the cover, the specific visit date, and unit details (bed count, specialty groups, accreditation status) must be corrected to match the real visit
- `c2616ff3` The user's previous two file sends were about 21MB each, exceeding WeChat's file size limit, so only one of the two reports was received
- `08dc9d75` The user's two interview report PDFs are stored in ~/生涯访谈报告/ as 吕淑琦-生涯人物访谈报告（医院检验科检验技师）.pdf and 吕淑琦-生涯人物访谈报告（第三方医学检验机构检验技术人员）.pdf
- `6a32ae54` Two career figure interview PDF reports were generated for the user on December 3, 2026, each 8 pages, about 3900 characters, and 21MB (under the 50MB limit), with identical structure: cover → interview preparation (including interview outline design table) → interviewee table → interview records (11 questions listed one by one, with 3 interviewees A, B, C answering side by side) → summary (three points of consensus, judgment on two disagreements, confirmation and revision of the original plan, three things to do in the next 12 months) → acknowledgments and feedback → appendix interview outline
- `8f359579` User asked for a realistic internship certificate (实习证明) PDF based on the internship report previously written, but the assistant produced blank templates instead — a 2-page PDF at /home/ubuntu/生涯访谈报告/吕淑琦-实践证明与介绍信模板（待单位填写盖章）.pdf
- `2c4bc93c` User needed a third PDF: an internship/practice report (实习实践报告) covering how they plan to explore their target occupation through enterprise visits (企业参访), social practice (社会实践), and work internships (工作实习), following the outline: 单位情况简介, 岗位简介, 工作主要内容, 工作具体安排, 反思与建议, 收获与体会, with 1-5 practice records allowed
- `45b4283f` User needed to create two PDF career figure interview reports (生涯人物访谈报告) for two target occupations, following the assignment guidelines: interview 2-3 experienced people working 3+ years in the field, 30-60 minutes each, via face-to-face (preferred), phone, email, or social media, with a prepared interview outline and a thank-you/feedback step
- `f6727f6c` User's career development presentation PPT files are stored in ~/生涯规划-优化版/: 吕淑琦-生涯发展展示（优化版）.pptx (25 pages, full version) and 吕淑琦-职业规划（3分钟比赛版）.pptx (9 pages), each with a preview PDF, all finalized on November 29 at 19:27
- `610de3bb` User's career development report PDF (7 pages, 2960 characters) is no longer on the local machine — it was uploaded as docx and pdf on November 29, was never archived to ~/生涯规划-优化版/, and was lost when the ~/.hermes/cache/documents/ cache was cleared on December 2
- `46254513` 用户的 Hermes 定制快照放在私有仓库 github.com/3471691973-eg/hermes-custom（2026-12-03 为 v2.0.0），用于系统重装后复原；用户要求把每次重大错误总结进该仓库并升版本，方便下次复刻。
- `e0c2a527` 用户的前端仓库是 github.com/zzx749/zyr-zzx，后端仓库是 github.com/3471691973-eg/zz，用户正在为这两个仓库搭建自动化部署。
- `b242a991` 用户要求助手编写自更正、自更新的 skill，并让系统自行更新、解决遇到的问题，只关注最终结果而不关心过程。
- `3474268b` 用户要求把记忆等内容也存入 hermes-custom 私有仓库，并随 dream 的更新而同步更新。
- `54fa30a5` 用户要求自动化部署使用端口 8845，并已关闭 22 端口。
- `302b2679` 记忆层（USER.md、MEMORY.md、SUMMARY.md 与 memory 脚本）已纳入私有仓库 hermes-custom（2026-12-03 起），由 dreaming 收尾自动同步，无变化不提交。

> 删条目：对话里说「删 <8位id>」；改内存策略见 `bioctl.py mode`。
