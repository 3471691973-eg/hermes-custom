---
name: git-remote-access
description: "Push to remote repos as a collaborator from this host."
version: 0.1.0
author: Hermes Agent
license: MIT
platforms: [linux, macos]
metadata:
  hermes:
    tags: [git, github, ssh, credentials, collaboration]
    related_skills: [devflow, requesting-code-review]
---

# 远端 Git 仓库：授权、拉取、推送

流程：确认连通 → 配密钥 → 验证身份 → **dry-run 验证写权限** → 拉取只读勘察 → 改 → 用户批准 → 推分支（受保护则走 PR）。

## When to Use

- 用户给仓库地址，要求拉代码、改完推上去
- 要判断这台主机能不能 push 某个仓库
- 服务器上要给某个仓库配访问凭据

Don't use for: 无远端的本地 git 操作，或纯代码评审。

## 步骤

### 1. 环境与连通性

```
git --version
git ls-remote https://github.com/<owner>/<repo>.git HEAD
```

用 `git ls-remote` 测连通，**不要用 `curl https://github.com`**：首页 HTTPS 请求可能返回空，git 协议却完全可用。私有仓库看到 `Permission denied (publickey)` 就是纯凭据问题。

- HTTPS 拉私有库报 `fatal: could not read Username for 'https://github.com'` → 是缺交互凭据，不是网络故障，直接切 SSH，别在 HTTPS 上折腾 token。
- `curl -s -o /dev/null -w "%{http_code}" https://api.github.com/repos/<owner>/<repo>` 返回 404 **不能**证明仓库不存在或没权限：私有库匿名一律 404（同一账号下有权限的私有库同样 404）。存在性只能靠带密钥的 `git ls-remote git@github.com:<owner>/<repo>.git` 判定。

**只读拿代码时，git 协议被掐也能拿到。** `git clone https://github.com/...` 报 `GnuTLS recv error (-110): The TLS connection was non-properly terminated` 时不要反复重试 clone；若 API 和 codeload 可达，直接拉 tarball：

```
curl -sS https://api.github.com/repos/<owner>/<repo>     # 确认 public + default_branch
curl -L -sS -o src.tgz https://codeload.github.com/<owner>/<repo>/tar.gz/refs/heads/<branch>
tar -xzf src.tgz -C /tmp/<dir>
```

公开库免 token。产物没有 `.git`，只够阅读与定位；真要提交仍得走 SSH clone。

### 2. 按身份选授权方式（别默认 Deploy Key）

| 用户身份 | 方式 |
|---|---|
| private 仓库的 collaborator（非 owner） | 公钥加到**用户自己的 GitHub 账号** → Settings → SSH and GPG keys |
| 仓库 owner / admin | Deploy key（Settings → Deploy keys，勾 Allow write access），权限最小 |
| 不想把密钥绑账号 | fine-grained PAT，只勾该仓库 Contents: Read/Write，**由用户自己**写进 `~/.git-credentials` |

**Deploy key 需要仓库管理员权限，collaborator 加不了。** 用户说「我只是共创者」时直接走账号密钥，别让他去 Settings 里撞墙。

### 3. 生成密钥（每项目一把，不覆盖默认 id_ed25519）

```
KEY=~/.ssh/id_ed25519_<project>
ssh-keygen -t ed25519 -f "$KEY" -N "" -C "hermes-<project>@$(hostname)"
chmod 600 "$KEY"
cat "$KEY.pub"    # 整行发给用户粘贴
```

用 `git -c core.sshCommand="ssh -i $KEY -o IdentitiesOnly=yes" ...` 传密钥，**不要改 `~/.ssh/config`**，避免污染其他仓库的认证。

同一仓库要反复操作时，把密钥写进**该仓库自己的** config，省掉每条命令的前缀，也不会影响别的仓库：

```
cd ~/work/<repo>
git config core.sshCommand "ssh -i $KEY -o IdentitiesOnly=yes"
```

裸 `git fetch/ls-remote/push` 报 `Permission denied (publickey)` 时，先看这一步有没有配——不是密钥失效。

clone 一个**本地还没有**的新仓库时没有仓库级 config 可用：先 `ls -la ~/.ssh/` 找是否存在 `id_ed25519_<project>` 形状的既有密钥（本机常已有一把对多个仓库有效的），没有才 `ssh-keygen`；clone 时用 `export GIT_SSH_COMMAND="ssh -i $KEY -o IdentitiesOnly=yes"` 或 `git -c core.sshCommand="..." clone ...`，落地后再写进该仓库 config 省掉前缀。

### 4. 验证身份

