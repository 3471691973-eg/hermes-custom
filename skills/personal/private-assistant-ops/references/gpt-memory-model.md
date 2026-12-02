# GPT 记忆体系 → Hermes 落地映射

建立日期 2026-11-04。依据：OpenAI 官方 FAQ《Memory in ChatGPT》（抓取时页面标注 3 天前更新）+ 本机源码与实测。

## 1. 概念对照

| GPT 的部件 | Hermes 实现 | 状态 |
|---|---|---|
| saved memories（自动抽取 + 可查清单） | 后置 background review fork（`agent/background_review.py`；`auxiliary.background_review.enabled` 默认 true）+ `MEMORY.md` / `USER.md` 条目清单 | 已有。【实测】2026-11-03 18:50 有一次自动写入尝试被容量拒绝（`logs/agent.log`: `2,231/2,200 chars -- over the limit`） |
| reference chat history（自动召回） | `session_search`（SQLite FTS）+ gpt 档里的召回规则 | 工具已有；自动性靠规则，不靠系统 |
| custom instructions | `agent.personalities.gpt`（`display.personality: gpt`） | 已有。2026-11-05 重写：6 条取自 Model Spec v2026.10.29 现行原则（语气匹配/不谄媚/不确定分级/安全补全式拒绝/能力边界诚实/上下文适度），后面是本地表达偏好与记忆协议 |
| Sources（回答下标注出处） | 回答中标注 `【记忆】` / `【历史 <日期>】` | 约定已写入 gpt 档 |
| "don't mention again" 软抑制 | 条目加 `[勿提]` 前缀：保留不删，不再主动引用 | 约定已写入 gpt 档 |
| memory summary（高层视图） | `MEMORY.md` 本身就是可读清单 | 已有 |
| 关闭记忆 | `memory.memory_enabled: false`，或逐条 `remove` | 已有 |

## 2. 2026-11-04 的落地动作

1. `MEMORY.md` 1,891 → 1,455 字符（88% → 66%）：三个项目指针合并为一行索引，仓库权限细节下沉到 `skills/projects/campus-resource/references/state.md`，删除与 state.md 完全重复的仓库条目。目的是腾出自动写入的空间——此前自动记忆已被硬上限挡住。
2. `gpt` personality 追加「记忆协议」五条（写入判定 / 召回触发 / 引用标注 / 软抑制 / 容量纪律）。它随 personality 每轮注入，不依赖技能加载。
3. 快照：`memories/backup/snapshot-20261104-151229-gpt-memory-port`。

## 3. 与 GPT 的已知偏差（有意保留）

1. **注入是全量，不是择优**。GPT 每轮只挑相关记忆；Hermes 每轮把 USER + MEMORY 全量塞进系统提示。所以容量必须小——「抬 limit」不是改进，是换一种贵法。
2. **召回机制已在，但检索质量差**。`agent/turn_context.py:873` 每轮调 `prefetch_all`，mem0 实现了 `prefetch()`（`plugins/memory/mem0/__init__.py:291`），实测 2026-11-05 已向 11 条消息注入过 `## Mem0 Memory` 块——所以不是"靠模型手动调 session_search"。真正的问题是注入内容噪声大：`_search` 无相关度阈值，top_k=5 必返回 5 条；实测问「我的服务器配置是什么」返回 personality 配置和 GitHub 仓库（score 0.47–0.57）。
3. **写入是模型判断 + 后置复核**，不是独立抽取管道；复核在后台 fork 里做，失败不改主对话。
4. **召回内容是"谁说过什么"而不是"事实"**：库里大量条目形如"助手说明…""用户询问…"，因为 mem0 抽取的是对话事件。要接近 GPT 的"用户偏好 X"，得改 `mem0.json` 的 `custom_instructions`（现在只约束语言为中文）。

## 4. 排队中的后续改造

- 每日 cron 跑 `memctl status` + `drift`，超阈值推消息（补上"检查闭环"）。
- `campus_ev` 建档（`skills/projects/campus-ev/`），把未建档项目纳入三层结构。
- 中文召回质量实测：用 `session_search` 搜「内存」「部署」这类两字词，看返回是否退化。

