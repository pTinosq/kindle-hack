#!/bin/sh
# Kindle monitor scriptlet. Tap it in the Kindle library to turn the Kindle
# into a display for whichever paired Mac is running Kindle Monitor. Tap it
# again to stop.
#
# Paired Macs are listed in /mnt/us/kindle-monitor.conf, one per line:
#   <label> <ip> <port> <token>
# ("Pair Kindle.command" on each Mac writes its own line.)
#
# The normal Kindle UI comes back when the Mac stops streaming or has been
# unreachable for about a minute.

CONF=/mnt/us/kindle-monitor.conf
DIR=/tmp/kindle-monitor
LOG=/mnt/us/kindle-monitor.log
PIDFILE=$DIR/pid

mkdir -p "$DIR"

restore_ui() {
    lipc-set-prop com.lab126.powerd preventScreenSaver 0
    eips -c
    start lab126_gui 2>/dev/null || start framework 2>/dev/null
    # The restarted UI can come back as a blank page; open the home screen.
    sleep 10
    lipc-set-prop com.lab126.appmgrd start app://com.lab126.booklet.home 2>/dev/null
    rm -f "$PIDFILE"
    echo "$(date) stopped" >> "$LOG"
}

# Print "<ip> <port> <token>" of the first paired Mac that is streaming.
find_mac() {
    [ -f "$CONF" ] || return 1
    while read -r label ip port token; do
        [ -n "$token" ] || continue
        code=$(curl -s -m 3 -o /dev/null -w '%{http_code}' "http://$ip:$port/ping?token=$token")
        if [ "$code" = 200 ]; then
            echo "$label: found at $ip:$port" >> "$LOG"
            echo "$ip $port $token"
            return 0
        fi
    done < "$CONF"
    return 1
}

run() {
    echo $$ > "$PIDFILE"
    echo "$(date) starting" > "$LOG"

    found=""
    for attempt in 1 2 3 4 5 6 7 8 9 10; do
        found=$(find_mac) && break
        sleep 3
    done
    if [ -z "$found" ]; then
        echo "no paired Mac is streaming" >> "$LOG"
        rm -f "$PIDFILE"
        eips 3 30 "Kindle monitor: no Mac found. Start it on the Mac first."
        return
    fi
    set -- $found
    MAC=$1 PORT=$2 TOKEN=$3

    trap 'restore_ui; exit 0' TERM INT
    lipc-set-prop com.lab126.powerd preventScreenSaver 1
    if stop lab126_gui >> "$LOG" 2>&1; then
        echo "stopped lab126_gui" >> "$LOG"
    elif stop framework >> "$LOG" 2>&1; then
        echo "stopped framework" >> "$LOG"
    else
        echo "could not stop the Kindle UI" >> "$LOG"
    fi
    sleep 2
    eips -c
    eips 3 12 "Kindle monitor: connecting..."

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
                echo "$(date) Mac stopped streaming" >> "$LOG"
                break
                ;;
            *)
                fails=$((fails + 1))
                echo "$(date) fetch failed: code=$code fails=$fails" >> "$LOG"
                [ "$fails" -ge 30 ] && break
                sleep 2
                ;;
        esac
    done
    restore_ui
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
