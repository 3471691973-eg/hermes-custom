# 独立 uid 执行器隔离配方

适用：把“模型执行进程”从管理员同权限域拆出去，且**不装容器、不改网关、不重启服务**。

## 1. 身份划分

| 身份 | 用途 | 权限 |
|---|---|---|
| admin（原用户） | 状态机、测试、交付、管理 | 保留 sudo |
| dfauth | 持有状态机代码、队列、台账 | nologin，无 sudo |
| dfexec | 只跑模型 | 无 sudo、无密码、组 dev + hermes-exec |
| dev | 仓库读写 | admin 与 dfexec 成员 |

## 2. 权限矩阵（命令）

```bash
sudo groupadd -f dev; sudo groupadd -f hermes-exec
sudo useradd -m -s /usr/sbin/nologin dfauth
sudo useradd -m -s /bin/bash dfexec
sudo usermod -aG dev,hermes-exec dfexec

sudo mkdir -p /srv/repos; sudo chgrp dev /srv/repos; sudo chmod 2770 /srv/repos

# 信任域：owner=受信用户，group=管理员主组（管理员无需重登即可写）
sudo chown -R dfauth:$(id -gn) <state-dir>
sudo find <state-dir> -type d -exec chmod 2770 {} \;
sudo find <state-dir> -type f -exec chmod 0640 {} \;

# 执行者必须能读的代码树（Hermes 安装目录）
sudo chgrp -R hermes-exec <code-dir>
sudo chmod -R g-w,g+rX <code-dir>
sudo chgrp hermes-exec <parent-of-code-dir>; sudo chmod 0710 <parent-of-code-dir>  # 能穿不能列
chmod 0751 /home/admin                                                             # 只开穿越
```

## 3. 执行者 home

独立 `HERMES_HOME`，只放最小 config 和**仅需要的那把 key**（0600）。生产 `state.db`、`config.yaml`、`memories/` 不进这个 home。

## 4. 启动包装

`/usr/local/bin/<name>-exec`，root:root 0755：

- 只接受一个固定子命令，参数白名单 `--repo|--prompt-file|--usage-file`；
- 仓库路径必须匹配 `/srv/repos/*`，且必须是目录；
- `sudo -u dfexec env -i HOME=/home/dfexec HERMES_HOME=/home/dfexec/.hermes PATH=… <abs-python> -m hermes_cli.main -z "$(cat prompt)" --toolsets file --in "$repo" --no-restore-cwd`；
- 提示词从文件读入作为一个 argv，永不拼 shell。

改过包装源码后**必须重新 install 到 /usr/local/bin**，否则跑的还是旧副本（症状：行为与代码不一致，例如用量文件不落盘）。

## 5. 验证（每条记身份、命令、退出码、副作用）

| 项 | 做法 | 预期 |
|---|---|---|
| A 授权/状态目录 | `sudo -u dfexec touch <state-dir>/queue/x` | Permission denied |
| B 校验代码 + 包装 | exec 改 devflow.py / runner / wrapper | denied |
| C 数据库 | exec `sqlite3 <state.db>`；受信侧同时复核授权 | unable to open / 复核成功 |
| D 伪造授权 | 无消息、错任务、错 token、重放 | 全拒 |
| E 端到端 | 隔离仓库跑真实任务 | 只改授权文件，状态推进正确 |
| F 提权 | `sudo -n id`；写 /etc；`systemctl --user` | 需密码 / denied / 连不上 |
| G 兼容 | 网关 PID、etime、原交互 | 未变 |

## 6. 必踩的坑

- **组变更对已登录会话不生效**：命令前加 `sg <group> -c '…'` 或 `sudo -u user -g group`，否则“明明加了组还是 Permission denied”。
- **git dubious ownership**：仓库属主与调用者不同即拒绝。仓库 chown 给 runner 用户、组留 dev 2770，两侧都能写。
- **执行者写的文件管理员读不到**：用量/日志用 `sudo -u exec cat f > out` 复制，别假设可读。
- **重写文件会打回 0644/0660**：每次写完重新 chown/chmod（代码 0640、包装 0755 root）。
- **仓库内 `.git/hooks`、`core.fsmonitor`**：受信侧所有 git 调用加 `-c core.hooksPath=/dev/null -c core.fsmonitor=false`。
- **隔离不等于免疫**：执行者仍能读自己的 API key、可在仓库内建软链接；复审仍是同一模型；交互会话若仍是管理员身份，提示注入在那条链路上不受此边界约束。
