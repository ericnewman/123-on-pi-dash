#!/bin/sh
# Boot splash on the framebuffer until the dash takes the screen: the Endogen logo, 123 On Pi,
# then the gauges at rest, 3 s each (the last stays). Images come from tools/splash.py.
d=$(dirname "$0")/splash
# wait for the panel's own framebuffer: an earlier, smaller one is up for a moment first
# (writes to it fail with "No space left on device")
fb=/sys/class/graphics/fb0
i=0
while [ "$(cat $fb/virtual_size 2>/dev/null)" != "720,1280" ] && [ $i -lt 150 ]; do sleep 0.1; i=$((i + 1)); done
show() { zcat "$d/$1.rgb565.gz" > /dev/fb0; echo "showing $1"; }   # the echo goes to the journal
# systemd sometimes starts this a second time during boot: don't go back to the logos
[ -e /run/123dash-splash-ran ] && { show gauges; exit 0; }
: > /run/123dash-splash-ran
# the initramfs shows the Endogen logo first when it can (deploy/initramfs); don't repeat it
[ -e /run/123dash-logo-shown ] || { show endogen; sleep 3; }
show app; sleep 3
show gauges
