# 123 On Pi

A vintage-style digital dash for classic cars fitted with a **123\TUNE+** electronic distributor. A Raspberry Pi behind the official touch display reads the distributor's live data over Bluetooth LE. It shows that data on photo-real gauges in the style of period British instruments, each with an LCD readout.

The 123\TUNE+ is a superb piece of engineering: it gives a classic engine precise, programmable ignition timing, and its Bluetooth link is what makes a live dash like this possible. 123 On Pi exists to show off what it does.

![The dash by day](docs/manual/pi/screenshots/dash-live.png)
![The dash at night](docs/manual/pi/screenshots/dash-night.png)

> **Just want a quick look?** You don't need to build anything. [123 On the Go](https://endogenllc.com/123onthego/) puts the same gauges on your iPhone, ready to go: open it beside the car to take a peek at the live data, run a quick test, or check that the engine is running as it should. It also graphs your advance curves and suggests what to change. It's in TestFlight beta; to join, email [endogen.va@gmail.com](mailto:endogen.va@gmail.com?subject=123%20On%20the%20Go%20TestFlight).

**Gauges:**
- RPM
- Ignition advance
- Manifold vacuum
- Battery volts
- Coil current
- 123 unit temperature

**Status panel:** a lamp, headline and detail line show the connection state in plain English.

**CHECK lamp:** lights for readings worth a look, such as advance outside the published range for your engine, a hot unit, low charging or an unsteady idle. A Checks screen explains each one.

**Night mode:** a backlit look, switched by the car's panel lights.

**Key-off shutdown:** the Pi shuts down cleanly after the ignition goes off.

**Read-only by design:** the dash never changes timing, curves or the PIN. Every write to the unit passes an allowlist of read requests, and anything else is refused.

## See how your engine is really running

This is the heart of 123 On Pi. The 123\TUNE+ knows things about your engine that are otherwise almost impossible to see: the advance it's giving at this moment, the manifold vacuum, the voltage at the unit and the coil current, all at once, at every speed and load, while you drive. Collecting that the old way would take a timing light, a vacuum gauge and a meter, and none of them can be read at 50 mph. 123 On Pi reads it all continuously, records it, and turns it into answers about your car.

**Live checks.** While you drive, the dash watches for:
- Timing that's off your loaded curve, or outside the published range for your engine
- Low charging, or a supply over 15 V
- A hot unit
- A slow, unsteady or low-vacuum idle, which can point to a vacuum leak
- A stumble as the throttle opens
- Tuning mode left on

The CHECK lamp lights when one appears. The Checks screen gives a diagnosis, a remedy, and the basis for each limit, such as a published figure or owner consensus.

**Curves screen.** Your ignition curve is drawn on two oscilloscope-style scopes, advance against RPM and vacuum advance against manifold pressure, with the live reading moving along them and recent readings trailing behind. Pick your car from 40 classic engines, and the published advance range is drawn as a band; any part of your curve or your readings outside it shows in red.

**Timing assessment.** Drive for a few minutes through the speeds you use, then tap **ASSESS**. The report tells you, speed by speed, where your engine needs more or less advance, from what it actually did on the road.

**Drive Logs.** Every recorded drive can be opened on the Pi:
- **Charts** of RPM, advance, manifold pressure, battery, coil current and unit temperature over the whole drive.
- **A load map** showing where the engine spent its time, by speed and manifold pressure.
- **The checks** for that drive.
- **A summary:** cranking voltage, charging voltage, idle steadiness and hesitations.

