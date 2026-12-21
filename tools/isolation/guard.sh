#!/bin/sh
# This runs before any input is interpreted. Require effective cgroup v2 limits.
set -eu
cd /sys/fs/cgroup
read -r quota period <cpu.max
test "$quota" -gt 0 && test "$quota" -le "$period" || exit 78
test "$(cat memory.max)" -le "$MEM_LIMIT"
test "$(cat memory.swap.max)" = 0
test "$(cat pids.max)" -le 128
test "$(ls /sys/class/net)" = lo
test "$(id -u)" -ne 0
grep -Eq '^NoNewPrivs:[[:space:]]+1$' /proc/self/status
grep -Eq '^Seccomp:[[:space:]]+2$' /proc/self/status
grep -Eq '^CapEff:[[:space:]]+0+$' /proc/self/status
cd /tmp
# Independent deadline if the broker disappears. The container PID namespace
# is torn down when the supervisor exits, including detached descendants.
exec timeout -k 1 "$WALL_LIMIT" "$@"
