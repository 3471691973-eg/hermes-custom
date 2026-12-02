# campus_resource — 校园资源管理与 AI 知识问答

> 本文件只维护**当前已知状态**。决策看 `decisions.md`，历史看 `archive/`。

## 1. 项目简介与档案入口

- 方向：校园资源管理 + AI 知识问答（RAG）。【用户资料】
- 历史技术栈（不保证当前版本同时存在）：Django、DRF、RAG、Milvus / Milvus Lite、文本向量化、OCR、Celery、Redis、Vue、Gunicorn。【历史】
- 长期关注点：检索召回、意图路由、回答可信度、响应延迟、日期/时区、引用与来源、文档权限隔离、评测体系。【用户资料】
- 已确认决策 → `references/decisions.md`
- 历史归档 → `references/archive/2026-10.md`
- 记忆与汇报规则 → `skills/personal/private-assistant-ops`

## 2. 当前状态及最后核验日期

- 最后核验：2026-10-27——已拉取真实仓库并实现「文档审核」功能，测试通过。
- 代码位置：本地 `~/work/campus_resource`（克隆自 `git@github.com:xj-25010220617/campus_resource.git`，账号 3471691973-eg 以 SSH 部署密钥身份协作）。
- 权限边界：账号 3471691973-eg 只有协作 Write 权限、非仓库所有者，加不了 deploy key。
- 当前分支：`feat/doc-review`（基于 main @ 09d4282，含 2 个本地提交，**未推送**）。
- 当前进度：[已实施] 文档审核后端（P0-P6 全部完成，见 `references/archive/2026-10.md`）。
- 运行/部署形态：[待验证] 生产为 MySQL + Milvus Lite + Gunicorn，部署由 GitHub Actions `backend-deploy.yml` SSH 到服务器；本次未部署。
- 本地验证环境：仓库内 `.venv`（最小依赖，已 gitignore）；测试命令
  `SECRET_KEY=x ENVIRONMENT=test DEBUG=False python manage.py test apps.accounts apps.knowledge.tests apps.chat --settings=config.settings_test`。
  ⚠️ `manage.py test apps` 会因 `apps/knowledge/tests.py` 与 `tests/` 目录同名而 ImportError，必须按 app 指定。

## 3. 已确认决策

- **D-001** 采用 RAG + 向量检索（Milvus / Lite）——有效性：[待核实]。详见 `references/decisions.md`。

## 4. 未解决问题与风险

- [待核实·高] **文档可见性过滤**：平台数据查询的权限过滤曾被审计指出可能导致私人文档元数据不当暴露；需在当前版本复核查询层，不得假定已修。
- [待核实·中] **批量上传重复提交**：多文件上传部分成功后重试，可能重复提交。

## 5. 当前任务、阻塞与下一步

- 当前任务：无进行中任务。
- 阻塞：[已阻塞] 缺代码位置与可运行版本。
- 下一步：
  1. 拿到代码路径/仓库后，先读查询层与上传链路（不改动）。
  2. 复核权限过滤是否覆盖私人文档。
  3. 确认「多文件逐个确认上传 + 三态管理」是需求还是要开发。

## 6. 历史记录入口

- `references/archive/2026-10.md`：AR-2026-10-001（检索不足扩大重试）、AR-2026-10-002（路由失败 LLM 兜底）。**均为历史记录，未经本机核实。**

## 需要你补充

1. 代码位置（本机路径或仓库地址）与当前分支
2. 最近一次可运行版本的时间 / commit
3. 权限过滤问题是否已修复（修在哪一层）
4. 单文件上传三态是否已实现
5. 部署形态（本机 / 云服务器 / 域名）

## 变更日志

- 2026-10-26 建立档案（骨架，无内容）。
- 2026-10-26 从用户导入资料：填入历史技术栈、关注点、两条风险。
- 2026-10-26  P0/P1 改造：历史改造记录移入 `archive/`，决策移入 `decisions.md`，本文件只留当前状态。
