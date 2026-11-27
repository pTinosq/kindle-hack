# Kindle Monitor

Use an old Kindle as an e-ink screen for your Mac — for reading code, PRs and
docs without staring at a backlit display.

Your Mac's desktop runs on a virtual 800×600 display, and the Kindle shows it
over Wi-Fi in 16-level grayscale. Your normal mouse, keyboard and logged-in
apps work as usual. Nothing is permanent: one click turns it off and puts your
Mac's screen back, and Uninstall removes everything.

Built for and tested on a Kindle Basic 8th gen (SY69JL, 600×800). Other Kindles
with the same screen size will likely work.

## Requirements

- A **jailbroken** Kindle (see [kindlemodding.org](https://kindlemodding.org)),
  on the same Wi-Fi network as the Mac
- [BetterDisplay](https://betterdisplay.pro) installed on the Mac
- Python 3 (if missing, run `xcode-select --install`)

## Install

```sh
git clone https://github.com/pTinosq/kindle-hack.git
cd kindle-hack
open Install.command
```

Then, once per Mac:

1. Plug the Kindle in over USB and wait for it to show up in Finder.
2. Double-click **Pair Kindle.command**. It copies a `kindle-monitor` script
   onto the Kindle and saves this Mac's address and a random secret on it.
   It ejects the Kindle when done — unplug it.

One Kindle can be paired with several Macs; it connects to whichever one is
streaming. Re-run Pair Kindle if a Mac's network address changes (the Mac
tells you out loud when this happens).

## Use

1. On the Mac, double-click **Kindle Monitor.command**. The desktop switches to
   800×600 and mirrors onto the virtual display.
2. On the Kindle, tap the **kindle-monitor** book in the library.

To stop, double-click **Kindle Monitor.command** again: the Mac's screen goes
back to normal and the Kindle returns to its usual home screen. The Kindle
also goes back to its home screen by itself if the Mac is unreachable for
about a minute.

Every step is announced out loud, so you can keep your eyes off the laptop.

### Touch

The Kindle's touchscreen controls the Mac:

| Gesture | Does |
|---|---|
| Tap | Click |
| Long press | Right-click |
| Swipe left / right | Next / previous page (Page Down / Page Up) |
| Swipe up / down | Scroll |

To read a PDF, open it full screen, tap it once so it has focus, then swipe.

Touch needs the Accessibility permission for Terminal (System Settings →
Privacy & Security → Accessibility). Kindle Monitor opens that page and says
"Allow Terminal in Accessibility" when it's missing; switch Kindle Monitor off
and on after allowing it.

## Settings

`config.local` (created by Install, never committed):

- `MODE=mirror` — the whole desktop runs at 800×600 on the Kindle and the
  laptop screen mirrors it. Set `MODE=extended` to use the Kindle as an extra
  screen instead.
- `PORT=8765` — the port the Mac serves frames on; touch uses the next port.
- `TOUCH_SWAP=1`, `TOUCH_FLIP_X=1`, `TOUCH_FLIP_Y=1` — only needed if taps land
  in the wrong place on a different Kindle model. `logs/stream.log` shows
  where each tap lands.

macOS won't run a desktop smaller than 800×600, so for bigger text zoom in the
apps themselves: ⌘+ in the browser (GitHub reads well at 125–150%), and larger
fonts in your editor and terminal. Light mode with *Increase contrast*
(System Settings → Accessibility → Display) looks best on e-ink.

## Updating

Run `git pull` in the `kindle-hack` folder on each Mac. The Kindle updates
itself over Wi-Fi: each time you tap **kindle-monitor**, it fetches the Mac's
copy of its script and installs it if that copy is newer. No cable needed.

## Troubleshooting

- **The Kindle shows another Mac's screen.** It connects to the first paired
  Mac that is streaming. Switch Kindle Monitor off on that Mac, then tap
  **kindle-monitor** again.
- **The Kindle says "no Mac found".** Make sure Kindle Monitor is on and both
  devices are on the same Wi-Fi. If the Mac's address changed, run Pair Kindle
  again.
- **The Kindle is stuck on a blank white screen**, or doesn't offer USB when
  plugged in: hold the power button for about 40 seconds to restart it.
- **Something failed.** The Mac's log is `logs/stream.log`; the Kindle
  uploads its own log to `logs/kindle-monitor.log` when it stops.

## Uninstall

Double-click **Uninstall.command**. It stops streaming, deletes the virtual
display, the Python environment and settings, and — if the Kindle is plugged
in — removes this Mac from it. Run Install again to redo. If you no longer
want Terminal to have the Accessibility permission, switch it off in
System Settings → Privacy & Security → Accessibility.

## How it works

- `lib/kindle_stream.py` captures the virtual display about twice a second,
  converts it to high-contrast grayscale, rotates it for the portrait panel
  and serves changed frames over HTTP (long-polling, so idle screens cost
  nothing). About once a minute it requests a full refresh to clear e-ink
  ghosting.
- `lib/kindle-monitor.sh` runs on the Kindle: it finds a paired Mac that is
  streaming, updates itself if the Mac has a newer version, pauses the
  Kindle's own UI, and draws each frame with the stock `eips` tool. It also
  streams raw touchscreen events back to the Mac. If the Mac goes away for
  about a minute it restores the UI.
- `lib/touch.py` turns those events into clicks, scrolls and page turns using
  macOS's own event APIs.

## Security

Frames and touches travel over your local network unencrypted. Only
connections carrying the per-Mac secret are accepted, but anyone who can watch
your Wi-Fi traffic could see the screen, and could use the secret to send
clicks to the Mac or to push a script update to the Kindle. Don't use it on networks you don't trust, and check your
employer's policy before using it on a work Mac. Many office networks also
block devices from talking to each other, which stops it from working.
