"""Turn raw Kindle touchscreen events into Mac clicks, scrolls and page turns.

The Kindle streams its touchscreen device (Linux `struct input_event` records)
over TCP, after a first line holding the shared secret. Gestures:

  tap               -> left click
  long press        -> right click
  swipe left/right  -> Page Down / Page Up (next / previous page)
  swipe up/down     -> scroll
"""

import ctypes
import ctypes.util
import hmac
import math
import socket
import struct
import threading
import time

# Linux input event types and codes.
EV_SYN, EV_KEY, EV_ABS = 0, 1, 3
SYN_REPORT = 0
BTN_TOUCH = 0x14A
ABS_X, ABS_Y = 0x00, 0x01
ABS_MT_POSITION_X, ABS_MT_POSITION_Y, ABS_MT_TRACKING_ID = 0x35, 0x36, 0x39

TAP_MAX_MOVE = 25        # screen points
LONG_PRESS_SECONDS = 0.7
SCROLL_GAIN = 3          # content pixels scrolled per point of finger travel
KEY_PAGE_UP, KEY_PAGE_DOWN = 116, 121


class CGPoint(ctypes.Structure):
    _fields_ = [("x", ctypes.c_double), ("y", ctypes.c_double)]


class CGSize(ctypes.Structure):
    _fields_ = [("width", ctypes.c_double), ("height", ctypes.c_double)]


class CGRect(ctypes.Structure):
    _fields_ = [("origin", CGPoint), ("size", CGSize)]


def _load(name):
    return ctypes.cdll.LoadLibrary(ctypes.util.find_library(name))


_cg = _load("CoreGraphics")
_cf = _load("CoreFoundation")
_ax = _load("ApplicationServices")

_cg.CGEventCreateMouseEvent.restype = ctypes.c_void_p
_cg.CGEventCreateMouseEvent.argtypes = [ctypes.c_void_p, ctypes.c_uint32, CGPoint, ctypes.c_uint32]
_cg.CGEventCreateKeyboardEvent.restype = ctypes.c_void_p
_cg.CGEventCreateKeyboardEvent.argtypes = [ctypes.c_void_p, ctypes.c_uint16, ctypes.c_bool]
_cg.CGEventCreateScrollWheelEvent2.restype = ctypes.c_void_p
_cg.CGEventCreateScrollWheelEvent2.argtypes = [
    ctypes.c_void_p, ctypes.c_uint32, ctypes.c_uint32, ctypes.c_int32, ctypes.c_int32, ctypes.c_int32]
_cg.CGEventPost.argtypes = [ctypes.c_uint32, ctypes.c_void_p]
_cg.CGGetActiveDisplayList.argtypes = [
    ctypes.c_uint32, ctypes.POINTER(ctypes.c_uint32), ctypes.POINTER(ctypes.c_uint32)]
_cg.CGDisplayBounds.restype = CGRect
_cg.CGDisplayBounds.argtypes = [ctypes.c_uint32]
_cf.CFRelease.argtypes = [ctypes.c_void_p]
_ax.AXIsProcessTrusted.restype = ctypes.c_bool

HID_TAP = 0
MOUSE_MOVED, LEFT_DOWN, LEFT_UP, RIGHT_DOWN, RIGHT_UP = 5, 1, 2, 3, 4
SCROLL_UNIT_PIXEL = 0


def accessibility_allowed():
    """Posting input events silently does nothing without this permission."""
    return bool(_ax.AXIsProcessTrusted())


def display_origin(width, height):
    """Global top-left point of the active display with this size, if any."""
    ids = (ctypes.c_uint32 * 16)()
    count = ctypes.c_uint32()
    _cg.CGGetActiveDisplayList(16, ids, ctypes.byref(count))
    for i in range(count.value):
        rect = _cg.CGDisplayBounds(ids[i])
        if (round(rect.size.width), round(rect.size.height)) == (width, height):
            return rect.origin.x, rect.origin.y
    return None


def _post(event):
    _cg.CGEventPost(HID_TAP, event)
    _cf.CFRelease(event)


def click(x, y, right=False):
    point = CGPoint(x, y)
    down, up, button = (RIGHT_DOWN, RIGHT_UP, 1) if right else (LEFT_DOWN, LEFT_UP, 0)
    _post(_cg.CGEventCreateMouseEvent(None, MOUSE_MOVED, point, button))
    _post(_cg.CGEventCreateMouseEvent(None, down, point, button))
    _post(_cg.CGEventCreateMouseEvent(None, up, point, button))


def press_key(keycode):
    _post(_cg.CGEventCreateKeyboardEvent(None, keycode, True))
    _post(_cg.CGEventCreateKeyboardEvent(None, keycode, False))


def scroll(x, y, pixels):
    # Scroll events go to the window under the pointer.
    _post(_cg.CGEventCreateMouseEvent(None, MOUSE_MOVED, CGPoint(x, y), 0))
    _post(_cg.CGEventCreateScrollWheelEvent2(None, SCROLL_UNIT_PIXEL, 1, int(pixels), 0, 0))


