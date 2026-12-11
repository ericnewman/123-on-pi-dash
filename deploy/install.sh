#!/usr/bin/env bash
# One-time setup on the Pi (Raspberry Pi OS Lite, 64-bit). From the repo folder:
#     sudo deploy/install.sh
# Safe to re-run. See docs/manual/pi/Manual.md for the steps it can't do for you.
set -euo pipefail

if [[ $EUID -ne 0 ]]; then echo "run with sudo" >&2; exit 1; fi
USER_NAME=${SUDO_USER:?run with sudo from your normal user}
REPO=$(cd "$(dirname "$0")/.." && pwd)

echo "== packages"
apt-get update -qq
apt-get install -y -qq python3-venv python3-pip python3-gpiozero python3-lgpio bluez \
    libegl1 libgles2 libgbm1 libdrm2 libxkbcommon0 libfontconfig1 libdbus-1-3
# Debian's Qt, not PyPI's: the PyPI PySide6 wheels lack libQt6EglFsKmsGbmSupport, so EGLFS
# can't drive the display without a desktop ("Failed to load EGL device integration eglfs_kms").
apt-get install -y -qq --no-install-recommends python3-pyside6.qtcore python3-pyside6.qtgui \
    python3-pyside6.qtqml python3-pyside6.qtquick qt6-qpa-plugins \
    qml6-module-qtquick qml6-module-qtquick-window qml6-module-qtquick-effects

echo "== python environment ($REPO/.venv)"
sudo -u "$USER_NAME" python3 -m venv --system-site-packages "$REPO/.venv"   # system PySide6, gpiozero, lgpio
sudo -u "$USER_NAME" "$REPO/.venv/bin/pip" install -q --upgrade pip
sudo -u "$USER_NAME" "$REPO/.venv/bin/pip" install -q qasync bleak

echo "== groups (display, input, GPIO, Bluetooth)"
usermod -aG video,render,input,gpio,bluetooth "$USER_NAME"

echo "== Bluetooth on at boot"
systemctl enable --now bluetooth
rfkill unblock bluetooth || true

echo "== keep the log across restarts (Raspberry Pi OS keeps it in memory), capped to spare the card"
mkdir -p /etc/systemd/journald.conf.d
printf "[Journal]\nStorage=persistent\nSystemMaxUse=20M\n" > /etc/systemd/journald.conf.d/50-123dash-persistent.conf
systemctl restart systemd-journald

echo "== key-off power-off permission"
sed "s|@USER@|$USER_NAME|g" "$REPO/deploy/50-123dash-poweroff.rules" > /etc/polkit-1/rules.d/50-123dash-poweroff.rules

echo "== dashboard service and boot splash"
for unit in 123dash 123dash-splash; do
    sed -e "s|@USER@|$USER_NAME|g" -e "s|@REPO@|$REPO|g" "$REPO/deploy/$unit.service" \
        > /etc/systemd/system/$unit.service
done
systemctl daemon-reload
systemctl enable 123dash.service 123dash-splash.service

echo "== display drivers and the Endogen logo in the initramfs (panel lit at ~4 s, not ~18 s)"
sed "s|@REPO@|$REPO|g" "$REPO/deploy/initramfs/hooks/123dash-splash" > /etc/initramfs-tools/hooks/123dash-splash
chmod 755 /etc/initramfs-tools/hooks/123dash-splash
install -m 755 "$REPO/deploy/initramfs/scripts/init-top/123dash-splash" /etc/initramfs-tools/scripts/init-top/
update-initramfs -u -k "$(uname -r)"

cat <<EOF

Done. Still to do by hand (docs/manual/pi/Manual.md, Getting started):
  1. Display overlay/rotation in /boot/firmware/config.txt
  2. Read-only root (sudo raspi-config → Performance → Overlay file system) once everything works
  3. Wire the optocoupler inputs (Manual.md, Wire the car inputs) — never 12 V straight to a GPIO
Then: sudo reboot     (logs: journalctl -u 123dash -f)
EOF
