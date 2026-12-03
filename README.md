# hermes-custom

Hermes Agent 的**个人定制快照**，用于重装系统后复原。不是应用代码。

| | |
|---|---|
| 仓库版本 | **2.0.0**（见 `VERSION`） |
| 导出源版本 | Hermes **0.21.5** |
| 已验证复原到 | Hermes **0.23.0**（2026-12-02） |
| 导出时间 | 2026-11-26 |

> **装的是 0.21.5** → 按本文档「复原步骤」走。
> **装的是 0.23.x** → 先读 **`RESTORE-0.23.md`**。跨版本有 5 处硬差异
> （作用域 / mem0 位置 / 网络 / 补丁目标 / 依赖时序），照老步骤做会白做。
> **想知道上次复原踩了什么坑** → **`ERRORS.md`**。

---

## 目录

| 路径 | 内容 |
|---|---|
| `config/config.yaml` | 主配置（模型、网关、记忆、persona 等） |
| `config/hermes-gateway.service` | 用户级 systemd 单元 |
| `config/bashrc-hermes-wrapper.sh` | `hermes update` 后自动重打补丁的 shell 包装 |
| `config/secrets.example.env` | 需要的环境变量清单（只有键名，无值） |
| `config/mem0.example.json` | mem0 OSS 配置模板（api_key 留空，复原时自动生成 `mem0.json`） |
| `patches/` | 本机补丁：`0001` clarify 清理、`0002-mem0-suite`、`apply_patches.sh`（幂等） |
| `patches/archive/` | 已被 0002 合并的旧补丁（0002–0005），0.21.5 专用 |
| `skills/` | 48 个技能：自建 `projects/` `personal/` `devops/` `dev-god` `gpt-memory` 等 + 官方捆绑 |
| `plugins/` | `bio` `funes` `memtrack` `lightclawbot` `weixinpay` |
| `memories/` | `MEMORY.md` `USER.md` `changes.jsonl` `tools/`（记忆运维脚本） |
| `memory/` | 记忆工具链：`biolib.py` `bioctl.py` `sensitive.py` `queue_ops.py` `build_summary.py` `dream_input.py` `memory_sync.py` + `SUMMARY.md` `mode.json`（由 dreaming 自动同步） |
| `cron/jobs.json` | 定时任务（dreaming 夜间整理） |
| `restore.sh` | 复原脚本（自动识别 profile 作用域与 Hermes 版本） |
| `tests/smoke-restore.sh` | 冒烟测试：隔离 HOME 里跑一遍复原，断言 15 项关键产物 |
| `RESTORE-0.23.md` | 跨版本复原指南 |
| `ERRORS.md` | 复原过程复盘：11 条错误的根因与下次做法 |

**不含**：`.env`（真实密钥）、会话数据库/日志、`memories/backup`（滚动快照）、
`skills/.hub`（技能市场缓存）、mem0 向量库、本地 embedding 服务、`funes` 二进制。

---

## 复原步骤（0.21.5）

```bash
# 0. 先确认作用域和版本
hermes --version              # 期望 0.21.5
hermes profile list           # 有没有 profile 目录要用

# 1. 备份
TS=$(date +%Y%m%d%H%M%S)
cd ~/.hermes && tar czf ~/hermes-backup-$TS.tar.gz config.yaml .env skills plugins cron memories

# 2. 克隆并复原（restore.sh 自动判断落到全局还是 profile）
git clone https://github.com/<you>/hermes-custom.git ~/.hermes-custom
bash ~/.hermes-custom/restore.sh

# 3. 填 ~/.hermes/.env（键名见 config/secrets.example.env，值全部重签 —— 旧机凭证已泄露）

# 4. 打补丁并重启
~/.hermes/patches/apply_patches.sh
hermes gateway restart
```

`restore.sh` 只做文件落位：不覆盖已存在的 `config.yaml`（备份成 `.bak`），不触碰 `.env`，
不覆盖现役 `lightclawbot` / `weixinpay`，dreaming 任务落为暂停态。

---

## 安全提示

- 本仓库内容来自一台**已被 root 控制**的机器（攻击者拥有 root，理论上可篡改任何文件）。
  复原前：`git diff` 看补丁、`grep -r` 抽查 `skills/` `plugins/` 里的可执行代码、
  **不要 `curl | bash`** 任何脚本。
- 仓库中不应出现真实密钥。已扫描：无 `sk-*` 真值、无私钥、无 token
  （只有 `native-mcp.md` 里的占位符 `sk-xxx...xxxx`）。新增密钥请进 `.env` 并确保被 `.gitignore` 覆盖。
- 旧机器的所有凭证都已视为泄露，必须全部轮换。

### 仓库内的敏感内容（**本仓库必须保持私有**）

| 位置 | 内容 | 为什么留着 |
|---|---|---|
| `memories/USER.md` | 服务器 IP `124.221.94.207`、内网端口、学校/专业/班级、健康与旅行偏好 | 这是 bio 原文，脱敏后复原会得到一份错的画像 |
| `memories/MEMORY.md` | 对外可连端口清单（含宝塔 37489、Django 8003 直连公网）、部署路径 | 环境笔记，复原后要靠它避免重复踩坑 |
| `memory/SUMMARY.md` | 上述两者的只读视图（由 dreaming 生成） | 视图，内容同源 |

