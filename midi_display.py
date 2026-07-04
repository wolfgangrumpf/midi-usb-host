#!/usr/bin/env python3
"""
midi_display.py - MIDI host status display for a 3.5" 480x320 SPI TFT.

Renders a full-screen status dashboard to the Linux framebuffer (no X/GUI):

    +----------------------------------------------------+
    |  MIDI USB HOST            host  192.168.1.50   up..|  <- title bar
    +----------------------------------------------------+
    |  ROUTES (4)                                        |
    |   nanoPAD2        -> Volca Beats                    |  <- connection list
    |   nanoPAD2        -> Volca Bass                     |
    |   keystation      -> Volca Sample                   |
    |   ...                                               |
    +----------------------------------------------------+
    |  CH:10*  act:[##  ]  used:1 7 10   cpu:12% ram:34%  |  <- diagnostics
    |  temp:48C  midi 0.2s ago                            |
    +----------------------------------------------------+

Designed for Raspberry Pi OS Bookworm (Lite) on a Pi 3B+, with the panel driven
by `dtoverlay=piscreen,drm` so it appears as the primary framebuffer /dev/fb0.
If you keep HDMI as fb0, set FB_DEVICE = "/dev/fb1" below.

Pixel format is 16-bit RGB565 (typical for these SPI panels). Confirm with:
    fbset -fb /dev/fb0

Data sources:
  - MIDI routes + names: `aconnect -l`
  - MIDI activity / channels: background `aseqdump -p 0`
  - Friendly names: /etc/midihost/aliases.conf
  - Seen-device log: /etc/midihost/possible_mappings.conf

Dependencies: python3-pil, python3-numpy, alsa-utils.
"""

import os
import re
import time
import socket
import subprocess
import threading

import numpy as np
from PIL import Image, ImageDraw, ImageFont

# ---- Display config ----
FB_DEVICE = "/dev/fb0"      # "/dev/fb1" if HDMI is also connected as fb0
WIDTH = 480
HEIGHT = 320
BPP = 16                    # RGB565; set 32 if fbset shows 32bpp (see writeout)

REFRESH = 0.25              # seconds between redraws
ACTIVITY_WINDOW = 0.4       # seconds a channel counts as "active"
CHANNEL_FORGET = 5.0        # seconds before a channel drops out of "in use"

CONFIG_DIR = "/etc/midihost"
ALIAS_FILE = os.path.join(CONFIG_DIR, "aliases.conf")
MAPPING_LOG = os.path.join(CONFIG_DIR, "possible_mappings.conf")

# ALSA internal clients we never display.
IGNORE = ("Through", "System", "Midi Through", "Timer", "Announce")

# ---- Colors (R, G, B) ----
BG = (0, 0, 0)
TITLE_BG = (0, 70, 140)
TITLE_FG = (255, 255, 255)
SECTION_FG = (120, 200, 255)
TEXT_FG = (230, 230, 230)
DIM_FG = (140, 140, 140)
OK_FG = (90, 220, 120)
WARN_FG = (240, 200, 80)
ACT_ON = (90, 220, 120)
ACT_OFF = (60, 60, 60)
DIAG_BG = (18, 18, 18)


