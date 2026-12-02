#!/usr/bin/env python3
"""memctl — 长期记忆容量检查 / 变更追踪 / 快照与恢复（只读优先，仅用标准库）。

设计约束：
  * 字符统计与 Hermes 完全一致：entries = raw.split("\\n§\\n") 逐条 strip、去空，
    chars = len("\\n§\\n".join(entries))；上限读 config.yaml 的 memory_char_limit /
    user_char_limit（tools/memory_tool_store.py:23,220-224 的同一算法）。
  * status 只读：只 open(..., "r")，不写、不锁、不删、不调用模型。
  * 变更日志 JSONL 追加 + flock，只在真实验证通过后写；哈希不符 → 拒绝记录。
  * 恢复默认 dry-run；写盘必须显式 --apply，且写生产目录还要 --allow-production。

退出码（status/check）：0 <70% · 10 ≥70% · 20 ≥80% · 30 ≥90% · 40 ≥100%
"""

import argparse
import hashlib
import json
import os
import re
import shutil
import sys
from datetime import datetime
from pathlib import Path

HOME = Path.home()
HERMES = HOME / ".hermes"
MEM_DIR = HERMES / "memories"
CONFIG = HERMES / "config.yaml"
CHANGES = MEM_DIR / "changes.jsonl"
BACKUP_DIR = MEM_DIR / "backup"
SKILLS = HERMES / "skills"
OPS_SKILL = SKILLS / "personal" / "private-assistant-ops" / "SKILL.md"
LOG_FILES = [HERMES / "logs" / "agent.log", HERMES / "logs" / "errors.log"]
DELIM = "\n§\n"
PROD_FILES = {"MEMORY.md": "memory_char_limit", "USER.md": "user_char_limit"}
THRESHOLDS = [(100, 40), (90, 30), (80, 20), (70, 10)]


# ---------------------------------------------------------------- 基础工具
def sha256_bytes(b):
    return hashlib.sha256(b).hexdigest()


def sha256_file(p):
    return sha256_bytes(Path(p).read_bytes())


def read_text(p):
    p = Path(p)
    if not p.exists():
        return ""
    return p.read_text(encoding="utf-8-sig")


def parse_entries(p):
    """与 MemoryStore._parse_entries 一致：按完整分隔符切分、strip、去空。"""
    return [e for e in (x.strip() for x in read_text(p).split(DELIM)) if e]


def char_count(p):
    return len(DELIM.join(parse_entries(p)))


def read_limits(cfg=CONFIG):
    lim = {"memory_char_limit": 2200, "user_char_limit": 1375}
    if Path(cfg).exists():
        for line in read_text(cfg).splitlines():
            m = re.match(r"\s*(memory_char_limit|user_char_limit)\s*:\s*(\d+)", line)
            if m:
                lim[m.group(1)] = int(m.group(2))
    return lim


def pct(cur, lim):
    return min(100, int(cur / lim * 100)) if lim > 0 else 0


def ts_now():
    return datetime.now().astimezone().strftime("%Y-%m-%d %H:%M:%S%z")


def resolve_file(name, mem_dir=MEM_DIR):
    p = Path(str(name)).expanduser()
    return p if p.is_absolute() else Path(mem_dir) / p


# ---------------------------------------------------------------- 变更日志
def last_records(log=CHANGES):
    """每个文件最近一条 after_sha256。"""
    out = {}
    if not Path(log).exists():
        return out
    for line in read_text(log).splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            rec = json.loads(line)
        except json.JSONDecodeError:
            continue
        if rec.get("after_sha256"):
            out[rec.get("file")] = rec
    return out


