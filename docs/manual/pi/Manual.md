# 123 On Pi

Show live data from a 123\TUNE+ distributor on vintage-style gauges, on a Raspberry Pi in your dash.

## Overview

123 On Pi turns a Raspberry Pi 5 and the official Raspberry Pi touch display into a gauge panel for a classic car fitted with a 123\TUNE+ electronic distributor. The Pi connects to the distributor over Bluetooth and shows six gauges, each with a small LCD readout, plus a status panel that tells you in plain words what the connection is doing.

![The 123 On Pi dash: a large R.P.M. gauge at the left, five smaller gauges for advance, vacuum, volts, coil amps, and unit temperature at the right, and the status panel showing LIVE, on a black pebble-grain leather panel.](screenshots/dash-live.png)
*The dash in day mode, reading 1,000 rpm.*

123 On Pi is read-only. It never changes your ignition timing, your advance curves, or the distributor's PIN, and it doesn't ask for the PIN. Every message it sends to the distributor is checked against a short list of read requests, and anything else is refused.

The dash also switches to a backlit night look when you turn on the panel lights, and it can shut the Pi down cleanly when you turn the key off.

123\TUNE+ and 123ignition are trademarks of Albertronic B.V. 123 On Pi is an independent project, not an official product of Albertronic B.V., the maker of the 123\TUNE+ distributor, and isn't made, endorsed or supported by them.

123 On Pi is © 2026 Endogen LLC and licensed under the Apache License 2.0. The Endogen name and logo aren't covered by the license. The `LICENSE` and `NOTICE` files in the repo give the details.

#### Sources

The way these apps read the distributor comes from public reverse-engineering work by others. Those projects publish their source without an open-source license, so the apps reuse facts about the protocol, not their code:

