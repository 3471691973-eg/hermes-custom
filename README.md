# hermes-custom

导出时间：2026-11-26（宿主机已确认被入侵、含 ld.so.preload rootkit）
导出对象：Hermes 0.21.5 上本人对助手做的定制，用于重装系统后快速复原。

## 目录

| 路径 | 内容 |
|---|---|
| `config/config.yaml` | 主配置（模型、网关、记忆、persona 等） |
| `config/hermes-gateway.service` | 用户级 systemd 单元 |
| `config/bashrc-hermes-wrapper.sh` | `hermes update` 后自动重打补丁的 shell 包装 |
| `config/secrets.example.env` | 需要的环境变量名清单（只有键名，无值） |
| `patches/` | 本机补丁：0001 clarify 清理、0002-mem0-suite，及 `apply_patches.sh`（幂等） |
| `skills/` | 自建与改写过的技能（projects/、personal/、devops/、dev-god 等） |
| `plugins/` | bio、funes、memtrack、lightclawbot、weixinpay（已剔除 prebuilds / __pycache__） |
| `memories/MEMORY.md`、`USER.md` | 长期记忆与用户画像 |
| `memories/changes.jsonl`、`memories/tools/` | 记忆变更流水与工具记忆 |
| `cron/jobs.json` | 定时任务定义 |
| `restore.sh` | 复原脚本 |

**不含**：`.env`（真实密钥）、会话数据库/日志、`memories/backup`（26M 滚动快照）、`skills/.hub`（50M 技能市场缓存，重装后会自动重建）、funes 的 14M 会话索引（由 funes 自己重建）。

## 复原步骤（新机器）

```bash
# 1. 装好同一版本并确认能启动
hermes --version            # 期望 0.21.5
hermes gateway status

# 2. 克隆本仓库到 ~/.hermes-custom，然后执行复原
git clone https://github.com/<you>/hermes-custom.git ~/.hermes-custom
bash ~/.hermes-custom/restore.sh

# 3. 用 secrets.example.env 的键名填好 ~/.hermes/.env（值从旧机器控制台/各平台重取）
#    注意：DEEPSEEK_API_KEY、WEIXIN_TOKEN、LIGHTCLAW_API_KEY_* 等全部按新值重签

# 4. 打补丁并重启网关
~/.hermes/patches/apply_patches.sh
hermes gateway restart
```

`restore.sh` 只做文件落位，不覆盖已存在的 `config.yaml`（会备份成 `.bak`），不触碰 `.env`。

funes 的二进制（`~/.local/bin/funes`）不在包内，需另行安装，`~/.funes` 索引会由 funes 自行重建。

## 安全提示

- 本仓库的内容来自一台**已被 root 控制**的机器。攻击者拥有 root，理论上可以篡改任何文件。
  复原前请：`git diff` 审视补丁内容、`grep -r` 抽查 skills/plugins 里新增的可执行代码、不要 `curl | bash` 任何脚本。
- 仓库里不应出现真实密钥。已扫描：无 `sk-*` 真值、无私钥、无 token。若后续新增密钥，请加到 `.gitignore` 而不是提交。
- 旧机器的所有凭证都已视为泄露，必须全部轮换后再生成本仓库里对应的配置。
