---
name: devflow
description: "Use when running a DevFlow dev task with approval gates."
version: 0.1.0
author: Hermes Agent
license: MIT
platforms: [linux]
metadata:
  hermes:
    tags: [workflow, engineering, approval, git, testing]
    related_skills: [private-assistant-ops]
---

# DevFlow：单任务开发工作流

把一个需求从「收到」推进到「交付」，每步都有**程序校验**：状态机、授权 token、Git 基线、变更范围、真实测试退出码。
程序：`~/.hermes/devflow/devflow.py`（stdlib，无后台服务）；数据：`~/.hermes/devflow/tasks/<ID>/`。

## When to Use

- 用户通过微信/会话提出**具体代码需求**（改功能、修 bug、加接口）
- 需要先审计、再等确认、再自动改+测+复审

Don't use for: 纯问答、查文档、纯运维操作、一次性脚本实验。

## 核心约束（不可绕过）

1. **没有授权 token 不得改业务代码**：`approve` 需要用户原话 + token，且必须处于 `WAITING_APPROVAL`。
2. **状态只能由程序推进**：`stage` 校验合法转移；`IMPLEMENTING` 只能通过 `approve` 进入。
3. **测试必须真跑**：`test` 记录真实退出码与日志哈希，模型不得口头声称通过。
4. **范围可验证**：改动必须落在 `plan --files` 的清单内，否则 `check-scope`/`review`/`deliver` 全部拒绝。
5. **不 commit / 不 push / 不部署 / 不重启服务 / 不 mig 数据库**。
6. **不动用户未提交改动**：基线里的脏文件按内容哈希记录，被再改会立刻暴露。

## 阶段与命令

| 阶段 | 命令 | 通过条件 |
|---|---|---|
| RECEIVED | `new --requirement "..." --project X --repo /path` | 任务 ID + Git 基线落盘 |
| ANALYZING | `stage --id ID --to ANALYZING` | 需求可拆解 |
| AUDITING | `audit --id ID --file audit.md`（自动转 AUDITING） | 报告含路径:行号证据 |
| PLAN_READY | `plan --id ID --file plan.md --files a.py,b.py` | 有明确文件清单与测试计划 |
| WAITING_APPROVAL | `request-approval --id ID` | 输出 token，发给用户 |
| IMPLEMENTING | `approve-trusted --id ID --token T`（校验入站消息）→ `impl-start --id ID` | 用户原话含 token、方案未变、基线与仓库锁一致 |
| TESTING | `test --id ID --cmd "..." [--timeout N]` | exit=0 |
| FIXING | `fix-begin --id ID`（最多 2 轮） | 第 3 次直接 BLOCKED |
| REVIEWING | `review --id ID --verdict pass --note "..."` | 生成 diff 文件 + 范围检查通过 |
| DELIVERED | `deliver --id ID` | 报告含测试证据与 diff 哈希 |

辅助：`show` / `list --active` / `resume --id` / `check-scope --id` / `block --id --reason` / `cancel --id` / `rebaseline --id --reason`。

## 微信交互（用户视角）

1. 用户说需求 → 你建任务、审计、出方案。
2. 一条消息发方案，末尾给：`确认 <任务ID> <TOKEN>`。
3. 用户回复这句话 → 你用**原话**调 `approve`。
4. 之后自动实施 → 测试 → （失败最多修 2 轮）→ 复审 → 交付，一次推进到底。
5. 中途断线：新消息里 `resume --id` 读状态，按提示继续；不重复已有效的审计。

## 执行模式的信任边界（B 阶段，已实施）

| 组件 | 身份 | 能做什么 | 不能做什么 |
|---|---|---|---|
| Gateway / 交互 shell | `ubuntu`（NOPASSWD sudo） | 全部管理员操作 | — |
| DevFlow 状态机 `devflow.py` | 文件 `dfauth:ubuntu 0640`，目录 `2770` | 被 ubuntu 读取执行；写 tasks/queue 走组权限 | dfexec 完全不可访问 |
| runner | `ubuntu`（需 `sg dev` 以进仓库） | 跑测试、记状态、交付 | 不改模型代码 |
| 模型执行进程 | `dfexec`（无 sudo、无登录密码、组 dev+hermes-exec） | 只读写 `/srv/devflow-repos/<repo>`；读自己的 `~/.hermes`；`--toolsets file`（无 terminal/code_execution） | 读 `state.db`/`config.yaml`/记忆；写 devflow 代码、队列、台账；改 systemd；提权 |

- 启动包装：`/usr/local/bin/devflow-exec`（root 0755，只接受 `run --repo <仓库> --prompt-file <f> [--usage-file <f>]`，仓库必须在 `/srv/devflow-repos` 且组为 dev），内部 `sudo -u dfexec env -i HOME=/home/dfexec HERMES_HOME=/home/dfexec/.hermes ... -z "$(cat prompt)" --toolsets file`。
- 模型只做两件事：按方案改授权文件（输出 `EDITS:`）；读 git diff 给 `PASS/ISSUES`。测试由 runner 执行 `test --cmd`，因此 `plan` 必须带 `--test-cmd`。
- 运行 runner：`sg dev -c 'DEVFLOW_HOME=... python3 ~/.hermes/devflow/devflow_runner.py --once'`（ubuntu 无 dev 组则进不去仓库）。
- git 调用统一加 `-c core.hooksPath=/dev/null -c core.fsmonitor=false`，避免仓库内 `.git/hooks` 或 fsmonitor 被 runner 触发。

## 强制程度（必须如实告知用户）

- **程序级强制**：状态转移、token 校验、方案指纹、范围检查、测试退出码、并发仓库锁、修复上限。
- **非程序级**：谁在什么时机调用这些命令、是否真把方案发给用户 —— 仍靠模型遵守本技能。
- `approve-trusted` 只认 `state.db` 里 `role='user'` 且有 `platform_message_id` 的 weixin 入站消息（token + 任务 ID + 创建时间之后 + 未被消费）；模型自己写的 `--user-message` 不能入队。
- 边界：执行模型与授权记录同一 Linux 用户（`ubuntu`，且免密 sudo），**可以直接写 `state.db`、`task.json`、队列、甚至 `devflow.py`**。当前所有校验都只是"提高门槛 + 可审计"，不是权限隔离；哈希链同样可被同权限改写。
- 真正的边界只能是：网关侧签名授权、独立 uid 运行执行器、或把执行器放进只读根文件系统。启用无人值守前必须单独评估，不要用"测试通过"代替这一评估。
- 后台执行默认**未启用**：没有 timer/cron 在跑时，任务仍要靠消息驱动一轮。启用需用户同意（见上）。

## 常见坑

- 用 `stage --to IMPLEMENTING` 跳授权 → 被拒，必须走 `approve-trusted`；`approve --user-message` 现在直接 exit 3。
- 崩过一次后 `agent-begin` 报"拒绝重放" → 先人工看工作区，必要时 `rebaseline`，确认后 `agent-end --discard`。
- 方案改了就重新 `request-approval`，旧 token 作废；不要复用旧授权。
- 测试命令要写真实项目命令（`pytest tests/x.py -q`、`python -m pytest`、`npm test -- x`），不要用 `echo ok` 冒充。
- 越界改文件（包括改了基线里的用户脏文件）会被 `check-scope` 拦截 —— 要么改回，要么重新授权。
- 交付前忘记 `review --verdict pass` → `deliver` 会拒。
