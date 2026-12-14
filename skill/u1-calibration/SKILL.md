---
name: "u1-calibration"
description: "Run Yarden's Snapmaker U1 calibration suite: generate calibration prints (temperature tower, flow, pressure advance, retraction, max volumetric flow, cooling, shrink and skew frame, head alignment) for a filament and head, record what they showed, and read the calibration history. Use whenever Yarden asks to calibrate the U1, a filament, a spool or a head, asks what to calibrate next, reports a calibration result ('segment 4 looked best', 'the frame measured 99.4'), loads a new spool, or asks which temperature, flow or pressure advance to print a filament with. Also use before generating any other G-code for the U1 (parts, plates, caps, brackets), to print with the calibrated values and to fill solid layers with its polygon fill rather than a hand-written one."
---

# U1 calibration suite

The suite lives in Yarden's U1 viewer repo, `D:\Google Drive (Studio)\My Drive\claude\u1` on his Windows laptop:

- `calibration/u1cal/`: the generators and data code (Python, standard library only).
- `calibration/data/`: `heads.json` (which filament is in which head), `filaments/<id>.json` (current best values), `printer.json`, and `history.jsonl` (every print and result, append-only). It's in git, so commit after recording results.
- `calibration.html`: the GUI, at `http://localhost:8765/calibration`, served by the same launcher as the viewer. Yarden can do everything there himself; you use the command line for the same actions.

Heads are numbered 1-4 like the printer's screen (T0-T3 in G-code).

A filament's id is its brand, material and colour (`snapmaker-pla-red`; a colour without a name uses its hex). Two colours of one brand and material are two filaments. Renaming (a new colour, brand or material) keeps the history: old ids in `history.jsonl` resolve through rename entries. In the GUI, Yarden swaps heads by dragging.

## Command line

Run from the `calibration` folder. Output is JSON.

```
python -m u1cal status                                    # heads, filaments, values, prints awaiting a result
python -m u1cal suggest <test> --filament <id> [--head N] # the range it would print
python -m u1cal generate <test> --filament <id> [--head N] [--set key=value ...]
python -m u1cal record <print id> --hood open|closed --set pick=<value> [--set key=value ...] --notes "..."
python -m u1cal value <filament id> <key> <value> --hood open|closed --notes "where it came from"
python -m u1cal plate <test>:<filament>[:<head>] ... [--plan]  # up to 4 prints of one material, printed object by object
```

The temperature tower is OrcaSlicer's own model, sliced by the installed Snapmaker Orca (`orca.py`); its blocks are embossed with their temperatures in 5°C steps, so ranges snap to multiples of 5 between 170 and 350. Its result takes `looks` (best-looking block), `strongest` (strongest when snapped) and `pick` (the temperature to use, usually the hottest block that still looks clean). Temperature towers share a plate only with other temperature towers.

Max volumetric flow is OrcaSlicer's own max flowrate test, also sliced by Snapmaker Orca: a 180x100mm comb printed as one 0.7mm wall in vase mode (0.32mm layers), its speed raised every layer so the flow at height h mm is `start + h x step` mm³/s (`step` is mm³/s per 1mm of height; Orca cuts it at `(end - start + 1) / step` mm). Run it at the filament's calibrated temperature. Its result `pick` is the flow at the highest whole millimetre where the wall is still clean (Yarden measures with calipers where it first goes thin, gappy, matte or rough, or the extruder clicks); the suite stores 90% of it. The comb takes a plate of its own. Its base is stronger than Orca's (8mm brim outside and 3mm inside, joined to the wall, side fan off) because the first one peeled off the plate: a comb that comes loose says nothing about flow, so skip it and reprint.

The hand-drawn tests (research: `reports/Calibration print best practice.md`) print like real parts: the U1 profile's feature speeds and accelerations (outer wall 200mm/s at 5000, top 2000, first layer 50mm/s at 500), capped by the filament's max volumetric flow, with its calibrated temperature, flow ratio, fan, retraction, 2mm wipe and minimum layer time. Every calibration print, the Orca-sliced ones too, leaves out the U1's own pressure advance measurement (`SM_PRINT_FLOW_CALIBRATE`): it reads low for some filaments and would override the file. Each head prints with its calibrated pressure advance instead (a value measured on that head wins). Tell Yarden to leave Dynamic Flow Calibration off if he starts a calibration file from the screen.

