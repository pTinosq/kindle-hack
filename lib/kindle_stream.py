#!/usr/bin/env python3
"""Stream the "Kindle" virtual display on this Mac to a jailbroken Kindle.

The virtual display is a real extended monitor, so mouse and keyboard input
already work on it. This script only moves pixels, Mac -> Kindle:

  capture display -> grayscale -> rotate to the panel -> publish if changed

Frames are served over HTTP. The Kindle runs lib/kindle-monitor.sh, which
long-polls GET /frame?after=<id>&token=<secret> and draws each PNG with the
stock `eips`. Requests without the secret from $KINDLE_TOKEN are refused.

The same server hands the Kindle the latest copy of its script
(GET /kindle-script) and stores the logs it uploads (PUT /upload) in logs/.
Touchscreen events arrive on the next port up; see touch.py.
"""

import argparse
import hashlib
import hmac
import io
import os
import re
import signal
import subprocess
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

from PIL import Image, ImageOps

import touch

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
KINDLE_SCRIPT = os.path.join(ROOT, "lib", "kindle-monitor.sh")
LOG_DIR = os.path.join(ROOT, "logs")

PANEL_W, PANEL_H = 600, 800  # KT3 panel, portrait
LONG_POLL_SECONDS = 20


def find_display_index(width, height):
    """Return the `screencapture -D` index of the display with this size."""
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, "probe.png")
        for idx in range(1, 9):
            result = subprocess.run(
                ["screencapture", "-x", "-D", str(idx), "-t", "png", path],
                capture_output=True,
            )
            if result.returncode != 0 or not os.path.exists(path):
                break
            with Image.open(path) as img:
                if img.size == (width, height):
                    return idx
            os.remove(path)
    return None


def capture(display_index, path):
    subprocess.run(
        ["screencapture", "-x", "-C", "-D", str(display_index), "-t", "png", path],
        check=True,
    )
    with Image.open(path) as img:
        return img.convert("L")


