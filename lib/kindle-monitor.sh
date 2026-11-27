#!/bin/sh
# Kindle monitor scriptlet. Tap it in the Kindle library to turn the Kindle
# into a display for whichever paired Mac is running Kindle Monitor.
#
# Paired Macs are listed in /mnt/us/kindle-monitor.conf, one per line:
#   <label> <ip> <port> <token>
# ("Pair Kindle.command" on each Mac writes its own line.)
#
# On start it updates itself from the Mac if the Mac has a newer version,
# then draws frames from the Mac and forwards touchscreen events back to it.
# The normal Kindle UI comes back when the Mac stops streaming or has been
# unreachable for about a minute.

KM_VERSION=2

SELF=/mnt/us/documents/kindle-monitor.sh
CONF=/mnt/us/kindle-monitor.conf
DIR=/tmp/kindle-monitor
LOG=/mnt/us/kindle-monitor.log
PIDFILE=$DIR/pid

mkdir -p "$DIR"

log() {
    echo "$(date '+%H:%M:%S') $*" >> "$LOG"
}

# Send the log (and anything else useful) to the Mac, so problems can be
# diagnosed without plugging the Kindle in.
upload() {
    curl -s -m 10 -T "$2" "http://$MAC:$PORT/upload?name=$1&token=$TOKEN" > /dev/null
}

restore_ui() {
    log "restoring UI"
    upload kindle-monitor.log "$LOG"
    lipc-set-prop com.lab126.powerd preventScreenSaver 0
    eips -c
    start lab126_gui 2>/dev/null || start framework 2>/dev/null
    # The restarted UI can come back as a blank page; open the home screen.
    sleep 10
    lipc-set-prop com.lab126.appmgrd start app://com.lab126.booklet.home 2>/dev/null
    rm -f "$PIDFILE"
}

# Print "<ip> <port> <token>" of the first paired Mac that is streaming.
find_mac() {
    [ -f "$CONF" ] || return 1
    while read -r label ip port token; do
        [ -n "$token" ] || continue
        code=$(curl -s -m 3 -o /dev/null -w '%{http_code}' "http://$ip:$port/ping?token=$token")
        if [ "$code" = 200 ]; then
            log "found $label at $ip:$port"
            echo "$ip $port $token"
            return 0
        fi
    done < "$CONF"
    return 1
}

# Replace this script with the Mac's copy if that is newer, and say so.
self_update() {
    curl -s -m 10 -o "$DIR/new.sh" "http://$MAC:$PORT/kindle-script?token=$TOKEN" || return 1
    new=$(sed -n 's/^KM_VERSION=//p' "$DIR/new.sh" | head -1)
    case "$new" in ''|*[!0-9]*) return 1 ;; esac
    [ "$new" -gt "$KM_VERSION" ] || return 1
    sh -n "$DIR/new.sh" || return 1
    cp "$DIR/new.sh" "$SELF" && sync
    log "updated from version $KM_VERSION to $new"
    return 0
}

# The touchscreen is the input device that reports absolute positions.
touch_device() {
    awk '/^H: Handlers=/ { h = $0 }
         /^B: ABS=/ && $2 != "ABS=0" {
             if (match(h, /event[0-9]+/)) { print substr(h, RSTART, RLENGTH); exit }
         }' /proc/bus/input/devices
}

# Stream raw input events to the Mac, reconnecting if the Mac restarts.
forward_touch() {
    dev=$(touch_device)
    if [ -z "$dev" ]; then
        log "no touchscreen found"
        return
    fi
    log "touchscreen: /dev/input/$dev"
    while true; do
        { echo "$TOKEN"; cat "/dev/input/$dev"; } | nc "$MAC" $((PORT + 1))
        sleep 2
    done
}

run() {
    echo $$ > "$PIDFILE"
    echo "$(date) kindle-monitor version $KM_VERSION starting" > "$LOG"

    found=""
    for attempt in 1 2 3 4 5 6 7 8 9 10; do
        found=$(find_mac) && break
        sleep 3
    done
    if [ -z "$found" ]; then
        log "no paired Mac is streaming"
        rm -f "$PIDFILE"
        eips 3 30 "Kindle monitor: no Mac found. Start it on the Mac first."
        return
    fi
    set -- $found
    MAC=$1 PORT=$2 TOKEN=$3

    if self_update; then
        rm -f "$PIDFILE"
        exec sh "$SELF" --loop
    fi

    { uname -a; cat /proc/bus/input/devices; } > "$DIR/devices.txt" 2>&1
    upload kindle-devices.txt "$DIR/devices.txt"

    trap 'restore_ui; trap - TERM INT; kill 0; exit 0' TERM INT
    lipc-set-prop com.lab126.powerd preventScreenSaver 1
    if stop lab126_gui >> "$LOG" 2>&1; then
        log "stopped lab126_gui"
    elif stop framework >> "$LOG" 2>&1; then
        log "stopped framework"
    else
        log "could not stop the Kindle UI"
    fi
    sleep 2
    eips -c
    eips 3 12 "Kindle monitor: connecting..."

    forward_touch &

    last=0
    fails=0
    while true; do
        code=$(curl -s -m 30 -D "$DIR/h" -o "$DIR/f.png" -w '%{http_code}' \
            "http://$MAC:$PORT/frame?after=$last&token=$TOKEN")
        case "$code" in
            200)
                fails=0
                id=$(tr -d '\r' < "$DIR/h" | sed -n 's/^X-Frame-Id: *//p')
                flash=$(tr -d '\r' < "$DIR/h" | sed -n 's/^X-Flash: *//p')
                if [ "$flash" = 1 ]; then
                    eips -g "$DIR/f.png" -f >/dev/null
                else
                    eips -g "$DIR/f.png" >/dev/null
                fi
                [ -n "$id" ] && last=$id
                ;;
            204)
                fails=0
                ;;
            410)
                log "Mac stopped streaming"
                break
                ;;
            *)
                fails=$((fails + 1))
                log "fetch failed: code=$code fails=$fails"
                [ "$fails" -ge 30 ] && break
                sleep 2
                ;;
        esac
    done
    restore_ui
    trap - TERM INT
    kill 0
}

if [ "$1" = "--loop" ]; then
    run
    exit 0
fi

# Tapping the scriptlet again while it is running stops it.
if [ -f "$PIDFILE" ] && kill -0 "$(cat "$PIDFILE")" 2>/dev/null; then
    kill "$(cat "$PIDFILE")"
    exit 0
fi

if command -v setsid >/dev/null 2>&1; then
    setsid sh "$0" --loop < /dev/null > /dev/null 2>&1 &
else
    nohup sh "$0" --loop < /dev/null > /dev/null 2>&1 &
fi
