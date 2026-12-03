#!/usr/bin/env python3
"""bioctl — 命令行改 bio（USER.md）。所有写操作都走 biolib，规则不重复实现。

用法:
  bioctl.py show                     看当前 bio + 用量
  bioctl.py check                    只校验（是否会超限/触敏感）
  bioctl.py path                     bio 文件路径
  bioctl.py set FILE                 用文件内容整体替换
  bioctl.py edit N "新文本"           改第 N 条（序号从 1 开始，见 show）
  bioctl.py add "新条目"              追加一条（放末尾）
  bioctl.py rm N                     删第 N 条
  bioctl.py restore <备份路径>        从备份恢复
  bioctl.py backups                  列出可用备份
  bioctl.py mode                     看当前记忆模式
  bioctl.py mode readonly [分钟]      设为只读（可带自动恢复分钟数）
  bioctl.py mode off 120             关 120 分钟，到时自动回 normal
  bioctl.py mode normal              恢复正常

退出码：0 成功 / 1 被规则拒绝 / 2 参数错误。
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import biolib  # noqa: E402


def _print_usage() -> None:
    u = biolib.usage()
    print(f"用量：{u['chars']:,}/{u['limit']:,} 字符（{u['pct']}%），余 {u['remaining']:,}")


def cmd_show() -> int:
    text = biolib.read_normalized()
    items = biolib.entries(text)
    print(f"# bio  {biolib.bio_path()}")
    _print_usage()
    print(f"模式：{biolib.mode()}")
    print(f"条目：{len(items)}\n")
    for i, entry in enumerate(items, 1):
        print(f"{i:>2}. {entry}")
    return 0


def cmd_check() -> int:
    text = biolib.read_normalized()
    problems = []
    if hit := biolib.sensitive_refusal(text):
        problems.append(f"敏感内容：{hit}")
    if threat := biolib._threat(text):
        problems.append(f"注入检测：{threat}")
    over = biolib.char_count(text) - biolib.limit()
    if over > 0:
        problems.append(f"超限 {over} 字符")
    _print_usage()
    if problems:
        for p in problems:
            print(f"✘ {p}")
        return 1
    print("✔ 校验通过")
    return 0


def _report(result: dict) -> int:
    if result.get("success"):
        u = result.get("usage") or {}
        print(f"✔ 已写入：{u.get('chars', '?')}/{u.get('limit', '?')} 字符，{result.get('entries', '?')} 条")
        if result.get("backup"):
            print(f"  备份：{result['backup']}")
        return 0
    print(f"✘ {result.get('error')}")
    return 1


def cmd_set(path: str) -> int:
    return _report(biolib.write(Path(path).expanduser().read_text(encoding="utf-8"), reason="bioctl:set"))


def cmd_edit(index: str, new_text: str) -> int:
    items = biolib.entries(biolib.read_normalized())
    try:
        n = int(index)
    except ValueError:
        print("✘ 序号必须是整数")
        return 2
    if not 1 <= n <= len(items):
        print(f"✘ 序号超出范围（1..{len(items)}）")
        return 2
    items[n - 1] = new_text
    return _report(biolib.write("\n§\n".join(items), reason=f"bioctl:edit#{n}"))


def cmd_add(text: str) -> int:
    items = biolib.entries(biolib.read_normalized()) + [text]
    return _report(biolib.write("\n§\n".join(items), reason="bioctl:add"))


def cmd_rm(index: str) -> int:
    items = biolib.entries(biolib.read_normalized())
    try:
        n = int(index)
    except ValueError:
        print("✘ 序号必须是整数")
        return 2
    if not 1 <= n <= len(items):
        print(f"✘ 序号超出范围（1..{len(items)}）")
        return 2
    removed = items.pop(n - 1)
    rc = _report(biolib.write("\n§\n".join(items), reason=f"bioctl:rm#{n}"))
    if rc == 0:
        print(f"  已删除：{removed[:60]}")
    return rc


def cmd_backups() -> int:
    files = sorted(biolib.BACKUPS.glob("USER-*.md"), reverse=True)
    if not files:
        print("（暂无备份）")
        return 0
    for f in files:
        print(f"{f.name}  {f.stat().st_size} B")
    return 0


def cmd_mode(args: list[str]) -> int:
    if not args:
        detail = biolib.mode_detail()
        print(json.dumps(detail, ensure_ascii=False, indent=2))
        return 0
    value = args[0]
    minutes = None
    if len(args) > 1:
        try:
            minutes = int(args[1])
        except ValueError:
            print("✘ 分钟数必须是整数")
            return 2
    try:
        detail = biolib.set_mode(value, minutes)
    except ValueError as exc:
        print(f"✘ {exc}")
        return 2
    print(f"✔ 模式 = {detail['_effective']}")
    if detail.get("until_human"):
        print(f"  自动恢复于 {detail['until_human']}")
    return 0


def main(argv: list[str]) -> int:
    if len(argv) < 2:
        print(__doc__)
        return 2
    cmd, rest = argv[1], argv[2:]
    try:
        if cmd == "show":
            return cmd_show()
        if cmd == "check":
            return cmd_check()
        if cmd == "path":
            print(biolib.bio_path())
            return 0
        if cmd == "set" and len(rest) == 1:
            return cmd_set(rest[0])
        if cmd == "edit" and len(rest) == 2:
            return cmd_edit(rest[0], rest[1])
        if cmd == "add" and len(rest) == 1:
            return cmd_add(rest[0])
        if cmd == "rm" and len(rest) == 1:
            return cmd_rm(rest[0])
        if cmd == "restore" and len(rest) == 1:
            return _report(biolib.restore(rest[0]))
        if cmd == "backups":
            return cmd_backups()
        if cmd == "mode":
            return cmd_mode(rest)
    except FileNotFoundError as exc:
        print(f"✘ 文件不存在：{exc}")
        return 2
    print(__doc__)
    return 2


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
