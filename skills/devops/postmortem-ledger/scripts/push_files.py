#!/usr/bin/env python3
"""用 GitHub Git Data API 把本地文件推成一个 atomic commit。

为什么不用 git push：在很多国内主机上 `github.com` 超时（`api.github.com` 却通），
`git push` / `git clone` 会静静卡死。GitHub 的 REST API 走的是另一个入口。

为什么不用 Contents API 逐文件 PUT：那样每个文件一个 commit。
Git Data API 可以指定 base_tree，在现有历史之上造**一个** commit，历史干净。

用法:
  GH_TOKEN=github_pat_xxx python3 push_files.py <本地仓库目录> [文件…]

环境变量:
  GH_TOKEN   必需，要有 contents:write
  GH_OWNER / GH_REPO   不给就从 <本地仓库目录>/.gitremote 读，或用参数
  GH_BRANCH  默认 main
  GH_MESSAGE 默认 "chore: update <文件数> file(s)"

退出码: 0 全部校验一致 / 1 失败
"""

import base64
import json
import os
import sys
import urllib.error
import urllib.request

BRANCH = os.environ.get("GH_BRANCH", "main")


def call(api: str, method: str, path: str, payload: dict | None = None, token: str = ""):
    data = json.dumps(payload).encode() if payload is not None else None
    req = urllib.request.Request(
        f"{api}{path}", data=data, method=method,
        headers={
            "Authorization": f"Bearer {token}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
            "Content-Type": "application/json",
            "User-Agent": "postmortem-ledger",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            body = r.read()
            return r.status, (json.loads(body) if body else {})
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read() or b"{}")


def main() -> int:
    if len(sys.argv) < 3:
        print(__doc__)
        return 2
    root = os.path.abspath(sys.argv[1])
    files = sys.argv[2:]
    token = os.environ.get("GH_TOKEN", "")
    if not token:
        print("✘ 缺 GH_TOKEN")
        return 2

    owner = os.environ.get("GH_OWNER") or ""
    repo = os.environ.get("GH_REPO") or ""
    if not owner or not repo:
        print("✘ 缺 GH_OWNER / GH_REPO（本脚本刻意不解析 .git/config，避免误推）")
        return 2
    api = f"https://api.github.com/repos/{owner}/{repo}"

    # 权限先查，别凭猜
    status, info = call(api, "GET", "", token=token)
    if status != 200:
        print(f"✘ 读仓库失败 {status}: {info.get('message')}")
        return 1
    if not info.get("permissions", {}).get("push"):
        print(f"✘ token 没有 push 权限：{info.get('permissions')}")
        return 1
    print(f"repo {info['full_name']}  push=ok")

    status, ref = call(api, "GET", f"/git/ref/heads/{BRANCH}", token=token)
    if status != 200:
        print(f"✘ 取 ref 失败 {status}: {ref.get('message')}")
        return 1
    head = ref["object"]["sha"]
    status, commit = call(api, "GET", f"/git/commits/{head}", token=token)
    if status != 200:
        print(f"✘ 取 commit 失败 {status}")
        return 1
    base_tree = commit["tree"]["sha"]
    print(f"HEAD {head[:12]}  base_tree {base_tree[:12]}")

    entries = []
    for name in files:
        local = os.path.join(root, name)
        if not os.path.isfile(local):
            print(f"✘ 文件不存在：{local}")
            return 1
        raw = open(local, "rb").read()
        mode = "100755" if os.access(local, os.X_OK) else "100644"
        status, blob = call(api, "POST", "/git/blobs",
                            {"content": base64.b64encode(raw).decode(), "encoding": "base64"},
                            token=token)
        if status not in (200, 201):
            print(f"✘ blob {name} 失败 {status}: {blob.get('message')}")
            return 1
        entries.append({"path": name, "mode": mode, "type": "blob", "sha": blob["sha"]})
        print(f"  blob {name:44} {len(raw):>7} B")

    status, tree = call(api, "POST", "/git/trees",
                        {"base_tree": base_tree, "tree": entries}, token=token)
    if status not in (200, 201):
        print(f"✘ tree 失败 {status}: {tree.get('message')}")
        return 1

    message = os.environ.get("GH_MESSAGE") or f"chore: update {len(entries)} file(s)"
    status, new = call(api, "POST", "/git/commits",
                       {"message": message, "tree": tree["sha"], "parents": [head]}, token=token)
    if status not in (200, 201):
        print(f"✘ commit 失败 {status}: {new.get('message')}")
        return 1
    print(f"commit {new['sha'][:12]}")

    # PATCH 必须是 /git/refs/heads/（复数）；写成 /git/ref/heads/ 会 404，
    # 而此时 blob/tree/commit 已经存在，只是 ref 没动。
    status, updated = call(api, "PATCH", f"/git/refs/heads/{BRANCH}",
                           {"sha": new["sha"], "force": False}, token=token)
    if status != 200:
        print(f"✘ 更新 ref 失败 {status}: {updated.get('message')}")
        return 1
    print(f"✔ {BRANCH} → {new['sha'][:12]}")

    print("\n=== 远端回读校验 ===")
    ok = True
    for name in files:
        status, got = call(api, "GET", f"/contents/{name}?ref={new['sha']}", token=token)
        if status != 200:
            print(f"  ✘ {name} 读不到 {status}")
            ok = False
            continue
        remote = base64.b64decode(got["content"])
        same = remote == open(os.path.join(root, name), "rb").read()
        print(f"  {'✔' if same else '✘'} {name:44} {len(remote):>7} B {'一致' if same else '不一致'}")
        ok = ok and same
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
