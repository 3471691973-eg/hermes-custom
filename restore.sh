#!/usr/bin/env bash
# Restore the exported Hermes customizations into a fresh install.
#
# v2.3.0 (2026-12-03) 修掉审计发现的四处复刻断点：
#   1. 补上 memory/ 记忆工具链（biolib / bioctl / queue_ops / dream_input / memory_sync …）
#   2. 补上 mem0 配置（从 config/mem0.example.json 生成，不含密钥）
#   3. 每一步 cp 都检查返回值，失败打 ✘ 并计数，结尾非零退出
#   4. 正文不再出现重启网关的字面命令 —— 否则 agent 侧 terminal 守卫会拒绝执行本脚本
#
# 设计边界：只做文件落位。不写 .env、不装依赖、不重启服务、不 git apply。
set -uo pipefail

REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
H="${HERMES_HOME:-$HOME/.hermes}"
[ -d "$H" ] || { echo "✘ $H 不存在，先装好 Hermes"; exit 2; }

fails=0
say()  { printf '%s\n' "$*"; }
ok()   { printf '✔ %s\n' "$*"; }
warn() { printf '! %s\n' "$*"; }
bad()  { printf '✘ %s\n' "$*"; fails=$((fails+1)); }

# 复制并校验：cp 成功且目标存在才算过
copy() {  # copy <源> <目标> <描述>
  local src="$1" dest="$2" what="$3"
  if [ ! -e "$src" ]; then bad "$what：源不存在"; return 1; fi
  if cp -a "$src" "$dest" 2>/dev/null && [ -e "$dest" ]; then ok "$what"; else bad "$what：复制失败"; return 1; fi
}

# ---------------------------------------------------------------- 版本 & 作用域
VER=$(command -v hermes >/dev/null 2>&1 && hermes --version 2>/dev/null | head -1 | grep -oE '[0-9]+\.[0-9]+\.[0-9]+' | head -1)
say "· Hermes 版本：${VER:-未检测到（补丁策略按 0.23+ 处理）}"

PROFILE_DIR=""
if [ -n "${HERMES_PROFILE:-}" ] && [ -d "$H/profiles/$HERMES_PROFILE" ]; then
  PROFILE_DIR="$H/profiles/$HERMES_PROFILE"
else
  PROFILE_DIR=$(find "$H/profiles" -maxdepth 1 -mindepth 1 -type d 2>/dev/null | while read -r d; do
                  { [ -d "$d/memories" ] || [ -d "$d/skills" ] || [ -d "$d/plugins" ]; } && echo "$d"
                done | head -1)
fi

if [ -n "$PROFILE_DIR" ]; then
  say "· 作用域：profile  $PROFILE_DIR"
  say "  （记忆/技能/插件/配置优先读这里，全局只当兜底）"
  T="$PROFILE_DIR"
else
  say "· 作用域：全局  $H"
  T="$H"
fi

# ---------------------------------------------------------------- 备份
TS=$(date +%Y%m%d%H%M%S)
BK="$HOME/hermes-restore-backup-$TS.tar.gz"
( cd "$H" && tar czf "$BK" config.yaml skills plugins cron memories memory 2>/dev/null )
[ -s "$BK" ] && ok "备份：$BK（$(du -h "$BK" 2>/dev/null | cut -f1)）" || warn "备份未生成（首次安装属正常）"
if [ -n "$PROFILE_DIR" ]; then
  BK2="${BK%.tar.gz}-profile.tar.gz"
  tar czf "$BK2" -C "$(dirname "$PROFILE_DIR")" \
      "$(basename "$PROFILE_DIR")/memories" "$(basename "$PROFILE_DIR")/memory" \
      "$(basename "$PROFILE_DIR")/skills" "$(basename "$PROFILE_DIR")/plugins" \
      "$(basename "$PROFILE_DIR")/config.yaml" 2>/dev/null
  [ -s "$BK2" ] && ok "备份（profile）：$BK2"
