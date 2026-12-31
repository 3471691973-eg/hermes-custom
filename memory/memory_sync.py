#!/usr/bin/env python3
"""memory_sync — 把记忆层（bio / 长期笔记 / 记忆工具链）同步进 hermes-custom 仓库。

为什么需要它：上一台机器重装后，`MEMORY.md`、`USER.md` 能恢复，但
`memory/` 下那套脚本（biolib / queue_ops / dream_input / sensitive …）**不在仓库里**，
只能凭技能文档重写一遍。记忆是长期的、工具链是配套的，两者必须一起进仓库，
否则下次复原还是缺半边。

设计要点：
  * **只推有变化的文件**。用 git blob sha 与远端逐个比对（`sha1("blob <len>\\0"+内容)`），
    全等就什么都不做、不发空 commit。dreaming 每晚都会调它，不能每次都造一条记录。
  * **不依赖 git**。`github.com` 在本机超时，`git push` 会静默卡死；走 Git Data API。
  * **单 commit**：blob → tree(base_tree) → commit → PATCH ref，历史干净。
  * **失败不阻断 dreaming**：同步是收尾动作，网络挂了只记一条日志，不影响记忆本身已落盘。

用法:
  python3 memory_sync.py             # 同步（有变化才提交）
  python3 memory_sync.py --dry-run   # 只比对，不提交
  python3 memory_sync.py --status    # 看哪些文件会变

凭据（任选其一）:
  1) 环境变量 GH_TOKEN / GH_OWNER / GH_REPO
  2) ~/.hermes/.memory-sync.env（0600），格式：
       GH_TOKEN=github_pat_xxx
       GH_OWNER=3471691973-eg
       GH_REPO=hermes-custom
       GH_BRANCH=main

退出码: 0 成功或无需同步 / 1 同步失败
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
import shutil
import sys
import urllib.error
import urllib.request
from pathlib import Path

HOME = Path(os.environ.get("HERMES_HOME") or (Path.home() / ".hermes"))
STAGE = HOME / "cache" / "memory-sync"
RECEIPT = HOME / "memory" / "memory-sync.log"


def _harness_dir() -> Path:
    """脚本所在目录：优先 HERMES_HOME/memory，其次全局 ~/.hermes/memory。"""
    here = Path(__file__).resolve().parent
    if (here / "biolib.py").exists():
        return here
    fallback = Path.home() / ".hermes" / "memory"
    return fallback if (fallback / "biolib.py").exists() else here


MEM = _harness_dir()

# (源文件, 仓库内路径)
SOURCES: list[tuple[Path, str]] = [
    (HOME / "memories" / "MEMORY.md", "memories/MEMORY.md"),
    (HOME / "memories" / "USER.md", "memories/USER.md"),
    (HOME / "memory" / "SUMMARY.md", "memory/SUMMARY.md"),
    (HOME / "memory" / "mode.json", "memory/mode.json"),
]
for _name in ("biolib.py", "bioctl.py", "sensitive.py", "queue_ops.py",
              "build_summary.py", "dream_input.py", "memory_sync.py", "memread.py"):
    SOURCES.append((MEM / _name, f"memory/{_name}"))


def _load_creds() -> dict:
    creds = {k: os.environ.get(k, "") for k in ("GH_TOKEN", "GH_OWNER", "GH_REPO", "GH_BRANCH")}
    # 凭据文件：先看 profile 的 HERMES_HOME，再看全局 ~/.hermes（nightly 由 cron 跑，
    # 两者都要能找到，否则 dreaming 里会静默跳过）
    for candidate in (HOME / ".memory-sync.env", Path.home() / ".hermes" / ".memory-sync.env"):
        if creds["GH_TOKEN"] or not candidate.exists():
            continue
        for line in candidate.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, _, value = line.partition("=")
            creds[key.strip()] = value.strip()
    creds["GH_BRANCH"] = creds.get("GH_BRANCH") or "main"
    return creds


def _git_blob_sha(data: bytes) -> str:
    """与 git hash-object 相同的算法：sha1('blob <len>\\0' + 内容)。"""
    return hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()


def _call(api: str, method: str, path: str, token: str, payload: dict | None = None):
    data = json.dumps(payload).encode() if payload is not None else None
    req = urllib.request.Request(
        f"{api}{path}", data=data, method=method,
        headers={
            "Authorization": f"Bearer {token}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
            "Content-Type": "application/json",
            "User-Agent": "hermes-memory-sync",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=45) as resp:
            body = resp.read()
            return resp.status, (json.loads(body) if body else {})
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read() or b"{}")


def _log(message: str) -> None:
    RECEIPT.parent.mkdir(parents=True, exist_ok=True)
    with RECEIPT.open("a", encoding="utf-8") as fh:
        fh.write(f"{__import__('time').strftime('%Y-%m-%d %H:%M:%S')} {message}\n")
    try:
        lines = RECEIPT.read_text(encoding="utf-8").splitlines()
        if len(lines) > 200:
            RECEIPT.write_text("\n".join(lines[-200:]) + "\n", encoding="utf-8")
    except OSError:
        pass


def stage_files() -> dict[str, bytes]:
    """把源文件收集进 stage 目录，返回 {仓库路径: 内容}。缺失的源跳过。"""
    STAGE.mkdir(parents=True, exist_ok=True)
    staged: dict[str, bytes] = {}
    for src, rel in SOURCES:
        if not src.is_file():
            continue
        data = src.read_bytes()
        dest = STAGE / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dest)
        staged[rel] = data
    return staged


def main() -> int:
    dry = "--dry-run" in sys.argv
    status_only = "--status" in sys.argv

    creds = _load_creds()
    token = creds["GH_TOKEN"]
    if not token:
        print("✘ 没有 GH_TOKEN：设置环境变量或写 ~/.hermes/.memory-sync.env（0600）")
        return 1
    if not creds["GH_OWNER"] or not creds["GH_REPO"]:
        print("✘ 缺 GH_OWNER / GH_REPO")
        return 1
    api = f"https://api.github.com/repos/{creds['GH_OWNER']}/{creds['GH_REPO']}"
    branch = creds["GH_BRANCH"]

    staged = stage_files()
    if not staged:
        print("（没有可同步的记忆文件）")
        return 0

    status, ref = _call(api, "GET", f"/git/ref/heads/{branch}", token)
    if status != 200:
        print(f"✘ 取 ref 失败 {status}：{ref.get('message')}")
        return 1
    head = ref["object"]["sha"]
    status, commit = _call(api, "GET", f"/git/commits/{head}", token)
    if status != 200:
        print(f"✘ 取 commit 失败 {status}")
        return 1
    base_tree = commit["tree"]["sha"]

    # 当前远端各文件的内容 sha
    changed: list[tuple[str, bytes]] = []
    for rel, data in staged.items():
        status, info = _call(api, "GET", f"/contents/{rel}?ref={head}", token)
        remote_sha = info.get("sha") if status == 200 else None
        if remote_sha != _git_blob_sha(data):
            changed.append((rel, data))

    if not changed:
        print(f"· 无变化（{len(staged)} 个文件均与远端一致），不提交")
        return 0

    print(f"· 需要同步 {len(changed)}/{len(staged)} 个文件：")
    for rel, data in changed:
        print(f"    {rel:28} {len(data):>7} B")

    if dry or status_only:
        print("（--dry-run/--status：未提交）")
        return 0

    entries = []
    for rel, data in changed:
        status, blob = _call(api, "POST", "/git/blobs", token,
                             {"content": base64.b64encode(data).decode(), "encoding": "base64"})
        if status not in (200, 201):
            print(f"✘ blob {rel} 失败 {status}：{blob.get('message')}")
            return 1
        mode = "100755" if rel.endswith((".py", ".sh")) else "100644"
        entries.append({"path": rel, "mode": mode, "type": "blob", "sha": blob["sha"]})

    status, tree = _call(api, "POST", "/git/trees", token,
                         {"base_tree": base_tree, "tree": entries})
    if status not in (200, 201):
        print(f"✘ tree 失败 {status}：{tree.get('message')}")
        return 1

    stamp = __import__("time").strftime("%Y-%m-%d %H:%M")
    message = (f"memory: dreaming 同步 {stamp}\n\n"
               + "\n".join(f"- {rel}" for rel, _ in changed))
    status, new = _call(api, "POST", "/git/commits", token,
                        {"message": message, "tree": tree["sha"], "parents": [head]})
    if status not in (200, 201):
        print(f"✘ commit 失败 {status}：{new.get('message')}")
        return 1

    # PATCH 必须用 /git/refs/heads/（复数）
    status, updated = _call(api, "PATCH", f"/git/refs/heads/{branch}", token,
                            {"sha": new["sha"], "force": False})
    if status != 200:
        print(f"✘ 更新 ref 失败 {status}：{updated.get('message')}")
        return 1

    msg = f"✔ {branch} → {new['sha'][:12]}（{len(changed)} 个文件）"
    print(msg)
    _log(msg)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
