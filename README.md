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
back to normal and the Kindle returns to its usual home screen. Tapping
**kindle-monitor** on the Kindle again also stops it.

Every step is announced out loud, so you can keep your eyes off the laptop.

## Settings

`config.local` (created by Install, never committed):

- `MODE=mirror` — the whole desktop runs at 800×600 on the Kindle and the
  laptop screen mirrors it. Set `MODE=extended` to use the Kindle as an extra
  screen instead.
- `PORT=8765` — the port the Mac serves frames on.

macOS won't run a desktop smaller than 800×600, so for bigger text zoom in the
apps themselves: ⌘+ in the browser (GitHub reads well at 125–150%), and larger
fonts in your editor and terminal. Light mode with *Increase contrast*
(System Settings → Accessibility → Display) looks best on e-ink.

## Updating

Run `git pull` in the `kindle-hack` folder on each Mac, then plug in the Kindle
and run **Pair Kindle** once to copy the latest Kindle script onto it. Keep
every paired Mac up to date: pairing from an outdated Mac puts its older
Kindle script back.

## Troubleshooting

- **The Kindle shows another Mac's screen.** It connects to the first paired
  Mac that is streaming. Switch Kindle Monitor off on that Mac, then tap
  **kindle-monitor** again.
- **The Kindle says "no Mac found".** Make sure Kindle Monitor is on and both
  devices are on the same Wi-Fi. If the Mac's address changed, run Pair Kindle
  again.
- **The Kindle is stuck on a blank white screen**, or doesn't offer USB when
  plugged in: hold the power button for about 40 seconds to restart it.
- **Something failed on the Mac.** Details are in `logs/stream.log`.

## Uninstall

Double-click **Uninstall.command**. It stops streaming, deletes the virtual
display, the Python environment and settings, and — if the Kindle is plugged
in — removes this Mac from it. Run Install again to redo.

## How it works

- `lib/kindle_stream.py` captures the virtual display about twice a second,
  converts it to high-contrast grayscale, rotates it for the portrait panel
  and serves changed frames over HTTP (long-polling, so idle screens cost
  nothing). About once a minute it requests a full refresh to clear e-ink
  ghosting.
- `lib/kindle-monitor.sh` runs on the Kindle: it finds a paired Mac that is
  streaming, pauses the Kindle's own UI, and draws each frame with the stock
  `eips` tool. If the Mac goes away for about a minute it restores the UI.

## Security

Frames travel over your local network unencrypted. Only requests carrying the
per-Mac secret are served, but anyone who can watch your Wi-Fi traffic could
see the screen. Don't use it on networks you don't trust, and check your
employer's policy before using it on a work Mac. Many office networks also
block devices from talking to each other, which stops it from working.