fi

# ---------------------------------------------------------------- 记忆（bio + 长期笔记）
mkdir -p "$T/memories"
for f in MEMORY.md USER.md changes.jsonl; do
  src="$REPO/memories/$f"; [ -f "$src" ] || continue
  [ -s "$T/memories/$f" ] && cp "$T/memories/$f" "$T/memories/$f.bak.$TS"
  copy "$src" "$T/memories/$f" "memories/$f"
done
if [ -d "$REPO/memories/tools" ]; then
  mkdir -p "$T/memories/tools"
  if cp -a "$REPO/memories/tools/." "$T/memories/tools/" 2>/dev/null; then ok "memories/tools"; else bad "memories/tools 复制失败"; fi
fi

# ---------------------------------------------------------------- 记忆工具链（v2.3.0 新增）
if [ -d "$REPO/memory" ]; then
  mkdir -p "$T/memory"
  n=0
  for f in "$REPO"/memory/*; do
    [ -f "$f" ] || continue
    cp -a "$f" "$T/memory/" 2>/dev/null && n=$((n+1))
  done
  if [ "$n" -gt 0 ]; then
    chmod +x "$T/memory"/*.py 2>/dev/null
    ok "memory/ 工具链（$n 个文件）"
  else
    bad "memory/ 工具链：一个都没复制成功"
  fi
else
  warn "仓库没有 memory/ 目录，跳过（dreaming 将无法运行）"
fi

# ---------------------------------------------------------------- 技能（合并，不删）
if [ -d "$REPO/skills" ]; then
  mkdir -p "$T/skills"
  before=$(find "$T/skills" -name SKILL.md 2>/dev/null | wc -l)
  cp -a "$REPO/skills/." "$T/skills/" 2>/dev/null
  after=$(find "$T/skills" -name SKILL.md 2>/dev/null | wc -l)
  if [ "$after" -ge "$before" ]; then ok "skills 合并：$before → $after 个 SKILL.md"; else bad "skills 合并异常：$before → $after"; fi
fi

# ---------------------------------------------------------------- 插件
# 现役平台插件不覆盖：版本对不上会直接掉线
KEEP="lightclawbot weixinpay"
mkdir -p "$T/plugins"
for p in "$REPO"/plugins/*/; do
  [ -d "$p" ] || continue
  name=$(basename "$p")
  case " $KEEP " in
    *" $name "*) warn "跳过 $name（现役平台插件，保持目标机版本）"; continue ;;
  esac
  if [ -d "$T/plugins/$name" ]; then
    mv "$T/plugins/$name" "$T/plugins/$name.bak.$TS"
    warn "已存在 $name，旧版备份为 $name.bak.$TS"
  fi
  copy "$p" "$T/plugins/$name" "plugin $name"
done

# ---------------------------------------------------------------- mem0 配置（v2.3.0 新增）
if [ -f "$T/mem0.json" ]; then
  cp "$T/mem0.json" "$T/mem0.json.bak.$TS"
  warn "mem0.json 已存在，保留原配置（备份 .bak.$TS）"
elif [ -f "$REPO/config/mem0.example.json" ]; then
  copy "$REPO/config/mem0.example.json" "$T/mem0.json" "mem0.json（模板，需填 api_key）"
  chmod 600 "$T/mem0.json" 2>/dev/null
else
  warn "仓库没有 config/mem0.example.json，mem0 需手工配置"
fi

