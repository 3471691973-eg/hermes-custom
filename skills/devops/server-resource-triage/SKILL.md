---
name: server-resource-triage
description: Use when host RAM/CPU/disk must be checked or reclaimed.
version: 1.0.0
author: Hermes Agent
license: MIT
metadata:
  hermes:
    tags: [linux, memory, cpu, disk, systemd, ops]
    related_skills: [hermes-agent]
---

# Server Resource Triage

Answering "内存还有多少 / 卡不卡 / 帮我关掉它省内存" on a Linux box. The job is evidence first, then a reversible reclaim action, then an honest before/after report.

## When to Use

- The user asks how much memory/CPU/disk is left, or whether the machine or the agent is slow.
- The user asks to close, stop, disable, or delete something because it "占用内存太多".
- You suspect a resident service (browser, desktop stack, dev server, database) is starving a small host.

Not for: diagnosing application-level latency with a healthy host (use `systematic-debugging`), or sizing a cloud instance from scratch.

## Procedure

### 1. One batched baseline snapshot — never guess numbers

Run `scripts/triage.sh` (in this skill) or the same commands by hand, in ONE call:

```bash
date; uptime; nproc; free -m; swapon --show
df -h /; cat /proc/pressure/memory; cat /proc/pressure/cpu
cat /sys/fs/cgroup/memory.max 2>/dev/null; cat /sys/fs/cgroup/memory.current 2>/dev/null
ps -eo pid,pcpu,pmem,rss,etime,comm --sort=-rss | head -12
top -bn2 -d1 | awk '/^top -/{n++} n==2' | head -12   # 2nd sample = real %CPU
dmesg 2>/dev/null | grep -i "out of memory" | tail -3
```

### 2. Attribute memory before calling anything the culprit

- Sum a process tree's RSS to size a service (`ps -eo rss,cmd | grep -i <name> | awk '{s+=$1} END {print s/1024" MB"}'`).
- **RSS sums double-count shared pages** across sibling processes. A 12-process browser showing 2.2 GB summed typically returns only ~0.9 GB to the OS. Report the sum as "resident", and the measured delta of `free -m` used as the real reclaim.
- `available` is the number to quote as "还剩多少", not `free` — `free` is small precisely when buff/cache is doing its job.

### 3. Decide whether memory is even the problem

- Swap used ≈ 0 **and** `/proc/pressure/memory` `some avg10=0.00` → no memory stall; the lag is CPU or elsewhere. Say so instead of agreeing with the premise.
- Load average > core count sustained, plus `cpu pressure some` > 0, points at CPU contention; find the process spinning with the second `top` sample.
- A long-lived agent/gateway process at a few % CPU and a few hundred MB is healthy — do not present it as the cause when a browser/desktop stack is eating the box.

### 4. Reclaim: stop the service, do not delete its files

- Disk wins and RAM wins are different: uninstalling frees disk only; a stopped service uses zero RAM and can be restarted. Tell the user this distinction explicitly when they ask "能删吗".
- Probe privilege once before planning anything privileged: `sudo -n true && echo OK || echo NEEDS_PASSWORD`.
- `systemctl stop <unit>` alone is often insufficient — `Restart=` and dependency pulls resurrect the unit seconds later. Use `sudo systemctl disable --now <all units>` and then `stop` again for anything still alive.
- Never edit or delete vendor/platform-managed directories (e.g. `/opt/<vendor>-*`) to save RAM: stopping achieves 0 RAM, edits get overwritten by image updates, and `chrome-data`-style profile dirs hold saved logins.

### 5. Verify, with the checks that actually fail

After stopping, in a second call (wait ~10-15 s so resurrect logic shows up):

```bash
systemctl is-active <units> | tr '\n' ' '; systemctl is-enabled <units> | tr '\n' ' '; pgrep -af '<name>' | grep -v pgrep || echo 无残留; ss -tlnp | grep <port>; free -m; uptime
```

- `pgrep -fc <pattern>` counts the shell that runs it whenever the pattern appears in your own command line — you will read "1 process left" forever. Use `pgrep -af` and eyeball, or pick a pattern absent from your command string.
- Load average decays over minutes: a 1-min figure still elevated right after the kill is trailing history, not a leftover hog. Re-sample once before reporting.

### 6. Report

- Before/after table of `used` / `available` / top CPU consumer, plus what was stopped and its current state.
- Name the real reclaim number and note the RSS double-count caveat in one sentence — do not present summed RSS as freed memory.
- State the capability cost of the action in the same breath as the win, and give a copy-pasteable, tested restore command (start order included).
- End with the next concrete decision (e.g. disk cleanup still available), not a summary of what was already said.

## Pitfalls

- Do not accept "这个智能体卡不卡" as a question about the agent process; measure the whole host, then attribute.
- Do not claim a service is off from a `stop` that returned success — unit state, process list, and listening port are three independent checks.
- Never write a "tool X is broken" conclusion after stopping a dependency; record the start command instead, so a later session can restore it in one step.
- Platform images re-enable their own units on redeploy/update. When a user reports the memory creeping back, re-check `is-enabled` rather than assuming your change held.
- **A running service can be invisible to `systemctl cat`.** Gateways installed per-user live under the user manager: `systemctl list-units | grep <name>` returns nothing while `systemctl --user cat <unit>` shows the unit and `sudo systemctl` cannot see it. Identify the scope from the process tree (`ps -o pid,comm -p <ppid>` → `systemd --user`) before concluding a unit does not exist.
- **Drop-ins override the unit without touching it.** Fragments under `<unit>.d/*.conf` can change `TimeoutStopSec`, `Restart`, or `KillMode`; `systemctl --user cat` prints every fragment, so read the LAST value of each key, not the first. A 70 s stop timeout overridden to 7 s lets systemd SIGKILL a gateway mid-write, which is a data-loss risk, not just a slow shutdown.
- **cgroup accounting is not process footprint.** systemd's `Memory:` line and `memory.current` include page cache charged to the service (a 330 MB RSS process can read 1.1 GB there). Quote RSS for "what the program uses" and cgroup numbers only for "what systemd charges the service".

## Files

- `scripts/triage.sh` — one-shot host snapshot (memory, CPU, pressure, disk, OOM history).
- `references/hermes-browser-vnc-stack.md` — the VNC/Chrome stack on Hermes hosts: units, cost, on-demand start, headless tradeoff.