## 5. 回滚

- 记忆：`memctl restore --snapshot ~/.hermes/memories/backup/snapshot-20261104-151229-gpt-memory-port --file MEMORY.md --to <隔离目录>`（默认 dry-run）。
- 配置：`~/.hermes/config.yaml.bak-20261104-150344`（personality 加入前）。

## 6. mem0 OSS 落地（2026-11-04，已实测跑通）

### 6.0 抽取与库维护（2026-11-05）

- `custom_instructions`（`~/.hermes/mem0.json`）已重写：只抽稳定事实，禁止记录对话过程/一次性进度。它参与后端缓存哈希，**改完必须重启网关**，否则新会话会新建 Memory 实例与旧实例抢 qdrant 文件锁。
- 旧库噪声清理：**优先用 `mem0_delete` 工具逐条删**——它走网关自己的 provider，不碰 qdrant 文件锁，不用停网关；`mem0_prune.py` 只在网关停着时才能用（文件锁）。批量删前先把 id+原文导出，删完复制一份库读条数验证。
- 实测（2026-11-05）：57 → 9 条后，相关查询得分从 0.44–0.46 升到 0.70–0.78，无关查询降到 0.36–0.44。
- 新 `custom_instructions` 生效前，旧规则会持续写事件型条目（实测一轮会话又写了 6 条），重启后仍需再清一次。
- 噪声主因不是阈值：库脏时噪声 0.44–0.57 与正确条目同区间，切不开——先把库清干净，再谈阈值。
- **召回门槛（补丁 0003）**：`OSSBackend.search` 把 `threshold` 传给 `mem0.Memory.search`；值取 `~/.hermes/mem0.json` 根级 `min_score`（默认 0.6）。mem0 自带默认 0.1，形同虚设。库清到 9 条后实测：相关 0.67–0.79、无关 0.20–0.53，0.6 正好卡在缝里；无关查询返回 0 条，工具回 `No relevant memories found.`。
- 同步把每轮自动注入条数 `_PREFETCH_TOP_K` 从 10 降到 4，并重写 `mem0_search` 工具描述：不再鼓励“多搜几次”，改为“一次通常够；空结果或明显不相关时才换词重试，短列表意味着库里没有，不要用近似条目凑答案”。
- 调参只动 `mem0.json` 的 `min_score`：误杀多降到 0.5，噪声多升到 0.65。改完要重启网关（`initialize` 时读取）。
- **抽取输入只送用户消息（补丁 0004）**：`sync_turn` 原来把 user+assistant 两段一起送去抽取，助手讲的技术细节会被 mem0 改写成“用户使用…”事实（实测出现过「用户使用 mem0 网关，阈值 0.6」）。现在只送 `user_content`，`assistant_content` 保留参数不用；短于 `_SYNC_MIN_CHARS`（8 字）的消息直接跳过，不花抽取费用。
- `custom_instructions` 加了正例/反例（反例逐条对标历史脏条目：系统配置、助手行为、路径、一次性过程）。
- 实测（2026-11-05，库副本 + 临时 HERMES_HOME，真实 DeepSeek 调用）：一组“用户说学吉他 + 助手讲阈值/补丁路径”的对话，抽取只产出 2 条吉他事实，零配置类条目。对照实验（同样内容把 assistant 一起送）也被新 prompt 挡住了——但**不要据此认定 prompt 够用**：当天 10:47 旧逻辑（旧 prompt + 送 assistant）把助手回复里的**示例对话**抽成了两条“用户从 2026-11 起练吉他”，即凭空生成用户事实。文本上看那就是事实陈述，prompt 无从分辨。结论：prompt 只能拦“配置类”这类有模式可循的脏条目，“只送用户消息”才是根治手段。
- 判据：脏条目分两类——①配置/过程类（prompt 可拦，靠反例）；②助手自述/举例被当成用户事实（prompt 拦不住，只能靠输入源隔离）。看库时先分类型，再决定改 prompt 还是改代码。
- **`~/.mem0/history.db` 是全局的**（history + messages 两张表），不随 `vector_store.path` 变化：用临时 `HERMES_HOME` + 库副本做隔离实验时，抽取事件照样写进生产 history.db（2026-11-05 实测，副本实验的 2 条记录进了生产历史）。做隔离实验前先备份/隔离这个文件。
- mem0 的删除是软删（`history.is_deleted=1`），实测出现过「03:28 删除、03:30 同义条目重新写入」的复活路径（可能来自 history 上下文回读）。删完要隔一轮再核库，别只看一次。