# ---- Fonts ----
def _load_font(size, bold=False):
    candidates = [
        "/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf" if bold
        else "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    ]
    for path in candidates:
        try:
            return ImageFont.truetype(path, size)
        except Exception:
            continue
    return ImageFont.load_default()


FONT_TITLE = _load_font(22, bold=True)
FONT_SECTION = _load_font(17, bold=True)
FONT_ROW = _load_font(18)
FONT_DIAG = _load_font(15)
FONT_SMALL = _load_font(13)


# ============================================================
# MIDI activity monitor (background thread reading aseqdump)
# ============================================================
class ActivityMonitor:
    _CH_EVENTS = (
        "Note on", "Note off", "Control change", "Program change",
        "Pitch bend", "Channel aftertouch", "Polyphonic aftertouch",
        "Aftertouch",
    )

    def __init__(self):
        self.last_event = 0.0
        self.last_channel = None             # 1-based
        self.channel_last_seen = {}          # ch (1-based) -> monotonic ts
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def _parse_channel(self, line):
        try:
            rest = line.split(None, 1)[1]
        except IndexError:
            return None
        for name in self._CH_EVENTS:
            if rest.startswith(name):
                tail = rest[len(name):].strip()
                m = re.match(r"(\d+)", tail)
                if m:
                    return int(m.group(1)) + 1
                return None
        return None

    def _run(self):
        while True:
            try:
                proc = subprocess.Popen(
                    ["aseqdump", "-p", "0"],
                    stdout=subprocess.PIPE,
                    stderr=subprocess.DEVNULL,
                    text=True,
                )
                for line in proc.stdout:
                    if line and line[0].isdigit():
                        now = time.monotonic()
                        self.last_event = now
                        ch = self._parse_channel(line)
                        if ch is not None:
                            self.last_channel = ch
                            self.channel_last_seen[ch] = now
            except Exception:
                pass
            time.sleep(2.0)

    def active(self, window=ACTIVITY_WINDOW):
        return (time.monotonic() - self.last_event) < window

    def channel(self):
        return self.last_channel

    def seconds_since_event(self):
        if self.last_event == 0.0:
            return None
        return time.monotonic() - self.last_event

    def channels_in_use(self, window=CHANNEL_FORGET):
        now = time.monotonic()
        return sorted(ch for ch, ts in self.channel_last_seen.items()
                      if now - ts < window)


# ============================================================
# System + network info
# ============================================================
def get_ip_address():
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("192.0.2.1", 1))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except Exception:
        return "no network"


def get_hostname():
    try:
        return socket.gethostname()
    except Exception:
        return "pi"