def levels_lut(black, white):
    """Gray levels at or below `black` become black, at or above `white` become
    white, and the rest is stretched in between and quantized to the panel's
    16 levels (which also stops tiny gradients from triggering redraws)."""
    lut = []
    for v in range(256):
        x = min(255, max(0, (v - black) * 255 // max(1, white - black)))
        lut.append((x >> 4) * 17)
    return lut


def to_panel(img, rotate, lut):
    """Convert a grayscale capture into a 600x800 frame for the e-ink panel."""
    # Zoomed (HiDPI) captures are larger than the panel; downscaling them keeps
    # the enlarged text sharp.
    landscape = (PANEL_H, PANEL_W) if rotate in (90, 270) else (PANEL_W, PANEL_H)
    if img.size != landscape:
        img = img.resize(landscape, Image.Resampling.LANCZOS, reducing_gap=2.0)
    if rotate:
        img = img.rotate(rotate, expand=True)
    if img.size != (PANEL_W, PANEL_H):
        img = ImageOps.pad(img, (PANEL_W, PANEL_H), color=255)
    return img.point(lut)


class FrameStore:
    """Latest frame plus a condition variable for long-polling clients."""

    def __init__(self):
        self.cond = threading.Condition()
        self.frame_id = 0
        self.png = b""
        self.flash = False
        self.quitting = False

    def publish(self, img, flash):
        buf = io.BytesIO()
        img.save(buf, format="PNG", compress_level=1)
        with self.cond:
            self.frame_id += 1
            self.png = buf.getvalue()
            self.flash = flash
            self.cond.notify_all()

    def quit(self):
        with self.cond:
            self.quitting = True
            self.cond.notify_all()

    def wait_newer(self, after, timeout):
        with self.cond:
            if after > self.frame_id:  # this server restarted; resend
                after = 0
            self.cond.wait_for(lambda: self.frame_id > after or self.quitting, timeout)
            return self.frame_id, self.png, self.flash, self.quitting


class FrameServer(ThreadingHTTPServer):
    daemon_threads = True
    # Fail loudly instead of silently sharing the port with an old streamer.
    allow_reuse_port = False


def make_handler(store, token):
    class Handler(BaseHTTPRequestHandler):
        def authorized(self):
            url = urlparse(self.path)
            query = parse_qs(url.query)
            given = query.get("token", [""])[0]
            if not hmac.compare_digest(given.encode(), token.encode()):
                self.send_error(403)
                return None
            return url, query

        def send_body(self, body, content_type="application/octet-stream"):
            self.send_response(200)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_PUT(self):
            parsed = self.authorized()
            if not parsed:
                return
            url, query = parsed
            name = re.sub(r"[^A-Za-z0-9._-]", "_", query.get("name", ["upload.txt"])[0])
            length = min(int(self.headers.get("Content-Length", "0")), 2_000_000)
            if url.path != "/upload" or not name.startswith("kindle-"):
                self.send_error(404)
                return
            os.makedirs(LOG_DIR, exist_ok=True)
            with open(os.path.join(LOG_DIR, name), "wb") as f:
                f.write(self.rfile.read(length))
            self.send_body(b"")

        def do_GET(self):
            parsed = self.authorized()
            if not parsed:
                return
            url, query = parsed
            if url.path == "/ping":
                self.send_body(b"")
                return
            if url.path == "/kindle-script":
                with open(KINDLE_SCRIPT, "rb") as f:
                    self.send_body(f.read(), "text/x-shellscript")
                return
            if url.path != "/frame":
                self.send_error(404)
                return
            try:
                after = int(query.get("after", ["0"])[0])
            except ValueError:
                after = 0
            frame_id, png, flash, quitting = store.wait_newer(after, LONG_POLL_SECONDS)
            if after > frame_id:
                after = 0
            if quitting:
                self.send_response(410)
                self.send_header("Content-Length", "0")
                self.end_headers()
            elif frame_id > after:
                self.send_response(200)
                self.send_header("Content-Type", "image/png")
                self.send_header("Content-Length", str(len(png)))
                self.send_header("X-Frame-Id", str(frame_id))
                self.send_header("X-Flash", "1" if flash else "0")
                self.end_headers()
                self.wfile.write(png)
            else:
                self.send_response(204)
                self.end_headers()

        def log_message(self, *args):
            pass

    return Handler


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--bind", default="0.0.0.0")
    p.add_argument("--port", type=int, default=int(os.environ.get("KINDLE_PORT", "8765")))
    p.add_argument("--size", default="800x600",
                   help="pixel size of the display to capture (larger for zoomed HiDPI modes)")
    p.add_argument("--rotate", type=int, default=90, choices=[0, 90, 180, 270])
    p.add_argument("--fps", type=float, default=2.0, help="max capture rate")
    p.add_argument("--flash-interval", type=float, default=60,
                   help="at most one full black/white refresh (clears ghosting) per this many seconds; 0 disables")
    p.add_argument("--black", type=int, default=40, help="gray level at or below which pixels become black")
    p.add_argument("--white", type=int, default=215, help="gray level at or above which pixels become white")
    p.add_argument("--touch-max", default=os.environ.get("TOUCH_MAX", "600x800"),
                   help="raw touchscreen range across x down the portrait panel")
    p.add_argument("--touch-swap", action="store_true", default=os.environ.get("TOUCH_SWAP") == "1")
    p.add_argument("--touch-flip-x", action="store_true", default=os.environ.get("TOUCH_FLIP_X") == "1")
    p.add_argument("--touch-flip-y", action="store_true", default=os.environ.get("TOUCH_FLIP_Y") == "1")
    p.add_argument("--dry-run", metavar="DIR", help="write frames to DIR/latest.png instead of serving")
    p.add_argument("--once", action="store_true", help="capture one frame and exit")
    args = p.parse_args()

    # Background jobs start with SIGINT ignored, so handle both signals
    # explicitly to always reach the cleanup that releases the Kindle.
    def stop(signum, frame):
        raise KeyboardInterrupt
    signal.signal(signal.SIGINT, stop)
    signal.signal(signal.SIGTERM, stop)

    width, height = (int(v) for v in args.size.split("x"))
    # macOS can take a few seconds to settle after connecting or mirroring.
    display = None
    deadline = time.monotonic() + 20
    while display is None and time.monotonic() < deadline:
        display = find_display_index(width, height)
        if display is None:
            time.sleep(1)
    if display is None:
        sys.exit(f"No {args.size} display found. Is the Kindle virtual display connected and not mirrored?")

    store = FrameStore()
    server = None
    if args.dry_run:
        os.makedirs(args.dry_run, exist_ok=True)
        target = args.dry_run
    else:
        token = os.environ.get("KINDLE_TOKEN", "")
        if len(token) < 16:
            sys.exit("Refusing to serve your screen without a secret: set KINDLE_TOKEN (run Install).")
        server = FrameServer((args.bind, args.port), make_handler(store, token))
        threading.Thread(target=server.serve_forever, daemon=True).start()
        target = f"http://{args.bind}:{args.port}"

        max_x, max_y = (int(v) for v in args.touch_max.split("x"))
        mapper = touch.TouchMapper((width, height), args.rotate, max_x, max_y,
                                   args.touch_swap, args.touch_flip_x, args.touch_flip_y)
        touch.serve_touch(args.port + 1, token, mapper,
                          lambda: touch.display_origin(width, height),
                          lambda msg: print(msg, flush=True))
    print(f"Streaming display #{display} ({args.size}) -> {target}  [Ctrl-C to stop]", flush=True)

    interval = 1.0 / args.fps
    lut = levels_lut(args.black, args.white)
    last_flash = time.monotonic()
    last_digest = None
    updates = 0
    try:
        with tempfile.TemporaryDirectory() as tmp:
            cap_path = os.path.join(tmp, "cap.png")
            while True:
                started = time.monotonic()
                try:
                    frame = to_panel(capture(display, cap_path), args.rotate, lut)
                except (subprocess.CalledProcessError, OSError):
                    # Display layout changed (e.g. mirroring toggled): find it again.
                    time.sleep(1)
                    display = find_display_index(width, height) or display
                    continue
                digest = hashlib.blake2b(frame.tobytes(), digest_size=16).digest()
                if digest != last_digest:
                    last_digest = digest
                    updates += 1
                    flash = args.flash_interval > 0 and started - last_flash >= args.flash_interval
                    if flash:
                        last_flash = started
                    if args.dry_run:
                        frame.save(os.path.join(args.dry_run, "latest.png"))
                    else:
                        store.publish(frame, flash)
                    elapsed_ms = (time.monotonic() - started) * 1000
                    print(f"frame {updates}{' (flash)' if flash else ''}: {elapsed_ms:.0f} ms", flush=True)
                if args.once:
                    break
                time.sleep(max(0.0, interval - (time.monotonic() - started)))
    except KeyboardInterrupt:
        pass
    finally:
        if server:
            # Tell a waiting Kindle to restore its own UI, then shut down.
            store.quit()
            time.sleep(1.5)
            server.shutdown()


if __name__ == "__main__":
    main()