真·自动抽取 + 语义召回层，与内置 MEMORY/USER 并存（`agent/memory_manager.py:337`：内置永远第一，外加最多一个外部 provider）。

| 组件 | 选择 | 说明 |
|---|---|---|
| 抽取 LLM | DeepSeek `deepseek-chat`（走 OpenAI 兼容协议） | 每次 sync_turn 后台调一次 |
| Embedder | 本地 BGE-small-zh-v1.5（512 维，ONNX 量化 24MB） | Ollama 官方包在本机下不动（GitHub 0 字节、代理 40KB/s），改用 onnxruntime 自建 HTTP 服务 |
| 向量库 | qdrant 本地文件 | `~/.hermes/mem0_qdrant` |
| 配置 | `~/.hermes/mem0.json`（0600）+ `config.yaml` 的 `memory.provider: mem0` | |

服务端：`~/.hermes/models/embed_server.py`（FastAPI + onnxruntime + tokenizers，暴露 `/v1/embeddings`），systemd 用户单元 `mem0-embed.service`（`Restart=always`，`MemoryMax=700M`，实测常驻 135MB）。

实测：`sync_turn` 把「腾讯云 4 核 3.6GB 跑 Hermes 网关」抽成一条英文事实，`prefetch` 用中文问句命中（score 0.53）。空库初始化 1.8s，空库 prefetch 返回空串。

已知偏差：
1. ~~事实用英文存储~~ **已修（2026-11-04，patch 0002）**：插件 OSSBackend 现在把 `oss.custom_instructions` 透传进 mem0 的 `MemoryConfig`，mem0 会把它渲染成抽取提示词的「## Custom Instructions」段；`~/.hermes/mem0.json` 已写入中文要求（技术术语保留原文）。实测：`mem0_lang_test.py` 用内存库跑一次抽取，三条事实全部为简体中文，检索命中 0.66/0.40/0.28。
2. ~~spaCy / fastembed 未装，BM25 关闭~~ **已装（2026-11-04）**：spacy 3.8.18 + en_core_web_sm 3.8.0 + fastembed 0.9.1，网关 RSS 317→469MB。健康标志：启动日志出现 `spaCy lemma model loaded`、`spaCy full model loaded`、`BM25 encoder loaded (fastembed Qdrant/bm25)`。
   - **不要装 `mem0ai[nlp,extras]`**：`extras` 会拉 torch / sentence-transformers / transformers / langchain（1GB+），本机只缺 fastembed 本体。单独装 `fastembed` + `spacy` 即可，零降级。
   - **装包三坑**：pypi.org 直连超时 → `--index-url https://mirrors.aliyun.com/pypi/simple/`；在 `~/.hermes/hermes-agent` 里跑 uv 会读到项目 pyproject 的 `exclude-newer = "14 days"` 导致 fastembed 解析失败 → 换目录（如 /tmp）；GitHub release 下载走 `https://ghfast.top/<原url>`（直连 objects.githubusercontent.com 不通）。
   - **旧记忆需要回填**：装之前写入的点没有 `bm25` 命名向量，稀疏一路永远查不到它们。停网关后跑 `python3 ~/.hermes/memories/tools/mem0_backfill_bm25.py --apply`（默认 dry-run；自动备份到 `mem0_qdrant.bak-<时间戳>`，只 upsert `{"": dense, "bm25": sparse}`，dense 与 payload 不动；脚本自带 re-exec 进 venv）。实测 30 条回填后 dense 32/32、payload 32/32 逐字节一致，bm25 查询 `CET-6` / `DeepSeek API` / `spacy` 均准确命中旧记忆。
   - BM25 对中文基本不出词（英文 stemmer），收益集中在英文术语、版本号、代码标识符的字面匹配。