class TouchMapper:
    """Maps raw touch coordinates onto the captured display.

    Raw coordinates are assumed to run 0..max_x across and 0..max_y down the
    portrait panel; swap/flip correct for touch controllers mounted
    differently. The panel image is the display rotated by `rotate` degrees
    counter-clockwise, so this undoes that rotation.
    """

    def __init__(self, display_size, rotate, max_x=600, max_y=800,
                 swap=False, flip_x=False, flip_y=False):
        self.width, self.height = display_size
        self.rotate = rotate
        self.max_x, self.max_y = max_x, max_y
        self.swap, self.flip_x, self.flip_y = swap, flip_x, flip_y

    def __call__(self, raw_x, raw_y):
        if self.swap:
            raw_x, raw_y = raw_y, raw_x
        # Grow the range if the controller reports more than assumed.
        self.max_x = max(self.max_x, raw_x + 1)
        self.max_y = max(self.max_y, raw_y + 1)
        u = raw_x / self.max_x  # 0..1 across the portrait panel
        v = raw_y / self.max_y  # 0..1 down the portrait panel
        if self.flip_x:
            u = 1 - u
        if self.flip_y:
            v = 1 - v
        if self.rotate == 90:
            x, y = 1 - v, u
        elif self.rotate == 270:
            x, y = v, 1 - u
        elif self.rotate == 180:
            x, y = 1 - u, 1 - v
        else:
            x, y = u, v
        return x * self.width, y * self.height


class GestureReader:
    """Consumes input_event records and fires gestures."""

    def __init__(self, mapper, origin_fn, log):
        self.mapper = mapper
        self.origin_fn = origin_fn
        self.log = log
        self.raw = [0, 0]
        self.down = False
        self.pending_down = None
        self.start = None      # (time, raw_x, raw_y)

    def feed(self, ev_type, code, value):
        if ev_type == EV_ABS:
            if code in (ABS_MT_POSITION_X, ABS_X):
                self.raw[0] = value
            elif code in (ABS_MT_POSITION_Y, ABS_Y):
                self.raw[1] = value
            elif code == ABS_MT_TRACKING_ID:
                self.pending_down = value != -1
        elif ev_type == EV_KEY and code == BTN_TOUCH:
            self.pending_down = value == 1
        elif ev_type == EV_SYN and code == SYN_REPORT:
            self._sync()

    def _sync(self):
        if self.pending_down is True and not self.down:
            self.down = True
            self.start = (time.monotonic(), *self.raw)
        elif self.pending_down is False and self.down:
            self.down = False
            self._gesture(time.monotonic(), *self.raw)
        self.pending_down = None

    def _gesture(self, now, raw_x, raw_y):
        t0, rx0, ry0 = self.start
        x0, y0 = self.mapper(rx0, ry0)
        x1, y1 = self.mapper(raw_x, raw_y)
        origin = self.origin_fn()
        if origin is None:
            self.log("touch ignored: Kindle display not found")
            return
        ox, oy = origin
        dx, dy = x1 - x0, y1 - y0
        held = now - t0
        where = f"raw=({rx0},{ry0})->({raw_x},{raw_y}) screen=({x0:.0f},{y0:.0f})->({x1:.0f},{y1:.0f})"
        if math.hypot(dx, dy) <= TAP_MAX_MOVE:
            right = held >= LONG_PRESS_SECONDS
            self.log(f"touch {'long press' if right else 'tap'} {where}")
            click(ox + x0, oy + y0, right=right)
        elif abs(dx) > abs(dy):
            # Finger moving left turns to the next page, like a book.
            self.log(f"touch swipe {'left' if dx < 0 else 'right'} {where}")
            press_key(KEY_PAGE_DOWN if dx < 0 else KEY_PAGE_UP)
        else:
            self.log(f"touch swipe {'up' if dy < 0 else 'down'} {where}")
            scroll(ox + x0, oy + y0, dy * SCROLL_GAIN)


def serve_touch(port, token, mapper, origin_fn, log, event_size=16):
    """Accept touch streams from the Kindle on `port` (in a daemon thread)."""
    fmt = "<llHHi" if event_size == 16 else "<qqHHi"
    if not accessibility_allowed():
        log("touch: input is disabled until this app is allowed under "
            "System Settings > Privacy & Security > Accessibility")

    def handle(conn):
        with conn:
            conn.settimeout(5)
            line = b""
            while not line.endswith(b"\n") and len(line) < 256:
                chunk = conn.recv(1)
                if not chunk:
                    return
                line += chunk
            if not hmac.compare_digest(line.strip(), token.encode()):
                log("touch: rejected connection with a wrong secret")
                return
            conn.settimeout(None)
            log("touch: Kindle connected")
            reader = GestureReader(mapper, origin_fn, log)
            buf = b""
            while True:
                data = conn.recv(4096)
                if not data:
                    break
                buf += data
                while len(buf) >= event_size:
                    _, _, ev_type, code, value = struct.unpack(fmt, buf[:event_size])
                    buf = buf[event_size:]
                    try:
                        reader.feed(ev_type, code, value)
                    except Exception as err:  # never let one bad gesture kill input
                        log(f"touch: error {err!r}")
            log("touch: Kindle disconnected")

    def accept_loop():
        srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        srv.bind(("0.0.0.0", port))
        srv.listen(2)
        while True:
            conn, _ = srv.accept()
            threading.Thread(target=handle, args=(conn,), daemon=True).start()

    threading.Thread(target=accept_loop, daemon=True).start()
