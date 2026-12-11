# Curve guide: from factory figures to a 123\TUNE+ curve

This guide shows how to turn the advance figures for an original distributor into a curve for the 123\TUNE+. It also shows how to check the result with 123 On Pi, 123 On Mac or 123 On the Go. The figures in the example are made up to show the method; they don't belong to any particular engine.

The apps never send a curve to the distributor. You enter the finished curve in the official 123\TUNE+ app.

## How the 123\TUNE+ builds the advance

The unit adds two curves together:

- **The RPM curve** replaces the centrifugal weights. It gives advance against engine speed.
- **The vacuum curve** replaces the vacuum unit. It gives extra advance against manifold pressure, and it only applies above a set engine speed.

Both curves use **crankshaft** degrees and **crankshaft** rpm. Each is a list of points joined by straight lines; beyond its first and last point, a curve holds that point's value.

The RPM curve holds **total** advance: the static timing plus the centrifugal advance. The apps read the unit's advance the same way.

## What you need

- The centrifugal figures for your distributor: from the workshop manual, the Lucas or Bosch data sheet, or the number stamped on the distributor body.
- The vacuum unit's figures, if it has one.
- The static timing for your engine.

## Convert the RPM curve

1. **Find out whether the figures are distributor or crankshaft figures.** Data sheets usually give distributor degrees at distributor rpm. The distributor turns at half engine speed, so double **both** numbers. Workshop manuals often give crankshaft figures already; they say "crankshaft" or "engine".
2. **Add the static timing to every point,** unless the source says its figures already include it. The total at idle should equal the static figure.
3. **Start at 500 rpm and finish at 8000 rpm.** The 123\TUNE+ app expects its first point at 500 rpm and its last at 8000 rpm. Repeat the static figure at 500 rpm, and the full advance at 8000 rpm.

### Example: an RPM curve

A data sheet gives these distributor figures, and the engine's static timing is 8° BTDC.

| Distributor rpm | Distributor degrees | Crankshaft rpm | Crankshaft degrees | Total with 8° static |
|---|---|---|---|---|
| 400 | 0 | 800 | 0 | 8 |
| 600 | 3 | 1200 | 6 | 14 |
| 1000 | 6 | 2000 | 12 | 20 |
| 2000 | 10 | 4000 | 20 | 28 |

The 123\TUNE+ RPM curve is then:

| rpm | Advance |
|---|---|
| 500 | 8° |
| 800 | 8° |
| 1200 | 14° |
| 2000 | 20° |
| 4000 | 28° |
| 8000 | 28° |

## Convert the vacuum curve

A vacuum unit is specified in **vacuum**: how far the pressure is below the air outside, in inches or millimeters of mercury. The 123\TUNE+ measures **absolute** manifold pressure in kPa. High vacuum is low absolute pressure, so the curve runs the other way round.

1. **Convert the vacuum to kPa:** multiply inches of mercury (inHg) by 3.386, or millimeters (mmHg) by 0.1333.
2. **Subtract from the air pressure** to get absolute pressure. At sea level that's about 100 kPa. The apps measure your local air pressure at key-on; it's shown on the Calibrate screen.
3. **Double the degrees** if the vacuum unit's figures are distributor degrees.
4. **Write the points in order of pressure,** lowest first: full advance at low pressure, no advance at high pressure.
5. **Set the speed vacuum advance starts at.** The unit applies no vacuum advance below it, so idle stays steady.

### Example: a vacuum curve

A vacuum unit starts to move at 4 inHg and gives 8 distributor degrees at 12 inHg.

| Vacuum | kPa of vacuum | Absolute pressure (100 − vacuum) | Crankshaft degrees |
|---|---|---|---|
| 4 inHg | 13.5 | 86.5 kPa | 0 |
| 12 inHg | 40.6 | 59.4 kPa | 16 |

The 123\TUNE+ vacuum curve is then:

| kPa | Advance |
|---|---|
| 0 | 16° |
| 59 | 16° |
| 87 | 0° |
| 100 | 0° |

Some vacuum units *retard* the timing instead. Their degrees are negative, and they act at high vacuum (on the overrun) rather than at part throttle.

## Check the curve with the apps

1. **Look at it.** Save the curve as a `.123` file and put it in `~/123 Curves` on the Pi. On the Curves screen, tap **CURVE…**, find it under **My curves**, and check the shape against the figures you started from. Tap **USE THIS CURVE**.
2. **Compare it with the published range.** On the Settings screen, under **Compare with**, pick your engine. If the loaded curve leaves the published range, the Curves screen flags where.
3. **Set the timing-light offset.** On the Calibrate screen, hold a steady speed, read the crank pulley with a timing light, and enter what it reads. The checks then judge where the spark actually fires.
4. **Drive, then assess.** After a few minutes of normal driving, tap **ASSESS** on the Curves screen. It compares the readings at each speed with the published range and suggests any change.
5. **Change one thing at a time.** Adjust the RPM curve or the vacuum curve, not both, and check the result before the next change.

On the Mac and iPhone, load the file with **Load Curve File…** on the Curves tab instead.

## The preset curves

The curve picker's maker tabs hold curves converted from the tables in 123ignition's 123\SWITCH installation manuals. Those tables give each curve as a start speed, a full-advance point and a vacuum range, and they exclude static timing.

- A curve whose distributor number matches a known engine has that engine's static timing added.
- A curve whose name ends in **(add static)** doesn't: add your engine's static timing to its RPM curve before you use it.

These curves are starting points, not a substitute for your engine's own figures.
