---
name: background-executor-hardening
description: "Use when hardening unattended agent executors."
version: 0.1.0
author: Hermes Agent
license: MIT
platforms: [linux, darwin]
metadata:
  hermes:
    tags: [automation, security, scheduler, authorization, testing]
    related_skills: [devflow, private-assistant-ops]
---

# 后台执行器加固（授权 → 调度 → 自动改代码）

适用于任何“用户授权一次，调度器自动调模型改代码/改文件”的机制：定时器 + runner + agent 命令 + 状态机。目标不是把它写出来，而是**在启用前证明它不会乱改、不会重复改、不能被自己的模型绕过**。

## When to Use

- 要实现或审查一个会自行修改代码/仓库的后台执行器
- 已有队列 + runner，准备安装 timer / cron / 常驻服务
- 用户问“能不能无人值守”

Don't use for：只读监控、纯定时提醒、不执行写入的 cron。

## 流程

### 1. 先列权限边界表，再动手

实施前给用户一张「操作 → 是否授权」表：能改哪些文件、能不能装 timer、能不能重启服务、能不能 commit/push。获得一次批准后**按顺序做完并在每项自测**，不要每修一处回来问一次；只有需要扩大范围时才停下说明。

### 2. 沿真实调用链完整走一遍，不要只看配置

`timer → service → runner → agent 命令 → 状态更新`，每环都要有实测输出。

- systemd user 单元的 `PATH` 很窄，通常不含 `~/.local/bin`：二进制写**绝对路径**，并按已有 gateway 单元的样子补 `Environment="PATH=..."`、`Environment="HERMES_HOME=..."`、`EnvironmentFile=-%h/.hermes/.env`。
- 新单元先 `systemd-analyze --user verify <file>`；安装/启用属高影响操作，单独征求同意。
- `KillMode=control-group` + `TimeoutStopSec`，避免 stop 后子进程还在写。

### 3. 三条必证的安全性质

| 性质 | 证法 |
|---|---|
| 用户文本不能变成 shell 命令 | 需求里写 `$(touch X)`、反引号、`;`，跑一轮后 X **不存在**，且被调命令收到的是含这些字符的原文 |
| 超时不会留下继续写文件的进程 | `sh -c 'sleep 3; touch X'` 配 1s 超时，4s 后 X 仍不存在 |
| 崩溃重跑不会叠加同一处修改 | stub 改一半被超时杀掉 → 租约接管 → 再跑，文件里的标记仍只有 1 份，任务进 BLOCKED 而不是交付 |
| 执行者改不了授权记录与校验代码 | 以执行者身份 touch/改 state.db、队列、台账、runner/wrapper → 全部 Permission denied；同时受信侧复授权仍成功 |

### 4. 六条硬规则

1. **永不把用户/模型文本拼进 shell 字符串**。命令模板 → `shlex.split` → argv 列表；`{prompt}` 作为单个参数，或写 0600 临时文件用 `{prompt_file}` 传入。`shell=False` 只是结果，接口本身必须是参数列表——否则换个人又会拼回去。
2. **超时杀进程组**。`subprocess.run(timeout=)` 只杀直接子进程，孙进程会继续写文件；用 `Popen(start_new_session=True)` + `os.killpg(pgid, SIGKILL)` 再 `communicate()`。
3. **授权在每一个入口都校验**。入队校验不够：实施入口、交付入口、后台领取前都要复核同一份可信事件，否则模型绕过队列直接走老路径。
4. **可信证据来自平台落库的入站消息**：`role='user'` + 平台消息 ID + 任务 ID + token + 晚于请求时间 + 一次性消费台账。模型自己传的字符串、文件里的标志位都不算授权。
5. **步骤级幂等标记**：每步开始记录「脏文件 + 内容哈希」，成功才清除；失败/崩溃保留，下一次发现工作区已变就拒绝重放并阻塞。没有标记就会静默重复插入代码，而且测试、复审都照样通过。
6. **终态短路**：BLOCKED / CANCELLED / DELIVERED 在调度器里直接结算通知，不再调模型；否则每个 tick 都在死任务上烧 token。

