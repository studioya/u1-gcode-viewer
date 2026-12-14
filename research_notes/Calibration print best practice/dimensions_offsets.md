# Dimensional and multi-head calibration prints on Klipper: shrinkage, XY skew, toolchanger XY offsets

Research date: 2026-12-14. About 20 tool calls. Several primary pages (CaliFlower on Printables, Bambu wiki, Snapmaker U1 wiki) refused automated fetches, so some points rest on search snippets. These are flagged.

## Shrinkage / dimensional accuracy: test design and measurement

### Takeaway
Don't tune shrinkage from the outside of a small cube. Outside dimensions add flow and line-width error, and caliper error on a 20 mm part is a large percentage. Use a large (about 100-150 mm) flat cross or star part such as CaliFlower or Calistar. Measure an outside AND a matching inside span on each axis so flow and line-width error cancel. Let the part cool fully and take it off the bed first. Calibrate per filament, colour included, and set it as the slicer's per-filament shrinkage, not by changing flow or steps.

### Cited Findings
- Ellis's Print Tuning Guide has no dedicated shrinkage or dimensional-accuracy article (the site index lists none). The relevant material is in "Misconceptions & Bad Advice" — [Ellis index](https://ellis3dp.com/Print-Tuning-Guide/), [Misconceptions](https://ellis3dp.com/Print-Tuning-Guide/articles/misconceptions.html)
- Ellis on measuring walls: "Two walls does NOT equal line width * 2 in some slicers". He also says you are "always measuring the bit that sticks out most", because layer wobble and inconsistent extrusion inflate outside readings — [Ellis, Misconceptions](https://ellis3dp.com/Print-Tuning-Guide/articles/misconceptions.html)
- Ellis on small errors: 0.42 vs 0.40 mm is about 5%, "a huge adjustment". Consumer calipers, caliper pressure and filament-diameter variation add error, so make dimensional adjustments on larger objects, where these errors are proportionally smaller — [Ellis, Misconceptions](https://ellis3dp.com/Print-Tuning-Guide/articles/misconceptions.html)
- Ellis's stance: tune extrusion multiplier for a perfect top surface, then fix dimensions with the slicer's shrinkage compensation or horizontal expansion. Don't make a print gappy or rough to hit a dimension — [Ellis, Misconceptions](https://ellis3dp.com/Print-Tuning-Guide/articles/misconceptions.html)
- Calistar (open-source CaliFlower alternative) measures outside X, inside X, outside Y, inside Y and two outer diagonals. Its stated reason: "for every outer measurement, you have a corresponding inner measurement to offset a wrong/uncalibrated flow value or E-steps" — [Calistar wiki: Measuring](https://github.com/dirtdigger/fleur_de_cali/wiki/Measuring)
- Calistar on cooling: "let the print cool down completely to avoid any warping". Remove it from the bed before measuring, because functional parts are not used attached to the bed, so that shrinkage should be allowed to happen — [Calistar wiki: Measuring](https://github.com/dirtdigger/fleur_de_cali/wiki/Measuring)
- Calistar caliper technique: measure inside spans with the caliper tips, from the top of the part (the jaws are offset). Built-in rests hold the calipers flush. Measure each location up to 3 times and average — [Calistar wiki: Measuring](https://github.com/dirtdigger/fleur_de_cali/wiki/Measuring)
- Calistar's example size is 150 x 5 mm (parametric). The wiki gives no minimum-size rule — [Calistar wiki: Measuring](https://github.com/dirtdigger/fleur_de_cali/wiki/Measuring)
- Calistar separates three error sources:
  - shrinkage, fixed in the slicer;
  - steps/mm or Klipper rotation_distance, fixed in firmware;
  - non-linear motion, which can't be fully fixed.

  It recommends changing rotation_distance only if the data says so: the part comes out larger than designed, the X and Y corrections differ by more than 2 sigma, or shrinkage exceeds the material's plausible maximum — [Calistar wiki: Dimensionality](https://github.com/dirtdigger/fleur_de_cali/wiki/Dimensionality)
- Calistar's maximum expected shrinkage: ABS 1.6%, PETG 0.8%, PLA 0.3%. Cited literature gives about 0.35-1.1% for ABS (Marwah et al.) and 1-2.5% for ABS annuli, with inner and outer diameters shrinking differently (Ahmed et al.) — [Calistar wiki: Dimensionality](https://github.com/dirtdigger/fleur_de_cali/wiki/Dimensionality)
- Applying the value: use the per-filament shrinkage setting in OrcaSlicer or SuperSlicer, which you set once. Scaling the model works too, but must be redone on every slice — [Calistar wiki: Dimensionality](https://github.com/dirtdigger/fleur_de_cali/wiki/Dimensionality)
- StealthChanger build docs: calibrate shrinkage per filament, "including different colours of the same brand", with CaliFlower (paid) or Calistar (free). Don't rely on a calibration cube — [StealthChanger docs: Printing](https://sdylewski.github.io/StealthChanger/Building/Printing); [CaliFlower](https://www.printables.com/model/682023-califlower-calibration-stl-calculator-mk1); [Calistar](https://www.printables.com/model/778188-calistar-parametric-open-source-alternative-to-cal/files)
- Bambu wiki formula: compensation % = measured / designed x 100 — [Bambu wiki, 3D prints shrinkage](https://wiki.bambulab.com/en/knowledge-sharing/3d-prints-shrinkage) (from search snippet; not fetched)
- On anisotropic materials (nylon, fibre-filled), measure X and Y separately, because one percentage may not correct both axes — snippet only, from search results; I did not verify which source said it ([search hit list incl. Bambu wiki](https://wiki.bambulab.com/en/knowledge-sharing/3d-prints-shrinkage))

### Inferences
- Averaging works because of geometry. An outside span reads as true length plus about 2·e, where e is the per-wall bulge from flow or line-width error. An inside span reads as true length minus about 2·e. So (outside + inside)/2 cancels e to first order, leaving scale error (shrinkage or steps). Centre-to-centre features cancel e for the same reason, since both edges of every feature move together. Calistar's design relies on this, but the wiki doesn't give the algebra.
- Size: a 0.02 mm caliper resolution is 0.1% on a 20 mm cube but about 0.013-0.02% on a 100-150 mm part. PLA shrinkage of about 0.3% is only 0.06 mm on 20 mm, at caliper noise level, so the 100 mm+ rule holds.
- For ABS/ASA (ASA was not covered by any source), shrinkage is several times PLA's and depends on chamber temperature, so calibrate with the hood/enclosure in the same state as real prints. This fits the project's existing rule to record hood state.

### Gaps
- No source gave a specific cooling time in minutes. The guidance is only "completely cool, off the bed".
- No source covered ASA specifically.
- CaliFlower's own page (Printables) returned 403, so its exact procedure and calculator method were not verified.

## XY skew (Klipper skew_correction)

### Takeaway
Klipper's method prints a square calibration object with flats on its corners (Thingiverse 2563185, commonly called YACS, or 2972743 for all planes). You measure AC and BD (diagonals) and AD (one side), excluding the corner flats, and pass them to `SET_SKEW XY=AC,BD,AD`. Measure across features, not to a printed corner point: corners round over and bulge, which corrupts the diagonals.

### Cited Findings
- Test object: Thingiverse thing:2563185 (one plane per print, corner A toward the plane's origin). thing:2972743 covers all planes in one model. Disable skew first with `SET_SKEW CLEAR=1` or by removing `[skew_correction]` — [Klipper Skew Correction](https://www.klipper3d.org/Skew_Correction.html)
- Measurements: AC = diagonal A to C, BD = diagonal B to D, AD = side A to D. Klipper says to exclude "the flats some test objects have on the corners" — [Klipper Skew Correction](https://www.klipper3d.org/Skew_Correction.html)
- Commands, in order:
  1. `SET_SKEW XY=140.4,142.8,99.8` (XZ and YZ can be added);
  2. `SKEW_PROFILE SAVE=name`, then `SAVE_CONFIG`;
  3. `SKEW_PROFILE LOAD=name` in start G-code, after homing and after any purge or wipe near the edges;
  4. `SET_SKEW CLEAR=1` in end G-code.

  — [Klipper Skew Correction](https://www.klipper3d.org/Skew_Correction.html)
- Verify: reprint with correction on. Run `CALC_MEASURED_SKEW AC= BD= AD=` and check the result is lower than `GET_CURRENT_SKEW` — [Klipper Skew Correction](https://www.klipper3d.org/Skew_Correction.html)
- Klipper recommends squaring the printer mechanically first. Software correction is a supplement. Correction can push moves past the X/Y limits, so keep parts away from the edges — [Klipper Skew Correction](https://www.klipper3d.org/Skew_Correction.html)
- Formula (klippy/extras/skew_correction.py, ported from Marlin):
  - side = sqrt(2·AC² + 2·BD² − 4·AD²) / 2
  - factor = tan(π/2 − acos((AC² − side² − AD²) / (2·side·AD)))
  - applied as x' = x − y·xy_factor (plus Z terms)

  — [Klipper source](https://raw.githubusercontent.com/Klipper3d/klipper/master/klippy/extras/skew_correction.py)
- Calistar also measures skew, from outer X, outer Y and both diagonals, and its spreadsheet outputs the `SET_SKEW XY` command. A skew of θ over length L gives an offset of L·sin θ, so 0.1° over 235 mm is about 0.4 mm. Skew can't be tuned iteratively the way dimensions can — [Calistar wiki: Skew](https://github.com/dirtdigger/fleur_de_cali/wiki/Skew)

### Inferences
- The formula uses the parallelogram law: side is the other side (AB), derived from the two diagonals and AD. Error in AC and BD feeds straight into it, and the useful signal is only the small difference AC − BD. On a 100 mm square, 0.1° of skew makes the diagonals differ by about 0.25 mm. A 0.1 mm error from a rounded or blobbed corner (seam, corner bulge from pressure advance or acceleration) is therefore a large fraction of the signal. That is why test objects put flats or measuring tabs at the corners, and why Klipper says to measure excluding them.
- Line-width error adds roughly equally to AC and BD, so it mostly cancels in the AC−BD difference. Corner defects are not symmetric (seam placement differs per corner), so they don't cancel. Put the seam away from the measured corners or features.
- Measure several times and average. Bigger is better (Klipper's example values are about 140 mm diagonals).

### Gaps
- The Klipper docs don't explicitly name "YACS" or "CaliFlower". The YACS name for thing:2563185 is from memory and was not verified against Thingiverse.
- No source quantified diagonal-measurement error from rounded corners. The reasoning above is inference.

## Toolchanger XY offset calibration (vernier/comb prints)

### Takeaway
The common print-based method is a comb or vernier pair: the reference tool (T0 / Tool 1) prints one comb and each other tool prints the matching comb next to it, with one zone each for X and Y. You read which line pair aligns and add that value to the tool's offset; T0's offset is always 0. Typical resolution is 0.1 mm per mark, with interpolation to 0.05 mm (Prusa XL, Hydra). Ranges are about ±1 mm. Finer 0.05 mm pitch-difference verniers and scanner/camera phase methods reach about 0.015-0.03 mm. Mechanical probes and cameras (Nudge, Sexball, kTAMV, Bambu's camera, Snapmaker's auto-calibration) do the first pass; prints verify.

### Cited Findings
- Prusa XL manual check, after automatic Tool Offset Calibration:
  - The print has an X zone and a Y zone, each with one comb per non-reference tool, compared against Tool 1.
  - The largest mark is 0 and the medium marks are 0.5 mm. The range is ±1 mm.
  - If two marks align equally, average them (0 and +0.1 gives +0.05). That implies 0.1 mm per mark and 0.05 mm effective resolution.
  - Add the value to the existing offset, then reprint to verify.
  - Use PLA on the Satin sheet, avoid dark colours for contrast, clean with 90%+ IPA, and remove plastic residue from the rails and belts afterwards.

  — [Prusa: Multi-tool manual calibration (XL)](https://help.prusa3d.com/article/multi-tool-manual-calibration-xl_470560); [Prusa: Tool offset calibration XL](https://help.prusa3d.com/article/tool-offset-calibration-xl_470560)
- Hydra MK1 toolchanger, coarse to fine:
  1. Estimate by eye.
  2. Line test: reference and tool lines 10 mm apart; the deviation from 10 mm is the correction.
  3. Calibration grid of two comb pairs: the centre struts aligning means zero, and each strut away from centre adds 0.1 mm.

  Common mistakes: wrong sign on Z (crash), not zeroing offsets before measuring, not saving after each step — [Hydra MK1 docs](https://hydramk1.readthedocs.io/en/latest/maintenance/offset.html)
- StealthChanger (Klipper):
  - T0's gcode_x_offset and gcode_y_offset are always 0.
  - Methods: Sexball/NozzleAlign, Nudge, camera (kTAMV, Axiscope), or a printed STL. The linked prints are the IDEX "X-Y and Z calibration tool" and "Nozzle Alignment Assist". For X/Y "you are looking at the vernier scales".
  - For Z, aim for equal squish on both sides. T0's squish comes from the probe Z offset, not the gcode offset.
  - Manual printing is "the simplest but most tedious method".

  — [StealthChanger wiki: Calibration](https://github.com/DraftShift/StealthChanger/wiki/Calibration); [StealthChanger docs: Tool Calibration](https://sdylewski.github.io/StealthChanger/SoftwareAndConfig/ToolCalibration); [IDEX XYZ calibration tool](https://www.printables.com/model/201707-x-y-and-z-calibration-tool-for-idex-dual-extruder); [Nozzle Alignment Assist](https://www.printables.com/model/109267-nozzle-alignment-assist)
- StealthChanger FAQ: with negative gcode offsets, slicer purge lines can push a tool past its travel limits. Leave edge padding for the largest offset of any tool — [StealthChanger docs: Tool Calibration](https://sdylewski.github.io/StealthChanger/SoftwareAndConfig/ToolCalibration)
- viesturz klipper-toolchanger has a contact-probe calibration workflow, applied with SET_TOOL_PARAMETER and SAVE_TOOL_PARAMETER — [DeepWiki summary of klipper-toolchanger](https://deepwiki.com/viesturz/klipper-toolchanger/4.3-tool-calibration) (secondary summary; not verified against the repo)
- A true vernier uses a pitch difference. A Printables "XL Calibration Tools" description says the top line's pitch "is .05mm less than the bottom line so it forms a vernier scale". So 0.05 mm resolution per line step — [3dgo mirror of Printables 1522150](https://3dgo.app/models/printables/1522150) (search snippet via mirror; not verified on Printables)
- A scanner-based method by a Hackaday author uses same-pitch interlocked combs and quadrature phase detection instead of a vernier. The whole pattern contributes, which makes it robust to single-line defects; it achieved about 30 µm. Backlash and play make pass direction matter, so it prints 4 patterns per nozzle (2 directions per axis). The main error source was likely shadows of dark filament on white paper — [Hackaday: XY calibration using a scanner](https://hackaday.io/project/193899-3d-printer-xy-calibration-using-a-scanner/details)
- Bambu H2D: standard calibration uses an eddy-current sensor behind the bed. High-precision calibration prints a test model and reads the XY offset with the toolhead camera (AI vision). Bambu says the printed method is theoretically more accurate because it measures the lines actually laid down. One user reported about 0.015 mm vs about 0.025 mm for the sensor (unofficial). Calibration fails if the test print has missing or crooked top lines or the camera is dirty — [Bambu wiki: nozzle offset calibration](https://wiki.bambulab.com/en/h2/manual/nozzle-offset-calibration) (fetch returned 402; from search snippet); [Bambu forum: high precision calibration](https://forum.bambulab.com/t/high-precision-nozzle-offset-calibration/170917)
- Snapmaker U1: Settings > Device Calibration > Multi-toolhead Offset Calibration is automatic. Snapmaker claims offsets within 0.04 mm. If calibration misbehaves, check XY belt tension. I found no official U1 printed-vernier procedure — [Snapmaker support: Calibration](https://support.snapmaker.com/hc/en-us/sections/36143450884119-Calibration); [Snapmaker U1 product page](https://www.snapmaker.com/en-US/snapmaker-u1); [U1 wiki: multi-color misalignment](https://wiki.snapmaker.com/en/snapmaker_u1/troubleshooting/multi-color_misalignment) (page body not retrievable)

### Inferences
- Resolution and pitch design. A comb with a fixed 0.1 mm step per mark (Prusa, Hydra) needs about 21 lines for ±1 mm. Interpolating between two equally aligned pairs gives 0.05 mm. A vernier with pitches P and P−0.05 (or P−0.025) gives finer steps, but the eye has to judge alignment of 0.4-0.5 mm lines to better than a quarter line width, which is roughly the practical limit. Below about 0.025 mm, use phase or camera methods. Pitch must be well above line width (e.g. 1.0 mm pitch for 0.4 mm lines) so the lines don't merge.
- Single vs multi layer. Prusa and Bambu read top lines. Bambu's failure mode shows that line quality decides the reading. A 1-2 layer comb on a contrasting base, with good first-layer squish, gives the sharpest edges. Make the reference and test combs different colours (Prusa: avoid dark colours).
- Prime/purge. Ooze, retraction state and pressure-advance lag after a tool change shift or blob the first lines. Print a prime or wipe line, or a sacrificial tower, after each tool change before the comb. Print the comb lines in one direction, or both directions as the Hackaday author did, so backlash shows up instead of hiding.
- Thermal state. Hot ends and frames expand, so calibrate at print temperature with the enclosure in its normal state. This matches the project's hood-state rule; no source quantified this for the U1.

### Gaps
- None of the sources gave line counts, layer count or prime settings for Prusa's or Bambu's comb prints.
- No source quantified how hood or chamber temperature changes head offsets on the U1.
- E3D/Jubilee and TapChanger communities: no specific vernier docs were found in this pass. Jubilee uses camera (TAMV-style) alignment as far as I know, but this is unverified.
