# 跨版本复原指南（0.21.5 → 0.23.0）

本仓库导出时是 **Hermes 0.21.5**，2026-12-02 在重装后的 **0.23.0** 上复原成功。
0.21.5 的原样复原步骤见 `README.md`；**装的是 0.23.x 时看这一份**。

---

## 0. 先认清三件事，否则一定白做

### ① 作用域：`~/.hermes` 不等于你在用的 profile

Hermes 有 profile 多路复用。`HERMES_HOME` 可能仍是 `~/.hermes`，
但 profile 目录里的同名文件**优先级更高**：

```
~/.hermes/config.yaml           # 全局默认
~/.hermes/profiles/<id>/config.yaml   # 覆盖全局
~/.hermes/profiles/<id>/memories/     # 记忆真实读这里
~/.hermes/profiles/<id>/skills/       # 技能真实读这里
~/.hermes/profiles/<id>/plugins/      # 插件真实读这里
```

**复原前必做**：

```bash
hermes profile list
ls ~/.hermes/profiles/<当前profile>/ | grep -E 'memories|skills|plugins|config'
```

有 profile 目录就**往 profile 落**，全局那份只当兜底。

### ② 版本：0.23.0 把 mem0 从内核移到了插件市场

| | 0.21.5 | 0.23.0 |
|---|---|---|
| mem0 位置 | 内核 `plugins/memory/mem0/` | 独立插件 `plugins/mem0/`（catalog 条目） |
| memory provider | 内置枚举 | `byterover` / `retaindb` / 插件 `mem0` |
| 打到哪 | `git apply` 到源码树 | `patch` 到插件目录，不是源码树 |

**最重要的发现**：catalog 里 pin 的 mem0 插件 **v1.3.0 已经吸收了 0002 的大部分改动**
（OSS Memory 缓存、`custom_instructions`、telemetry 关闭）。真正需要手写的只剩：

- `OSSBackend.__init__` 增加 `min_score` 参数；
- `OSSBackend.search` 传 `threshold`；
- provider 侧 `min_score` / `prefetch_top_k` / `mode.json` / `sensitive.py` / 沉淀队列。

### ③ 网络：这台机器连不上 github.com

```bash
curl -sS -m 10 -o /dev/null -w '%{http_code}\n' https://github.com/      # 超时
curl -sS -m 10 -o /dev/null -w '%{http_code}\n' https://api.github.com/  # 200
```

所以 `git clone` 会卡死。用 API 取包：

```bash
# 整个仓库
curl -L -H "Authorization: Bearer $GH_TOKEN" \
     -o repo.tar.gz https://api.github.com/repos/<owner>/<repo>/tarball

# 单个子目录（大仓库，tarball 会超时，用这个）
API=https://api.github.com/repos/mem0ai/mem0/contents/integrations/hermes-plugin-mem0
for f in __init__.py _backend.py plugin.yaml _openai_llm.py _oss_providers.py _setup.py pyproject.toml; do
  curl -sS -m 60 -L -H 'Accept: application/vnd.github.raw' -o "$f" "$API/$f?ref=<sha>"
done
```

---

## 1. 备份（不可跳过）

```bash
TS=$(date +%Y%m%d%H%M%S)
cd ~/.hermes && tar czf ~/hermes-restore-backup-$TS.tar.gz \
    config.yaml .env skills plugins cron memories
```

---

## 2. 记忆（最高价值，先做）

记忆是**每轮注入**的，恢复它等于恢复「人设 + 长期上下文」。

```bash
P=~/.hermes/profiles/<当前profile>
cp -a memories/MEMORY.md memories/USER.md memories/changes.jsonl "$P/memories/"
cp -a memories/tools/. "$P/memories/tools/"
```

验证：`wc -l "$P/memories/MEMORY.md"`，条数应与仓库一致（本仓库 33 条）。
注意 `MEMORY.md` 用 `\n§\n` 分隔条目，手工编辑时不要把 `§` 删掉。

---

## 3. 技能

```bash
cp -a skills/. "$P/skills/"          # 合并，不删除已有
find "$P/skills" -name SKILL.md | wc -l
```

`cloudbase` / `playwright-cli-openclaw` 这类新技能应保留，不要 `rsync --delete`。

---

## 4. 插件

```bash
# 只加这三个；lightclawbot / weixinpay 用目标机现役版本，覆盖会掉线
for p in bio funes memtrack; do cp -a plugins/$p "$P/plugins/"; done
```

**上线前必须验证**，否则网关可能启动即崩：

```bash
PY=$(ls -d ~/.hermes/tools/python-*/bin/python3 | head -1)
for p in bio funes memtrack; do
  $PY -I -c "import sys;sys.path.insert(0,'$P/plugins/$p');import $p;print('$p OK')"
done
# hook 名必须在白名单里
python3 - <<'EOF'
import re
src=open('/home/ubuntu/.hermes/hermes-agent/hermes_cli/plugins.py').read()
m=re.search(r'VALID_HOOKS: set\[str\] = \{(.*?)\n\}',src,re.S)
hooks=set(re.findall(r'"([a-z_]+)"',m.group(1)))
for h in ('post_llm_call','post_tool_call','on_session_start','on_session_finalize'):
    print(h, 'OK' if h in hooks else '不在白名单')
EOF
```

