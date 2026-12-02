# 执行器测试矩阵（隔离环境）

目标：用真实退出码、真实状态文件、真实 Git 状态证明行为；不用模型自述当证据。

## 夹具骨架

- 每次测试重建根目录：`BASE=~/.hermes/cache/scratch/<name>`；状态目录与消息库都用可覆盖的环境变量指向 `BASE` 内。
- 目标仓库 `git init -q -b main` + 一次 commit，绝不复用真实项目。
- 授权来源库用独立 SQLite，只建被测查询用到的表：

```sql
CREATE TABLE sessions (id TEXT PRIMARY KEY, source TEXT, session_key TEXT, chat_id TEXT);
CREATE TABLE messages (id INTEGER PRIMARY KEY AUTOINCREMENT, session_id TEXT, role TEXT,
                       content TEXT, timestamp REAL, platform_message_id TEXT);
```

每个来源（chat/频道）建一条 `sessions` 行，插入消息的 helper 用 `{来源: session_id}` 映射；helper 忽略来源参数会让“错误来源被拒”的断言全部假通过。

## 授权矩阵（每条一个断言）

| # | 输入 | 期望 |
|---|---|---|
| 1 | 库里没有消息 | 拒绝 |
| 2 | 消息里 token 正确但任务 ID 是别人的 | 拒绝 |
| 3 | 同 token 但来自未允许的来源 | 拒绝 |
| 4 | 正确消息 | 通过，且记录的 platform_message_id 与插入值一致 |
| 5 | 同一任务再次授权 | 拒绝（状态已不是待授权） |
| 6 | 请求授权后改了方案文件 | 拒绝（指纹失效） |
| 7 | 把已消费的 platform_message_id 塞给新任务 | 拒绝（一次性账本） |
| 8 | 旧式“调用方传原话”的授权 | 状态机可过，入队必拒 |

## 队列与执行器矩阵

| 场景 | 做法 | 期望 |
|---|---|---|
| 入队 | 已可信授权的任务 `enqueue` | 生成一个队列文件 |
| 重复入队 | `enqueue` 两次 | 仍一个文件，提示已忽略 |
| 并发领取 | 两次 `claim` 不同 owner | 第二次拒绝 |
| 无模型命令 | 不配置 AGENT_CMD，连跑两轮 | attempts 1→2，转 BLOCKED，outbox 落盘 |
| 崩溃接管 | 手改队列文件 claim 过期时间为过去 | 下一轮可领取并跑完 |
| 外部改动 | 授权后目标仓库/对象发生变化 | 复核失败 → 阻塞，未产生副作用 |
| 重复执行保护 | 终态后再跑调度器 | 状态不变、副作用次数不增 |
| 端到端 | stub agent 走完实施→测试→复审 | 终态 DELIVERED、报告与 outbox 均存在 |

stub agent 读任务、改授权文件、跑测试、写复审结论即可，不调用 LLM；它验证的是调度与状态机接线，不是模型能力。

## 收尾核对

- `unset` 所有测试用环境变量，再用默认路径跑一次空队列/空任务列表，确认生产目录干净。
- 对真实来源库只做只读核对（`mode=ro` + 计数查询），证明查询在真实 schema 上可用；不要在真实库里插测试消息。
- 报告里明确区分：隔离实测 / 真实项目未跑 / 仅设计。