The same logs open in [123 On the Go](https://endogenllc.com/123onthego/) on iPhone, iPad and Mac.

The distributor reports the advance it commands. Before you change anything, confirm the timing with a timing light.

## Status

| Area | State |
|---|---|
| Protocol decoder, stream reassembly, curves | Tested against real-unit frames published by earlier protocol research |
| Dash (Qt/QML), gauges, night mode, status panel | Tested offscreen and on a Raspberry Pi 3 B+ with a 5-inch Touch Display 2 |
| Bluetooth link | Tested against a simulated Bluetooth stack. Units that use the Nordic UART Service have sent live data in a garage test. The start sequence for older units, which use BlueRadios BRSP, is unconfirmed. |
| Key-off shutdown | Logic tested. No hold-up power supply has been chosen or tested yet. |
| In the car | Not yet compared side by side with the official phone app while driving |

## Hardware

| Item | Notes |
|---|---|
| Raspberry Pi 5 | 2 GB of memory is enough. The dash also runs on a Pi 3 B+, which it was first tested on. |
| Official Raspberry Pi Touch Display 2 | 5-inch or 7-inch. It's a portrait panel; set landscape rotation in its display overlay and the dash scales to fit. Touch opens the menu screens and swaps gauges. |
| microSD card or NVMe drive | For Raspberry Pi OS Lite, 64-bit. |
| Automotive 12 V to 5 V, 5 A buck converter | Fused where it taps the car's supply. It must keep the Pi running through the voltage dip while cranking. |
| Hold-up supply | A UPS HAT or supercapacitor module that keeps the Pi running for 10 to 15 seconds after key-off, so it can shut down cleanly. Needed only for key-off shutdown; none has been chosen or tested yet. |
| 2 PC817 optocouplers, with resistors, diodes and fuses | For the panel-light input (GPIO17, header pin 11) and the ignition input (GPIO27, header pin 13). |
| A 123\TUNE+ distributor | The Bluetooth model. The dash finds it by name, then remembers its address. |

The [123 On Pi manual](docs/manual/pi/Manual.md) has the full list, the display setup and the wiring diagrams.

For a 1979 MGB, [`hardware/mgb-panel/`](hardware/mgb-panel/README.md) has a 3D-printable bezel that mounts the 5-inch display in the center vent opening of the dash, as STL and STEP files with the CadQuery script that generates them. It's a fit prototype: its fit in the car and how it prints haven't been verified.

## Try it on any computer

You need Python 3; it's tested with Debian's Python on the Pi and Python 3.15 on a Mac. With no other source, the dash runs on a simulated engine.

```bash
python3 -m venv .venv
.venv/bin/pip install PySide6 qasync bleak pytest
.venv/bin/python -m pytest
.venv/bin/python -m dash.app
```

Other ways to run it:

```bash
.venv/bin/python -m dash.app --night on                         # night mode; N toggles it
.venv/bin/python -m dash.app --source replay --file drive.log   # replay a recorded drive
.venv/bin/python -m dash.app --bench 30                         # frame rate and CPU use
```

Run `python -m pytest` from the repository root. A bare `pytest` fails at collection, because `tune123` isn't an installed package.

## Install in the car

1. Write Raspberry Pi OS Lite (64-bit) to the Pi's card, and turn on SSH.
2. Clone this repository onto the Pi.
3. From the repository folder, run:

   ```bash
   sudo deploy/install.sh
   ```

The install script sets up the Python environment, permissions, Bluetooth and the `123dash` service, which starts the dash at boot with `--source ble --fullscreen --night-pin 17 --ignition-pin 27`. The [123 On Pi manual](docs/manual/pi/Manual.md) covers the hardware list, the display, protecting the card from power cuts, the car wiring and troubleshooting by on-screen message.

> **Warning:** Never connect car wiring directly to a GPIO pin. Car voltage destroys the Pi. The panel-light and ignition inputs each go through an optocoupler; see [Wire the car inputs](docs/manual/pi/Manual.md#wire-the-car-inputs) in the manual.

## Documentation

| Document | For |
|---|---|
| [123 On Pi manual](docs/manual/pi/Manual.md) | Hardware, install, using the dash, recording and replaying drives, settings, troubleshooting |
| [Curve guide](<docs/manual/Curve guide.md>) | Turning an original distributor's published advance into a curve for the 123\TUNE+, and checking it |

## Repository

| Path | What |
|---|---|
| `tune123/` | Python library: protocol, stream reassembly, telemetry, curves, link states, key-off, timing checks, `.pklg` import, and the simulated, replay and Bluetooth sources |
| `dash/` | The dash app (PySide6 and QML) and its GPIO inputs |
| `deploy/` | Install script, systemd services, polkit rule and boot splash |
| `assets/` | Rendered gauge artwork and its `manifest.json`, the CHECK lamp rules, the engine database and fonts |
| `tools/gauges/` | The gauge artwork renderer. Edit `render.py` and re-run it rather than editing the PNGs. |
| `testdata/` | Test vectors, sample curves and synthetic Bluetooth captures |
| `tests/` | Python test suite |
| `hardware/` | 3D-printable mounting parts, with the scripts that generate them |

Re-rendering the gauges needs `numpy`, `pillow` and `scipy` as well:

```bash
.venv/bin/pip install numpy pillow scipy
.venv/bin/python tools/gauges/render.py
```

## License and credits

- **License:** Apache License 2.0; see [LICENSE](LICENSE). The Endogen name and logo and the images in `assets/brand/` aren't covered by the license; see [NOTICE](NOTICE). © 2026 Endogen LLC.
- **Protocol facts** come from public reverse-engineering work. None of these repositories has a license, so this project reuses facts only, not code:
  - [iafilius/123Tune-plus-Simulator](https://github.com/iafilius/123Tune-plus-Simulator): the BRSP link, start-up requests and live frame format.
  - [niedi74/waveshare-vdo-clock](https://github.com/niedi74/waveshare-vdo-clock) and its [123TUNE BLE protocol notes](https://github.com/niedi74/waveshare-vdo-clock/blob/main/docs/123TUNE-BLE-Protokoll.md): the Nordic UART Service link.
  - [niedi74/spartan3v2-can-adapter](https://github.com/niedi74/spartan3v2-can-adapter): a cross-check of the Nordic UART decoding.
- **Engine figures:** [Lucas distributor specifications](https://mgaguru.com/mgtech/ignition/pdf/lucas_distributor_specs.pdf) (TDC Engineering), [MGB distributor curves](https://www.mgb-stuff.org.uk/curvestext.htm) (mgb-stuff.org.uk), [Triumph TR6 PI workshop manual](https://www.manualslib.com/manual/953301/Triumph-Tr6-Pi.html?page=465). Each entry in `assets/engines.json` names its source.
- **Fonts:** Barlow Semi Condensed, DSEG7 Classic and Space Grotesk, all under the SIL Open Font License. The license texts are in `assets/fonts/`.
- **Contact:** [endogen.va@gmail.com](mailto:endogen.va@gmail.com)
- **Not an official product.** 123\TUNE+ and 123ignition are trademarks of Albertronic B.V. 123 On Pi is an independent project, not made, endorsed or supported by Albertronic B.V.