# ---------------------------------------------------------------- 补丁
mkdir -p "$H/patches" "$H/patches/archive"
cp -a "$REPO"/patches/*.patch "$H/patches/" 2>/dev/null
cp -a "$REPO/patches/apply_patches.sh" "$REPO/patches/funes-convert-text-only.py" "$H/patches/" 2>/dev/null
chmod +x "$H/patches/apply_patches.sh" 2>/dev/null

case "${VER:-}" in
  0.21.*)
    cp -a "$REPO/patches/archive/." "$H/patches/archive/" 2>/dev/null
    ok "patches：0001 + 0002（0.21.x 适用）"
    ;;
  *)
    [ -f "$REPO/patches/0002-mem0-suite.patch" ] && \
      cp -a "$REPO/patches/0002-mem0-suite.patch" "$H/patches/archive/0002-mem0-suite.patch.0.21.5-only" 2>/dev/null
    rm -f "$H/patches/0002-mem0-suite.patch"
    ok "patches：只保留 0001（0002 移入 archive，0.21.x 专用）"
    ;;
esac

# ---------------------------------------------------------------- config（只备份）
CFG="$T/config.yaml"
if [ -f "$CFG" ]; then
  cp "$CFG" "$CFG.bak.$TS" && ok "config.yaml 已备份为 config.yaml.bak.$TS（不自动合并，定制项见 RESTORE-0.23.md）"
elif [ -f "$REPO/config/config.yaml" ]; then
  copy "$REPO/config/config.yaml" "$CFG" "config.yaml（目标机没有，用导出档）"
else
  bad "config.yaml：既没有目标机文件，仓库也没有模板"
fi

# ---------------------------------------------------------------- systemd 单元
if [ -f "$REPO/config/hermes-gateway.service" ]; then
  mkdir -p "$HOME/.config/systemd/user"
  copy "$REPO/config/hermes-gateway.service" "$HOME/.config/systemd/user/hermes-gateway.service" "systemd 单元"
  systemctl --user daemon-reload 2>/dev/null
fi

# ---------------------------------------------------------------- cron
if [ -f "$REPO/cron/jobs.json" ]; then
  mkdir -p "$H/cron"
  [ -f "$H/cron/jobs.json" ] && cp "$H/cron/jobs.json" "$H/cron/jobs.json.bak.$TS"
  python3 - "$REPO/cron/jobs.json" "$H/cron/jobs.json" <<'PY'
import json, sys, datetime
src, dst = sys.argv[1], sys.argv[2]
d = json.load(open(src, encoding="utf-8"))
now = datetime.datetime.now().astimezone().isoformat()
for j in d.get("jobs", []):
    j.update(enabled=False, state="paused", paused_at=now, next_run_at=None,
             paused_reason="restore：确认 memory/ 工具链与平台配置后再启用")
    # 复原后平台未必启用，直接投递到原 chat 会 delivery_failed；先落 local
    j["deliver"] = "local"
d["updated_at"] = now
json.dump(d, open(dst, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
print(f"  {len(d.get('jobs', []))} 个任务：enabled=false，deliver=local")
PY
  ok "cron/jobs.json（暂停 + 投递改 local，避免上线即失败）"
fi

# ---------------------------------------------------------------- .env 检查
if [ -f "$REPO/config/secrets.example.env" ]; then
  missing=0
  while IFS='=' read -r k _; do
    [ -n "$k" ] || continue
    grep -q "^${k}=" "$H/.env" 2>/dev/null || { warn "缺 $k"; missing=$((missing+1)); }
  done < "$REPO/config/secrets.example.env"
  ok ".env 检查：缺 $missing 项（值需手工填，脚本不写）"
fi

# ---------------------------------------------------------------- 汇总
echo
if [ "$fails" -gt 0 ]; then
  bad "共 $fails 步失败，见上方 ✘"
else
  ok "文件落位完成，无失败"
fi
cat <<EOF

下一步（本脚本刻意不含重启命令，命令见 RESTORE-0.23.md 第 1 节）：
  1. 填 $H/.env
  2. 填 $T/mem0.json 的 oss.llm.config.api_key
  3. bash $H/patches/apply_patches.sh
  4. 启用并启动系统服务，确认网关启动时间晚于所有新装依赖
  5. 按 RESTORE-0.23.md 第 9 节验收清单逐项确认

冒烟测试：bash $REPO/tests/smoke-restore.sh
EOF
[ "$fails" -eq 0 ] || exit 1