def get_uptime():
    try:
        with open("/proc/uptime") as f:
            secs = float(f.read().split()[0])
        h = int(secs // 3600)
        m = int((secs % 3600) // 60)
        if h > 0:
            return f"{h}h{m:02d}m"
        return f"{m}m"
    except Exception:
        return "?"


_last_cpu = {"idle": 0, "total": 0}


def get_cpu_percent():
    """Non-blocking CPU usage from delta of /proc/stat between calls."""
    try:
        with open("/proc/stat") as f:
            parts = f.readline().split()[1:]
        vals = list(map(int, parts))
        idle = vals[3] + (vals[4] if len(vals) > 4 else 0)
        total = sum(vals)
        d_idle = idle - _last_cpu["idle"]
        d_total = total - _last_cpu["total"]
        _last_cpu["idle"] = idle
        _last_cpu["total"] = total
        if d_total <= 0:
            return 0
        return max(0, min(100, int(100 * (1 - d_idle / d_total))))
    except Exception:
        return 0


def get_ram_percent():
    try:
        info = {}
        with open("/proc/meminfo") as f:
            for line in f:
                k, v = line.split(":")
                info[k.strip()] = int(v.strip().split()[0])
        total = info.get("MemTotal", 0)
        avail = info.get("MemAvailable", info.get("MemFree", 0))
        if total <= 0:
            return 0
        return int(100 * (total - avail) / total)
    except Exception:
        return 0


def get_temp_c():
    try:
        with open("/sys/class/thermal/thermal_zone0/temp") as f:
            return int(f.read().strip()) / 1000.0
    except Exception:
        return None


# ============================================================
# Aliases + connection parsing
# ============================================================
def load_aliases():
    aliases = {}
    try:
        with open(ALIAS_FILE) as f:
            for line in f:
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                raw, label = line.split("=", 1)
                raw, label = raw.strip(), label.strip()
                if raw:
                    aliases[raw] = label or raw
    except FileNotFoundError:
        pass
    except Exception:
        pass
    return aliases


def alias_for(name, aliases):
    if name in aliases:
        return aliases[name]
    low = name.lower()
    for raw, label in aliases.items():
        if raw.lower() == low:
            return label
    return name


_logged_names = set()


def log_possible_mappings(names):
    new = [n for n in names if n not in _logged_names]
    if not new:
        return
    try:
        os.makedirs(CONFIG_DIR, exist_ok=True)
        existing = set()
        if os.path.exists(MAPPING_LOG):
            with open(MAPPING_LOG) as f:
                for line in f:
                    line = line.strip()
                    if line and not line.startswith("#") and "=" in line:
                        existing.add(line.split("=", 1)[0].strip())
        else:
            with open(MAPPING_LOG, "w") as f:
                f.write(
                    "# Auto-generated list of MIDI device names seen by the\n"
                    "# host. Copy lines you want into aliases.conf and change\n"
                    "# the right-hand side to a friendly label. Example:\n"
                    "#     USB2.0-MIDI = Volca Beats\n\n"
                )
        to_add = [n for n in new if n not in existing]
        if to_add:
            with open(MAPPING_LOG, "a") as f:
                for n in to_add:
                    f.write(f"{n} = {n}\n")
    except Exception:
        pass
    finally:
        _logged_names.update(new)


def get_connections():
    """Return (connections, visible_names).
    connections is a list of (src_label, dst_label)."""
    try:
        out = subprocess.check_output(
            ["aconnect", "-l"], stderr=subprocess.DEVNULL
        ).decode("utf-8", "replace")
    except Exception:
        return [], []

    id_to_name = {}
    for line in out.splitlines():
        m = re.match(r"client\s+(\d+):\s+'([^']*)'", line)
        if m:
            id_to_name[int(m.group(1))] = m.group(2).strip()

    aliases = load_aliases()

    visible_names = []
    for cid, name in id_to_name.items():
        if cid == 0:
            continue
        if any(s.lower() in name.lower() for s in IGNORE):
            continue
        if name and name not in visible_names:
            visible_names.append(name)
    log_possible_mappings(visible_names)

    connections = []
    cur = None
    for line in out.splitlines():
        mc = re.match(r"client\s+(\d+):", line)
        if mc:
            cur = int(mc.group(1))
            continue
        mconn = re.search(r"Connecting To:\s*(.+)", line)
        if mconn and cur is not None:
            for tgt in mconn.group(1).split(","):
                mt = re.match(r"(\d+):(\d+)", tgt.strip())
                if not mt:
                    continue
                dst = int(mt.group(1))
                src_name = id_to_name.get(cur, str(cur))
                dst_name = id_to_name.get(dst, str(dst))
                if any(s.lower() in src_name.lower() for s in IGNORE):
                    continue
                if any(s.lower() in dst_name.lower() for s in IGNORE):
                    continue
                if cur == 0 or dst == 0:
                    continue
                pair = (alias_for(src_name, aliases), alias_for(dst_name, aliases))
                if pair not in connections:
                    connections.append(pair)
    return connections, visible_names


# ============================================================
# Framebuffer output
# ============================================================
class Framebuffer:
    def __init__(self, device=FB_DEVICE, width=WIDTH, height=HEIGHT, bpp=BPP):
        self.device = device
        self.width = width
        self.height = height
        self.bpp = bpp

    def show(self, img):
        """Write a PIL RGB image to the framebuffer in the right pixel format."""
        arr = np.array(img, dtype=np.uint8)
        if self.bpp == 16:
            r = arr[:, :, 0].astype(np.uint16)
            g = arr[:, :, 1].astype(np.uint16)
            b = arr[:, :, 2].astype(np.uint16)
            rgb565 = ((r & 0xF8) << 8) | ((g & 0xFC) << 3) | (b >> 3)
            raw = rgb565.astype("<u2").tobytes()
        else:  # 32bpp BGRA/XRGB
            bgra = np.zeros((self.height, self.width, 4), dtype=np.uint8)
            bgra[:, :, 0] = arr[:, :, 2]
            bgra[:, :, 1] = arr[:, :, 1]
            bgra[:, :, 2] = arr[:, :, 0]
            bgra[:, :, 3] = 255
            raw = bgra.tobytes()
        try:
            with open(self.device, "wb") as f:
                f.write(raw)
            return True
        except Exception:
            return False


# ============================================================
# Layout / rendering
# ============================================================
TITLE_H = 34
DIAG_H = 70


def _text(draw, xy, s, font, fill):
    draw.text(xy, s, font=font, fill=fill)


def _fit(s, max_chars):
    if len(s) <= max_chars:
        return s
    if max_chars <= 1:
        return s[:max_chars]
    return s[:max_chars - 1] + "\u2026"


def render_frame(conns, mon):
    img = Image.new("RGB", (WIDTH, HEIGHT), BG)
    d = ImageDraw.Draw(img)

    # ---- Title bar ----
    d.rectangle((0, 0, WIDTH, TITLE_H), fill=TITLE_BG)
    _text(d, (8, 6), "MIDI USB HOST", FONT_TITLE, TITLE_FG)
    right = f"{get_hostname()}  {get_ip_address()}"
    w = d.textlength(right, font=FONT_SMALL)
    _text(d, (WIDTH - w - 8, 11), right, FONT_SMALL, TITLE_FG)

    # ---- Routes section ----
    y = TITLE_H + 6
    _text(d, (8, y), f"ROUTES ({len(conns)})", FONT_SECTION, SECTION_FG)
    y += 24

    routes_bottom = HEIGHT - DIAG_H - 4
    row_h = 22
    if not conns:
        _text(d, (16, y), "No routes - plug in a MIDI device",
              FONT_ROW, DIM_FG)
    else:
        max_rows = (routes_bottom - y) // row_h
        for src, dst in conns[:max_rows]:
            line = f"{_fit(src, 16):<16} -> {_fit(dst, 18)}"
            _text(d, (16, y), line, FONT_ROW, TEXT_FG)
            y += row_h
        if len(conns) > max_rows:
            _text(d, (16, y), f"... +{len(conns) - max_rows} more",
                  FONT_ROW, DIM_FG)

    # ---- Diagnostics footer ----
    dy0 = HEIGHT - DIAG_H
    d.rectangle((0, dy0, WIDTH, HEIGHT), fill=DIAG_BG)
    d.line((0, dy0, WIDTH, dy0), fill=(60, 60, 60))

    active = mon.active()
    ch = mon.channel()
    in_use = mon.channels_in_use()
    cpu = get_cpu_percent()
    ram = get_ram_percent()
    temp = get_temp_c()
    since = mon.seconds_since_event()

    # Line 1: channel indicator + activity light + cpu/ram
    ly = dy0 + 6
    ch_txt = f"CH:{ch}" if ch else "CH:--"
    _text(d, (8, ly), ch_txt, FONT_DIAG, OK_FG if active else TEXT_FG)
    # activity "light"
    lx = 8 + d.textlength("CH:99 ", font=FONT_DIAG) + 6
    d.rectangle((lx, ly + 2, lx + 14, ly + 16),
                fill=ACT_ON if active else ACT_OFF,
                outline=(90, 90, 90))
    _text(d, (lx + 22, ly), "act", FONT_DIAG, DIM_FG)

    cr = f"cpu:{cpu:>3}%  ram:{ram:>3}%"
    w = d.textlength(cr, font=FONT_DIAG)
    cpu_fill = WARN_FG if cpu >= 85 else TEXT_FG
    _text(d, (WIDTH - w - 8, ly), cr, FONT_DIAG, cpu_fill)

    # Line 2: channels-in-use strip 1..16
    ly2 = dy0 + 26
    _text(d, (8, ly2), "used:", FONT_SMALL, DIM_FG)
    bx = 8 + d.textlength("used:", font=FONT_SMALL) + 4
    cell = 26
    for c in range(1, 17):
        on = c in in_use
        x0 = bx + (c - 1) * cell
        col = ACT_ON if on else (40, 40, 40)
        d.rectangle((x0, ly2 + 1, x0 + cell - 3, ly2 + 15),
                    fill=col, outline=(70, 70, 70))
        lbl = str(c)
        lw = d.textlength(lbl, font=FONT_SMALL)
        _text(d, (x0 + (cell - 3 - lw) / 2, ly2 + 1), lbl, FONT_SMALL,
              (0, 0, 0) if on else DIM_FG)

    # Line 3: temp + uptime + last midi age
    ly3 = dy0 + 48
    bits = []
    if temp is not None:
        bits.append(f"temp:{temp:.0f}C")
    bits.append(f"up:{get_uptime()}")
    if since is None:
        bits.append("midi:--")
    else:
        bits.append(f"midi {since:.1f}s ago" if since < 60 else "midi idle")
    temp_fill = WARN_FG if (temp is not None and temp >= 70) else DIM_FG
    _text(d, (8, ly3), "   ".join(bits), FONT_SMALL, temp_fill)

    return img


def main():
    fb = Framebuffer()
    mon = ActivityMonitor()
    # Prime CPU counter so first reading isn't bogus.
    get_cpu_percent()

    while True:
        try:
            conns, _ = get_connections()
            img = render_frame(conns, mon)
            fb.show(img)
        except Exception:
            # Never die; just try again next tick.
            pass
        time.sleep(REFRESH)


if __name__ == "__main__":
    main()
