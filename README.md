# Raspberry Pi MIDI USB Host with 3.5" TFT Status Display

A headless Raspberry Pi that acts as a **USB MIDI host**: plug in a USB MIDI
controller (e.g. Korg nanoPAD2) and it is automatically routed to your USB MIDI
outputs (e.g. USB-to-DIN cables feeding Korg Volca units). A 3.5" 480x320 SPI
TFT shows a live status dashboard — title bar, the active routing map, and a
diagnostics footer (MIDI channel indicator, channels in use, CPU/RAM, temp).

Built for **Raspberry Pi OS (Bookworm) Lite** on a **Raspberry Pi 3B+**, with
the panel driven as a **console framebuffer** (no desktop, no X, no touch).

---

## 1. What you need

**Hardware**
- Raspberry Pi 3B+ (4 USB ports)
- Quality 5V / 2.5A power supply
- microSD card (8 GB+)
- 3.5" 480x320 SPI TFT (ILI9486, the common "piscreen"-class board; e.g. the
  JUN-ELECTRON 3.5" with case, Amazon B07N38B86S). It plugs onto the 40-pin
  header.
- USB MIDI controller (Korg nanoPAD2)
- USB-to-DIN MIDI cables (one per Volca)
- *(Optional)* momentary button for safe shutdown (wired to GPIO26 + GND)

**The Volcas take DIN MIDI in, not USB**, so each needs a class-compliant
USB-to-DIN cable. On the Pi you end up with one USB MIDI input (nanoPAD2) and
one USB MIDI output per cable.

---

## 2. The display: how it works

This 3.5" panel is an **SPI framebuffer** display, not an I2C OLED. The setup
script configures it with the mainline `piscreen,drm` device-tree overlay so it
becomes the Pi's primary framebuffer (`/dev/fb0`). The status program renders a
full 480x320 image with Pillow and writes it straight to the framebuffer — no
desktop environment involved.

Layout (landscape):
- **Title bar:** "MIDI USB HOST" plus hostname and IP.
- **Routes:** each active connection as `source -> destination`, using your
  friendly aliases.
- **Diagnostics footer:**
  - `CH:n` — the most recent MIDI channel seen (bang one pad to read it).
  - `act` light — lit while MIDI is flowing.
  - `used:` strip — channels 1-16, highlighting those active recently.
  - `cpu` / `ram` percentages, `temp`, uptime, and time since last MIDI event.

---

## 3. Wiring

**The TFT** plugs directly onto the 40-pin GPIO header (it uses SPI0 plus a few
control pins: GPIO 7,8,9,10,11,17,22,24,25).