3. 生效时机：provider 在 agent 初始化时创建，已缓存的会话 agent 不会热加载——需新会话；**改过 `mem0.json` 则必须重启网关**：配置参与 `_OSS_MEMORY_CACHE` 的 key，新配置会构造第二个 Memory，撞上本地库独占锁直接失败。
4. **qdrant 文件锁**：同进程已用 `_OSS_MEMORY_CACHE` 按配置哈希复用 Memory。跨进程仍互斥，根因有两层：
   - mem0 2.2.1 在 `MEM0_TELEMETRY` 开启时**另开一个 `~/.mem0/migrations_qdrant`**，纯为遥测，同样独占锁 —— 已修（2026-11-04，patch 0002）：插件把 `mem0.memory.main` / `mem0.memory.telemetry` 的 `MEM0_TELEMETRY` 置 False（改模块全局而非环境变量，避免污染 os.environ、也不让 flag 活过 backend 生命周期）。副作用是同时停掉了发往第三方的 telemetry 事件。
   - 主库 `~/.hermes/mem0_qdrant` 的锁无解：本地模式天然单进程。网关运行时命令行 `hermes` 里 mem0 后端不可用（工具返回 `Mem0 backend not initialized`），内置记忆不受影响。真正并发只有两条路：qdrant server 模式（+150MB 内存、需下二进制）或 mem0 走 HTTP 服务（插件 SelfHostedBackend 已就绪，需要一个常驻进程）。两条都未做，等用户明确要求。
5. 补丁会被 `hermes update` 冲掉（autostash 冲突后 reset --hard + park stash）—— 见第 7 节。

运维：
- 状态：`systemctl --user status mem0-embed` / `curl 127.0.0.1:8123/health`
- 数据：`~/.hermes/mem0_qdrant`（向量）+ `~/.mem0/history.db`（变更历史）
- 清空记忆：停服务 → 删上述两处 → 重启服务
- 关闭：`hermes memory off`（回到纯内置）

## 7. 本机补丁与自动重打（2026-11-04）

`hermes update` 在 git checkout 上先 autostash 再 pull，冲突时 `reset --hard` 并把 stash 搁置（`update_cmd_stash.py`），本地改动会**从运行代码里静默消失**。所以补丁不再只存在工作树里：

| 位置 | 内容 |
|---|---|
| `~/.hermes/patches/0001-gateway-clear-clarify-gate-on-session-boundary.patch` | `gateway/run_agent_cache.py`：会话边界清理 `tools.clarify_gateway.clear_session`（修 /new 残留 clarify） |
| `~/.hermes/patches/0002-mem0-suite.patch` | mem0 全部本机改动，一个补丁：`_backend.py` 进程内缓存 + `custom_instructions` 透传 + 关遥测；`__init__.py` 召回阈值 `min_score`、每轮注入 4 条、抽取只送用户消息、`source`/`recorded_at` 元数据。**0003/0004/0005 已合并进来，旧文件在 `patches/archive/`**（拆开打会因上游行号偏移失败） |
| `~/.hermes/patches/apply_patches.sh` | 幂等重打：`git apply --reverse --check` 判已在树上则跳过；否则 `git apply` → `patch --dry-run` 两级尝试；失败退出 1 且**不留下半打的树或 .rej** |
| `~/.bashrc`（`# >>> hermes local patches >>>` 块） | `hermes()` 包装函数：`hermes update` 跑完自动调上面的脚本 |

规矩：
- 改完补丁要**重新生成**对应 `.patch`（`git diff -- <file> > 补丁文件`），否则脚本重打的是旧内容。
- 上游改动太大导致重打失败时，脚本报错退出 1，此时按提示 `git checkout -- <file>` 回滚，再手工把改动重新落一遍并重生成 patch。
- 脚本刻意不用 `git apply --3way`：冲突时会把冲突标记写进工作树，比拒绝更糟。
- 验证：`~/.hermes/patches/apply_patches.sh`（应输出「跳过 2 / 失败 0」）；gateway 侧回归 `venv/bin/python -m pytest tests/gateway/test_session_boundary_security_state.py -q`；mem0 侧 `venv/bin/python -m pytest tests/plugins/memory -q`（全跑时 `test_mem0_v3.py::TestCreateBackendRouting` 有 2 个**既有**顺序污染失败，单跑通过，与补丁无关）。


