# Shared helpers for the *.command scripts. Source after setting ROOT.

BD=/Applications/BetterDisplay.app/Contents/MacOS/BetterDisplay
CONFIG=$ROOT/config.local
PY=$ROOT/.venv/bin/python
STREAMER=$ROOT/lib/kindle_stream.py
KINDLE_VOLUME=/Volumes/Kindle

# Print a message and say it out loud.
announce() {
  echo "$1"
  say "$1" >/dev/null 2>&1
}

ensure_betterdisplay() {
  if [[ ! -x $BD ]]; then
    announce "BetterDisplay is not installed. Install it from betterdisplay.pro, then try again."
    return 1
  fi
  if ! pgrep -x BetterDisplay >/dev/null; then
    open -a BetterDisplay
    sleep 3
  fi
}

# bd_tag kindle|main - BetterDisplay tagID of the Kindle virtual screen, or of
# the built-in display (falling back to the first physical display).
bd_tag() {
  local python=$PY
  [[ -x $python ]] || python=python3
  "$BD" get -identifiers 2>/dev/null | "$python" -c '
import json, sys
try:
    items = json.loads("[" + sys.stdin.read() + "]")
except ValueError:
    sys.exit()
if sys.argv[1] == "kindle":
    match = [i for i in items if i.get("name") == "Kindle" and i.get("deviceType") == "VirtualScreen"]
else:
    displays = [i for i in items if i.get("deviceType") == "Display"]
    match = [i for i in displays if i.get("name") == "Built-in Display"] or displays
if match:
    print(match[0]["tagID"])
' "$1"
}

# IP address of the interface that carries the default route.
mac_ip() {
  local ifc
  ifc=$(route -n get default 2>/dev/null | awk '/interface:/{print $2}')
  ipconfig getifaddr "${ifc:-en0}"
}

is_running() {
  pgrep -f "$STREAMER" >/dev/null
}

load_config() {
  if [[ ! -x $PY || ! -f $CONFIG ]]; then
    announce "Kindle Monitor is not installed on this Mac. Open Install first."
    return 1
  fi
  source "$CONFIG"
}

# Turn mirroring off and disconnect the Kindle virtual screen.
release_display() {
  local kindle main
  kindle=$(bd_tag kindle)
  main=$(bd_tag main)
  [[ -n $kindle ]] || return 0
  [[ -n $main ]] && "$BD" set -tagID="$kindle" -mirror=off -targetTagID="$main" >/dev/null 2>&1
  "$BD" set -tagID="$kindle" -connected=off >/dev/null 2>&1
}

start_monitor() {
  load_config || return 1
  ensure_betterdisplay || return 1
  local kindle main
  kindle=$(bd_tag kindle)
  main=$(bd_tag main)
  if [[ -z $kindle || -z $main ]]; then
    announce "Could not find the Kindle virtual display. Open Install again."
    return 1
  fi

  "$BD" set -tagID="$kindle" -connected=on >/dev/null 2>&1
  sleep 1
  "$BD" set -tagID="$main" -mirror=off -targetTagID="$kindle" >/dev/null 2>&1
  "$BD" set -tagID="$kindle" -mirror=off -targetTagID="$main" >/dev/null 2>&1
  "$BD" set -tagID="$kindle" -resolution=800x600 >/dev/null 2>&1
  if [[ ${MODE:-mirror} == mirror ]]; then
    # The Kindle display is the mirror source, so the desktop runs at its size.
    "$BD" set -tagID="$kindle" -mirror=on -targetTagID="$main" >/dev/null 2>&1
    sleep 2
  fi

  mkdir -p "$ROOT/logs"
  KINDLE_TOKEN=$TOKEN nohup "$PY" "$STREAMER" --port "$PORT" >"$ROOT/logs/stream.log" 2>&1 &
  disown
  sleep 4
  if ! is_running; then
    release_display
    announce "Kindle Monitor failed to start. Details are in the logs folder."
    tail -5 "$ROOT/logs/stream.log"
    return 1
  fi

  if [[ -z ${PAIRED_IP:-} ]]; then
    announce "The Kindle is not paired with this Mac yet. Plug it in and open Pair Kindle."
  elif [[ $(mac_ip) != "$PAIRED_IP" ]]; then
    announce "This Mac's network address has changed since pairing. Plug in the Kindle and open Pair Kindle again."
  fi
  announce "Kindle monitor on. Tap kindle monitor on the Kindle."
}

stop_monitor() {
  if pkill -TERM -f "$STREAMER"; then
    # Let the streamer tell the Kindle to restore its UI before the display goes.
    for _ in {1..20}; do
      is_running || break
      sleep 0.25
    done
  fi
  release_display
  announce "Kindle monitor off."
}
