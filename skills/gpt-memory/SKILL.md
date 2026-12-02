---
name: gpt-memory
description: "Use when writing, recalling or curating long-term memory."
version: 1.0.0
author: Hermes Agent
license: MIT
platforms: [linux]
metadata:
  hermes:
    tags: [memory, bio, dreaming, mem0, funes, continuity]
    related_skills: [private-assistant-ops, hermes-memory-audit]
---

# GPT 式记忆体系

三层，各管一件事。模型自己写、自己整理，用户能看能改。

| 层 | 存哪 | 谁写 | 何时进上下文 |
|---|---|---|---|
| **bio**（摘要） | `~/.hermes/memories/USER.md`（≤1,375 字符） | 模型用 `bio` 工具改写 | 每轮注入（冻结快照） |
| **saved memories**（条目） | mem0 库（qdrant `~/.hermes/mem0_qdrant`） | 自动抽取 + 模型 `mem0_add/update/delete` | **不注入**，需要时 `mem0_search` |
| **原始会话** | `state.db` + funes 索引 | 系统 | 需要时 `session_search` / `mcp__funes__recall` |

用户看的两样东西：`~/.hermes/memory/SUMMARY.md`（bio + 带 id 的条目清单）、`bioctl.py`（改 bio 的命令行）。

## When to Use

- 要判断某条信息该写进哪一层（或根本不写）
- 用户提到过去的事、偏好、项目背景，需要先检索再回答
- 跑夜间 dreaming（cron 调起）、用户要看/改记忆清单

Don't use for: 项目当前状态（→ 各项目技能的 state 档案）、操作手册（→ 技能本身）。

## 写入：三条判据

1. **bio** —— 半年后仍成立、且影响每次交互的「这个人是谁 + 怎么配合」。称呼、语言、表达偏好、授权边界、长期身份、长期方向。
   - 用 `bio(action=write)` 整块重写：合并同类、删过时、压到 1,375 字符内。**不要**用 `memory` 工具往 USER.md 里追条目（那会变成清单，bio 的价值就是压缩）。
   - 写前先 `bio(action=read)`，基于现有内容改，不要凭印象重建。
2. **saved memory** —— 具体、可检索、不该占常驻预算的事实。一条一个事实，自包含，不写代词。用 `mem0_add`；事实变了用 `mem0_update` 而不是再 add 一条。
3. **什么都不写** —— 一次性进度、今天做了什么、改过哪个文件、助手自己的行为、系统配置值。这些属于会话历史，需要时检索原话，不进记忆库。

冲突时保留双方并标日期，等用户裁决；不得自行择一。

## 召回与引用

- 顺序：**bio 里有的直接用** → 缺事实 `mem0_search`（一次通常够，空结果或明显不相关才换词）→ 缺原话 `mcp__funes__recall` 或 `session_search`。
- 引用格式：`【记忆】`（bio 或 saved memory）、`【历史 2026-11-04】`（会话原文，带日期）、`【记忆 2026-11-05】`（带记下日期时更准）。
- 没检索到就说没有，不要用近似条目凑答案；不要把 bio 的概括当成本次对话里用户说过的话。
- 用户说「别再提」→ 条目加 `[勿提]` 前缀保留原文，之后不主动引用。

## 记忆模式（运行时开关，即时生效）

`~/.hermes/memory/mode.json`，三个值，工具**每次调用时**读，不用重启也不用新会话：

| 模式 | 召回 | 写入 | 自动抽取 | 对应 GPT |
|---|---|---|---|---|
| `normal` | ✅ | ✅ | ✅ | 默认 |
| `readonly` | ✅ | ❌ bio、mem0_add/update/delete 全拒 | ❌ | “能引用但不学新东西” |
| `off` | ❌ 连 mem0_search 也不返 | ❌ | ❌ | 关闭记忆 / 临时对话 |

```
python3 ~/.hermes/memory/bioctl.py mode            # 看当前
python3 ~/.hermes/memory/bioctl.py mode readonly  # 只读
python3 ~/.hermes/memory/bioctl.py mode off 120    # 关 120 分钟，到时自动回 normal
python3 ~/.hermes/memory/bioctl.py mode normal      # 恢复
```

**读不到文件时 fail-open 回 normal**：开关坏了不能表现出“不要记忆了”。只读模式不影响 MEMORY.md（那是环境/规则笔记，不是关于用户的画像）。用户说「临时对话」「这轮别记」就用 `mode off <分钟>`，并在会话结束时切回。

## 内容策略（写入侧）

`~/.hermes/memory/sensitive.py` 的 7 类高精度规则，在 bio 与 mem0 两条写入路径上都拦：凭据/密钥、证件号、金融账号、手机号、精确住址、健康诊断、敏感身份（政治/宗教/性取向）。命中就拒写并给理由，**不静默改写成脱敏版**——脱敏版比不存更危险（用户会以为记住了）。

