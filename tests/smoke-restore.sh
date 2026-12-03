#!/usr/bin/env bash
# 冒烟测试：在隔离的 HOME/HERMES_HOME 里跑一遍 restore.sh，断言关键产物都在。
#
# 为什么要有它：restore.sh 跑错会毁掉一台机器的配置，而它此前零测试。
# 这个脚本只碰临时目录，不接触真实 ~/.hermes，也不启停任何服务。
#
# 用法：bash tests/smoke-restore.sh
# 退出码：0 全通过 / 1 有断言失败
set -uo pipefail

REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
TMP="$(mktemp -d "${TMPDIR:-/tmp}/restore-smoke.XXXXXX")"
trap 'rm -rf "$TMP"' EXIT

fail=0
check() {  # check <描述> <命令...>
  local what="$1"; shift
  if "$@" >/dev/null 2>&1; then printf '  ✔ %s\n' "$what"; else printf '  ✘ %s\n' "$what"; fail=$((fail+1)); fi
}

echo "== 准备隔离环境 =="
mkdir -p "$TMP/.hermes/profiles/p1/memories" "$TMP/.hermes/profiles/p1/skills" \
         "$TMP/.hermes/profiles/p1/plugins" "$TMP/.config/systemd/user"
printf 'model:\n  default: x\n_config_version: 52\n' > "$TMP/.hermes/config.yaml"
printf 'PROBE=1\n' > "$TMP/.hermes/.env"
printf '旧记忆\n' > "$TMP/.hermes/profiles/p1/memories/MEMORY.md"
echo "  沙箱：$TMP"

echo "== 执行 restore.sh =="
if HOME="$TMP" HERMES_HOME="$TMP/.hermes" PATH="$PATH" bash "$REPO/restore.sh" >"$TMP/run.log" 2>&1; then
  echo "  退出码 0"
else
  echo "  退出码非 0 —— 见 $TMP/run.log 尾部"
  tail -15 "$TMP/run.log" | sed 's/^/    /'
  fail=$((fail+1))
fi
echo "  输出前 12 行："; head -12 "$TMP/run.log" | sed 's/^/    /'

P="$TMP/.hermes/profiles/p1"
echo "== 断言 =="
check "memory/ 工具链已落位（≥7 个 .py）" bash -c "[ \$(ls '$P/memory'/*.py 2>/dev/null | wc -l) -ge 7 ]"
check "memory_sync.py 存在"      test -f "$P/memory/memory_sync.py"
check "dream_input.py 可执行"    test -x "$P/memory/dream_input.py"
check "mem0.json 已生成"         test -f "$P/mem0.json"
check "mem0.json 无真实密钥"     bash -c "! grep -q 'github_pat\|sk-[A-Za-z0-9]\{20,\}' '$P/mem0.json'"
check "记忆已覆盖（非旧内容）"   bash -c "! grep -qx '旧记忆' '$P/memories/MEMORY.md'"
check "旧记忆有备份"             bash -c "ls '$P/memories/MEMORY.md.bak.'* >/dev/null 2>&1"
check "技能已合并（≥40 个 SKILL.md）" bash -c "[ \$(find '$P/skills' -name SKILL.md | wc -l) -ge 40 ]"
check "插件 bio 已落位"          test -d "$P/plugins/bio"
check "现役插件未被覆盖"         bash -c "[ ! -d '$P/plugins/lightclawbot' ] && [ ! -d '$P/plugins/weixinpay' ]"
check "补丁已落位"               test -f "$TMP/.hermes/patches/apply_patches.sh"
check "0.21 专用补丁未混入"      bash -c "[ ! -f '$TMP/.hermes/patches/0002-mem0-suite.patch' ]"
check "cron 任务已暂停"          bash -c "python3 -c \"import json;d=json.load(open('$TMP/.hermes/cron/jobs.json'));assert all(not j['enabled'] for j in d['jobs'])\""
check "cron 投递改为 local"      bash -c "python3 -c \"import json;d=json.load(open('$TMP/.hermes/cron/jobs.json'));assert all(j['deliver']=='local' for j in d['jobs'])\""
check "备份已生成"               bash -c "ls '$TMP'/hermes-restore-backup-*.tar.gz >/dev/null 2>&1"

echo
if [ "$fail" -eq 0 ]; then
  echo "✔ 冒烟测试全部通过"
else
  echo "✘ $fail 项失败"
fi
exit $([ "$fail" -eq 0 ] && echo 0 || echo 1)
