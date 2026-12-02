# >>> hermes local patches >>>
# `hermes update` autostashes the working tree and discards the stash on conflict, which silently
# drops the local patches in ~/.hermes/patches. Re-apply them right after an update; the script is
# idempotent and refuses (exit 1) rather than leaving a half-patched tree.
hermes() {
  command hermes "$@"; local rc=$?
  case "${1:-}" in
    update) "$HOME/.hermes/patches/apply_patches.sh" ;;
  esac
  return $rc
}
# <<< hermes local patches <<<
