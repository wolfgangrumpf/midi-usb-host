#!/usr/bin/env bash
#
# setup.sh - Install the MIDI USB host + 3.5" SPI TFT status display on a
#            Raspberry Pi 3B+ running Raspberry Pi OS (Bookworm) Lite.
#
# Run with:  sudo bash setup.sh
#
# What this does:
#   - installs ALSA tools, Python imaging libs, build tools
#   - builds and installs amidiauto (automatic MIDI routing)
#   - configures the 3.5" ILI9486 SPI panel as a framebuffer (piscreen,drm)
#   - installs the framebuffer status display + service
#   - installs a shutdown button on a non-I2C GPIO pin
#
set -euo pipefail

if [ "$(id -u)" -ne 0 ]; then
  echo "Please run as root:  sudo bash setup.sh" >&2
  exit 1
fi

HERE="$(cd "$(dirname "$0")" && pwd)"
cd "$HERE"

# Boot config lives at /boot/firmware/config.txt on Bookworm.
BOOTCFG=/boot/firmware/config.txt
[ -f "$BOOTCFG" ] || BOOTCFG=/boot/config.txt
CMDLINE=/boot/firmware/cmdline.txt
[ -f "$CMDLINE" ] || CMDLINE=/boot/cmdline.txt

echo "==> Updating package lists"
apt-get update

echo "==> Installing dependencies"
apt-get install -y \
  alsa-utils \
  libasound2-dev \
  python3-pip \
  python3-pil \
  python3-numpy \
  fonts-dejavu-core \
  console-setup \
  git \
  build-essential

echo "==> Enabling SPI (for the 3.5\" TFT)"
raspi-config nonint do_spi 0 || true

echo "==> Configuring the 3.5\" ILI9486 SPI panel"
# Use the mainline 'piscreen,drm' overlay (modern KMS/DRM path).
if ! grep -q "MIDIHOST display" "$BOOTCFG"; then
  {
    echo ""
    echo "# --- MIDIHOST display (3.5\" ILI9486 SPI TFT, landscape) ---"
    echo "dtparam=spi=on"
    echo "dtoverlay=piscreen,drm,speed=18000000,rotate=90"
    echo "# Console-only build: SPI panel is the primary framebuffer."
    echo "# If your screen is white/garbled, lower speed to 16000000."
  } >> "$BOOTCFG"
fi

echo "==> Setting a large console font for the small screen"
if [ -f /etc/default/console-setup ]; then
  sed -i 's/^FONTFACE=.*/FONTFACE="Terminus"/' /etc/default/console-setup || true
  sed -i 's/^FONTSIZE=.*/FONTSIZE="16x32"/' /etc/default/console-setup || true
  grep -q '^FONTFACE=' /etc/default/console-setup || echo 'FONTFACE="Terminus"' >> /etc/default/console-setup
  grep -q '^FONTSIZE=' /etc/default/console-setup || echo 'FONTSIZE="16x32"' >> /etc/default/console-setup
fi
# Stop the console blanking so the display stays on.
if [ -f "$CMDLINE" ] && ! grep -q "consoleblank=0" "$CMDLINE"; then
  sed -i '1 s/$/ consoleblank=0/' "$CMDLINE"
fi

echo "==> Building amidiauto (Blokas) for automatic MIDI routing"
if [ ! -d /usr/local/src/amidiauto ]; then
  git clone https://github.com/BlokasLabs/amidiauto /usr/local/src/amidiauto
fi
( cd /usr/local/src/amidiauto && make && make install )

echo "==> Installing amidiauto config"
install -m 0644 amidiauto.conf /etc/amidiauto.conf

echo "==> Installing display script"
mkdir -p /opt/midihost
install -m 0755 midi_display.py /opt/midihost/midi_display.py

echo "==> Installing alias config"
mkdir -p /etc/midihost
if [ ! -f /etc/midihost/aliases.conf ]; then
  install -m 0644 aliases.conf /etc/midihost/aliases.conf
else
  echo "    /etc/midihost/aliases.conf exists; leaving it untouched."
fi

echo "==> Installing shutdown button overlay (GPIO26, avoids I2C/SPI pins)"
# gpio-shutdown defaults to GPIO3, which clashes with I2C. Use GPIO26.
if ! grep -q "gpio-shutdown" "$BOOTCFG"; then
  echo "dtoverlay=gpio-shutdown,gpio_pin=26,active_low=1,gpio_pull=up" >> "$BOOTCFG"
fi

echo "==> Installing systemd services"
install -m 0644 midi-display.service /etc/systemd/system/midi-display.service
systemctl daemon-reload
systemctl enable amidiauto.service || systemctl enable amidiauto || true
systemctl enable midi-display.service

echo "==> Starting MIDI services (display starts after reboot)"
systemctl restart amidiauto.service || systemctl restart amidiauto || true

echo
echo "==> Done."
echo "    A REBOOT is required for SPI/display/console changes to take effect:"
echo "        sudo reboot"
echo
echo "    After reboot, verify:"
echo "      ls -l /dev/fb*                 # the panel's framebuffer should exist"
echo "      dmesg | grep -i ili9486        # driver bound to the panel"
echo "      cat /dev/urandom > /dev/fb0    # noise = panel alive (Ctrl-C to stop)"
echo "      aconnect -l                    # lists connected MIDI devices"
echo "      systemctl status midi-display amidiauto"
echo
echo "    If HDMI is also attached, the panel may be /dev/fb1 instead of fb0;"
echo "    set FB_DEVICE = \"/dev/fb1\" near the top of /opt/midihost/midi_display.py"
echo "    then: sudo systemctl restart midi-display"
