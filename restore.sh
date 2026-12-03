#!/usr/bin/env bash
# Restore the exported Hermes customizations into a fresh install.
#
# v2 (2026-12-02):
#   * 自动识别 Hermes 版本（0.21.x vs 0.23.x）并按版本选择落地策略
#   * 自动识别 profile 作用域：profile 有 memories/skills/plugins 时落到 profile，而不是全局
#   * 技能用合并而非覆盖；现役平台插件（lightclawbot / weixinpay）绝不覆盖
#   * config 只备份不自动合并（跨版本合并会丢新增键，按 RESTORE-0.23.md 手工加）
#   * 动手前先整体备份
#
# 不做的事：不写 .env、不装依赖、不重启服务、不 git apply（补丁由 apply_patches.sh 负责）。
set -uo pipefail

REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
H="${HERMES_HOME:-$HOME/.hermes}"
[ -d "$H" ] || { echo "✘ $H 不存在，先装好 Hermes"; exit 2; }

say() { printf '%s\n' "$*"; }
ok()  { printf '✔ %s\n' "$*"; }
warn(){ printf '! %s\n' "$*"; }

# ---------------------------------------------------------------- 版本 & 作用域
VER=$(hermes --version 2>/dev/null | head -1 | grep -oE '[0-9]+\.[0-9]+\.[0-9]+' | head -1)
say "· Hermes 版本：${VER:-未知}"

# profile 作用域：HERMES_PROFILE 可显式指定；否则取第一个带 memories/skills/plugins 的 profile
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
  say "  （记忆/技能/插件优先读这里，全局只当兜底）"
else
  say "· 作用域：全局  $H"
fi

# ---------------------------------------------------------------- 备份
TS=$(date +%Y%m%d%H%M%S)
BK="$HOME/hermes-restore-backup-$TS.tar.gz"
( cd "$H" && tar czf "$BK" config.yaml skills plugins cron memories 2>/dev/null )
if [ -n "$PROFILE_DIR" ]; then
  tar czf "${BK%.tar.gz}-profile.tar.gz" -C "$(dirname "$PROFILE_DIR")" \
      "$(basename "$PROFILE_DIR")/memories" "$(basename "$PROFILE_DIR")/skills" \
      "$(basename "$PROFILE_DIR")/plugins" "$(basename "$PROFILE_DIR")/config.yaml" 2>/dev/null
fi
ok "备份：$BK（$(du -h "$BK" 2>/dev/null | cut -f1)）"

# ---------------------------------------------------------------- 目标目录
T="$H"; [ -n "$PROFILE_DIR" ] && T="$PROFILE_DIR"

# ---------------------------------------------------------------- 记忆
mkdir -p "$T/memories"
for f in MEMORY.md USER.md changes.jsonl; do
  src="$REPO/memories/$f"; [ -f "$src" ] || continue
  [ -s "$T/memories/$f" ] && cp "$T/memories/$f" "$T/memories/$f.bak.$TS"
  cp "$src" "$T/memories/$f"
done
if [ -d "$REPO/memories/tools" ]; then
  mkdir -p "$T/memories/tools"
  cp -a "$REPO/memories/tools/." "$T/memories/tools/"
fi
ok "memories → $T/memories"

# ---------------------------------------------------------------- 技能（合并）
mkdir -p "$T/skills"
before=$(find "$T/skills" -name SKILL.md 2>/dev/null | wc -l)
cp -a "$REPO/skills/." "$T/skills/"
after=$(find "$T/skills" -name SKILL.md 2>/dev/null | wc -l)
ok "skills 合并：$before → $after 个 SKILL.md（不删除现有技能）"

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
  cp -a "$p" "$T/plugins/"
  ok "plugin $name"
done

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
    cp -a "$REPO/patches/0002-mem0-suite.patch" "$H/patches/archive/0002-mem0-suite.patch.0.21.5-only" 2>/dev/null
    rm -f "$H/patches/0002-mem0-suite.patch"
    ok "patches：只保留 0001；0002 移入 archive（0.21.x 专用，移植见 RESTORE-0.23.md）"
    warn "apply_patches.sh 的语法门禁含 plugins/memory/mem0/_backend.py，0.23+ 需删掉该行"
    ;;
esac

# ---------------------------------------------------------------- config（只备份）
CFG="$T/config.yaml"
if [ -f "$CFG" ]; then
  cp "$CFG" "$CFG.bak.$TS"
  ok "config.yaml 已备份为 config.yaml.bak.$TS（不自动合并，定制项按 RESTORE-0.23.md 手工加）"
else
  cp "$REPO/config/config.yaml" "$CFG"
  ok "config.yaml 已落位（目标机原本没有）"
fi

# profile 作用域：插件平台（plugin.yaml 里 kind: platform）必须显式关掉。
# profile 的 .env 软链到主 Home，平台凭证会让 Core 在该 profile 再起一个 adapter；
# 而插件工厂是进程级单例，那个 "profile adapter" 就是主 adapter，登记两次后
# _binding 判重复 → 入站消息一律 not_found（既不回复也不报错）。见 ERRORS E10。
if [ -n "$PROFILE_DIR" ] && [ "$T" = "$PROFILE_DIR" ]; then
  for y in "$T"/plugins/*/plugin.yaml; do
    [ -f "$y" ] || continue
    p=$(awk '/^name:/{print $2; exit}' "$y"); k=$(awk '/^kind:/{print $2; exit}' "$y")
    [ -n "$p" ] && [ "$k" = "platform" ] || continue
    HERMES_HOME="$T" hermes config set "platforms.$p.enabled" false >/dev/null 2>&1 \
      && ok "profile：platforms.$p.enabled=false（插件平台不在 profile 起 adapter）"
  done
fi

# ---------------------------------------------------------------- systemd
if [ -f "$REPO/config/hermes-gateway.service" ]; then
  mkdir -p "$HOME/.config/systemd/user"
  cp "$REPO/config/hermes-gateway.service" "$HOME/.config/systemd/user/"
  systemctl --user daemon-reload 2>/dev/null
  ok "systemd 单元（需 enable --now）"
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
             paused_reason="restore：依赖的 memory/ 工具链未随包导出，确认后再启用")
d["updated_at"] = now
json.dump(d, open(dst, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
print(f"  {len(d.get('jobs', []))} 个任务落为暂停态")
PY
  ok "cron/jobs.json（任务暂停，避免每天报错）"
fi

# ---------------------------------------------------------------- .env 检查
if [ -f "$REPO/config/secrets.example.env" ]; then
  missing=0
  while IFS='=' read -r k _; do
    [ -n "$k" ] || continue
    grep -q "^${k}=" "$H/.env" 2>/dev/null || { warn "缺 $k"; missing=$((missing+1)); }
  done < "$REPO/config/secrets.example.env"
  ok ".env 检查：缺 $missing 项（真实值需手工填，脚本不写）"
fi

cat <<EOF

下一步：
  1. 填 $H/.env（键名见 config/secrets.example.env）
  2. bash $H/patches/apply_patches.sh
  3. systemctl --user enable --now hermes-gateway
  4. hermes gateway restart
  5. 按 RESTORE-0.23.md 第 9 节的验收清单逐项确认

注意：网关启动时间必须晚于所有新装依赖（mem0ai 等），否则进程里会缓存 ImportError。
EOF
