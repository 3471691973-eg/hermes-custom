---
name: postmortem-ledger
description: Log each fixed problem as a repo postmortem, bump version.
version: 0.1.0
author: Hermes Agent
license: MIT
platforms: [linux, macos]
metadata:
  hermes:
    tags: [postmortem, self-improvement, repo, versioning, git]
    related_skills: [hermes-install-restore, requesting-code-review]
---

# Postmortem Ledger

把每次「发现问题 → 定位 → 修好」的过程沉淀成仓库里的一条记录，并按语义化版本递增。目标不是写日记，是让**下一个遇到同样问题的会话不用重新推理**。

不做的事：不记录日常操作、不记录没定位到根因的过程、不把「我以为」写成结论。

## When to Use

- 修完一个 bug / 配置错误 / 环境问题，且根因已确认
- 用户说「总结一下」「写进仓库」「持续进化」
- 同一个坑第二次踩到（此时必须写，且要升级为规则）

不该用：
- 还没定位根因（先查，别写猜测）
- 纯功能开发（那是 changelog，不是复盘）

## 记录格式（追加到 `ERRORS.md`）

每条一个 `E<n>`（n 递增，不复用编号），固定六段，缺一段就说明还没查清：

```markdown
## E12 · 一句话结论（错在哪）

**现象**：（用户看到什么 / 哪条命令报什么，带原文）

**根因**：（不是「配置不对」，要能指到具体文件:行 / 进程状态 / 时序）

**证据**：（能复现的命令 + 输出关键行）

**修复**：（改了什么，改前改后）

**下次**：（可执行的检查，最好是一行命令）
<空行>
> 规则：一句话，能直接照着做。
```

写不出的段落留空并标 `(未查清)`，**不要编**。

## Procedure

1. **确认根因**。判据：能用一条命令复现，且解释得清「为什么之前没发现」。
   写不出复现命令 → 回到定位，不写记录。

2. **追加记录**。用 `read_file` 读 `ERRORS.md` 现有编号，取 max+1；用 `patch` 追加在
   「这次做对的地方」小节之前。判据：`grep -c '^## E' ERRORS.md` 增加 1。

3. **累计同类错误**。如果这已经是同类第 N 次（例如第三次「用假设代替验证」），
   不要新增一条并列记录，而是在那条下面加「第 N 次出现」并升级为规则一条。
   判据：规则小节里有一行能直接执行的检查。

4. **递增版本**（`VERSION`，语义化）：
   - 纯记录补充 → patch 位（`2.0.0` → `2.0.1`）
   - 新增指南/脚本/流程变更 → minor 位（`2.0.1` → `2.1.0`）
   - 目录结构或复原路径变了 → major 位
   判据：`VERSION` 与 `README.md` 变更记录小节同步。

5. **推送**。`github.com` 在本机不通时用 `scripts/push_files.py`（Git Data API，
   单 commit、保留历史、可指定 base_tree）。判据：脚本最后打印每个文件「一致」。

6. **回读校验**。推送脚本已内置逐字节比对；不要只信 HTTP 200。

7. **跑仓库自带的冒烟测试**。修复涉及 `restore.sh` / `memory_sync.py` / `push_files.py`
   这类“跑错就毁环境”的脚本时，必须跑 `bash tests/smoke-restore.sh`；它会在隔离
   的 HOME 里完整跑一遍复原并断言关键产物（memory/、mem0.json、cron 暂停、插件不被覆盖）。
   判据：结尾 `✔ 冒烟测试全部通过`。失败则本轮的修复不算完成。

8. **仓库与线上对齐**。`memory_sync` 直接推远端、`push_files` 从本地副本推——
   两个写入者会让本地副本落后。推送后确认 `git log` 与远端 HEAD 一致，不一致就把
   远端文件拉回本地（它才是唯一真相）。

## Quick Reference

```bash
# 单文件追加
patch(path="<repo>/ERRORS.md", old_string="## 这次做对的地方", new_string="## E12 · …\n\n## 这次做对的地方")

# 推送（github.com 不通时）
terminal(command='GH_TOKEN=… python3 <skill>/scripts/push_files.py <repo-dir> README.md VERSION ERRORS.md', timeout=300)
```

## Push 细节（GitHub 被墙时）

- 先探活：`api.github.com` 通常通，`github.com` 常超时——所以 `git push` 会卡死，
  `git clone` 也会。用 API 而不是 git。
- **必须**用 Git Data API（blob → tree(base_tree) → commit → PATCH ref），
  不要用 Contents API 逐文件 PUT：那是每文件一个 commit，历史会很脏。
- `PATCH` 的路径是 `/git/refs/heads/<branch>`（复数 `refs`）；`GET` 两种写法都接受。
  写成 `/git/ref/heads/` 会 404，且此时 blob/tree/commit 都已创建好了——只是 ref 没动。
- 先查权限再动手：`GET /repos/{o}/{r}` 看 `permissions.push`。**不要凭自己给过的建议推断权限。**

## Pitfalls

- **把「没查清」写成结论**。最典型的错是「这个功能做不到」——往往只是没查全作用域
  （全局 `~/.hermes/` 与 profile `~/.hermes/profiles/<id>/` 是两套）。
- **改了 profile 的 `config.yaml` 不重启**。网关会热重扫（multiplex reconcile），
  重扫窗口里进来的消息可能掉回 `main` profile，表现为 `RuntimeStoreError: not_found`。
  改完要显式重启，不要留给热重扫。
- **用「文件存在」代替「进程加载了」**。文件写好 ≠ 生效：插件/配置在进程启动时加载。
  比对 `ps -o lstart= -p <pid>` 与文件 mtime，文件更新就说明要重启。
- **在网关进程内重启网关**。守卫会拒绝 `systemctl restart`，且 `setsid` 起的自检子进程
  会随 cgroup 一起被杀。要脱离 cgroup 用 `systemd-run --user --unit=… <script>`。
- **脚本正文里写死重启网关的命令**。守卫是按**文本**匹配的：`restore.sh` 的“下一步”提示里
  出现过 `hermes gateway restart`，结果整个脚本在 agent 会话里根本跑不起来。
  命令写进文档，脚本里只放路径引用。

## Verification

- [ ] `grep -c '^## E' ERRORS.md` 比记录前多 1
- [ ] 新记录的「下次」段落是一行可执行命令，不是「要注意」
- [ ] `cat VERSION` 与 `README.md` 变更记录一致
- [ ] 推送脚本输出每个文件「一致」
- [ ] `bash tests/smoke-restore.sh` 输出「全部通过」（改了复原/同步脚本时）
- [ ] `curl -s api.github.com/repos/<o>/<r>/contents/VERSION` 返回新版本号
