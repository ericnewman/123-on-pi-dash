# MGB dash bezel (fit prototype)

A bezel that mounts the 5-inch Raspberry Pi Touch Display 2 in the dash of a 1979 MGB, in the opening of the center vent. It's a fit prototype: physical fit and print behavior haven't been verified.

| File | What it is |
|---|---|
| `output/bezel_PROTOTYPE.stl` | The complete printable bezel: front trim, a 16 mm rear sleeve that slides into the dash opening, and four screen mounting pads. |
| `output/face_fit_gauge.stl` | A 2 mm slice of the front trim, to check the screen aperture before printing the full part. |
| `output/dash_fit_gauge.stl` | A 3 mm slice of the sleeve, to check the fit in the dash opening. |
| `output/*.step` | The same three parts as editable solids. |
| `output/validation.json` | The checks and volumes from the last build. |
| `build.py` | The CadQuery script that generates all of the above. |

All dimensions are in millimeters. Import at 100% scale.

## Dimensions

- **Visible flange:** 151.2 × 111.6 mm, with 6 mm corner radii (provisional) and a 0.8 mm round on the front edge.
- **Screen:** 143.83 × 91.3 mm glass, fully exposed through a 144.43 × 91.9 mm aperture. The glass front sits 0.5 mm behind the bezel face.
- **Sleeve:** 135.4 × 92.4 mm outside, which leaves 0.3 mm per side in the measured 136 × 93 mm vent opening. It projects 16 mm behind the dash face; total depth is 21.5 mm.
- **Projection:** the flange stands 5.5 mm proud of the dash, the glass 5 mm.
- **Mounting holes:** four 4 mm clearance holes at a 104.37 × 51.5 mm pitch. From the top-left corner of the glass, they're at x = 20 and 124.37 mm, y = 21 and 72.5 mm.
- **Pads:** 3 mm thick, their mating face 10.38 mm behind the glass front.

## Print and fit

1. Print the two fit gauges first, and check them against the screen and the dash opening.
2. Print the bezel face down on the bed, with the sleeve pointing up.
3. Turn on supports, and check the slicer preview. The four mounting pads overhang inward and need support underneath; the rounded front edge might too.

No slicer profile or G-code is included.

The rear clearance is assumed, not measured. The model assumes the full-width glass clears a ledge 3 mm behind its front surface, and the rest of the display fits through a 129.4 × 82 mm opening. Check these against your display before fitting it, and don't force the glass. Hold the screen by the mounting pads, not by clamping the glass against the ledge. The sleeve centers the bezel in the opening and gives a surface for adhesive or a future mount; screw positions into the dash aren't specified.

## Rebuild

From the repository root:

```bash
uv run --with cadquery python hardware/mgb-panel/build.py
```

The script writes the parts to `output/` and checks that each is a single valid solid, that the STEP files reimport with the same volume, that the pad holes and sleeve are clear, the rear depth, and that the bezel's volume matches the previous build. Change that last value in `build.py` when you change the design on purpose.
