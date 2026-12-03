# 本次还原的复盘（2026-12-02）

记录这次把 `hermes-custom` 还原到一台**已重装**的 0.23.0 机器上时犯的错。目的不是自责，
是让下一次复刻不要重复踩。

---

## E1 · 没有先探活就 clone，白等两次

**做了什么**：直接 `git clone https://github.com/3471691973-eg/hermes-custom`。
**结果**：`fatal: could not read Username` —— 私有库不带凭证必然这样。第二次加了凭证，
`git clone` 又硬等 180s 超时才失败。

**根因**：没先花 5 秒判断「这台机器能不能连 github.com」。
实测本机 `curl https://github.com/` 20s 超时，但 `api.github.com` 通、`codeload.github.com` 通。

**下次**：拿仓库先跑三条探活，再决定用 git 还是 HTTP API 取 tarball：

```bash
curl -sS -m 10 -o /dev/null -w 'github %{http_code}\n'   https://github.com/
curl -sS -m 10 -o /dev/null -w 'api    %{http_code}\n'   https://api.github.com/
curl -sS -m 10 -o /dev/null -w 'codes  %{http_code}\n'   https://codeload.github.com/
```

`github.com` 不通时用这个取包（**实测可用**）：

```bash
curl -L -H "Authorization: Bearer $GH_TOKEN" \
     -o repo.tar.gz \
     https://api.github.com/repos/<owner>/<repo>/tarball
```

---

## E2 · 把 token 落成明文文件

**做了什么**：为了让 `git clone` 不弹用户名，写了 `/…/scratch/.ghtoken` 再配 `GIT_ASKPASS`。
虽然事后 `shred -u` 删了，但中间有一个窗口期。

**下次**：token 只进进程环境变量，不落盘；用完 `unset`。要落盘就 `umask 077` + 立刻删除，
并在同一条命令里完成。

---

## E3 · 误判「mem0 无法还原」，向用户下了错误结论

**做了什么**：在 `~/.hermes/hermes-agent` 里 `find -iname '*mem0*'`，只找到
`plugin-catalog/mem0.yaml`，于是判断「0.23.0 移除了 mem0，0002 补丁无处可附」，
并把这个结论告诉了用户。

**错在哪**：**只查了全局 `~/.hermes/plugins/`，没查 profile 作用域
`~/.hermes/profiles/<profile>/plugins/`。** 实际上：

- `profiles/agent-eccb3547/plugins/mem0/` 早就装着 mem0 插件 v1.3.0；
- 而且它**已经带上了 0002 的移植版**（`_SYNC_MIN_CHARS` / `_memory_mode` /
  `_drain_pending_ops` / `min_score` 全在），旁边还留着 `__init__.py.orig-1.3.0`；
- `~/.hermes/mem0.json` 也在（OSS + 本地 bge-small-zh-v1.5 + qdrant）；
- `mem0-embed.service` 在跑（`:8123`），`mem0_qdrant/` 已建库。

**结论错了整整两轮对话。**

**下次**：判断「某能力在不在」时，先把三个作用域都列一遍再开口：

```bash
ls ~/.hermes/plugins/
ls ~/.hermes/profiles/*/plugins/
hermes plugins list | grep -i <name>
```

**另一条铁律**：向用户断言「XX 做不到」之前，必须有反向搜索的证据
（`grep -r`/`find` 覆盖所有作用域），不能只凭顶层目录为空就下结论。

---

## E4 · 还原写错了作用域

**做了什么**：把 `memories/`、`skills/`、`plugins/` 全量 `cp` 进 `~/.hermes/`。

**错在哪**：实际在跑的是 profile `agent-eccb3547`（`HERMES_HOME` 虽是 `~/.hermes`，
但 profile 有自己的 `memories/`、`skills/`、`plugins/`、`config.yaml`，优先级更高）。
结果大部分还原**没进到我在用的作用域**：技能在全局、记忆读的是 profile 的。

**表现**：还原完 `skills_list` 里还是只有 3 个技能，而全局已经有 47 个 SKILL.md。

**下次**：先确认作用域再落文件：

```bash
hermes profile list          # 当前 profile 是哪个
ls ~/.hermes/profiles/<id>/  # 有没有 memories/ skills/ plugins/
```

有 profile 目录就往 profile 落，全局那份只当兜底。

---

## E5 · 「延迟重启 + 自检」方案本身就是错的

**做了什么**：`setsid bash -c 'sleep 20; systemctl --user restart hermes-gateway'`，
想先把回复发出去再重启，并让脚本写 `restart_check.log`。