**Optional shutdown button:** a normally-open momentary button between **GPIO26
(physical pin 37)** and any **GND** pin. Press it to trigger a clean shutdown.
(We deliberately avoid GPIO3 for shutdown because it clashes with I2C; GPIO26 is
free of the display's pins.)

---

## 4. Flash the OS

1. Use **Raspberry Pi Imager**, choose **Raspberry Pi OS Lite (64-bit)**
   (Bookworm).
2. In Imager's settings enable **SSH**, set a username/password, and configure
   Wi-Fi or plan to use Ethernet. (You'll want SSH since the TFT is a status
   display, not an input device.)
3. Flash, boot, and SSH in.

---

## 5. Install

Copy the project folder onto the Pi (e.g. via `scp` or a USB stick), then:

```bash
cd midi-usb-host
sudo bash setup.sh
sudo reboot
```

The reboot is required — the SPI panel, console font, and shutdown overlay only
take effect after restart. After reboot, the dashboard should appear on the TFT
on its own.

---

## 6. What the installer does

- Installs ALSA tools, Python imaging libs (Pillow, numpy), and build tools.
- Enables SPI and adds `dtoverlay=piscreen,drm,speed=18000000,rotate=90` to
  `/boot/firmware/config.txt` so the panel comes up in landscape as the primary
  framebuffer.
- Sets a large console font (Terminus 16x32) and disables console blanking so
  any text console on the panel stays readable.
- Builds and installs **amidiauto** (Blokas) for automatic MIDI routing.
- Installs the status program to `/opt/midihost/midi_display.py` and a systemd
  service to run it at boot.
- Installs the friendly-name alias config to `/etc/midihost/aliases.conf`
  (left untouched if it already exists).
- Adds a `gpio-shutdown` overlay on GPIO26.

---

## 7. Friendly names (aliases) and the mapping log

The display shows routes as `source -> destination`. ALSA only knows raw device
names (often something like `USB2.0-MIDI`), so to show "Volca Beats" you map raw
names to labels in **`/etc/midihost/aliases.conf`** (`RawName = Label`).

To make this easy, the program writes every device name it has ever seen to
**`/etc/midihost/possible_mappings.conf`** as ready-to-edit `RawName = RawName`
lines. Boot once with everything plugged in, then:

```bash
sudo nano /etc/midihost/possible_mappings.conf   # see what names exist
sudo nano /etc/midihost/aliases.conf             # add: USB2.0-MIDI = Volca Beats
sudo systemctl restart midi-display
```

Matching is case-insensitive. Devices with no alias show their raw name, so
nothing disappears if you forget one.

---

## 8. MIDI routing

amidiauto connects every MIDI input to every output as devices appear. With the
default `* -> *` rule in `/etc/amidiauto.conf`, the nanoPAD2 reaches every Volca
cable. To split devices, edit that file (names match `aconnect -l`):

```ini
[allow]
nanoPAD2 -> *
```

See **VOLCA_MIDI_REFERENCE.md** for each Volca's default channel, note maps, and
the channel-mismatch traps that cause "connected but silent."

---

## 9. Service management

```bash
systemctl status midi-display amidiauto

# Restart after editing the display script or aliases
sudo systemctl restart midi-display

# Logs
journalctl -u midi-display -f
```

---

## 10. Troubleshooting

| Symptom | Fix |
|---------|-----|
| Panel stays white/blank | Lower SPI speed: edit the `piscreen` line in `/boot/firmware/config.txt`, set `speed=16000000`, reboot. |
| No `/dev/fb0` | Check `dmesg \| grep -i ili9486`. Ensure `dtparam=spi=on` and the `piscreen,drm` overlay are present; reboot. |
| Panel works but is `/dev/fb1` (HDMI also attached) | Set `FB_DEVICE = "/dev/fb1"` near the top of `/opt/midihost/midi_display.py`, restart the service. |
| Colors look wrong / garbled | SPI clock too high for this clone; lower `speed=` as above. |
| Display text but no routes | `aconnect -l` to confirm devices; check amidiauto is running. |
| Volca silent but `act` light blinks | MIDI channel mismatch — see VOLCA_MIDI_REFERENCE.md. |
| Wrong rotation | Change `rotate=90` (try 270) on the overlay line; reboot. |
| `cat /dev/urandom > /dev/fb0` shows nothing | Panel not initialised — wiring/overlay/speed problem, not software. |

---

## 11. Files in this project

- `setup.sh` — one-shot installer (`sudo bash setup.sh`).
- `midi_display.py` — the framebuffer status dashboard.
- `midi-display.service` — systemd unit that runs the dashboard at boot.
- `amidiauto.conf` — routing rules (defaults to connect-everything). Installed
  to `/etc/amidiauto.conf`.
- `aliases.conf` — friendly device-name labels. Installed to
  `/etc/midihost/aliases.conf` (not overwritten on re-runs). The program also
  writes `/etc/midihost/possible_mappings.conf` with every name it has seen.
- `VOLCA_MIDI_REFERENCE.md` — channel defaults, note maps, and silent-failure
  traps for Volca Beats / Sample2 / Bass.
- `README.md` — this file.