- `pressure_advance`: nested 90° corners, one per value, 3 lines wide and 4 layers tall, at outer-wall speed and 5000 acceleration. Pick the sharpest tip with even arms. Pass 1 covers the material's range in 0.005 steps; pass 2 (±0.02 in 0.002 steps) only follows a pattern pick that was inside its range. (Old prints in the history were single lines; their labels still read "Line".)
- `flow`: nine round pads, 2 solid layers, 3 of sparse infill, 5 top layers with a spiral top. Pick the pad whose spiral turns just touch, no gaps and no ridges; between two, the higher (a marker rubbed on and wiped off shows gaps on light or glossy filament). Coarse then fine: pass 1 is ±12% in 3% steps around the starting value, pass 2 is ±4% in 1% steps around a pass-1 pick that was inside its range, then 0.5% only if two pads look alike. An edge pick, or a value from the retired square pads, starts over with a coarse pass.
- `retraction`: two hollow pillars, from 0mm in 0.1mm steps, 2mm per segment, printed 10°C hotter than calibrated (`hotter`), three crossings per layer. The bottom segment should string; pick one segment above the lowest clean one. A test where every segment is clean says nothing: raise `hotter` and run again.
- `cooling`: one tower, the fan stepping up every 5mm band (`band_height`), each band with a 40° then 60° overhang. Judge the upper part of each band. (Old prints were side-by-side columns.)
- If a pick is the first or last value of its range, the real value may lie past it: say so and suggest a shifted re-run before treating it as final.

Tests, in the order to run them per filament: `temp_tower`, `max_flow`, `pressure_advance`, `flow`, `retraction`, `cooling`, `dimensions`. Printer-level: `head_alignment` (needs filament in at least two heads, ideally contrasting colours against head 1).

`generate` writes the file into the U1 jobs folder and returns its name. Then **open it in the viewer with the open-u1-viewer skill**, as with any G-code. Never send it to the printer unless Yarden asks.

## Building or changing a test: three rules

These come from a mistake on 2026-12-14. The flow test had a fine pass and no coarse pass, and it was centred on a value from a broken older test. Yarden's picks walked 1.00, 0.96, 0.92, costing three prints, even though the research had described Orca's two-pass method.