## 8. funes 并行（2026-11-05）

分工：mem0 存画像（每轮推送 4 条），funes 存原始会话（模型主动 `recall`，带 session/turn 出处）。funes 不做 LLM 抽取，因此无抽取幻觉；它只负责「我们做过什么、原话是什么」。

- 安装：`huggingface.co` 直连超时，官方 `install.sh` 把 root 换成 `https://hf-mirror.com/buckets/huggingface/funes` 后可用（本机 1m43s 下完 217MB）。二进制落 `~/.local/bin/funes`，v1.11.0。
- 模型：`funes index --multilingual` 用 `intfloat/multilingual-e5-small`，缓存 `~/.cache/huggingface`（337MB）；下载须 `HF_ENDPOINT=https://hf-mirror.com`。
- 数据：spool `~/.funes/spool/hermes/*.funes.jsonl`（会话转换），索引 `~/.funes/memory`（Lance）。22 个会话 → 11813 chunks。
- 接入：`funes add hermes` 装 `~/.hermes/plugins/funes/` 并 `hermes mcp add funes`（写 `config.yaml` 的 `mcp.servers.funes`）。**非交互必须 `yes y |`**，否则提问默认跳过、什么都不装。
- 索引速度：4 核上与网关、mem0-embed 抢 CPU，约 9 chunks/s，全量 20+ 分钟。增量可重跑。
- **坑：fastembed 的 BM25 模型 `Qdrant/bm25` 也从 HF 下，网络不通 → mem0 的 sparse 槽实际不可用**，检索退化纯语义；每轮 add/search 还会重试 30–60 秒再放弃，拖慢抽取。日志噪声大但不影响结果。
- 卸载：`funes remove hermes`，再删 `~/.local/bin/funes` 与 `~/.funes`。
- **只索引对话原文（2026-11-06）**：funes 官方无按类型删除/过滤能力（`scrub` 只打码密钥）。改 `~/.hermes/plugins/funes/convert.py` 的 `blocks_for()`：只保留 `role in (user, assistant)` 的 `text` 块，丢弃 thinking / tool_use / tool_result（`tool_use_blocks` 函数一并删除）。效果：chunks 11813→907（-92%）、memory 36M→2.2M、spool 12M→1.2M；recall 命中全部是 text，不再返回思考链。代价：只在 tool_result 里出现过的原始数据（命令输出、实测分数）不再可召回，需要时走 `session_search`。
- **funes update 会覆盖 convert.py**：改后版本备份在 `~/.hermes/patches/funes-convert-text-only.py`，update 后复制回 `~/.hermes/plugins/funes/convert.py`，再 `rm -rf ~/.funes/memory ~/.funes/index-coverage.json` + 重新 `convert.py` + `funes index --harness hermes --yes` 重建。重建前备份 memory 目录。

## 9. GPT 式改造落地（2026-11-06）

目标原文（用户）：模型自主写 bio 工具 + dreaming；原始对话可查、引用历史，但上下文里无清单；用户能看清单（summary / saved memories）；用户能改（改摘要、删单条）。

### 9.1 三层与实现件

| 层 | 实现 | 注入 |
|---|---|---|
| bio | 插件 `~/.hermes/plugins/bio`（工具 `bio`：read / write / edit）+ `~/.hermes/memory/biolib.py`（唯一写入器） | 每轮（USER PROFILE 块） |
| saved memories | mem0 库不变；`mem0.json` 新增 `prefetch_top_k: 0` | **不注入**，按需 `mem0_search` |
| 原始会话 | funes + `session_search` | 按需，引用带日期 |

