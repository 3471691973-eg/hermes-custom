环境｜4核/3.6GB/40GB，Ubuntu 24.04，sudo 免密；Hermes 0.21.5，网关=用户级 systemd（hermes-gateway.service）；历史记录 4vCPU/4GB/300GB月流量、到期 2027-10-20（待核实）
§
环境｜browser-vnc 已 stop+disable 省内存；需浏览器时 sudo systemctl start browser-vnc-xvnc browser-vnc-session browser-vnc-openbox browser-vnc-websockify browser-vnc-chromium，用完 stop；web_search/web_extract 不受影响
§
环境｜SQLite 3.45.1 命中 WAL-reset bug，state.db 实际 journal_mode=DELETE（与 config 的 wal 不一致），已记录暂不处理
§
规则｜技能 description ≤60 字符且以句号结尾，否则 skill_manage 拒绝（自动技能创建曾连续失败）
§
规则｜状态只用四态：[已实施][待验证][计划实施][已阻塞]；不确定信息标 [待验证]，不得当事实
§
规则｜外部导入的历史=历史事实来源，非当前状态；代码/部署/测试结论必须带日期或标 [待核实]
§
资料源｜用户 2026-10-26 导入《个人认知与长期记忆档案》：其中的项目状态均为历史，执行前需核实
§
项目｜campus_ev（电动车租赁，未建档）：~/work/campus_ev；2026-10-28 实测 652 测试全过；跑测复用 campus_resource 的 .venv（缺 python-dotenv，需 PYTHONPATH shim）
§
环境｜本机补丁 2 个：0001 gateway clarify 清理、0002-mem0-suite（mem0 阈值/抽取/元数据全部合并，旧 0003-0005 在 patches/archive）；hermes update 后由 ~/.bashrc 包装自动重打，手工跑 ~/.hermes/patches/apply_patches.sh（幂等，失败 exit 1）；细节见 private-assistant-ops/references/gpt-memory-model.md §6-8
§
环境｜网关进程内无法重启网关（terminal 守卫 terminal_tool_guards.py:248 拦截 systemctl/hermes gateway restart），须用户在外部 shell 执行 `hermes gateway restart`
§
环境｜clarify 挂起项曾不随 /new 清除，会吞下一条文本；消息"没收到"时先查 logs/gateway.log 有无 intercepted clarify text response
§
项目｜campus_resource / gonggabei / yilinbei → 详情与历史在 skills/projects/<slug>/references/（state/decisions/archive）；本档只留入口
§
记忆｜GPT 式三层（2026-11-06）：bio=USER.md（bio 工具整块重写，≤1375，每轮注入）；saved=mem0（prefetch_top_k=0 不注入，按需 mem0_search）；原话=funes/session_search。开关：`bioctl.py mode normal|readonly|off [分钟]` 即时生效；dreaming=cron 03:30；视图 SUMMARY.md；敏感内容由 sensitive.py 拦写
§
环境｜funes v1.11.0 装于 ~/.local/bin（HF 走 hf-mirror），存会话原文带出处，索引 ~/.funes/memory；分工=mem0 存画像、funes 存原话
§
规则｜USER.md 只由 bio 工具或 dreaming 整块改写；memory(target=user) 仅在用户明确要求记住时用，不往里追条目
§
环境｜宝塔 nginx 静态资源默认 expires 30d，改 dist 里的 js 后浏览器仍跑旧缓存（曾导致改动“不生效”）；解法：vhost 里给单文件加 location + no-store，html 引用加 ?v=；vhost 目录需 sudo bash -c 才能 glob
§
环境｜本机对外可连端口：22/80/37489(宝塔面板)/6001/7725/5277/8003；8003=Django 后端直连公网（风险，可关）；443/888/8888 ufw 放行但云安全组未开
§
项目｜ggb_soccer（Gitee 同名 fe/be）：本机 :6865 部署，脚手架 ~/projects/deploy-6865，11-27 提交 fe f5e4632/be a486343