1. **Copy a proven procedure.** Build every test from a named reference (Orca's calibration pages and source, Ellis' Print Tuning Guide, Klipper's docs) and match it step by step: the passes, ranges, step sizes, speeds and how the result is read. Write the reference in the test's comment, and explain any departure from it in the code and to Yarden before he prints it. Re-read the research notes (`reports/Calibration print best practice.md`) for that test first.
2. **Check readability before printing.** For each test, ask whether neighbouring steps can be told apart by eye on this filament (light or glossy colours hide flow and stringing). If not, use bigger steps, a coarse pass first, or a reading aid in the notes (marker on flow pads, raking light, snapping). Never narrow a range around a value that came from a retired test design or from an edge pick.
3. **Watch for a walking result.** If a pick lands on the edge of its range twice in a row on the same side, stop. Question the test (the step size, the centre, whether it can show a difference at all) and tell Yarden before he prints again. Don't just move the range again.

## Plates

A plate holds up to four filament prints of one material, printed one object after another (each finished before the next starts), so heads swap only between objects. `--plan` checks the layout without writing a file. The planner uses Orca's U1 by-object rules: prints at least 72.5mm apart, and prints taller than the 26mm gantry rod keep a Y band to themselves (tallest last). Four of any one test fit for every material, except the max-flow comb (one per plate); on a plate of two or more, use the 60mm shrink frame (the CLI does this itself). One head can't print two different filaments on a plate; if a filament isn't in the head it's assigned to, the result says to load it first. Pass that on. Each print on a plate gets its own history entry, recorded as usual.

## Recording results

- **Always ask whether the hood was open or closed** for every result, every firmware run and every value set by hand, and never guess or carry it over from an earlier result. `record` and `value` refuse to save without it. Ask it in the same message as any other question about the result. The launcher logs the chamber temperature during calibration prints by itself (`chamber` on a print's result and history); it isn't a substitute for asking, and prints without it are simply not logged. There's no room sensor: `before` is about room temperature only when `cold` is true.
- For prints with a "pick" result, `pick` is the value of the chosen option (a temperature, flow ratio, PA value, retraction length, mm³/s or fan %), not the segment number. Translate what Yarden says ("segment 4 from the bottom") using the print's notes in `status`, and say back which value that is.
- `dimensions` takes `measured_x`, `measured_y`, optional `diag_ac`, `diag_bd` and `corner_lift`. `head_alignment` takes `head2_x`, `head2_y`, ... in mm.
- Recording applies the value to the filament (or printer) and logs from → to. Tell Yarden the change in one line.

## Learning from the history

`suggest` already narrows ranges around a filament's own calibrated value, or the average of other filaments of the same material. When Yarden asks what to do next or why a print went wrong, read `history.jsonl` and look for: results that differ between hood open and closed, values drifting on the same filament over time (moisture, nozzle wear), and filaments of one material that disagree.

## Printing anything else

When you generate other G-code for the U1, take nozzle temperature, flow ratio, pressure advance, retraction, fan and max volumetric flow for each head's filament from `status` (calibrated values, else the material defaults it shows), and say which values are still defaults.

### Toolpaths for solid layers

Never write your own fill for anything but a plain rectangle. Use `fill.py`: `calibration/u1cal/fill.py` in the repo, or `scripts/polygon_fill.py` bundled with this skill when you're in a chat without the repo. They're the same file, standard library only, and work with any writer that has `travel(x, y)`, `extrude(x, y, w, h, speed)` and `kind(name, w)` (the suite's `Gcode`, or u1-gcode-kit's writer through a thin adapter).

```python
from u1cal.fill import solid_layer, l_shape           # or: from polygon_fill import ...
plan = solid_layer(g, outline, 0.5, 0.2, 30, walls=2, wall_speed=25)               # layer 1
plan = solid_layer(g, outline, 0.42, 0.2, 60, angle=plan["angle"] + 90, first_layer=False)  # next solid layer
```

`outline` is a list of (x, y) corners in mm, either winding; `holes=[ring, ...]` for holes. `plan_fill()` returns the same plan without printing it, with `strokes`, `travel` and `angle`, so you can check it first. These rules are why (research: `reports/Solid layer toolpaths for polygons.md`); keep them if you ever have to fill by hand:

- **Lines run parallel to one of the part's own edges**, never at Orca's fixed 45°. At 45° an L splits into many short strokes with travel between them, which is how the L-leg caps came out. Along its own edges, an L, a rectangle with a tab or a U is one continuous zigzag from one arm's tip to the other.
- **Choose which end of the first line to start from** so the zigzag turns each inside corner on the straight side. A link may be at most 3 line spacings long and must stay inside the shape; otherwise end the stroke (never draw a long link along a step, on top of the next line).
- **Spacing = width − height × (1 − π/4)** (0.457 mm at 0.5 × 0.2), fitted so a whole number of lines fits each band between corners, with a line at every wall's distance. Extrude spacing × height per mm, not width × height.
- **Walls first on layer 1** (outer wall first), and fill line ends overlap the inner wall by about 15% of a spacing. First layer at 20–40 mm/s (the U1 caps it at 50).
- Turn the lines 90° on each following solid layer.
- After generating, check the plan: `len(plan["strokes"])` should be 1 for an L, a tab or a U, and only holes or shapes like an H should need more. Look at the first layer in the viewer before sending.

## If the GUI says it can't load the data

The background launcher started at Windows sign-in is an older copy. Ask Yarden to end `pythonw.exe` in Task Manager and click the **U1 Viewer** shortcut, or sign out and back in.
