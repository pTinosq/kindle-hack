#!/bin/zsh
# With the Kindle plugged in over USB: copy the kindle-monitor scriptlet onto
# it and record this Mac's address and secret in /mnt/us/kindle-monitor.conf.
# Re-run whenever this Mac's network address changes.

ROOT=${0:A:h}
source "$ROOT/lib/common.sh"

load_config || exit 1

if [[ ! -d $KINDLE_VOLUME/documents ]]; then
  announce "Kindle not connected." "The Kindle is not connected. Plug it in, wait for it to appear in Finder, then open Pair Kindle again."
  exit 1
fi

ip=$(mac_ip)
if [[ -z $ip ]]; then
  announce "No network." "This Mac is not on a network. Connect to Wi-Fi and try again."
  exit 1
fi
label=$(scutil --get ComputerName | tr -cs 'A-Za-z0-9' '-')
label=${label%-}

cp "$ROOT/lib/kindle-monitor.sh" "$KINDLE_VOLUME/documents/kindle-monitor.sh"

conf=$KINDLE_VOLUME/kindle-monitor.conf
touch "$conf"
{ grep -v "^$label " "$conf"; echo "$label $ip $PORT $TOKEN"; } > "$conf.tmp"
mv "$conf.tmp" "$conf"

sed -i '' '/^PAIRED_IP=/d' "$CONFIG"
echo "PAIRED_IP=$ip" >> "$CONFIG"

sync
diskutil eject "$KINDLE_VOLUME" >/dev/null 2>&1
announce "Paired. Unplug the Kindle." "Kindle paired with this Mac. You can unplug it now."
