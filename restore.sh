#!/usr/bin/env bash
# Restore the exported Hermes customizations into a fresh install.
# Idempotent-ish: existing config.yaml is backed up, .env is never touched.
set -uo pipefail

REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
H="${HERMES_HOME:-$HOME/.hermes}"
[ -d "$H" ] || { echo "✘ $H 不存在，先装好 Hermes"; exit 2; }

echo "· 目标：$H"

# config
if [ -f "$H/config.yaml" ]; then
  cp "$H/config.yaml" "$H/config.yaml.bak.$(date +%Y%m%d%H%M%S)"
fi
cp "$REPO/config/config.yaml" "$H/config.yaml"
echo "✔ config.yaml"

# systemd unit (user scope)
if [ -f "$REPO/config/hermes-gateway.service" ]; then
  mkdir -p "$HOME/.config/systemd/user"
  cp "$REPO/config/hermes-gateway.service" "$HOME/.config/systemd/user/"
  systemctl --user daemon-reload 2>/dev/null && echo "✔ systemd 单元（需 enable --now）"
fi

# patches
mkdir -p "$H/patches"
cp -a "$REPO/patches/." "$H/patches/"
chmod +x "$H/patches/apply_patches.sh" 2>/dev/null
echo "✔ patches（下一步手工执行 apply_patches.sh）"

# skills / plugins
mkdir -p "$H/skills" "$H/plugins"
cp -a "$REPO/skills/." "$H/skills/"
for p in "$REPO"/plugins/*/; do
  [ -d "$p" ] || continue
  cp -a "$p" "$H/plugins/"
done
echo "✔ skills / plugins"

# memory: never clobber a non-empty existing memory without a backup
mkdir -p "$H/memories"
for f in MEMORY.md USER.md changes.jsonl; do
  src="$REPO/memories/$f"
  [ -f "$src" ] || continue
  if [ -s "$H/memories/$f" ]; then
    cp "$H/memories/$f" "$H/memories/$f.bak.$(date +%Y%m%d%H%M%S)"
  fi
  cp "$src" "$H/memories/$f"
done
[ -d "$REPO/memories/tools" ] && cp -a "$REPO/memories/tools/." "$H/memories/tools/" 2>/dev/null
echo "✔ memories"

# cron definitions
if [ -f "$REPO/cron/jobs.json" ]; then
  cp "$REPO/cron/jobs.json" "$H/cron/jobs.json"
  echo "✔ cron/jobs.json"
fi

# secrets: report missing keys instead of writing anything
if [ -f "$REPO/config/secrets.example.env" ]; then
  missing=0
  while IFS='=' read -r k _; do
    [ -n "$k" ] || continue
    grep -q "^${k}=" "$H/.env" 2>/dev/null || { echo "  ! 缺 $k"; missing=$((missing+1)); }
  done < "$REPO/config/secrets.example.env"
  echo "✔ .env 检查：缺 $missing 项（需手工填真实值）"
fi

cat <<'EOF'

下一步：
  1. 填 ~/.hermes/.env（键名见 config/secrets.example.env）
  2. $HOME/.hermes/patches/apply_patches.sh
  3. systemctl --user enable --now hermes-gateway
  4. hermes gateway status
EOF