它挡不住的两件事，得靠判断：

1. 规则之外的敏感信息（规则是正则，不是分类器）；
2. 用户自己都没意识到的隐含细节。

用户说「这句别记」「不要记这个」→ 立即 `mem0_delete` 对应条目（先 `mem0_search` 拿 id）+ bio 里删对应行，并告知已删；不需要 [勿提]，那是留给“保留但不提”的。

## dreaming（夜间整理）

cron 任务每晚跑一次，输入由 `~/.hermes/memory/dream_input.py` 生成（新对话 + 当前 bio + 当前条目），**只做三件事**：

1. **bio 重写**：新材料里出现新的稳定偏好/身份变化 → 合并进 bio；同一主题的多条压成一条；与新材料矛盾的旧句改写并带日期。没新材料就**不动**。
2. **saved memories 整理**：
   - 合并同义条目（留一条改写成合并版，其余删）；
   - 删除过程型脏条目：形如「助手提醒…」「用户被告知…」「助手为…安装…」、一次性进度、系统配置值；
   - 已被 bio 完整覆盖且不再单独检索的条目可以删；
   - 不得删除：授权边界、已确认的决定、未解决风险、用户明确要求记住的事。
3. **重建视图**：`python3 ~/.hermes/memory/build_summary.py`，然后往 `~/.hermes/memory/dreams/<YYYY-MM>.md` 追加一节（日期、改了什么、id、理由）。

**cron 会话改不了 mem0**：它是独立 worker 进程，拿不到网关持有的 `~/.hermes/mem0_qdrant/.lock`，`mem0_*` 工具在那边报 `already accessed by another instance`。因此 dreaming 的条目改动一律**排队**，不直接调：

```
python3 ~/.hermes/memory/queue_ops.py update <uuid> "新文本" --why "合并"
python3 ~/.hermes/memory/queue_ops.py delete <uuid> --why "过程型条目"
python3 ~/.hermes/memory/queue_ops.py add "用户…" --why "新事实"
python3 ~/.hermes/memory/queue_ops.py list
```

网关下一次会话初始化时由 mem0 provider 自动执行（`_drain_pending_ops`），回执写 `memory/pending-ops.receipt.jsonl`。**bio 不受影响**：cron 里直接 `bio(action=write)` 就行（写文件，不碰库）。

排完队、重建视图、写日志后 `python3 ~/.hermes/memory/dream_input.py --commit`；中途放弃就不 commit，明晚重来。最终回复只给一行：`[dream] bio 18→17 条；排队 3 改 7 删（待网关执行）`，无变更写 `[dream] 无变更`。

## 用户侧操作

| 用户说 | 做什么 |
|---|---|
| 「记忆清单」「看看记忆」 | 读 `~/.hermes/memory/SUMMARY.md` 摘要给他，或跑 `build_summary.py` 后贴出 |
| 「bio 第 3 条改成 …」 | `bio(action=edit, old_string=…, new_string=…)` |
| 「删 3f2a91c0」 | `mem0_delete(memory_id=…)`（先用 `build_summary.py --json` 把 8 位短 id 映射到完整 id） |
| 「<id> 改成 …」 | `mem0_update` |
| 想自己改 | `python3 ~/.hermes/memory/bioctl.py show / edit N "…" / rm N / set FILE` |

短 id 是 qdrant point id 的前 8 位，映射用 `build_summary.py --json` 的 `short`/`id` 字段，不要凭猜。

## Pitfalls

- **bio 写入不热更新**：系统提示是会话开始时的冻结快照，写了也要下个会话才生效，必须告知用户。
- **重启才生效**：`mem0.json`（阈值、`prefetch_top_k`、抽取指令）只在 provider `initialize` 时读，改完要重启网关。
- **不要在网关进程外写 mem0 库**：qdrant 本地模式独占锁。交互会话里直接用 `mem0_*` 工具；命令行和 cron dreaming 都是「进程外」，只能 `queue_ops.py` 排队或 `build_summary.py` 快照只读。
- **dreaming 不是总结会**：没有新材料时正确动作是不动。为了「有产出」而改 bio 会污染常驻提示。
- **删之前先导出**：批量删前把 id + 原文写到 `~/.hermes/memory/dreams/` 或 scratch，删完核条数。
- **mem0 删除是软删**，同义条目可能被 history 上下文复活；删完隔一轮再核库。
- `build_summary.py` 依赖 venv 的 `qdrant_client`：用 `~/.hermes/hermes-agent/venv/bin/python` 跑，系统 python 可能缺包。