---

## 5. mem0（0.23.0 特有）

### 5.1 依赖

`mem0ai` 不在内核里，要装到网关用的那个 python：

```bash
$PY -c "import mem0;print(mem0.__version__)"   # 期望 2.x
```

### 5.2 本地 embedding 服务

`mem0.json` 指向 `http://127.0.0.1:8123/v1`（bge-small-zh-v1.5，512 维）。
这个服务**不在本仓库里**，需要目标机自备。就绪标志：

```bash
curl -sS http://127.0.0.1:8123/v1/models
# {"object":"list","data":[{"id":"bge-small-zh-v1.5",...}]}
```

### 5.3 配置

`~/.hermes/mem0.json` 或 `profiles/<id>/mem0.json`，键：`mode=oss`、`min_score=0.6`、
`prefetch_top_k`、`sync_max_chars=450`、`oss.{llm,embedder,vector_store,custom_instructions}`。

### 5.4 移植补丁

```bash
cd /tmp && mkdir -p port/plugins/memory/mem0 && cd port
# 把插件源码放进 plugins/memory/mem0/ 后（补丁路径按 0.21.5 的目录结构写死）：
patch -p1 --dry-run < ~/.hermes-custom/patches/0002-mem0-suite.patch
```

命中率参考（v1.3.0）：`__init__.py` 9/11，`_backend.py` 1/5。
剩下的按 `.rej` 手写，手写要点见本文件「0.②」。

### 5.5 验证（关键）

```bash
# 网关启动时间 必须 > mem0ai 安装时间，否则进程里缓存的是 ImportError
ps -o lstart= -p $(systemctl --user show -p MainPID --value hermes-gateway)
stat -c '%y' $($PY -c 'import mem0;print(mem0.__file__)')
```

然后在会话里调一次 `mem0_search`。返回正常结果即通。

---

## 6. 补丁（源码树）

0.23.0 上只有 `0001`（clarify 清理）还适用：

```bash
cd ~/.hermes/hermes-agent
git apply --check ~/.hermes/patches/0001-*.patch && git apply ~/.hermes/patches/0001-*.patch
python3 -m compileall -q gateway/run_agent_cache.py
```

`apply_patches.sh` 里的语法门禁原本还 compile `plugins/memory/mem0/_backend.py`，
0.23.0 要删掉那一段，否则每次 `hermes update` 后都报失败。

配合 `~/.bashrc`：

```bash
hermes() {
  command hermes "$@"; local rc=$?
  case "${1:-}" in update) "$HOME/.hermes/patches/apply_patches.sh" ;; esac
  return $rc
}
```

---

## 7. 已知无法从本仓库复原的东西

| 项 | 原因 | 影响 |
|---|---|---|
| `funes` 二进制 | 不在包内（README 已声明） | funes 插件加载但不索引；`on_session_*` hook 静默跳过 |
| `~/.hermes/memory/` 的 dream 工具链 | `dream_input.py` / `biolib.py` / `queue_ops.py` / `build_summary.py` / `sensitive.py` 都不在仓库 | dreaming 任务无法运行，保持 `enabled: false` |
| mem0 向量库 | 随旧机销毁 | 从空库开始，`MEMORY.md` 才是长期记忆主体 |
| 本地 embedding 服务 | 服务代码不在此仓库 | 需目标机自备，否则 mem0 OSS 起不来 |
| 旧机凭证 | 已泄露，必须全部轮换 | 用 `secrets.example.env` 的键名重签 |

---

## 8. 回滚

```bash
systemctl --user stop hermes-gateway
cd ~/.hermes && tar xzf ~/hermes-restore-backup-<ts>.tar.gz
cd ~/.hermes/hermes-agent && git checkout -- gateway/run_agent_cache.py
systemctl --user start hermes-gateway
```

---

## 9. 验收清单

- [ ] `hermes config check` → `Config version: N ✓`
- [ ] `hermes plugins list` → bio / funes / memtrack / mem0 均 `enabled`
- [ ] `find <profile>/skills -name SKILL.md | wc -l` 与仓库一致
- [ ] `<profile>/memories/MEMORY.md` 条数一致
- [ ] 会话内 `mem0_search` 有返回
- [ ] `git -C ~/.hermes/hermes-agent diff --stat` 只有 `run_agent_cache.py`
- [ ] `grep -n "lightclawbot" -A2 <profile>/config.yaml` → `enabled: false`（插件平台在 profile 里必须关，见 ERRORS E10）
- [ ] `grep "connected (profile:" ~/.hermes/logs/gateway.log` → 无输出（出现即该 profile 起了自己的 adapter，消息会 `not_found`）
- [ ] 网关 `active`，且启动时间晚于所有新装依赖