- **写 bio 的四个保证**：`USER.md.lock` 排他锁、每次覆盖前备份到 `memories/backup/bio/`（留 20 份）、`os.replace` 原子写 + 0600、注入扫描（`tools.threat_patterns` strict）——因为 bio 进系统提示。字符算法与 `MemoryStore._char_count` 完全一致（实测同文本 25/25），超限直接拒写并给超出多少。
- **prefetch_top_k 是补丁 0002 里的新旋钮**（`plugins/memory/mem0/__init__.py`：`initialize` 读配置、`_start_prefetch` 早期返回、搜索用实例值）。默认 4 → 设 0 = 关闭自动注入；设回 4 就恢复。**改完必须重启网关**。
- **dreaming**：cron 任务 `d09c1b5fd389`，每天 03:30，`script=~/.hermes/scripts/dream_input.py`（转发到 `~/.hermes/memory/dream_input.py`），技能 `gpt-memory`。脚本产出：上次整理后的新对话 + 当前 bio + 当前条目（含 8 位短 id）+ commit 命令；`--commit` 只在落地后执行，失败就不推进标记，材料下晚重来。首跑把标记设到改造当天：历史语料已由 bio + mem0 承载。
- **用户视图**：`~/.hermes/memory/build_summary.py`（`--json` 供 dreaming 用）→ `SUMMARY.md`（bio 分段 + 带 id 的条目清单）；`bioctl.py` 提供 show/check/path/set/rm/edit/add/restore/backups。
- **cron 能写 mem0**：`cron/scheduler.py:2437` 传 `skip_memory=False`（`cron/AGENTS.md` 里"cron 跳过记忆"的说法已过时），provider 与网关共享 `_OSS_MEMORY_CACHE` 的同一个 Memory 实例，不撞 qdrant 文件锁。

### 9.2 与 GPT 的剩余差异

1. **没有后台替你决定「该记什么」的独立进程**：抽取靠 mem0 的 sync_turn + dreaming 复核，不是独立管道。
2. **bio 与 saved memories 都是明文/本地**，GPT 侧是服务端存储，语义等价但可审计性强得多（这是优势）。
3. **单条删除仍要经过对话或工具**：qdrant 本地模式独占锁，命令行不能直接写库；用户说「删 <id>」由模型调 `mem0_delete`。

### 9.3 回滚

- bio：`memories/backup/bio/USER-<ts>.md` 或 `memctl restore --snapshot ...`。
- 恢复清单注入：`mem0.json` 的 `prefetch_top_k` 改回 4 → 重启网关。
- 去掉 dreaming：`cronjob_manage(action='pause', job_id='d09c1b5fd389')`。

### 9.4 模式开关与内容策略（2026-11-06 第二轮）

GPT 的「关闭记忆 / 只引用不学新东西」与「敏感内容不记」两档，用两个**运行时文件**补上，不改 config、不重启（bio 侧热生效）：

| 文件 | 作用 | 读取点 |
|---|---|---|
| `memory/mode.json` | `normal` / `readonly` / `off`（可带 `until` 定时恢复） | `biolib.write`、mem0 的 `sync_turn` / `_start_prefetch` / `handle_tool_call` |
| `memory/sensitive.py` | 7 类高精度正则：凭据、证件号、金融账号、手机号、精确住址、健康诊断、敏感身份 | `biolib.write`、mem0 `_tool_add` / `_add` |

- **fail-open**：`mode.json` 读不到或格式错 → 回 `normal`。开关坏了不能表现成“停止记忆”。
- **只读只盖“关于用户”**：bio + mem0；MEMORY.md（环境/规则笔记）不受影响。
- **`off` 连 search 也不返回**，`readonly` 照常检索；两者都跳过自动抽取（省 token）。
- **敏感过滤只拦不脱敏**：脱敏版比不存更危险（用户会以为真记住了）。
- mem0 侧改动需重启网关（模块在进程内）；bio 侧热生效。
- 实测 2026-11-06：10 个用例正反双向全过（手机号/身份证/密码/sk-/诊断/住址拦；学校/备考/健康声明/日期不拦）；模式切换、过期回落、readonly 下 sync_turn 零写入均实测。
