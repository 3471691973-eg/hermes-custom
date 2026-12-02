---
name: repo-pull-verify
description: "Use when pulling a repo and verifying tests locally."
version: 0.1.0
author: Hermes Agent
license: MIT
platforms: [linux, macos]
metadata:
  hermes:
    tags: [git, verification, testing, dependencies]
    related_skills: [repo-audit, systematic-debugging]
---

# 拉取仓库并做本地验证

“拉一下代码 / 验证一下”这类请求的完整路径：定位仓库 → 看清差异 → 快进拉取 → 同步依赖 → 跑门禁与测试 → 区分环境漂移与真回归 → 按格式汇报（含自己引入的改动）。

## When to Use

- 用户说“拉一下后端/前端代码”“更新到最新”“验证一下”
- 部署前要在本机确认某个 commit 能跑
- 拉取后测试失败，需要判断是代码回归还是本机配置漂移

Don't use for：审查陌生仓库并打分（用 `repo-audit`）、定位单个 bug 的根因（用 `systematic-debugging`）。

## 1. 定位仓库，别靠印象猜

```bash
ls -d ~/work/*/                       # 候选
for d in ~/work/*/; do [ -d "$d/.git" ] && { echo "== $d"; git -C "$d" remote -v | head -2; git -C "$d" log -1 --format='%h %ad %s' --date=iso; }; done
```

多候选时按**最近 commit 时间 + 用户当前在做的项目**判断，并在回复第一句点明拉的是哪个仓库哪个分支 —— 拉错仓库比多问一句代价大。部署目录里的 clone（如 `work/<proj>/<repo>_b`）也是真仓库，别只看顶层目录。

## 2. 拉之前先看差异

```bash
git status -sb                  # 未跟踪文件要保留，绝不清理
git fetch origin
git rev-list --left-right --count origin/main...HEAD   # 左=落后，右=领先
```

有本地未提交改动或“领先”>0 时停手问用户；未跟踪文件（如 `config/settings/deploy_http.py` 这类不入库的部署补丁）保持原样，在回复里点一句就说清楚。

## 3. 只快进

`git pull --ff-only origin <branch>`。不要 merge、不要 rebase 替用户决定历史形状；ff 失败即代表分叉，停下来说明两边各有什么。拉完用 `git log --format='%h %ad %s' --date=short <old>..HEAD` 把提交清单读出来，汇报时归类（功能/修复/文档/依赖），别贴原始 log。

## 4. 依赖同步

先看依赖文件是否在差异里（`git diff --stat <old>..HEAD -- pyproject.toml uv.lock package.json`）；变了就必须装，否则新模块 import 直接失败。

```bash
UV_DEFAULT_INDEX=https://pypi.tuna.tsinghua.edu.cn/simple uv sync --all-groups
# npm 侧：npm ci --registry=https://registry.npmmirror.com
```

- `uv sync` **必须带 `--all-groups`**：裸 `uv sync` 只装默认 dev/test 组，会把 `gunicorn`、`whitenoise` 这类 prod 依赖从 `.venv` 卸掉。误卸了用 `uv sync --all-groups` 装回，并在收尾主动说明。
- 直连 PyPI 首次同步可能卡过 5 分钟（不是仓库坏），加 `UV_DEFAULT_INDEX` 指国内镜像后通常 1 分钟内完成。
- `requires-python` 与系统 python 不一致时由 uv 自己下解释器（如 3.10.11 vs 系统 3.12），不要用 `python3 -m venv` 另建环境。

## 5. 验证阶梯

按仓库自带的顺序跑，逐项给结果，别只报最后一行：

```bash
uv run python scripts/preflight.py                      # 仓库门禁（规则/文档/迁移/测试），有就跑
uv run pytest -q                                        # 全量测试
uv run python manage.py makemigrations --check --dry-run # 新模块是否漏迁移
uv run ruff check .                                     # 静态检查
```

长命令放后台：`background=true, notify=true`，再用 `process_manage(action='poll')` 读到 `exited` 才算完；`uv sync` 这类慢命令给足 300s 以上或干脆后台跑。

## 6. 测试失败的判断顺序：先配置，后代码

单机失败而仓库其他人绿，先怀疑本机环境，再怀疑代码：

```bash
uv run python -c "import os,django; os.environ.setdefault('DJANGO_SETTINGS_MODULE','config.settings.dev'); django.setup(); from django.conf import settings; print(settings.PASSWORD_REQUIRED_CHAR_TYPES)"
```

- `.env` 被 gitignore 时几乎总是**旧文件**，取值早于最近的策略改动；真相基准是 `config/settings/*.py` 的默认值与 `.env.example`。
- 判据：`VAR=<代码默认值> uv run pytest -q` 覆盖后全绿 → 环境漂移；仍失败 → 真回归。
- 漂移的处理：**不擅自改 `.env`**，也不把它写成已修；报「本地 .env 值 X / 代码默认 Y / 影响是什么 / 建议改不改」，等授权。

## 7. 汇报格式（固定）

1. 结论先行一句：过 / 不过 / 几个失败，附带关键数字。
2. 结果清单：每条命令 + 实测结果（`710 passed`、`No changes detected`、`All checks passed!`），能给路径就 `文件:行号`。
3. 环境漂移单独一节：值、来源、影响、待你决定。
4. **自己引入的改动**单独一节：装了什么、卸了什么、还原了没有 —— 用户要求自引入改动必须主动列出并还原。
5. 明确写没验证的部分：未启动服务、未连真实数据库、未跑真实上传/支付。

## Pitfalls

- 把「测试全绿」说成「功能可用」：测试常默认关外部依赖（`COS_ENABLED=False`、短信、支付 mock），只能证明代码路径通。
- pull 完不 sync 就测试：新增模块 `ImportError`，会被误读成回归。
- 用 `git status --porcelain | head` 判断脏不脏：截断会漏文件，看 `-sb` 全文。
- 项目状态写错地方：具体项目的 commit/部署状态进对应的 `projects/<slug>` 档案，本技能只留流程。
- 前台 300s 超时后直接判死：先 `poll` 那个后台会话（或看 `EXIT=`），别重复跑第二次。

## Verification

- 回复里每个结论都能对应一条刚跑过的命令输出。
- 依赖与 venv 的最终状态与拉取前一致，或者变动已被明确列出并说明。
