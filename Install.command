#!/bin/zsh
# Set up Kindle Monitor on this Mac: Python environment, the "Kindle" virtual
# display in BetterDisplay, and a random secret for this Mac. Safe to re-run.
# Undo with Uninstall.command.

ROOT=${0:A:h}
source "$ROOT/lib/common.sh"
cd "$ROOT"

ensure_betterdisplay || exit 1

if ! python3 -c 'import venv' >/dev/null 2>&1; then
  announce "Python missing." "Python 3 is missing. Run xcode-select --install in Terminal, then open Install again."
  exit 1
fi

if [[ ! -x $PY ]] || ! "$PY" -c 'import PIL' >/dev/null 2>&1; then
  echo "Setting up the Python environment..."
  python3 -m venv "$ROOT/.venv" && "$PY" -m pip install --quiet --disable-pip-version-check pillow
  if ! "$PY" -c 'import PIL' >/dev/null 2>&1; then
    announce "Install failed." "Could not install the Pillow image library. Check the internet connection and try again."
    exit 1
  fi
fi

if [[ -z $(bd_tag kindle) ]]; then
  echo "Creating the Kindle virtual display..."
  "$BD" create -type=VirtualScreen -virtualScreenName=Kindle -aspectWidth=4 -aspectHeight=3 \
    -sizeInch=6 -useResolutionList=on -resolutionList=800x600,1024x768 -virtualScreenHiDPI=off >/dev/null 2>&1
  sleep 2
  if [[ -z $(bd_tag kindle) ]]; then
    announce "Install failed." "BetterDisplay did not create the virtual display. In BetterDisplay settings, enable command line integration, then try again."
    exit 1
  fi
fi
# Keep it disconnected until Kindle Monitor is switched on.
release_display

if [[ ! -f $CONFIG ]]; then
  cat > "$CONFIG" <<EOF
# Kindle Monitor settings for this Mac (not committed to git).
TOKEN=$(openssl rand -hex 16)
PORT=8765
# mirror: whole desktop at 800x600 on the Kindle; extended: Kindle is an extra screen
MODE=mirror
EOF
fi

announce "Installed." "Kindle Monitor is installed. Next, plug in the Kindle and open Pair Kindle.command."