### 5. 幂等靠标记，不靠锁

锁和租约只防并发，不防“上一步改了一半”。租约过期接管、重复入队、消息重复投递都要用工作区签名判断“这一步到底做完没有”。判断不了就拒绝（fail-safe），不要自动重做。

### 6. 隔离测试的坑

- 一个 tick 会遍历**所有**待办任务：stub 里不要硬编码某个仓库路径，否则别的任务把修改写到同一文件，计数断言全乱。跨场景用独立状态目录，或在场景之间把队列清空、任务转终态。
- 断言“拒绝”时必须同时断言**副作用未发生**（文件没改、agent 没被调用），只看退出码会漏掉“先改了再报错”。
- 探针用“写标记文件”比解析 stdout 可靠；孤儿进程探针要等过 sleep 时长再检查。

### 7. 真正隔离：独立 uid 执行器（配方见 `references/uid-isolation.md`）

不改网关、不装容器、不重启服务也能断掉“模型改自己的授权记录”。四个身份：管理员（保留 sudo，只跑状态机与测试）、受信状态用户（nologin，持有队列/台账/校验代码）、执行者（无 sudo、无密码，只跑模型）、开发组（仓库读写）。

- 信任域用 `owner=受信用户, group=管理员主组 2770`，**不要把管理员加进新组**——组变更对已登录会话不生效，共享写侧直接用管理员主组。
- 执行者只拿 `--toolsets file`（read/write/patch/search）：没有 terminal、没有 code_execution，模型连起 shell 的入口都没有；测试由受信 runner 跑。
- 启动包装 root:root 0755，固定子命令 + 白名单参数 + 仓库前缀校验 + `sudo -u exec env -i HOME=… HERMES_HOME=…`；提示词经文件读入作为单个 argv。
- 受信侧 git 调用一律加 `-c core.hooksPath=/dev/null -c core.fsmonitor=false`，防执行者在仓库内埋 hook 被反向触发。

## 汇报口径（用户明确要求）

- 逐项给「问题 → 修复方式 → 证据」，证据是真实退出码/文件状态，不是自我判断。
- 严格区分：**已实现并实测 / 已实现未实测 / 只有规则 / 未实现**；未调用真实模型就写“未验证”，不要从配置推断为通过。
- **测试全绿 ≠ 可无人值守**。同 uid 执行意味着能写数据库、任务文件和执行器本身；哈希链、台账只是提高门槛。真正的隔离只有三条：网关侧签名授权、独立 uid 运行执行器、只读根文件系统。
- 做完独立 uid 隔离后，报告要写清**断开了什么、没断开什么**：执行者读不到 state.db/配置/记忆、写不了队列与校验代码；但交互会话本身若仍是管理员身份，提示注入在那条链路上不受此边界约束，复审仍是同一模型的判断。
- 启用某个高影响动作（装 timer、重启服务、接入真实模型）前，明确说“这一步需要你同意”，并给出可回退的命令。

## 常见坑

- 只在前台停用旧授权接口，后台/状态机还能用旧路径推进 → 等于没修。
- 把“测试通过”当作“安全边界已建立”，用户会直接指出这是两件事。
- 队列任务只要不是终态，每个 tick 都会调一次模型；成本随修复轮次线性上涨，要在报告里如实给 token 数与调用次数（`cost_status: unknown` 时不要编费用）。但**不要因此新增 Token 预算闸门**：用户已明确 Token 可报销，禁止加单步/单任务/日预算或为省钱压 `max_turns`；只保留超时、重试上限、异常退出保护这类稳定性措施。
- 报表/通知里写入需求原文与仓库绝对路径前，确认没有凭据；命令模板里塞 API key 会进 `ps`。

深度检查表见 `references/preflight-audit.md`。
