---
name: repo-audit
description: "Use when scoring an unfamiliar repo with real evidence."
version: 0.1.0
author: Hermes Agent
license: MIT
platforms: [linux, macos]
metadata:
  hermes:
    tags: [audit, evaluation, code-review, evidence, maintainability]
    related_skills: [git-remote-access, requesting-code-review, private-assistant-ops]
---

# 陌生仓库只读评估

用户丢一个仓库地址说「添加一下这个仓库，评价一下这个项目」时的做法：克隆 → 跑可执行证据 → 读代码 → 按固定结构交付。全程只读——评估不含修改，没授权就不改代码、不装依赖、不建项目档案。

## When to Use

- 「评价/评估这个项目」「这仓库怎么样」「要不要参考它」「接手前先看看」
- 判断一个外部项目能否复用、能否上线、值不值得合作

Don't use for: 自己改动过的代码在提交前自检（用 requesting-code-review）；接手后开始改代码（用 dev-god 的实现流程）。

评估常被顺着追问「产品能不能成 / 能不能上线 / 怎么变现」——那属于 product-feasibility-review 的镜头，用户切走后不要在回答里继续夹带代码发现。

## 步骤

### 1. 落地仓库并留证

按 git-remote-access 走密钥拉取（私有库 HTTPS 会报 `could not read Username`；api.github.com 404 不代表不存在）。拉完立刻记录：

```
git log --format="%h %ad %s" --date=iso
git rev-list --count HEAD
find . -path ./.git -prune -o -type f -print | wc -l
```

提交很少而每次改动巨大 = 历史被压缩，最后一条消息可能是 `1`。这算工程化发现，不当代码缺陷。

### 2. 先拿可执行证据，不采信文档宣称的数字

README 里的「已完成 / N 项测试通过」是待核实材料。至少跑三件套：项目自己的测试全套、生成物与模型的一致性检查、部署视角检查。Django/DRF 的具体命令与逐项核对表见 [Django 评估证据](references/django-audit.md)；其他栈用 pytest/npm test + 锁文件一致性 + 生产配置检查对应替代。

每个进结论的数字都必须能被复算：测试数与耗时、安全警告数、后端/测试/前端行数、迁移数、提交数。

### 3. 无安装授权时（用户硬边界：不装依赖、不改目标 venv）

- 借机器上已有项目的 venv 只读跑测试：先 `<venv>/bin/python -c "import django, rest_framework"` 探兼容，再跑 manage.py。
- 缺单个模块（如 python-dotenv）不要装：在 scratch 目录写 shim（`load_dotenv() -> False`），用 `PYTHONPATH=<scratch>` 注入，配置改由命令行环境变量提供。
- 换轻量数据库跑测试（`DB_ENGINE=sqlite ENVIRONMENT=test`）；测试会生成 `db.sqlite3` 之类文件，跑完删掉。
- 汇报写清「借了哪个 venv、补了什么 shim、用的什么数据库」，不把 SQLite 上的结果说成目标环境验证。

### 4. 读代码，专找三类高价值问题

1. **文档 / 注释与代码矛盾**：注释写「旧入口弃用」而客户端仍在调用；README 写「实施中」而代码已完成。这类发现比风格问题有说服力。
2. **双路径并存**：新旧计费、新旧模型两套入口同时活着。指出它必然分叉，不停在「建议统一」。
3. **机制空转**：`compute_x()` 恒返回 0、TODO 常量、扣款类型只存在于枚举里、超时清理命令没有调度配置。机制在，但不生效。

### 5. 断言降级（否则会给假好评）

- 测试全过 ≠ 可上线：限流、`DEBUG`/`SECRET_KEY`/`ALLOWED_HOSTS` 默认值、定时任务是否真被调度、支付是真实通道还是 MOCK，逐项单独核对。
- SQLite 下 `select_for_update` 是 no-op，测试里的「并发」多为顺序调用模拟；全套通过只证明状态机与金额，不能推出并发安全。
- 静态扫到的可疑点，缺调用上下文时标 [推测]，不判成漏洞。

### 6. 交付结构（这个用户要的形状）

- 结论先行：一句话结论 + 分项评分（代码质量 / 测试 / 工程化 / 可上线度），并给双视角「作为作品集什么水平」vs「作为生产系统还差什么」。
- 独立的「实测证据」块，只放可复算数字。
- 亮点写可核对的技术机制（DB 约束、幂等键、行锁 + CAS、私有文件受控读取），带 `file:line`。
- 问题分 P0 上线阻塞 / P1 架构债 / P2 工程化 / 产品合规，每条给位置与后果。
- 收尾给 2~3 个可选下一步（按收益/成本排序）+ 一句「要不要建项目档案」，不自动动手。

## Pitfalls

- 把 README 的「N 项测试通过」当结论——必须本机跑一遍再引用数字。
- 拿 api.github.com 的 404 判「仓库不存在」——私有库匿名一律 404，只有带密钥的 `ls-remote` 能判定。
- 为审计去装依赖或改目标 venv——越权，且审计应当零侵入。
- 把 SQLite 上的全绿说成并发安全。
- 只列「不规范」不列后果——每条发现要给触发条件和影响，否则只是风格意见。
- 未经询问就建 `skills/projects/<repo>` 档案或改仓库——评估结论先落在回答里，建档要单独授权。
- 漏掉产品合规层（校方许可、资金池、责任划分）：不是代码问题，但对「能不能真上线」比代码缺陷更致命。

## Verification

- 测试命令的真实输出已拿到（Ran N tests / OK，或失败列表），不是引用文档。
- 迁移/生成物一致性检查有明确结果（如 `No changes detected`）。
- 每个评分都能追溯到证据条目；无证据的推断已标 [推测]。
- 工作区干净（无 `db.sqlite3`、无改动），`git status` 与远端一致。