**结果**：`restart_check.log` **从未生成**。因为 terminal 起的进程是网关的子进程，
落在 `hermes-gateway.service` 的 cgroup 里，`KillMode=mixed` 会连带杀掉，
自检代码跟着服务一起死。

**下次**：要让自检活过重启，得脱离 cgroup：

```bash
systemd-run --user --scope --collect bash -c 'sleep 20; systemctl --user restart hermes-gateway; sleep 12; ... > log'
```

或者干脆别在同一轮里自检——重启写在最后，下一轮再验证。

---

## E6 · 用「文件在不在」代替「进程是否加载了」

**做了什么**：看到 mem0 报 `No module named 'mem0'`，第一反应是「装不上」。

**实际**：网关 18:05:15 启动，`mem0ai` 18:21:19 才装进 site-packages。
provider 在首次使用时把 ImportError 缓存进了 `_init_error`，之后一直返回同一句错误。
**代码没问题，进程太老。**

**下次**：报「模块找不到」时，先比两个时间：

```bash
ps -o lstart= -p <网关PID>
stat -c '%y %n' $(python3 -c 'import mem0;print(mem0.__file__)')
```

模块比进程新 → 重启即可，不用改代码。

---

## E7 · 补丁不能整套搬，要按目标文件重定位

**做了什么**：`git apply 0002-mem0-suite.patch` 直接失败（目标路径不存在）。

**正确做法**（这次事后补做，已成功）：

1. 按 catalog 的 pin 从 `api.github.com` 逐文件取插件源码（tarball 太大，7MB 会超时）；
2. 把补丁路径映射成新目录 `plugins/memory/mem0/` 后 `patch -p1`：
   `__init__.py` 11 个 hunk 过 9 个，`_backend.py` 5 个过 1 个；
3. 读 `.rej`，按新代码结构手写剩下的部分（v1.3.0 的 `OSSBackend` 已经重构，
   `_OSS_MEMORY_CACHE` / `custom_instructions` / telemetry 关闭**上游已经吸收**，
   不需要再打）；
4. `compileall` + 真实调用验证。

**结论**：跨大版本搬补丁，先 `patch --dry-run` 看命中率，命中率低于 60% 就改成手写移植，
别硬凑。

---

## E8 · 小疏忽

- 问用户「要不要建 token」之前，没先查本机已有凭证（`~/.git-credentials` 里只有 gitee 的）。
- 把 `~/.bashrc` 的 `hermes()` 包装追加在 PATH 设置之后，位置没问题但没验证新开 shell 是否生效。
- 第一次 `ls -la ~/.hermes/` 用了 `head -30`，把 `mem0.json` 截掉了，直接导致 E3 的误判。

---

## E9 · 又一个「用假设代替验证」：臆断 token 权限

**做了什么**：用户在第一条消息里给了 PAT。我在**指导他建 token 时**写的是「权限只勾
Contents: Read-only」，于是后来就按「这个 token 只能是只读」来推断，
甚至对用户说「你给的是 Read-only」。

**实际**：`GET /repos/{owner}/{repo}` 返回 `permissions: {admin: true, push: true, ...}`。
用户建的是读写 token，他当场纠正了我。

**这已经是第三次同一类错误**（E3 凭目录为空断言能力不存在、E6 凭报错断言装不上、
E9 凭自己给的说明断言 token 权限）。归成一条规则：

> **任何关于外部系统状态的断言，先取一次证据再说。**
> 权限 → `GET /repos/...` 看 `permissions`；
> 能力 → 三个作用域都 `find` 一遍；
> 进程 → 比 PID 启动时间与依赖安装时间。
> 「我以为」不是证据，自己写过的说明也不是证据。

**另外**：不要因为自己给过一条建议，就把那条建议当成对现状的描述。
建议是「应该怎样」，现状要重新测。

---

## E10 · 改 profile 配置没有配一次显式重启

**现象**：改完 profile 的 `platforms.lightclawbot.enabled` 后，用户 10:38 发来一条消息，
收到 `Sorry, I encountered an error (RuntimeStoreError: not_found)`。

**根因**：我那次改动触发了网关的多路复用热重扫（`[MULTIPLEX] Re-scanned profile`），
重扫窗口里那一条消息没拿到 profile 路由，掉回默认 profile：

