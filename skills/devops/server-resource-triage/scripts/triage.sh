#!/usr/bin/env bash
# Host resource snapshot: memory, CPU, pressure, disk, OOM history.
# Usage: ./triage.sh [process-name-filter]
set -u

FILTER="${1:-}"

echo "=== time ==="; date
echo "=== uptime / load ==="; uptime
echo "=== cores ==="; nproc
echo "=== memory (free -m) ==="; free -m
echo "=== swap ==="; swapon --show 2>/dev/null || echo none
echo "=== pressure (memory) ==="; cat /proc/pressure/memory 2>/dev/null || echo n/a
echo "=== pressure (cpu) ==="; cat /proc/pressure/cpu 2>/dev/null || echo n/a
echo "=== cgroup limits ==="; cat /sys/fs/cgroup/memory.max 2>/dev/null; cat /sys/fs/cgroup/memory.current 2>/dev/null
echo "=== disk ==="; df -h /
echo "=== top by RSS ==="; ps -eo pid,pcpu,pmem,rss,etime,comm --sort=-rss | head -13
echo "=== top by CPU (2nd top sample = real %CPU) ==="; top -bn2 -d1 | awk '/^top -/{n++} n==2' | head -12
echo "=== OOM history ==="; dmesg 2>/dev/null | grep -i "out of memory" | tail -3 || echo none

if [ -n "$FILTER" ]; then
  echo "=== summed RSS for /$FILTER/ (double-counts shared pages) ==="
  ps -eo rss,cmd | grep -i -- "$FILTER" | grep -v grep \
    | awk '{s+=$1; n++} END {printf "%d procs, %.0f MB summed RSS\n", n, s/1024}'
  echo "=== matching processes ==="
  pgrep -af "$FILTER" | grep -v pgrep || echo none
fi
