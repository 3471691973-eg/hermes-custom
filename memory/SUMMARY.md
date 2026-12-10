# 记忆视图

生成时间：2026-12-11 03:30:55 · 模式：`normal`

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

## saved memories（19 条）

- `7823ba96` One of the user's two interview reports covers a hospital clinical laboratory (医院检验科), interviewing three people — a supervising technician (主管技师), a technician (技师), and an immunology group technician (免疫组技师) — focusing on quality control, staffing quotas (编制), and the promotion ceiling for professional titles
- `985bf6fe` One of the user's two interview reports covers a third-party laboratory (第三方实验室), interviewing three people — a team leader (组长), a molecular group member (分子组), and a pre-analytical position (前处理岗) — with two extra questions on cold chain and error grading, focusing on capacity metrics, lateral job transfers, and the necessity of upgrading from associate to bachelor's degree (专升本)
- `15617bdc` PPT 审美偏好（2026-12 确认）：认可 Hearth 式「暖色编辑风」——米色底 #FBF4EC、宋体大标题、全页仅一处陶土色强调、右侧满版真实照片、大量留白；此前深色发布会风、高饱和块面、小字多信息版都被否为「丑」，该版是多轮改稿后首个被认可的。给提示词最有效的是参考物 + 禁用清单 + 每页字数上限，纯形容词（高级感/精美）无效。已应用成品：乡村振兴主题演讲 /home/ubuntu/乡村振兴-主题演讲/乡村振兴-Hearth.pptx 及同名 PDF。
- `2c4bc93c` User needed a third PDF: an internship/practice report (实习实践报告) covering how they plan to explore their target occupation through enterprise visits (企业参访), social practice (社会实践), and work internships (工作实习), following the outline: 单位情况简介, 岗位简介, 工作主要内容, 工作具体安排, 反思与建议, 收获与体会, with 1-5 practice records allowed
- `45b4283f` User needed to create two PDF career figure interview reports (生涯人物访谈报告) for two target occupations, following the assignment guidelines: interview 2-3 experienced people working 3+ years in the field, 30-60 minutes each, via face-to-face (preferred), phone, email, or social media, with a prepared interview outline and a thank-you/feedback step
- `f6727f6c` User's career development presentation PPT files are stored in ~/生涯规划-优化版/: 吕淑琦-生涯发展展示（优化版）.pptx (25 pages, full version) and 吕淑琦-职业规划（3分钟比赛版）.pptx (9 pages), each with a preview PDF, all finalized on November 29 at 19:27
- `512287d5` 用户决定停用云桌面功能以节约运行内存，并计划在需要时再重新启用。
- `ed409bf5` 用户希望把对自己 AI 助手的全部改造经验总结成一份可直接复用的提示词，供其他项目的 AI 使用。
- `38a93083` 用户希望把改造经验整理成提示词直接复用，不需要生成文件。
- `46254513` 用户的 Hermes 定制快照与记忆文件（USER.md、MEMORY.md、SUMMARY.md、memory 脚本）放在私有仓库 github.com/3471691973-eg/hermes-custom，用于系统重装后复原；用户要求把每次重大错误总结进该仓库并升版本，dream 更新后同步推送（无变化不提交）。
- `08dc9d75` 用户的三份生涯材料 PDF（2026-12-03 生成）都放在 ~/生涯访谈报告/：吕淑琦-生涯人物访谈报告（医院检验科检验技师）.pdf、吕淑琦-生涯人物访谈报告（第三方医学检验机构检验技术人员）.pdf、吕淑琦-实习实践报告（企业参访·医院检验科）.pdf。三份仍含待替换占位项：封面学号、被访者姓名与单位、收入数据、访谈/参访日期。
- `e0c2a527` 用户的前端仓库是 github.com/zzx749/zyr-zzx（React19+Vite，站点名「绿行 GreenRide」，纯前端演示无 /api），后端仓库是 github.com/3471691973-eg/zz（私有）；站点跑在 8845 端口，2026-12-04 用户开好端口并授权其余配置由助手处理；因 22 端口已关闭，采用零入站拉取式部署（服务器每 5 分钟轮询构建 + 原子切换 + 回滚）；2026-12-04 上线时后端 zz 尚未接入，/api 返 502。
- `b242a991` 用户要求助手编写自更正、自更新的 skill，并让系统自行更新、解决遇到的问题，只关注最终结果而不关心过程。
- `d516833c` 用户要求把对其 AI 助手的改造经验压缩成一份完整提示词，重点覆盖记忆体系、语气风格、记忆存储，以及将助手改造成 GPT 风格的一系列改动，skill 与配置方面可以不写。
- `b2419301` 用户要求私有化完整实现 ChatGPT 式记忆（摘要每轮注入 + 独立条目库 + 夜间整理），不要前端页面；2026-12-04 起旧的 MEMORY.md/USER.md 整块式记忆被该体系取代，记忆以 gpt-memory 三层结构为准。
- `48537e93` 用户订阅每日微信简报（2026-12-04 起）：每天 09:00 全球新闻快报 5 条、09:30 GitHub 今日热门项目 5 个。
- `a063fe12` 用户订阅的每日微信简报（09:00 新闻快报 5 条、09:30 GitHub 热门 5 个）投递依赖 iLink 客服会话窗口：窗口失效时报 session not ready，须用户先给 bot 发一条消息或重新配对才恢复（2026-12-02、12-06、12-07 出现过，12-07 两班全失败）；2026-12-08 两班已恢复正常投递。稿件始终照常生成在 cache/scratch/ 下。
- `9aa54423` 用户重视对 AI 助手记忆体系的改造，包括记忆存储方式的改造。
- `b43f0f6d` 用户重视对 AI 助手语气风格的改造。

> 删条目：对话里说「删 <8位id>」；改内存策略见 `bioctl.py mode`。