```
ssh -i ~/.ssh/id_ed25519_<project> -o IdentitiesOnly=yes -T git@github.com
# 期望：Hi <username>! You've successfully authenticated
```

这一行同时显示密钥绑到哪个账号，可直接和用户核对是否绑错号。

### 5. 验证写权限（dry-run，不留远端痕迹）

```
git -c core.sshCommand="ssh -i $KEY -o IdentitiesOnly=yes" \
  push --dry-run origin HEAD:refs/heads/__perm_check_tmp
```

- 有写权限：`* [new branch] HEAD -> __perm_check_tmp`
- 只读密钥：does not have write access / Permission denied

dry-run 不会创建 ref，可当作「能不能推」的判定，不必真推一次。

### 6. 拉取后先勘察再讨论改动

```
git clone <ssh url> ~/work/<repo>
git branch -a; git log --oneline -10; git rev-list --count HEAD
git ls-remote --heads origin
git log --oneline origin/main..origin/<branch>   # 每个非 main 分支都看一眼
```

`main` 往往不是全部：他人 WIP 分支可能领先或被遗弃，先看再下结论。汇报现状要带 commit、分支、目录结构等可指认证据。

### 7. 推送纪律（硬门）

- 先给 diff + commit message，**用户明确同意才 push**；「改好了」不包含「已推送」。
- 在 `feat/<topic>` 分支提交；能直推 main 才合并，main 有保护就推分支 + 给 PR 链接让用户点合并。
- 推前 `git pull`／`fetch` 后 rebase；冲突如实报告，不硬来。
- 不 force push，不删他人分支，不改远端默认分支。
- 推完回读验证：`git log origin/<branch> --oneline -1` 与本地一致再声称成功。

### 8. 合并进 main 之前（这一步最容易出事）

**先读 `.github/workflows/`，确认 push main 会不会触发自动部署。** 很多仓库（含本项目）是「push main = 直接发版到生产」，此时合并、发版、动生产库是同一个动作，必须得到「合并/发布」的明确授权，不能只当普通 merge。

```
ls .github/workflows && grep -nE "on:|branches|migrate|systemctl|reload|ssh" .github/workflows/*.yml
```

确认三件事再合：

1. 部署脚本里**有没有** `manage.py migrate`；没有就必须让用户先自己跑迁移，否则新代码读不存在的列会全站 500。
2. 迁移/重载的先后顺序是否安全（一般 reset → migrate → 平滑重载）。
3. 功能上线后是否缺配套数据（新角色没有任何账号、新开关没人打开）——这种「代码对了但功能半截」最容易被当成故障。先讲清后果再合。

合并前还要处理远端漂移：别人可能在同一批文件上提交了。

```
git fetch origin main
git log --oneline <old-main>..origin/main     # 看别人改了什么
git merge origin/main                          # 进自己分支
git diff <old-main>..origin/main -- <关键文件> # 确认没把对方的改动吃掉
```

**「自动合并无冲突」不等于语义兼容**：合并后必须重跑测试再推 main。

## Pitfalls

- 让 collaborator 去加 Deploy Key —— 需要 Admin 权限，白跑一轮。
- 用 curl 判断「GitHub 不通」—— 首页请求与 git 协议是两回事。
- 拿 api.github.com 的 404 当「仓库不存在 / 没权限」—— 私有库匿名一律 404，只有带密钥的 `ls-remote` 能判定。
- 拿到新仓库地址就直接 `ssh-keygen` 造新钥匙 —— 先 `ls ~/.ssh/`，本机常已有一把已绑账号的 per-project 密钥，重复生成只会多一把要用户去粘贴。
- 把 PAT 要进对话 —— 任何 token/密码都不进聊天记录，让用户自己落到 `~/.git-credentials`。
- 只 clone 默认分支就断言项目结构 —— 先 `ls-remote --heads`。
- dry-run 用了会误当真的分支名 —— 固定用 `__perm_check_tmp` 这类明显临时名，且保持 `--dry-run`。
- 把 push main 当成普通推送 —— 有部署工作流时它就是发版，且往往连带别人的未发改动一起上线。
- 只看「合并无冲突」就宣布可上线 —— 冲突是文本层的，语义层要靠合并后重跑测试验证。

## Verification

- `ssh -T` 返回 `Hi <username>!`
- dry-run 推送返回 `[new branch]`
- 推送后 `git log origin/<branch> -1` 与本地一致
- 有 Actions 时：`curl -sS https://api.github.com/repos/<owner>/<repo>/actions/runs?per_page=3`（public 仓库免 token）把 run 的 status/conclusion/html_url 报给用户，别口头说「应该部署好了」。