def append_record(rec, log=CHANGES):
    """单行原子追加：flock 排他 + 一次 write + fsync。"""
    import fcntl

    log = Path(log)
    log.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    line = json.dumps(rec, ensure_ascii=False, sort_keys=False) + "\n"
    fd = os.open(log, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        # 序号在锁内确定，避免并发下重复编号
        with open(log, "r", encoding="utf-8") as fh:
            rec["seq"] = sum(1 for l in fh if l.strip()) + 1
        line = json.dumps(rec, ensure_ascii=False, sort_keys=False) + "\n"
        os.write(fd, line.encode("utf-8"))
        os.fsync(fd)
    finally:
        fcntl.flock(fd, fcntl.LOCK_UN)
        os.close(fd)
    return rec["seq"]


# ---------------------------------------------------------------- status
def scan_projects():
    rows = []
    root = SKILLS / "projects"
    if not root.exists():
        return rows
    for skill in sorted(p for p in root.iterdir() if p.is_dir()):
        refs = skill / "references"
        row = {"project": skill.name, "files": 0, "chars": 0, "empty": [], "dup_ids": []}
        files = [refs / "state.md", refs / "decisions.md"]
        files += sorted((refs / "archive").glob("*.md")) if (refs / "archive").exists() else []
        seen = {}
        defined = set()
        for f in files:
            if not f.exists():
                row["empty"].append(f"{f.name}(缺失)")
                continue
            row["files"] += 1
            txt = read_text(f)
            row["chars"] += len(txt)
            if not txt.strip():
                row["empty"].append(f.name)
            for m in re.finditer(r"(?m)^#{1,6}\s+((?:AR|D)-\d{4}-\d{2}-\d{3})\b", txt):
                seen.setdefault(m.group(1), []).append(f.name)
                defined.add(m.group(1))
        row["dup_ids"] = sorted(k for k, v in seen.items() if len(v) > 1)
        # 状态文件里引用但档案中并不存在的编号
        missing = set()
        for f in [refs / "state.md", refs / "decisions.md"]:
            if f.exists():
                for m in re.finditer(r"\b(?:AR|D)-\d{4}-\d{2}-\d{3}\b", read_text(f)):
                    if m.group(0) not in defined:
                        missing.add(m.group(0))
        row["dangling_ids"] = sorted(missing)
        rows.append(row)
    return rows


def scan_refs(entries):
    """记忆条目里引用的本地路径，检查是否真实存在。"""
    broken = []
    pat = re.compile(r"(?:~/\.hermes|/home/[\w.-]+/\.hermes|skills|memories)/[\w./-]+")
    for e in entries:
        for m in pat.finditer(e):
            tok = m.group(0).rstrip(".)，,；;")
            path = Path(tok.replace("~", str(HOME), 1)) if tok.startswith("~") else (
                HOME / ".hermes" / tok if not tok.startswith("/") else Path(tok))
            if not path.exists():
                broken.append(f"{tok} ← {e[:38]}…")
    return broken


def scan_rejections():
    """只在存在可靠日志时检查：内存写入被硬上限拒绝的记录。"""
    hits = []
    for lf in LOG_FILES:
        if not lf.exists():
            continue
        try:
            with open(lf, "rb") as fh:
                fh.seek(0, os.SEEK_END)
                size = fh.tell()
                fh.seek(max(0, size - 2_000_000))
                tail = fh.read().decode("utf-8", "replace")
        except OSError:
            continue
        for line in tail.splitlines():
            if "would exceed the limit" in line or "exceeds its char limit on load" in line:
                hits.append(line.strip()[:180])
    return hits[-5:]


def cmd_status(args):
    mem_dir = Path(args.memory_dir)
    lim = read_limits(args.config)
    checks, findings, actions = [], [], []
    level = 0

    for name, limit_key in PROD_FILES.items():
        p = mem_dir / name
        entries = parse_entries(p)
        chars = len(DELIM.join(entries))
        limit = lim[limit_key]
        p_pct = pct(chars, limit)
        raw_bytes = p.stat().st_size if p.exists() else 0
        checks.append({
            "file": str(p), "exists": p.exists(), "entries": len(entries),
            "chars": chars, "limit": limit, "pct": p_pct, "bytes_utf8": raw_bytes,
            "sha256": sha256_file(p) if p.exists() else None,
        })
        for th, code in THRESHOLDS:
            if p_pct >= th:
                level = max(level, code)
                break
        if p_pct >= 70:
            findings.append(f"{name} 占用 {p_pct}%（{chars:,}/{limit:,} 字符）")
            if p_pct >= 100:
                actions.append(f"{name}：已达/超硬上限，任何新增都会被拒绝 → 先合并、下沉到项目 references/、归档，再写")
            elif p_pct >= 90:
                actions.append(f"{name}：先完成一次整理（去重 + 下沉）再考虑新增非必要条目")
            elif p_pct >= 80:
                actions.append(f"{name}：优先整理；把项目细节下沉到 state/decisions/archive")
            else:
                actions.append(f"{name}：扫一遍重复/过时条目，合并近似项")

    projects = scan_projects()
    all_entries = parse_entries(mem_dir / "MEMORY.md") + parse_entries(mem_dir / "USER.md")
    broken = scan_refs(all_entries)
    if broken:
        findings.append(f"引用路径失效 {len(broken)} 处")
        actions.append("修正或删除失效引用：" + "；".join(broken[:3]))
    dups = {}
    for e in all_entries:
        dups[e] = dups.get(e, 0) + 1
    exact_dups = [e for e, n in dups.items() if n > 1]
    if exact_dups:
        findings.append(f"完全重复条目 {len(exact_dups)} 条")
        actions.append("合并重复条目：" + "；".join(d[:30] for d in exact_dups[:3]))
    for row in projects:
        if row["empty"]:
            findings.append(f"{row['project']} 空缺文件：{', '.join(row['empty'])}")
        if row["dup_ids"]:
            findings.append(f"{row['project']} 编号重复定义：{', '.join(row['dup_ids'][:5])}")
        if row.get("dangling_ids"):
            findings.append(f"{row['project']} 引用了不存在的编号：{', '.join(row['dangling_ids'][:5])}")

    rejections = scan_rejections()
    drift = []
    for name in PROD_FILES:
        p = mem_dir / name
        rec = last_records(args.log).get(name)
        if p.exists() and rec and rec.get("after_sha256") != sha256_file(p):
            drift.append(f"{name} 与最近一条记录不符（记录 {rec['after_sha256'][:12]}… ≠ 当前 {sha256_file(p)[:12]}…）")
    if drift:
        findings.append("存在未记录的变更：" + "；".join(drift))
        actions.append("用 memctl record 补记，或由 memctl restore --apply 回滚（需授权）")

    payload = {
        "generated_at": ts_now(), "level": level,
        "checks": checks, "projects": projects,
        "findings": findings, "actions": actions,
        "broken_refs": broken, "duplicate_entries": exact_dups,
        "recent_rejections": rejections, "unlogged_drift": drift,
        "read_only": True,
    }
    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        print(f"记忆容量报告 {payload['generated_at']}")
        for c in checks:
            state = "OK" if c["exists"] else "缺失"
            print(f"  {Path(c['file']).name:10s} {c['chars']:>5,}/{c['limit']:<5,} 字符  {c['pct']:>3}%  "
                  f"{c['entries']:>2} 条  {c['bytes_utf8']:>5} 字节  [{state}]")
        tot = sum(r["files"] for r in projects)
        tot_c = sum(r["chars"] for r in projects)
        print(f"  项目档案 {len(projects)} 个 / {tot} 文件 / {tot_c:,} 字符")
        print(f"  最近拒绝记录：{len(rejections)} 条（日志可读时）")
        print("\n检查发现：")
        for f in findings or ["未发现重复、失效引用、空缺文件或未记录变更"]:
            print(f"  - {f}")
        print("\n建议操作：")
        for a in actions or ["无需动作"]:
            print(f"  - {a}")
        if level:
            print(f"\n阈值等级：{dict((c, t) for t, c in THRESHOLDS).get(level, level)}% 档")
    return level


# ---------------------------------------------------------------- record / log
def cmd_record(args):
    if args.type == "note":
        rec = {"time": ts_now(), "file": str(args.file), "type": "note", "reason": args.reason,
               "before_sha256": None, "after_sha256": None, "backup": None,
               "backed_up": False, "verified": True}
        append_record(rec, args.log)
        print(f"已记录注解 #{rec['seq']} {args.file}: {args.reason[:60]}")
        return 0
    p = resolve_file(args.file, args.memory_dir)
    if not p.exists():
        print(f"拒绝记录：{p} 不存在（未发生的变更不得写入日志）", file=sys.stderr)
        return 3
    after = sha256_file(p)
    if args.after and args.after != after:
        print(f"拒绝记录：--after {args.after[:12]}… 与磁盘实际 {after[:12]}… 不符", file=sys.stderr)
        return 3
    if args.expected and args.expected != after:
        print(f"拒绝记录：期望校验和 {args.expected[:12]}… ≠ 实际 {after[:12]}…（写入可能未生效）", file=sys.stderr)
        return 3
    fname = p.name if p.parent == Path(args.memory_dir) else str(p)
    prev = last_records(args.log).get(fname)
    before = args.before or (prev or {}).get("after_sha256")
    if args.type not in ("baseline", "add") and not before:
        print("拒绝记录：缺少变更前哈希，且无历史记录可继承 —— 无法证明这是可追溯的变更", file=sys.stderr)
        return 3
    if args.type not in ("baseline", "add") and before == after:
        print("拒绝记录：前后哈希相同，内容未变化（计划不算变更）", file=sys.stderr)
        return 3
    rec = {
        "time": ts_now(), "file": fname, "type": args.type,
        "reason": args.reason, "before_sha256": before, "after_sha256": after,
        "backup": args.backup, "backed_up": bool(args.backup),
        "verified": bool(args.verified),
    }
    append_record(rec, args.log)
    print(f"已记录 #{rec['seq']} {fname} [{args.type}] {str(before)[:12]}… → {after[:12]}…")
    return 0


def cmd_log(args):
    rows = [json.loads(l) for l in read_text(args.log).splitlines() if l.strip()] if Path(args.log).exists() else []
    rows = rows[-args.limit:]
    if not rows:
        print("变更日志为空或无记录")
        return 0
    for r in rows:
        print(f"#{r.get('seq')} {r.get('time')} {r.get('type'):8s} {r.get('file')} "
              f"{(r.get('before_sha256') or '-')[:8]}→{(r.get('after_sha256') or '-')[:8]} "
              f"backup={'Y' if r.get('backed_up') else 'N'} verified={'Y' if r.get('verified') else 'N'} "
              f"| {r.get('reason','')[:60]}")
    return 0


def cmd_drift(args):
    bad = 0
    for name in PROD_FILES:
        p = Path(args.memory_dir) / name
        rec = last_records(args.log).get(name)
        if not p.exists():
            continue
        cur = sha256_file(p)
        if rec is None:
            print(f"未追踪：{name} 无任何记录")
            bad += 1
        elif rec.get("after_sha256") != cur:
            print(f"未记录变更：{name} {rec['after_sha256'][:12]}… → {cur[:12]}…")
            bad += 1
        else:
            print(f"一致：{name} {cur[:12]}…")
    return 1 if bad else 0


# ---------------------------------------------------------------- 快照 / 校验
def cmd_snapshot(args):
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    dst = BACKUP_DIR / f"snapshot-{stamp}-{args.label}"
    dst.mkdir(mode=0o700, parents=True, exist_ok=False)
    picked = []
    for src in [Path(args.memory_dir) / "MEMORY.md", Path(args.memory_dir) / "USER.md",
                Path(args.log), OPS_SKILL]:
        if src.exists():
            target = dst / src.name
            shutil.copy2(src, target)
            os.chmod(target, 0o600)
            picked.append(target)
    lines = [f"{sha256_file(f)}  ./{f.name}" for f in sorted(picked, key=lambda x: x.name)]
    man = dst / "MANIFEST.sha256"
    man.write_text("\n".join(lines) + "\n", encoding="utf-8")
    os.chmod(man, 0o600)
    os.chmod(dst, 0o700)
    print(f"快照 {dst}")
    print("\n".join(lines))
    return 0


def cmd_verify(args):
    d = Path(args.snapshot)
    man = d / "MANIFEST.sha256"
    if not man.exists():
        print(f"缺少 MANIFEST.sha256：{d}", file=sys.stderr)
        return 3
    bad, ok = [], 0
    for line in read_text(man).splitlines():
        if not line.strip():
            continue
        digest, _, rel = line.partition("  ")
        f = d / rel.lstrip("./")
        if not f.exists():
            bad.append(f"{rel} 缺失")
        elif sha256_file(f) != digest:
            bad.append(f"{rel} 哈希不符")
        else:
            ok += 1
    print(f"MANIFEST 校验：{ok} 个文件通过，{len(bad)} 个问题")
    for b in bad:
        print(f"  - {b}")
    return 1 if bad else 0


# ---------------------------------------------------------------- 恢复
def cmd_restore(args):
    src_dir = Path(args.snapshot)
    man = src_dir / "MANIFEST.sha256"
    key = f"./{args.file}"
    digest = None
    for line in read_text(man).splitlines():
        d, _, rel = line.partition("  ")
        if rel == key:
            digest = d
    if digest is None:
        print(f"快照中无 {args.file}，或 MANIFEST 不可读", file=sys.stderr)
        return 3
    src = src_dir / args.file
    if not src.exists() or sha256_file(src) != digest:
        print(f"源文件缺失或哈希不符（期望 {digest[:12]}…），拒绝恢复", file=sys.stderr)
        return 3
    dest_dir = Path(args.to)
    dest = dest_dir / args.file
    target_is_prod = dest_dir.resolve() == Path(args.memory_dir).resolve()
    print(f"恢复计划（{'APPLY' if args.apply else 'DRY-RUN'}）")
    print(f"  源      : {src}  sha256={digest[:16]}…  已验证")
    print(f"  目标目录: {dest_dir}{'  ← 生产记忆目录' if target_is_prod else '  (隔离)'}")
    print(f"  目标文件: {dest}{'  [已存在，将被替换]' if dest.exists() else '  [新建]'}")
    if dest.exists():
        print(f"  现有内容: sha256={sha256_file(dest)[:16]}…  {len(parse_entries(dest))} 条 / "
              f"{len(DELIM.join(parse_entries(dest))):,} 字符")
    print(f"  影响范围: 仅 {dest.name}；其他文件不动")
    if not args.apply:
        print("未写入任何文件（dry-run）。确认无误后加 --apply。")
        return 0
    if target_is_prod and not args.allow_production:
        print("拒绝写入生产目录：需要 --allow-production，并先 memctl snapshot。", file=sys.stderr)
        return 3
    dest_dir.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(dest.suffix + ".restore-tmp")
    shutil.copyfile(src, tmp)
    os.chmod(tmp, 0o600)
    os.replace(tmp, dest)
    now = sha256_file(dest)
    print(f"已写入 {dest}  sha256={now[:16]}…  校验：{'一致' if now == digest else '不一致！'}")
    return 0 if now == digest else 3


# ---------------------------------------------------------------- CLI
def main(argv=None):
    ap = argparse.ArgumentParser(prog="memctl", description="Hermes 长期记忆容量检查 / 变更追踪 / 快照恢复")
    ap.add_argument("--memory-dir", default=str(MEM_DIR))
    ap.add_argument("--config", default=str(CONFIG))
    ap.add_argument("--log", default=str(CHANGES))
    sub = ap.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("status", aliases=["check"], help="只读容量与健康检查")
    s.add_argument("--json", action="store_true")
    s.set_defaults(func=cmd_status)

    r = sub.add_parser("record", help="追加一条已发生并已验证的变更")
    r.add_argument("--file", required=True)
    r.add_argument("--reason", required=True)
    r.add_argument("--type", default="modify", choices=["modify", "add", "archive", "restore", "baseline", "note"])
    r.add_argument("--before")
    r.add_argument("--after")
    r.add_argument("--expected", help="写入前声明的目标哈希；与磁盘不符则拒绝记录")
    r.add_argument("--backup")
    r.add_argument("--verified", action="store_true")
    r.set_defaults(func=cmd_record, log_exists_hint=True)

    l = sub.add_parser("log", help="查看最近变更")
    l.add_argument("--limit", type=int, default=10)
    l.set_defaults(func=cmd_log)

    d = sub.add_parser("drift", help="检测未记录的变更")
    d.set_defaults(func=cmd_drift)

    sn = sub.add_parser("snapshot", help="生成带 MANIFEST 的受限快照")
    sn.add_argument("--label", default="manual")
    sn.set_defaults(func=cmd_snapshot)

    v = sub.add_parser("verify", help="校验快照 MANIFEST")
    v.add_argument("snapshot")
    v.set_defaults(func=cmd_verify)

    rs = sub.add_parser("restore", help="从快照恢复单个文件（默认 dry-run）")
    rs.add_argument("--snapshot", required=True)
    rs.add_argument("--file", required=True)
    rs.add_argument("--to", required=True)
    rs.add_argument("--apply", action="store_true")
    rs.add_argument("--allow-production", action="store_true")
    rs.set_defaults(func=cmd_restore)

    args = ap.parse_args(argv)
    args.log_exists_hint = True
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
