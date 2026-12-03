#!/usr/bin/env bash
# Re-apply local patches after `hermes update` / `hermes plugins update`.
#
# 两类补丁，目标目录不同，不能混着打：
#   ~/.hermes/patches/*.patch       → Hermes 源码树（$HERMES_REPO）
#   0002-mem0-*.patch               → mem0 插件目录（profile 优先，其次全局）
#
# 为什么存在：`hermes update` 在 git checkout 上先 autostash 再 pull，冲突时 reset --hard
# 并把 stash 搁置，本地改动会从运行代码里静默消失。这里是幂等的重打步骤：
# 已在树上就跳过，绝不重复打，也不留半打的树或 .rej。
set -uo pipefail

REPO="${HERMES_REPO:-/home/ubuntu/.hermes/hermes-agent}"
PDIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

# mem0 插件目录：profile 优先，其次全局
PLUGIN_MEM0=""
for d in "${HERMES_HOME:-$HOME/.hermes}/plugins/mem0" "$HOME/.hermes/plugins/mem0" "$HOME"/.hermes/profiles/*/plugins/mem0; do
  [ -d "$d" ] && { PLUGIN_MEM0="$d"; break; }
done

rc=0; applied=0; skipped=0; failed=0

apply_repo_patch() {  # $1=补丁
  local p="$1" name
  name="$(basename "$p")"
  [ -d "$REPO" ] || { echo "✘ 仓库不存在: $REPO"; failed=$((failed+1)); rc=1; return; }
  if git -C "$REPO" apply --reverse --check "$p" >/dev/null 2>&1; then
    echo "· $name 已在树上，跳过"
    skipped=$((skipped+1)); return
  fi
  if git -C "$REPO" apply --check "$p" >/dev/null 2>&1 && git -C "$REPO" apply --whitespace=nowarn "$p" >/dev/null 2>&1; then
    echo "✔ $name 应用成功（git apply）"
    applied=$((applied+1)); return
  fi
  # dry-run first: `patch` can half-apply a file and leave .rej litter behind on a mismatch.
  if patch -d "$REPO" -p1 --forward --batch --dry-run --no-backup-if-mismatch <"$p" >/dev/null 2>&1 &&
     patch -d "$REPO" -p1 --forward --batch --no-backup-if-mismatch <"$p" >/dev/null 2>&1; then
    echo "✔ $name 应用成功（patch -p1，带偏移）"
    applied=$((applied+1)); return
  fi
  echo "✘ $name 应用失败：上游改动太大，需要手工重做"
  failed=$((failed+1)); rc=1
}

apply_plugin_patch() {  # $1=补丁
  local p="$1" name
  name="$(basename "$p")"
  if [ -z "$PLUGIN_MEM0" ]; then
    echo "! $name 跳过：没找到 mem0 插件目录"
    return
  fi
  if patch -d "$PLUGIN_MEM0" -p1 --forward --batch --dry-run --no-backup-if-mismatch <"$p" >/dev/null 2>&1; then
    if patch -d "$PLUGIN_MEM0" -p1 --forward --batch --no-backup-if-mismatch <"$p" >/dev/null 2>&1; then
      echo "✔ $name 应用成功（mem0 插件）"
      applied=$((applied+1)); return
    fi
  fi
  if patch -d "$PLUGIN_MEM0" -p1 -R --forward --batch --dry-run --no-backup-if-mismatch <"$p" >/dev/null 2>&1; then
    echo "· $name 已在插件里，跳过"
    skipped=$((skipped+1)); return
  fi
  echo "✘ $name 应用失败：插件上游改动太大，需要手工重做（原件在 *.orig-*）"
  failed=$((failed+1)); rc=1
}

for p in "$PDIR"/*.patch; do
  [ -e "$p" ] || continue
  case "$(basename "$p")" in
    0002-mem0-*) apply_plugin_patch "$p" ;;
    *)           apply_repo_patch "$p" ;;
  esac
done

# 一棵编译不过的树比缺补丁更糟，所以闸门看语法不看意图。
if ! python3 -m compileall -q "$REPO/gateway/run_agent_cache.py" >/dev/null 2>&1; then
  echo "✘ Hermes 侧语法校验失败：检查 git status 与 git diff"
  rc=1
fi
if [ -n "$PLUGIN_MEM0" ] && ! python3 -m compileall -q "$PLUGIN_MEM0/__init__.py" "$PLUGIN_MEM0/_backend.py" >/dev/null 2>&1; then
  echo "✘ mem0 插件语法校验失败：$PLUGIN_MEM0"
  rc=1
fi

echo "补丁结果：应用 $applied / 跳过 $skipped / 失败 $failed"
if [ "$failed" -ne 0 ]; then
  echo "回滚：git -C $REPO checkout -- <失败补丁涉及的文件>；插件用 .orig-1.3.0 备份还原"
fi
exit "$rc"
