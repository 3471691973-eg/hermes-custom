#!/usr/bin/env bash
# Re-apply Hermes local patches after `hermes update`.
#
# Why this exists: the install is a git checkout on `main`, so the updater autostashes the working
# tree, pulls, and on a conflict resets the tree and parks the stash — local fixes silently disappear
# from the running code. This script is the idempotent re-apply step, so a patch already in the tree
# is skipped rather than applied twice.
set -uo pipefail

REPO="${HERMES_REPO:-/home/ubuntu/.hermes/hermes-agent}"
PDIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$REPO" 2>/dev/null || { echo "✘ 仓库不存在: $REPO"; exit 2; }

rc=0; applied=0; skipped=0; failed=0
for p in "$PDIR"/*.patch; do
  [ -e "$p" ] || continue
  name="$(basename "$p")"
  if git apply --reverse --check "$p" >/dev/null 2>&1; then
    echo "· $name 已在树上，跳过"
    skipped=$((skipped+1)); continue
  fi
  if git apply --check "$p" >/dev/null 2>&1 && git apply --whitespace=nowarn "$p" >/dev/null 2>&1; then
    echo "✔ $name 应用成功（git apply）"
    applied=$((applied+1)); continue
  fi
  # dry-run first: `patch` can half-apply a file and leave .rej litter behind on a mismatch.
  if patch -p1 --forward --batch --dry-run --no-backup-if-mismatch <"$p" >/dev/null 2>&1 &&
     patch -p1 --forward --batch --no-backup-if-mismatch <"$p" >/dev/null 2>&1; then
    echo "✔ $name 应用成功（patch -p1，带偏移）"
    applied=$((applied+1)); continue
  fi
  echo "✘ $name 应用失败：上游改动太大，需要手工重做"
  failed=$((failed+1)); rc=1
done

# A tree that no longer compiles is worse than a missing patch, so gate on syntax, not on intent.
if ! python3 -m compileall -q plugins/memory/mem0/_backend.py gateway/run_agent_cache.py >/dev/null 2>&1; then
  echo "✘ 语法校验失败：检查 git status 与 git diff"
  rc=1
fi

echo "补丁结果：应用 $applied / 跳过 $skipped / 失败 $failed"
if [ "$failed" -ne 0 ]; then
  echo "回滚：git -C $REPO checkout -- <失败补丁涉及的文件>"
fi
exit "$rc"
