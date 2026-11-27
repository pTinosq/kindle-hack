#!/bin/zsh
# One click on, one click off.

ROOT=${0:A:h}
source "$ROOT/lib/common.sh"

if is_running; then
  stop_monitor
else
  start_monitor
fi
