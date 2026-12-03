---
name: "u1-calibration"
description: "Run Yarden's Snapmaker U1 calibration suite: generate calibration prints (temperature tower, flow, pressure advance, retraction, max volumetric flow, cooling, shrink and skew frame, head alignment) for a filament and head, record what they showed, and read the calibration history. Use whenever Yarden asks to calibrate the U1, a filament, a spool or a head, asks what to calibrate next, reports a calibration result ('segment 4 looked best', 'the frame measured 99.4'), loads a new spool, or asks which temperature, flow or pressure advance to print a filament with. Also use before generating any other G-code for the U1, to print with the calibrated values."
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

Tests, in the order to run them per filament: `temp_tower`, `max_flow`, `pressure_advance`, `flow`, `retraction`, `cooling`, `dimensions`. Printer-level: `head_alignment` (needs filament in at least two heads, ideally contrasting colours against head 1).

`generate` writes the file into the U1 jobs folder and returns its name. Then **open it in the viewer with the open-u1-viewer skill**, as with any G-code. Never send it to the printer unless Yarden asks.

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

## If the GUI says it can't load the data

The background launcher started at Windows sign-in is an older copy. Ask Yarden to end `pythonw.exe` in Task Manager and click the **U1 Viewer** shortcut, or sign out and back in.