```
10:37:53  bind round context: agent_id=agent-eccb3547  sessions_dir=.../profiles/agent-eccb3547/sessions
10:38:01  bind round context: agent_id=main            sessions_dir=/home/ubuntu/.hermes/sessions
10:38:01  ERROR RuntimeStoreError: not_found
10:46:44  agent_id=agent-eccb3547                      ← 自己恢复
```

`main` 的会话库里没有这个会话，于是 not_found。

**证据**：上面四行日志（`logs/gateway.log`）。

**修复**：配置改动只在网关**停止**时做，或在改完后立刻显式重启；
不要指望热重扫的空窗期不吞消息。

**下次**：

```bash
grep 'Re-scanned profile' ~/.hermes/logs/gateway.log | tail -1   # 有热重扫记录就说明最近改过配置
ps -o lstart= -p $(systemctl --user show -p MainPID --value hermes-gateway)
```

> 规则：改 `profiles/<id>/config.yaml` 前先 `hermes gateway stop`，改完再 `start`；
> 保持网关运行时改配置，就只能接受偶发的路由丢失。

---

## E11 · 两个 profile 抢同一套微信凭证

**现象**：每次网关启动都报

```
ERROR gateway.run: Profile 'default' and 'agent-eccb3547' both configure weixin
with the same credential — refusing to start the duplicate (one credential
cannot be consumed twice).
```

**根因**：`profiles/agent-eccb3547/.env` 是指向 `~/.hermes/.env` 的软链，
两个 profile 因此读到同一组 `WEIXIN_TOKEN` / `WEIXIN_ACCOUNT_ID`。
微信适配器只允许一个消费方，于是第二个被拒。

**证据**：`ls -la ~/.hermes/profiles/agent-eccb3547/.env` → 软链；
10:50 之前的每次启动都有一条该 ERROR。

**修复**：在 profile 配置里显式关掉该平台，让默认 profile 独占它：

```yaml
platforms:
  weixin:
    enabled: false
```

重启后 `grep -c 'both configure weixin'` 在 10:50 之后为 0。

**下次**：

```bash
grep -c 'both configure weixin' ~/.hermes/logs/gateway.log   # 启动后应停在旧数
```

> 规则：profile 的 `.env` 若是全局 `.env` 的软链，就默认它**不能**再启用任何
> 已被默认 profile 占用的平台；要独立，就得给 profile 一份自己的凭证文件。

---

## E12 · 多路复用下 profile 不能自己持有平台，cron 只能投 local

**现象**：把 profile 的 `platforms.lightclawbot.enabled` 改成 `true` 后，dreaming 投递一次成功；
过一阵再查，配置里又变回 `false`，投递继续报

```
platform 'weixin' not configured/enabled; platform 'lightclawbot' not configured/enabled
```

**根因**：profile 由默认 profile 的网关托管（multiplex）。profile 一开平台，就等于第二个进程
要用同一套凭证，多路复用 reconciler 会把开关**改回 false** 来消除冲突——我 11:1x 写进去的
`true` 在下次 reconcile 时被覆盖了。

**证据**：`grep -A4 '^platforms:' <profile>/config.yaml` 恒为两个 `false`；
`grep 'Re-scanned profile' logs/gateway.log` 能看到 reconcile 记录。

**修复**：`deliver: "local"`。dreaming 照常跑，报告写到
`<profile>/cron/output/<job_id>/`，不再尝试推消息。实测 `last_status = ok`、
`last_delivery_error = None`。

**下次**：

```bash
python3 -c "import json;print(json.load(open('<profile>/cron/jobs.json'))['jobs'][0]['deliver'])"
# 期望 local；若看到平台名，它一定会 delivery_failed
```

> 规则：profile 作用域里**不要**给 `platforms.<x>.enabled` 写 true——
> reconciler 会改回去。要让 profile 主动发消息，得给该 profile 独立的平台凭证，
> 而不是复用它已经在用的那套。

---

## 这次做对的地方（保留）

1. 改任何东西之前先整体备份：`tar czf ~/hermes-restore-backup-<ts>.tar.gz config.yaml .env skills plugins cron memories`。
2. 配置**合并**而不是覆盖：保 `_config_version`、保新版本新增键，只加定制项。
3. 覆盖 `lightclawbot` / `weixinpay` 前先判断——那两个是现役 0.23.0 版本，覆盖会掉线，所以没动。
4. 打补丁前 `git apply --check` + 打完后 `compileall`，外加 `apply_patches.sh` 幂等重跑测试。
5. 新插件上线前先 `__import__` + 核对 `VALID_HOOKS` 白名单，避免网关启动即崩。