- [iafilius/123Tune-plus-Simulator](https://github.com/iafilius/123Tune-plus-Simulator): the BRSP Bluetooth link, the start-up requests and the live frame format.
- [niedi74/waveshare-vdo-clock](https://github.com/niedi74/waveshare-vdo-clock), its [123TUNE BLE protocol notes](https://github.com/niedi74/waveshare-vdo-clock/blob/main/docs/123TUNE-BLE-Protokoll.md): the Nordic UART (NUS) link newer units use.
- [niedi74/spartan3v2-can-adapter](https://github.com/niedi74/spartan3v2-can-adapter): a cross-check of the NUS decoding.

Published advance figures come from the [Lucas distributor specifications](https://mgaguru.com/mgtech/ignition/pdf/lucas_distributor_specs.pdf) compiled by TDC Engineering, the [MGB distributor curves table](https://www.mgb-stuff.org.uk/curvestext.htm) at mgb-stuff.org.uk and the [Triumph TR6 PI workshop manual](https://www.manualslib.com/manual/953301/Triumph-Tr6-Pi.html?page=465).

### What you need

| Item | Notes |
|---|---|
| A car with a 123\TUNE+ distributor | The Bluetooth model. 123 On Pi only reads from it. |
| Raspberry Pi 5 | 2 GB of memory is enough. |
| Official Raspberry Pi touch display | Touch Display 2, 5-inch or 7-inch. The dash scales to fit. It doesn't use touch. |
| microSD card or NVMe drive | For Raspberry Pi OS Lite, 64-bit. |
| Automotive 12 V to 5 V, 5 A buck converter | Fused where you tap the car's supply. It must keep the Pi running through the voltage dip while you crank. |
| Hold-up supply | A UPS HAT or supercapacitor module that keeps the Pi running for about 10 to 15 seconds after key-off, so it can finish shutting down. Needed only for key-off shutdown. |
| 2 PC817 optocouplers, with resistors, diodes, and fuses | For the panel-light and ignition inputs. See [Wire the car inputs](#wire-the-car-inputs). |
| A computer and Raspberry Pi Imager | To prepare the card. |
| A USB keyboard | Optional. Useful for setup and for testing night mode. |

The distributor accepts only one Bluetooth connection at a time. While your phone's 123\TUNE+ app is connected, the Pi can't connect, and the other way around.

## Getting started

Installing on a real Pi hasn't been tested from start to finish yet. The steps below follow the included install script, which has been written and checked but not yet run on a Pi. See [What hasn't been tested yet](#what-hasnt-been-tested-yet).

### Install on the Pi

1. Use Raspberry Pi Imager to write **Raspberry Pi OS Lite (64-bit)** to the card. In the Imager settings, set your user name and Wi-Fi, and turn on SSH.
2. Start the Pi and copy the `123 On Pi` folder onto it, for example with `scp` or a USB stick.
3. On the Pi, open the folder and run `sudo deploy/install.sh`.

The install script installs the software the dash needs, sets up its Python environment in `.venv`, gives your user access to the display, GPIO, and Bluetooth, turns Bluetooth on at boot, lets the dash power the Pi off without a password, and sets up the `123dash` service that starts the dash at boot. You can run it again safely.

### Set up the display

1. Open `/boot/firmware/config.txt` on the Pi, for example with `sudo nano /boot/firmware/config.txt`.
2. Add the display overlay for your panel, with landscape rotation. Check the official Touch Display 2 documentation for the exact overlay name for your panel size.
3. Save the file, then run `sudo reboot`.

For the 7-inch Touch Display 2, for example, the overlay line is:

```
dtoverlay=vc4-kms-dsi-ili9881-7inch,rotation=90
```

The dash should appear within a few seconds of startup, with no desktop. To watch what it's doing, connect over SSH and run `journalctl -u 123dash -f`.

### Protect the card from power cuts

A car can cut power to the Pi at any moment. A power cut while the Pi is writing can corrupt the card and stop the Pi from starting. Once everything works, make the card read-only:

1. Run `sudo raspi-config`.
2. Choose **Performance** > **Overlay file system**, and turn it on.
3. Reboot.

While the overlay is on, changes you make on the Pi, including settings and recorded drives, disappear at the next restart. Turn the overlay off again before you update the software, change the dash's options, or record drives you want to keep.

### Wire the car inputs

The Pi has two optional inputs from the car:

| Input | GPIO (BCM) | Header pin | Used for |
|---|---|---|---|
| Panel-light feed | 17 | 11 | [Night mode](#night-mode) |
| Ignition-switched feed | 27 | 13 | [Key-off shutdown](#key-off-shutdown) |
| Ground for both optocouplers | — | 9 | |

The installed service already listens on both pins, so you don't need to change any settings after wiring them. Without wiring, the dash still works in day mode and doesn't shut down on its own.

**Warning: never connect car wiring directly to a GPIO pin.** The Pi's GPIO pins take 3.3 V at most. The car's circuits run at 12 to 14.5 V, with spikes above that, and a direct connection destroys the Pi. Always connect each input through an optocoupler, which keeps the car's wiring electrically separate from the Pi.
{: style="break-inside: avoid; border-left: 3px solid #C42A20; padding-left: 10px" }

For each input, you need:

| Part | Notes |
|---|---|
| PC817 optocoupler, or a ready-made PC817 module | Isolates the car from the Pi. |
| 1 kΩ, ½ W resistor | Limits the optocoupler's LED current to about 13 mA at 14.5 V. Still triggers with the panel-light dimmer turned well down, above about 3 V. |
| 1N4148 diode | Across the optocoupler's LED, reversed, to protect it from reverse spikes. |
| 1 A inline fuse | On the feed you tap. |

To wire the panel-light input:

1. Find the feed that powers the instrument illumination bulbs behind the dash, so night mode follows the panel lights and the dimmer, if fitted. Don't use the headlamp circuit.
2. Connect the feed through the 1 A fuse and the 1 kΩ resistor to the anode of the optocoupler's LED.
3. Connect the LED's cathode to car earth.
4. Fit the 1N4148 diode across the LED, reversed: its cathode to the LED's anode, and its anode to the LED's cathode.
5. Connect the optocoupler's collector to GPIO17 (header pin 11), and its emitter to GND (header pin 9).

```
 Panel-light feed ──[1 A fuse]──[1 kΩ]──►|── opto LED ──┬── car earth
                                    (anode)   (cathode)  │
                         1N4148 across the LED, reversed ┘

 Opto transistor:  collector ── Pi GPIO17 (header pin 11)
                   emitter   ── Pi GND    (header pin 9)
```

To wire the ignition input, repeat the same steps with the second optocoupler, using a feed that is live only while the key is on, such as the coil's ignition-switched supply. Connect its collector to GPIO27 (header pin 13) and its emitter to GND (header pin 9).

**Positive-earth cars:** On a positive-earth car, such as an MGB built before about late 1967 that hasn't been converted, the feed is negative relative to the body. Reverse the LED: connect its anode to car earth, and its cathode through the resistor and fuse to the feed. Everything on the Pi side stays the same.

The dash turns on the Pi's internal pull-up resistor on each pin. With the feed off, the pin reads high. With the feed live, the optocoupler pulls it low. If you build a circuit that drives the pin high instead, see [Change the dash's options](#change-the-dashs-options).

### Connect to the distributor

1. On your phone, close the 123\TUNE+ app or turn off the phone's Bluetooth, so the distributor is free.
2. Turn the ignition on.
3. Watch the status panel. It shows **SEARCHING**, then **CONNECTING**, then **STARTING**, and finally **LIVE** when data arrives.

After the first connection, the dash remembers the distributor's Bluetooth address and connects to it directly next time, which is faster than searching.

## Using the dash

### Read the gauges

Each gauge has a needle and an LCD window that shows the same value as a number.

To see a gauge at full size, tap it. It trades places with the gauge in the large slot, and the dash remembers the arrangement after a restart.

| Gauge | Scale | LCD shows | What it measures |
|---|---|---|---|
| R.P.M. × 100 | 0 to 7000 rpm | Whole rpm, in steps of 50 | Engine speed. The band from 5500 to 6000 rpm is amber, and 6000 to 7000 rpm is red. |
| Advance, ° B.T.D.C. | 0 to 50° | Degrees, to 0.1° | The ignition advance the distributor is applying now, in degrees before top dead center. |
| Vacuum, in. Hg | 0 to 30 in. Hg | Inches of mercury, to 0.1 | Manifold vacuum, worked out from the distributor's pressure reading. |
| Volts | 8 to 16 V | Volts, to 0.1 | Supply voltage at the distributor. Red below 11.5 V and above 15 V. |
| Coil, amps | 0 to 6 A | Amps, to 0.1 | Coil current. |
| Temp, °C · 123 unit | 0 to 120 °C | Whole degrees | The temperature inside the distributor's electronics, not the engine's coolant temperature. Red above 95 °C. |

Keep these points in mind:

- **Vacuum** assumes sea-level air pressure, so at high altitude it reads lower than a vacuum gauge on the manifold.
- **Volts** moves in coarse steps of about 0.3 V, because that is how finely the distributor reports it.
- **Readings past the end of a scale** hold the needle at the end stop.
- **When data stops** for more than 1 second, every needle falls back to rest and every LCD shows dashes (`----`). They come back as soon as data resumes.

![The dash with every needle at rest, dashes in each LCD, an amber lamp, and the status panel showing SEARCHING.](screenshots/dash-searching.png)
*No data yet: needles at rest and dashes in the LCDs while the dash searches for the distributor.*

### Read the status panel

The status panel, at the lower right, has a lamp, a headline, and up to two lines of detail.

| Lamp | Means |
|---|---|
| Off (dark red) | All is well: live data, a simulation, or a replay. |
| Amber | The dash is working on it, such as searching or reconnecting. Usually clears by itself. |
| Red | Something needs your attention. |

![Eight status panels: SEARCHING, CONNECTING, and STARTING with amber lamps; LIVE with the lamp off; NO DATA with a red lamp; RECONNECTING with an amber lamp; BLUETOOTH OFF with a red lamp; and KEY OFF with an amber lamp.](screenshots/status-states.png)
*The status panel in each Bluetooth and key-off state.*

These are all the headlines the dash can show:

| Headline | Lamp | Detail line | What's happening |
|---|---|---|---|
| **SEARCHING** | Amber | Looking for the 123\TUNE+ — ignition on? | The dash is looking for the distributor. |
| **CONNECTING** | Amber | The distributor's Bluetooth address | The dash found the distributor and is connecting. |
| **STARTING** | Amber | Requesting live data | Connected. The dash is asking for live data. This normally lasts under a second. |
| **LIVE** | Bright green | None | Data is arriving. In night mode the green dims to about a third. |
| **NO DATA** | Red | Connected, but the 123 isn't sending data | Connected for 3 seconds or more with no data. |
| **RECONNECTING** | Amber | Why the connection failed, then `retry in N s` | The dash lost the distributor or couldn't reach it, and tries again within 2 seconds. |
| **BLUETOOTH OFF** | Red | Why Bluetooth isn't available | The Pi's Bluetooth isn't working. |
| **KEY OFF** | Amber | Shutting down in N s | The ignition is off, and the Pi shuts down when the count reaches zero. |
| **SIMULATED** | Off | Simulated engine, or a curve file name | The dash is showing a built-in test engine, not your car. |
| **REPLAY** | Off | The drive file's name | The dash is playing back a recorded drive. |
| **STOPPED** | Red | Replay finished | A replay set to play once has ended. |

![Three status panels: SIMULATED and REPLAY with the lamp off, and STOPPED with a red lamp.](screenshots/status-other.png)
*The status panel when the dash isn't connected to a car.*

For what to do about an amber or red headline, see [Troubleshooting](#troubleshooting).

### Read the CHECK lamp

The round red lamp marked **CHECK** in the lower left corner of the gauges is a warning lamp, like the ones on a period dashboard. It stays dim while the readings look right.

It lights red when a live check finds a problem: low charging, a supply over 15 V, a hot unit, a slow, unsteady or low-vacuum idle, a stumble as the throttle opens, tuning mode, or timing that's off the loaded curve or outside your engine's published range. The timing checks need your engine picked in Settings.

If the 123\TUNE+ vacuum hose connects to a carburetor take-off rather than the inlet manifold, it sees almost no vacuum at idle, and the low-vacuum check would light the lamp at every idle. To check where it connects, open the throttle slightly from idle: vacuum from a carburetor take-off rises, and manifold vacuum falls. For a carburetor take-off, tap **TURN ON** under **Ported vacuum** on the **Calibrate** screen. The idle checks then stop judging vacuum, and still check the idle speed.

Tap the lamp to open the **Checks** screen. For each problem it shows:

- **Diagnosis:** what the dash measured and what it suggests.
- **Remedy:** what to check or adjust.
- **Basis:** where the limit comes from, for example a published figure or owner consensus.

A problem that's present now is marked **NOW**. One that has cleared stays on the list, marked **EARLIER** with the time. The lamp stays lit while a problem is present, and also after a problem clears, until you've opened the Checks screen. The list starts again each time the dash starts. To remove the problems that have cleared, tap **CLEAR EARLIER**; problems present now stay. To see the checks for a recorded drive, tap **PAST DRIVES**.

The checks are a guide. Confirm the timing with a timing light before you change anything.

### Read the Curves screen

Open the menu and tap **Curves**. The Curves screen shows your ignition curve on two oscilloscope-style scopes, with the engine's live reading on them. It answers a question no gauge can: is the distributor giving the advance your curve asks for, and does that curve suit your engine?

From the top down, the screen has:

- **The curve's name,** with a note saying where it came from. To change it, tap **CURVE…** (see [Choose and build a curve](#choose-and-build-a-curve)).
- **COMPARE WITH:** the engine whose published advance the screen shows. To choose it, open **Settings** and tap **Compare with**. **Any** followed by a model name covers every engine listed for that car, with the widest range.
- **Readouts:** **RPM**, **MEASURED °** (the advance the unit reports), **ON CURVE °** (the advance your curve gives at this speed and pressure), **DIFFERENCE °**, and **PRESSURE kPa** (manifold pressure).
- **The flag strip,** which shows the first thing worth checking, with the basis of its limit at the right. When there's more than one, it shows **+N more ›**; tap the strip to see them all. With nothing to flag, it reads "Nothing to flag. That doesn't confirm the timing: only a timing light can."
- **ADVANCE vs RPM:** the curve's RPM part in yellow, and the RPM part plus the vacuum part at the current pressure in cyan. The live reading is a cursor that should sit on the cyan trace, and recent readings trail behind it. The published range for the engine in **Compare with** is a cream band, and anything outside it shows in red.
- **VACUUM ADVANCE:** the vacuum part of the curve against manifold pressure, with the live reading on it. The legend says from what speed vacuum advance applies.

The dash runs these checks four times a second whatever screen is showing, so the CHECK lamp lights for them on the gauges too.

### Assess the timing

The assessment turns a few minutes of driving into advice on your curve.

1. In **Settings**, choose your engine under **Compare with**.
2. Drive for a few minutes through the speeds you use, holding each for a few seconds.
3. Open the **Curves** screen and tap **ASSESS**.

The dash compares up to the last five minutes of readings with the published range, in steps of 500 rpm. A speed needs at least 8 readings, about 2 seconds, to be judged. The report's subtitle shows how many minutes and readings it used, and the basis of the range. It then gives:

- **What to change,** speed by speed, for example "Lower the advance at 3000 rpm by about 14°: it reads 26.6°, and the range there is 6–19°." When every speed checked is off by about the same amount, it suggests one shift of the whole RPM curve instead. When everything is in range, it says no change is suggested.
- **Notes** on what it couldn't judge, such as speeds with too few readings, or readings with the throttle part open when no curve file is loaded.

The report changes nothing on the unit. Make the change in the 123\TUNE+ app, send the curve to the unit, then check the result with a timing light. If the light disagrees with what the dash shows, set the distributor body position instead of changing the curve.

Keep these limits in mind:

- The distributor reports the advance it commands. A timing light confirms the advance at the crankshaft.
- Only the RPM part is judged, because the published figures have no vacuum figures.
- Without your curve loaded, only readings with almost no vacuum count, and normal driving has few of them. Pick your `.123` file with **CURVE…** so part-throttle readings count too.
- Readings from the demo don't count.

### Night mode

When you turn on the panel lights, the dash fades over about a second to a backlit look: a warm glow behind each face, dimmer LCDs, and darker chrome, so it doesn't dazzle you at night. When you turn the panel lights off, it fades back to day mode.

![The dash in night mode: the gauge faces glow warmly, the chrome bezels are nearly dark, and the status panel shows LIVE.](screenshots/dash-night.png)
*Night mode, with the panel lights on.*

Night mode needs the [panel-light input](#wire-the-car-inputs). To try it without wiring, connect a USB keyboard and press `N`, which switches between day and night.

### Key-off shutdown

With the ignition input wired and a hold-up supply fitted, the dash shuts the Pi down cleanly when you turn the key off:

1. When the ignition feed goes off, the status panel shows **KEY OFF** and counts down from 5 seconds.
2. If the feed stays off, the dash finishes writing any drive recording and powers the Pi off.
3. The hold-up supply keeps the Pi running until it has finished shutting down.

If you turn the key back on during the countdown, the shutdown is canceled and the dash carries on. If the Pi starts with the ignition already off, for example on the bench, it doesn't shut down until the ignition has been on at least once.

The ignition feed sags while you crank but shouldn't fall to zero, so cranking shouldn't start a shutdown. This hasn't yet been checked in a car.

The hold-up supply hasn't been chosen or tested yet. Without one, turning the key off can cut the Pi's power before it finishes shutting down, so keep the [read-only card](#protect-the-card-from-power-cuts) turned on.

## Record and replay drives

The dash records the raw data it receives from the distributor, so you can study a drive afterward on the Drive Logs screen, or play it back on the Pi or any computer that runs 123 On Pi.

### Record a drive

The dash records every drive on its own. While it's connected to the distributor, it writes the data to a new file in `~/123 Logs` on the Pi, named for the date and time, for example `drive-2026-12-11T14-05-00.log`. Each run of the dash is one drive, because the Pi shuts down at key-off. The demo isn't recorded.

To stop recording, open **Settings** and tap **OFF** under **Record drives**.

While the read-only card is on, recorded drives disappear at the next restart. To keep drives, turn it off (see [Protect the card from power cuts](#protect-the-card-from-power-cuts)), or copy the logs off the Pi before you switch off.

### Replay a drive

1. Copy the recording off the Pi, for example with `scp`.
2. In the `123 On Pi` folder on any computer with the dash installed, run `python -m dash.app --source replay --file drive.log`.

The status panel shows **REPLAY** and the file name, and the replay starts again from the beginning when it ends. To play it once, add `--once`; the panel then shows **STOPPED** at the end. To play faster or slower, add `--speed` with a multiplier, for example `--speed 2` for double speed.

### Read a drive in Drive Logs

Open the menu and tap **Drive Logs**. The list on the left shows your recorded drives, newest first, with each file's size. Tap a drive to open it. Above the charts, the dash shows the number of frames and how long the drive was.

Choose a view with the buttons at the top right:

- **CHARTS:** RPM, advance, vacuum and battery voltage across the whole drive, each with its range of readings.
- **LOAD MAP:** where the engine spent its time, by speed (rpm, across) and manifold pressure (kPa, up). Each cell shows its share of the drive, and brighter cells had more time. Higher pressure means more load. Tune the curve where the time is.
- **CHECKS:** what the drive says about the car, in the order you'd check it:
  - **Cranking:** the lowest voltage while the engine cranked. Below about 9.6 V points to a weak battery or poor connections.
  - **Charging:** the middle battery reading above 1,500 rpm, and the share under 13.0 V.
  - **Idle:** the speed and vacuum range for most of the idle time, and whether it was steady.
  - **Hesitation:** each stumble as the throttle opened, and at what speed.
  - **Tuning mode:** whether the unit reported it during the drive.

The **PAST DRIVES** button on the **Checks** screen opens this view too.

Logs open in 123 On the Go and 123 On Mac too. Copy them from `~/123 Logs` on the Pi.

## Move between screens

Tap the menu button in the top right corner to open the menu: **Gauges**, **Checks**, **Curves**, **Drive Logs**, **Calibrate**, **Settings** and **About…**. On any screen except the gauges, tap the title in the top left corner to go straight back to the gauges.

## Run the demo

On the About screen, tap **DEMO**. The simulated engine drives every gauge, and the screens take turns every 15 seconds: the gauges, Curves, the gauges again, then Checks. The simulated engine has a fault each lap: a stumble as the throttle opens, an overcharging regulator, then a hot unit. Each fault lights the CHECK lamp until the Checks screen has shown it. The status lamp lights blue and reads **DEMO**, so the demo can't be mistaken for live readings. Touch the screen anywhere to stop: the gauges come back and the dash reconnects to the 123\TUNE+. The demo isn't recorded as a drive, doesn't count toward **ASSESS**, and its faults are cleared when it stops. To start the dash in the demo, for example on a show car, add `--demo` to the service's `ExecStart` line.

## Capture the installed curve's data

The dash doesn't read the curve stored in your 123\TUNE+ yet. To help add that, capture the data the unit sends about its curve:

1. Switch the ignition on, with the dash connected to the 123\TUNE+. Close the 123\TUNE+ app on your phone: the unit accepts one connection at a time.
2. On the Settings screen, under **Installed curve**, tap **CAPTURE**.
3. Wait for the note under it to say where the capture was saved, in `~/123 Captures` on the Pi.

The dash reconnects once, sends only its usual read requests, and pauses after each one so the replies stay apart. It never keeps the reply that holds the distributor's security settings; if that reply doesn't end cleanly, the capture stops and nothing is saved.

## Change the gauge faces

On the Settings screen, under **Gauge faces**, tap a **DIAL** color and a **NUMBERS** color. Colors that wouldn't stand out against the other choice are dimmed and can't be picked. **CLASSIC** goes back to black and cream. The dash remembers your choice. At night the numbers glow in your color, warmed by the bulbs behind the face.

## Switch night mode by hand

If the panel-light wire isn't connected, tap the moon button in the top left corner of the gauges screen. It switches between day and night. To follow the panel lights again, set **Night mode** to **AUTO** on the Settings screen.

## Choose and build a curve

On the Curves screen, tap **CURVE…** to open the curve picker. The tabs across the top group the curves by automaker; **My curves** holds the default curve and any `.123` file you put straight in `~/123 Curves`. The highlighted curve is drawn on the right: RPM advance against the bottom scale and vacuum advance against the top one. Tap **USE THIS CURVE** to put it on the Curves screen, or **CANCEL**. The dash remembers your choice.

To turn your distributor's factory figures into a curve, see the [curve guide](../Curve%20guide.md).

## Change the dash's options

The service starts the dash with `--source ble --fullscreen --night-pin 17 --ignition-pin 27`. To change an option, edit the `ExecStart=` line with `sudo systemctl edit --full 123dash`, then run `sudo systemctl restart 123dash`. Turn off the read-only card first, or your change is lost at the next restart.

| Option | Effect |
|---|---|
| `--source ble` | Read the distributor over Bluetooth. `sim` (the default) shows a built-in test engine. `replay` plays a recorded drive. |
| `--address ADDRESS` | Connect to the distributor at this Bluetooth address instead of searching. |
| `--fullscreen` | Fill the screen. |
| `--size WxH` | Window size when not full screen. The default is `1280x720`. |
| `--night-pin 17` | GPIO pin (BCM number) for the panel-light input. |
| `--night-active-high` | Use night mode when that pin is high, for a circuit that drives it high. |
| `--night on` | Start in night mode. |
| `--ignition-pin 27` | GPIO pin (BCM number) for the ignition input. |
| `--ignition-active-high` | Treat the ignition as on when that pin is high. |
| `--shutdown-delay S` | Seconds the key must stay off before shutdown. The default is `5`. |
| `--log FILE` | Record received data to this file. |
| `--file FILE` | The recording to play with `--source replay`. |
| `--once` | Play a replay once instead of repeating it. |
| `--speed X` | Replay speed multiplier. The default is `1`. |
| `--curve FILE` | Use an advance curve file (`.123`) for the test engine. |
| `--bench SECONDS` | Run for that many seconds, then print the frame rate and processor use, and quit. |
| `--screenshot FILE` | Save a picture of the dash to a PNG file after `--after` seconds, then quit. |

## Troubleshooting

### SEARCHING doesn't change

**Cause:** The dash can't find the distributor. The ignition is off, the distributor is out of range, or another device, usually your phone, is connected to it.

**Fix:**
{: style="break-after: avoid" }

1. Turn the ignition on.
2. Close the 123\TUNE+ app on your phone, or turn off the phone's Bluetooth.
3. Wait about 10 seconds. The dash keeps searching on its own.

123 On Pi hasn't yet been connected to a real distributor. Some 123\TUNE+ units might use a different Bluetooth service from the one the dash looks for. If the dash never finds your distributor while the phone app can, see [Support](#support).

### CONNECTING doesn't change

**Cause:** The dash found the distributor but can't finish connecting, often because another device connected first.

**Fix:** Disconnect your phone from the distributor, then wait. If the dash can't reach the address it remembered, it searches again on the next try.

### NO DATA

**Cause:** The Pi is connected, but the distributor isn't sending live data. The most likely reason is that the distributor expects a different start sequence from the one the dash sends. That sequence hasn't yet been confirmed against a real distributor.

**Fix:**
{: style="break-after: avoid" }

1. Turn the ignition off and on again.
2. If **NO DATA** comes back, see [Support](#support). Fixing it needs a recording of the phone app's Bluetooth traffic, and a software update.

### RECONNECTING

**Cause:** The connection dropped or the attempt failed. The detail line says why:

- **123\TUNE+ not found — ignition on?:** The distributor didn't answer.
- **Lost connection to the 123:** The connection dropped, for example when you turned the key off or the distributor went out of range.
- **Found the 123\TUNE+, but it won't connect:** The distributor answers but won't take the connection, twice running. It takes one connection at a time, so close its app on any phone nearby. If no phone is connected, move the Pi closer. Every connection attempt is recorded, with its timings and any error, in `~/123 Logs/bluetooth.log` on the Pi.
- **Other text:** The error the Pi's Bluetooth reported.

**Fix:** Wait. The dash retries within 2 seconds, again and again. If it doesn't recover, check that the ignition is on and that your phone isn't connected.

### BLUETOOTH OFF

**Cause:** The Pi's Bluetooth isn't working. The detail line says which problem:

| Detail line | Fix |
|---|---|
| Bluetooth service isn't running | Run `sudo systemctl restart bluetooth`, then check it with `sudo systemctl status bluetooth`. |
| No Bluetooth adapter found | Restart the Pi. If the message stays, run `bluetoothctl list` to check that the Pi sees its adapter. |
| Bluetooth adapter is off | Run `rfkill list`. If Bluetooth shows as blocked, run `sudo rfkill unblock bluetooth`. |
| No permission to use Bluetooth | Run `sudo deploy/install.sh` again, then restart the Pi. |

The headline stays red until Bluetooth works again, and then the dash starts searching by itself.

### KEY OFF appears while you're driving

**Cause:** The ignition input lost its signal: a loose wire, a blown fuse, or a feed that isn't live with the key on.

**Fix:** Turn the key off and on to cancel the countdown, if there's time. Then check the fuse, the wiring, and that the feed you tapped is live whenever the key is on.

### The Pi doesn't shut down at key-off

**Cause:** The ignition input isn't wired, isn't working, or read off when the Pi started.

**Fix:**
{: style="break-after: avoid" }

1. Check the ignition wiring against [Wire the car inputs](#wire-the-car-inputs).
2. Turn the key on, wait for the dash, then turn it off. The Pi only shuts down after it has seen the ignition on.
3. If **KEY OFF** appears but the Pi doesn't power off, run `journalctl -u 123dash` and look for the power-off command and any error after it. Running `sudo deploy/install.sh` again reinstalls the power-off permission.

### Night mode doesn't switch on

**Cause:** The panel-light input isn't wired, is wired to the wrong feed, or the LED is the wrong way round for your car's earth.

**Fix:**
{: style="break-after: avoid" }

1. Check that you tapped the instrument illumination feed, not the headlamps.
2. On a positive-earth car, reverse the optocoupler's LED (see [Wire the car inputs](#wire-the-car-inputs)).
3. Press `N` on a USB keyboard to check that night mode itself works.

### Night mode is on during the day

**Cause:** The input reads backwards. Your circuit drives the pin high, or the dash is set up with `--night-active-high` for a circuit that pulls it low.

**Fix:** Add or remove `--night-active-high` (see [Change the dash's options](#change-the-dashs-options)).

### SIMULATED appears in the car

**Cause:** The dash is running its test engine, not reading the distributor. The readings aren't from your car.

**Fix:** Make sure the service's `ExecStart=` line includes `--source ble` (see [Change the dash's options](#change-the-dashs-options)).

### The gauges show dashes

**Cause:** No data has arrived for more than a second. The status panel says why.

**Fix:** Follow the steps for the headline the status panel shows.

### The screen stays black

**Cause:** The display overlay is missing or wrong, or the dash didn't start.

**Fix:**
{: style="break-after: avoid" }

1. Check the overlay line in `/boot/firmware/config.txt` (see [Set up the display](#set-up-the-display)).
2. Connect over SSH and run `journalctl -u 123dash -f` to see any errors.
3. Run `sudo systemctl status 123dash` to check that the service is running.

### Changes disappear after a restart

**Cause:** The read-only card (overlay file system) is on.

**Fix:** Turn the overlay off with `sudo raspi-config`, reboot, make your changes, then turn it back on.

### Forget the remembered distributor

The dash keeps the distributor's Bluetooth address in `~/.config/123dash/state.json`. It already searches again when that address stops answering. To make it forget the address, for example after you fit a new distributor, delete that file and run `sudo systemctl restart 123dash`.

## What hasn't been tested yet

123 On Pi has been tested with its built-in test engine, against a simulated Bluetooth connection, and with sample readings from a real 123\TUNE+ published by an earlier researcher. It hasn't yet been used in a car. In particular:

- **The start sequence:** The requests the dash sends to start live data come from earlier public research and haven't been confirmed against a real distributor. If they're wrong, the dash shows **NO DATA**. Confirming them needs a recording of the phone app's Bluetooth traffic.
- **Your distributor's Bluetooth service:** Some 123\TUNE+ units might use a different Bluetooth service from the one the dash looks for. Those units would stay at **SEARCHING**.
- **Gauge calibration:** The scaling for volts and coil current might differ slightly from what the phone app shows.
- **Hold-up power:** No hold-up supply has been chosen or tested, so key-off shutdown hasn't run with real hardware. The shutdown logic itself has been tested.
- **Installing on a Pi:** The install script and display setup haven't yet been run on a real Pi.
- **In the car:** Cranking, the panel-light and ignition inputs, and a side-by-side comparison with the phone app are still to do.

## Privacy

123 On Pi works entirely on the Pi. Endogen LLC doesn't receive any of your data.

- **What it reads:** Live readings from your distributor, and the two car inputs.
- **What it never asks for or stores:** Your distributor's PIN or other security settings. The dash discards any reply about them unread and never records it.
- **Where data goes:** Only to the screen, and to a recording file if you turn recording on. The dash includes no analytics or tracking and sends nothing over the internet.
- **What it stores on the Pi:** The distributor's Bluetooth address, in `~/.config/123dash/state.json`, and any drive recordings you make.

For Endogen's full privacy policy, see the [Endogen privacy policy](https://endogenllc.com/privacy/).

## Support

For help, email [support@endogenllc.com](mailto:support@endogenllc.com). Include the headline and detail line the status panel shows, your Pi model and display, and, if you can, the output of `journalctl -u 123dash -b`.

For updates and more information, visit the [123 On Pi page](https://endogenllc.com/123onpi/).
