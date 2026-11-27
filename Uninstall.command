#!/bin/zsh
# Remove everything Install added on this Mac: stop streaming, delete the
# "Kindle" virtual display, the Python environment, settings and logs. If the
# Kindle is plugged in, also remove this Mac from it. Re-run Install to redo.

ROOT=${0:A:h}
source "$ROOT/lib/common.sh"

if [[ -x $BD ]] && pgrep -x BetterDisplay >/dev/null; then
  is_running && stop_monitor
  release_display
  kindle=$(bd_tag kindle)
  # Always discard by explicit tagID: without one, BetterDisplay discards
  # every virtual screen.
  if [[ $kindle == <-> ]]; then
    "$BD" discard -tagID="$kindle" >/dev/null 2>&1 && echo "Removed the Kindle virtual display."
  fi
fi

if [[ -d $KINDLE_VOLUME/documents ]]; then
  label=$(scutil --get ComputerName | tr -cs 'A-Za-z0-9' '-')
  label=${label%-}
  conf=$KINDLE_VOLUME/kindle-monitor.conf
  if [[ -f $conf ]]; then
    grep -v "^$label " "$conf" > "$conf.tmp"
    mv "$conf.tmp" "$conf"
    if [[ ! -s $conf ]]; then
      rm -f "$conf" "$KINDLE_VOLUME/documents/kindle-monitor.sh" "$KINDLE_VOLUME/kindle-monitor.log"
      echo "Removed Kindle Monitor from the Kindle."
    else
      echo "Removed this Mac from the Kindle; other paired Macs are kept."
    fi
    sync
  fi
fi

rm -rf "$ROOT/.venv" "$ROOT/logs" "$CONFIG"
announce "Uninstalled." "Kindle Monitor is uninstalled from this Mac. Open Install.command to set it up again."