**规则**：要开源/分享，先跑下面这条把上面三处替换成占位符，再改仓库可见性：

```bash
sed -i -E 's/\b([0-9]{1,3}\.){3}[0-9]{1,3}\b/<IP>/g' memories/USER.md memories/MEMORY.md memory/SUMMARY.md
```

注意：这个替换**只该在公开前做**。公开版和私有版的记忆文件不能混用，
否则下次复原会把 `<IP>` 写进 bio。

### 构建产物不入库

`plugins/*/dist/*.mjs`（如 weixinpay 的 1.34MB 打包文件）已被 `.gitignore` 排除——
它们由 `plugins/weixinpay/package.json` 的构建脚本生成。`lightclawbot` / `weixinpay`
两个平台插件在仓库里是**参考副本**，`restore.sh` 刻意跳过它们（版本对不上会掉线），
目标机缺这两个插件时应从上游安装，而不是从这里复制。


---

## 变更记录

### 2.3.2 — 2026-12-03

- `ERRORS.md` 新增 **E12**：多路复用下 profile 不能自己持有平台——`platforms.<x>.enabled: true`
  会被 reconciler 改回 false，cron 投递只能 `local`。实测 `deliver=local` 后
  `last_status = ok`、无投递错误
- 本机 dreaming 已改为 `deliver: local`，报告落在 `cron/output/<job_id>/`

### 2.3.1 — 2026-12-03

审计 P2 三条收口：

- **构建产物不再入库**：`plugins/*/dist/*.mjs` 进 `.gitignore`，删除 weixinpay 的 1.34MB 打包文件
  （仓库 8.8M → 7.7M，plugins 2.1M → 896K）；它由 `package.json` 构建生成
- **5 个技能 description 收敛到 ≤60 字符**（dev-god / office 三件套 / llm-council），
  原长描述以注释形式移入正文，46 个技能现在 0 个违规
- README 增加「仓库内的敏感内容」清单：明确 `USER.md` / `MEMORY.md` / `SUMMARY.md`
  含 IP、端口、学校与健康偏好，并给出一条只在公开前执行的脱敏命令

### 2.3.0 — 2026-12-03

审计发现四处「按现版本复原会把坑重踩一遍」，逐条修掉：

- `restore.sh` 补上 **`memory/` 工具链**（此前仓库有、脚本不搬，复原后 dreaming 必失败）
- `restore.sh` 补上 **mem0 配置**：新增 `config/mem0.example.json`，复原时生成 `mem0.json`；
  已存在则只备份不覆盖
- `restore.sh` 所有 `cp` 加返回值检查：失败打 `✘` 并计数，结尾以非零退出（此前失败也打 `✔`）
- `restore.sh` 正文移除重启网关的字面命令（terminal 守卫按文本匹配，导致 agent 无法执行本脚本）
- `restore.sh` 复原 cron 时把 `deliver` 改为 `local`：平台未启用时直接投递原 chat 会 `delivery_failed`
- `patches/apply_patches.sh` 换成本机已修好的版本（旧版 compile 0.21.5 的 mem0 路径，0.23 恒失败）
- 新增 `tests/smoke-restore.sh`：隔离 HOME 完整跑一遍复原 + 15 项断言，全部通过
- `postmortem-ledger` 技能补两条：修完必须跑冒烟测试；脚本里不要写死重启命令

### 2.2.0 — 2026-12-03

- **记忆层纳入仓库**：新增 `memory/memory_sync.py`，把 `memories/MEMORY.md`、`memories/USER.md`、
  `memory/SUMMARY.md`、`memory/mode.json` 和 7 个记忆脚本同步进本仓库
- `dream_input.py --commit` 收尾时自动调用同步，因此**记忆随 dreaming 一起更新**；
  同步按 git blob sha 逐个比对，**无变化不发 commit**
- 凭据放 `~/.hermes/.memory-sync.env`（0600，fine-grained token，仅本仓库 Contents 读写）
- 为什么重要：上一台机器重装后 `memory/` 那套脚本不在仓库里，只能凭技能文档重写一遍

### 2.1.0 — 2026-12-03

- 新增技能 `skills/devops/postmortem-ledger`：每修好一个问题就往本仓库写一条复盘并递增版本
  （含 `scripts/push_files.py`，`github.com` 不通时用 Git Data API 推）
- `ERRORS.md` 新增 E10（改 profile 配置未重启导致 `RuntimeStoreError: not_found`）、
  E11（两个 profile 抢同一套微信凭证）
- `VERSION` 升到 2.1.0

### 2.0.0 — 2026-12-02

跨版本复原到 0.23.0 后的修订：

- 新增 `RESTORE-0.23.md`：0.21.5 → 0.23.0 的 5 处硬差异与逐项验收清单
- 新增 `ERRORS.md`：8 个错误的根因分析（作用域误判、mem0 误判、token 落盘、
  延迟重启自检失效等）
- 新增 `VERSION`
- `restore.sh` 重写：自动识别 Hermes 版本与 profile 作用域；技能改为合并；
  不再覆盖现役平台插件；dreaming 落为暂停
- `0002-mem0-suite` 标注为 0.21.5 专用并移入 `archive/`，附 0.23.0 移植方案

### 1.0.0 — 2026-11-26

初版导出。
