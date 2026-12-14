# Calibration print best practice: retraction, max volumetric speed, cooling (Klipper FDM)

Researched 2026-12-14. Primary sources: OrcaSlicer wiki (GitHub), Ellis' Print Tuning Guide, Klipper Config Reference, CNC Kitchen, Prusa knowledge base. Teaching Tech's calibration site was not reached (see Gaps).

## Retraction test: design, ranges, steps, reading, mistakes, cost

### Takeaway
Tune temperature, flow and pressure advance first, dry the filament, then print a tower whose retraction length steps up with height. For direct drive, use 0 to 1 mm (2 mm at most) in 0.1 mm steps at about 30-35 mm/s. Pick the shortest clean value, plus 1-2 steps of headroom. PETG will always string a little.

### Cited Findings
- OrcaSlicer's test generates a retraction tower: a vertical structure with notches, each printed at a different retraction length. The defaults are start 0 mm, end 2 mm, step 0.1 mm, "suitable for most direct drive extruders". For Bowden it suggests 1-6 mm in 0.2 mm steps. — [OrcaSlicer wiki: retraction_calib](https://github.com/OrcaSlicer/OrcaSlicer/wiki/retraction_calib)
- To read the Orca tower, find the section with the least stringing, measure its height, and look up the `Calib_Retraction_tower` comment in the G-code preview. Don't trust the `; retract` comment, which "doesn't always show the actual retraction length" (it omits the amount retracted before wipe). The optimum is "the shortest one that produces the cleanest tower". — [OrcaSlicer wiki: retraction_calib](https://github.com/OrcaSlicer/OrcaSlicer/wiki/retraction_calib)
- Orca: low-ooze filaments such as PLA and ABS may give a clean tower from the bottom. In that case 0.2-0.4 mm is enough. If stringing persists at the top, dry the filament and check the nozzle is seated with no leaks. — [OrcaSlicer wiki: retraction_calib](https://github.com/OrcaSlicer/OrcaSlicer/wiki/retraction_calib)
- Ellis: "In many cases, following this tuning method is not necessary." Start at 0.5 mm @ 35 mm/s for direct drive (1 mm @ 35 mm/s for Bowden) and only tune if stringing persists. — [Ellis: Retraction](https://ellis3dp.com/Print-Tuning-Guide/articles/retraction.html)
- Ellis prerequisites:
  - Tune pressure advance first, because PA reduces the retraction needed.
  - Dry the filament. Wet filament, even new and factory sealed, causes stringing that retraction can't fix.
  - Clean and hot-tighten the nozzle.
  - Check for extruder backlash and loose Bowden fittings.
  — [Ellis: Retraction](https://ellis3dp.com/Print-Tuning-Guide/articles/retraction.html)
- Ellis test design (SuperSlicer calibration tool):
  - Fan at 80-100%, retract and unretract speeds at 30 mm/s.
  - Step 0.1 mm for direct drive, with height 11 rings (max = (height − 1) × step = 1 mm). Step 0.5 mm for Bowden.
  - Three towers 10 °C apart, starting about 10 °C above normal printing temperature, arranged front to back hottest to coolest to avoid collisions.
  - Direct drive: stay under 1 mm, and go to 2 mm only if necessary.
  — [Ellis: Retraction](https://ellis3dp.com/Print-Tuning-Guide/articles/retraction.html)
- Ellis reading: count rings from the bottom, subtract 1 (the first ring is 0 retraction), multiply by the step, then choose 1-2 rings above where stringing disappears, for headroom. If hotter towers string much more, lower the temperature. — [Ellis: Retraction](https://ellis3dp.com/Print-Tuning-Guide/articles/retraction.html)
- Z-hop: if you normally use it, keep it on during the test at about 0.2-0.3 mm. More z-hop can increase stringing. Ellis found retraction speeds much faster than about 30 mm/s were worse. — [Ellis: Retraction](https://ellis3dp.com/Print-Tuning-Guide/articles/retraction.html)
- PETG: Ellis says don't expect zero stringing. Use well-tuned PA and extrusion multiplier, temperature and cooling, plus avoid-crossing-perimeters or combing. — [Ellis: Retraction](https://ellis3dp.com/Print-Tuning-Guide/articles/retraction.html)
- Prusa KB:
  - Max 2 mm retraction on its direct-drive MK3; Bowden MINI defaults to 3.2 mm.
  - Higher retraction speed reduces stringing, but too high skips steps.
  - Lower the temperature 5-10 °C to reduce stringing.
  - Moisture causes heavy stringing.
  - Long PETG runs leave residue in the nozzle that causes stringing, so clean it.
  - Keep "wipe while retracting" and "retract on layer change" on.
  - A lower z-hop reduces stringing.
  - Raising "minimum travel after retraction" increases oozing.
  — [Prusa KB: Stringing and oozing](https://help.prusa3d.com/article/stringing-and-oozing-issues_1805)
- Klipper: extrude-only and retract moves are limited by `max_extrude_only_distance` (default 50 mm) and `max_extrude_only_velocity`/`accel`. Unset, these are derived from a 4 × nozzle² cross section. — [Klipper Config Reference](https://www.klipper3d.org/Config_Reference.html)

### Inferences
- Calibration order implied by Orca and Ellis: temperature → flow → pressure advance → retraction. Retraction should come after PA because PA changes the residual pressure at travel start.
- A 0-2 mm range in 0.1 mm steps gives 21 bands. On a direct-drive toolchanger like the U1, 0-1 mm in 0.1 mm steps probably covers it, with 0-2 mm as a fallback for PETG or TPU.
- Wipe is in effect part of the retraction (Orca's comment note), so test with the wipe and z-hop you will actually print with.
- Print time and filament: two thin towers are small (single-digit grams, roughly 10-20 min). No source gave figures.

### Gaps
- Neither Orca nor Ellis gives an explicit wipe-distance recommendation.
- No source gave print time or filament mass for the retraction tower.
- Whether Orca's tower is hollow or solid, and its exact height per step, wasn't stated on the wiki page.
- No firsthand data on PETG retraction ranges beyond "some stringing is normal".

## Max volumetric speed (max flow): Orca test vs extrude-in-air and weigh

### Takeaway
Orca's current test is a curved/twisted-wall tower whose flow rises with height (default 5→20 mm³/s, 0.5 mm³/s per mm). The wiki itself calls it a best case and says to cut the result by 10-20%. The more objective alternatives:
- Ellis: extrude 100 mm in air at rising feedrates and measure what entered.
- CNC Kitchen: weigh fixed-length extrusions at 3 mm³/s steps.

Both are also optimistic because there is no back-pressure from the bed or previous layers.

### Cited Findings
- Orca test defaults: start 5 mm³/s, end 20 mm³/s, step 0.5 (per mm of height). If the model reaches the top without failing, reprint with a higher end value. — [OrcaSlicer wiki: volumetric_speed_calib](https://github.com/OrcaSlicer/OrcaSlicer/wiki/volumetric_speed_calib)
- Orca reads three heights:
  1. Gloss lost: the surface turns matte. This gives "Max external volumetric speed".
  2. Quality lost: the walls deform, first at the curves. This gives "Max volumetric speed".
  3. Failure: severe deformation and under-extrusion. This is the hotend limit; never set it here.

  Formula: start + height × step (example: 5 + 36 × 0.5 = 23 mm³/s). Alternatively, read the "Flow" color scheme in Preview at the measured height. — [OrcaSlicer wiki: volumetric_speed_calib](https://github.com/OrcaSlicer/OrcaSlicer/wiki/volumetric_speed_calib)
- Orca says the test "is a best case scenario" and ignores retraction and other settings that raise clog and under-extrusion risk. It recommends reducing the value by 10-20% or more, because "printing at high volumetric speed can lead to poor layer adhesion or even clogs". Calibrate per printer, nozzle, extruder, material and even brand or color. A higher nozzle temperature, toward the top of the filament's range, raises flow. — [OrcaSlicer wiki: volumetric_speed_calib](https://github.com/OrcaSlicer/OrcaSlicer/wiki/volumetric_speed_calib)
- Obico's guide describes the Orca model as a "tower of twisted walls" with flow rising by the step per mm of height. It suggests a 5-10% margin and print speed = flow / (layer height × line width). Its default step is stated inconsistently (0.5 vs 1). — [Obico: MVS test in OrcaSlicer](https://obico.io/blog/maximum-volumetric-speed-test-in-orcaslicer-a-comprehensive-guide)
- Ellis method:
  1. Set `max_extrude_only_distance` ≥ 101 in `[extruder]`.
  2. Heat the hotend and mark 100 mm of filament.
  3. Run `G1 E100 F<mm/min>` at rising speeds.
  4. Stop when less than 100 mm went in. The example tolerance is "under 2-3% dropoff".
  5. Convert with mm/s × 2.4 = mm³/s for 1.75 mm filament (F600 → 10 mm/s → 24 mm³/s).
  6. Confirm with a longer 200-300 mm extrusion, then set "slightly lower".

  Ellis calls it "quick and dirty". Results are synthetic: with no resistance from pressing onto previous layers, real prints will be somewhat lower. Temperature has a big effect. — [Ellis: Determining Max Volumetric Flow Rate](https://ellis3dp.com/Print-Tuning-Guide/articles/determining_max_volumetric_flow_rate.html)
- Ellis reference values for 0.4 mm brass: E3D V6 ~11, Dragon HF ~24, Rapido UHF ~30 mm³/s. Hardened steel flows less; Bondtech CHT flows more. Ellis points to CNC Kitchen's scale-based method for precision. You may need to raise `max_extrude_cross_section` temporarily. — [Ellis: Determining Max Volumetric Flow Rate](https://ellis3dp.com/Print-Tuning-Guide/articles/determining_max_volumetric_flow_rate.html)
- CNC Kitchen method:
  - Setup: MK3S, E3D V6, Bondtech gears, PLA at 215 °C.
  - Prime 20 mm, then extrude 0.5 m at a set rate onto the bed and weigh each pile on a precise scale.
  - Steps start at 3 mm³/s in 3 mm³/s increments.

  Results: weight falls at higher rates even though the commanded length is the same. About 3% under-extrusion at 9 mm³/s, then much steeper once the extruder skips (audible at 15 mm³/s). Weighing detects slip before skipping is audible. The practical limit for V6 at 215 °C was ~10-15 mm³/s. At 15 mm³/s, 185-215 °C lost steps while 275 °C had essentially no slip. — [CNC Kitchen: Flow rate benchmarking of a hotend](https://cnckitchen.com/blog/flow-rate-benchmarking-of-a-hotend?format=amp)
- CNC Kitchen also notes that some slip is always present, so the extrusion multiplier is effectively flow-rate dependent. He suggested slicers adopt a flow-dependent multiplier. — [CNC Kitchen](https://cnckitchen.com/blog/flow-rate-benchmarking-of-a-hotend?format=amp)
- Klipper `max_extrude_cross_section` defaults to 4.0 × nozzle_diameter². Larger requested cross sections error out, which matters for wide/tall test lines. — [Klipper Config Reference](https://www.klipper3d.org/Config_Reference.html)
- The slicer MVS cap only limits speed. Other limits such as "slow down for layer cooling" can make the actual flow much lower than expected (one forum case: 40 calculated vs ~14 mm³/s actual). — [Bambu forum thread via search](https://forum.bambulab.com/t/speed-flowrate-exceeding-limitations-over-object-geometry-bug/198974)

### Inferences
- How the two approaches compare:
  - Orca's printed tower captures real back-pressure, but its "quality lost" point is subjective. It also runs only steady-state speeds: on curves the toolhead may never reach the commanded speed if acceleration is low, which would overstate the flow actually tested.
  - The air/weigh methods are objective but give an upper bound.
  - In practice: take whichever is lower, then apply a 10-20% margin.
- Recommended step: 0.5 mm³/s per mm (Orca default) for fine resolution, or 1 mm³/s per mm for a shorter tower. For extrude-in-air, 1-3 mm³/s steps, then refine.
- Tower size: with Orca's defaults, the 5→20 range at 0.5 per mm is a 30 mm tower. Print time grows with the end value, since the top layers are fast but heavy.

### Gaps
- I couldn't confirm the older/legacy Orca geometry described in the brief (vase-mode comb, layer = 0.8 × nozzle, width = 1.75 × nozzle) from the current wiki. The wiki now describes curved walls and states no layer height or width. Check the Orca source (`calib.cpp` / `CalibUtils`) if exact geometry matters.
- I found no primary source quantifying how much the Orca test overestimates compared with real prints, or the effect of corners or acceleration.
- No source gave print time or filament mass for the MVS tower.
- CNC Kitchen's newer extrusion benchmark page returned 404, so its exact current procedure wasn't verified.

## Cooling / part fan tests: design validity, towers vs separate objects, overhangs, layer time, ABS/ASA

### Takeaway
Part fans lag commands by about 1-2 s, so changing fan speed between several small columns within one layer is unreliable. The accepted design is a fan tower: speed changes by Z band, set via layer-change G-code, with the slicer's own fan control neutralised. Overhangs at 10-80° and a bridge sit in each band. Minimum layer time must be handled (wider objects, copies, or a fixed slowdown) or small towers overheat. Ellis also warns that varying fan speed mid-print causes banding. ABS/ASA trade layer adhesion for overhang quality, so their fan test needs to be paired with a strength check.

### Cited Findings
- Measured fan lag: users report about 1.8 s to spin up, enough to cause sagging PLA bridges, and others estimate 1-2 s. Airflow may peak after the nozzle has moved on. — [Duet forum (fan advance)](https://forum.duet3d.com/post/267659); [Duet forum](https://forum.duet3d.com/post/117281) (user reports, not a spec)
- OrcaSlicer has dedicated lag compensation:
  - `fan_speedup_time`: "Start the fan this number of seconds earlier than its target start time". It works on G0/G1 only, and custom-G-code fan commands act as barriers that are not moved.
  - `fan_speedup_overhangs`: only applies the lead to overhang cooling.
  - `fan_kickstart`: max speed for N s before dropping to target.
  - `part_cooling_fan_min_pwm`: example pairing is Klipper `off_below: 0.10` with 10%.

  — [OrcaSlicer wiki: Cooling Fan](https://github.com/OrcaSlicer/OrcaSlicer/wiki/printer_basic_information_cooling_fan)
- Klipper `[fan]`:
  - `kick_start_time` default 0.100 s: full power when first enabled or when speed rises by more than 50%.
  - `off_below` default 0.0: requests below it turn the fan off.
  - `max_power` scales all requests; `cycle_time` default 0.010 s.
  - An optional tachometer can monitor actual RPM.

  — [Klipper Config Reference](https://www.klipper3d.org/Config_Reference.html)
- Fan towers in practice switch M106 at set Z heights. One standardized bridge/overhang tower (split 10-50% and 60-100%) uses before-layer-change G-code and warns to enable cooling but set all slicer fan values to zero, or the slicer overrides the tower's speeds. Another tower disables the part fan and inserts custom G-code at specific layers, then re-slices to verify. — [Printables 88112 fan bridging tower](https://www.printables.com/model/88112-fan-bridging-tower?lang=cs); [Printables 1182137 cooling tower](https://www.printables.com/model/1182137-cooling-tower)
- Overhang test geometry: progressive overhang models cover 10°-80° to compare fan efficiency and settings. Some towers put overhangs on three sides relative to the fan duct, plus a circle and a bridge. — [V0 auxiliary fan overhang tests](https://raw.githubusercontent.com/JackJack3231/V0-Auxiliary-Fan/main/docs/OverhangTests.md); [Printables 1182137](https://www.printables.com/model/1182137-cooling-tower)
- Ellis on fan speed:
  - Keep fan speed constant when possible: "Varying fan speeds during a print will cause inconsistent layers and banding."
  - PLA: more cooling is generally better, with a moderate strength cost.
  - ABS: often needs cooling, especially enclosed, with higher fan at higher chamber temperatures.
  - Curling at low fan may be bed adhesion, not cooling.

  — [Ellis: Cooling and Layer Times](https://ellis3dp.com/Print-Tuning-Guide/articles/cooling_and_layer_times.html)
- Ellis on minimum layer time: about 15 s for ABS, less for PLA/PETG. Too-short layers don't cool and you print onto soft plastic. Spread several copies apart, use slower travel, or add sacrificial objects to add cooling time. — [Ellis: Cooling and Layer Times](https://ellis3dp.com/Print-Tuning-Guide/articles/cooling_and_layer_times.html)
- Orca cooling logic:
  - Slowdown keeps each layer above the layer-time threshold. It slows only extrusions, floored by Min print speed.
  - Fan ramps between min and max between the min and max fan-speed thresholds.
  - Overhang fan threshold options are 0/10/25/50/75/95% unsupported width.
  - "Keep fan always on" reduces start/stop cycles.
  - Orca's tip is to print several copies so each layer takes longer.

  — [OrcaSlicer wiki: Material Cooling](https://github.com/OrcaSlicer/OrcaSlicer/wiki/material_cooling)
- ABS/ASA vs fan: Prusa says ABS is highly susceptible to layer separation with any cold air and suggests fan off for ABS. Polymaker says fans are typically recommended off for ABS-type polymers. Ellis says enclosed ABS often needs more fan than expected. Sources conflict, and the answer depends on enclosure or chamber temperature. — [Prusa KB: Layer separation](https://help.prusa3d.com/article/layer-separation_1806); [Polymaker wiki: Poor layer adhesion](https://wiki.polymaker.com/printing-tips/common-printing-issues/poor-layer-adhesion); [Ellis: Cooling](https://ellis3dp.com/Print-Tuning-Guide/articles/cooling_and_layer_times.html)
- Cooling improves surface and overhangs but reduces layer strength, because adjacent layers fuse less. — [3DPrinting.com: stronger prints](https://3dprinting.com/how-to/how-to-get-stronger-fdm-3d-prints/) (secondary; CNC Kitchen's original numbers not retrieved)

### Inferences
- Several small columns with different M106 values in the same layer is not valid as a fan test.
  - Why: each column's perimeters take well under 1-2 s, so the fan is still ramping toward the previous column's speed. Klipper's kick-start (full power on increases over 50%) further distorts low-to-high steps. Each column would also be cooled by the previous setting and by residual airflow.
  - Valid options: a Z-banded tower with a few mm per band (several layers per setting, so the fan settles), or separate objects printed one at a time (sequential).
  - Sequential printing gives true per-object fan speeds but needs gantry/toolhead clearance and costs more time.
- Small test objects will trigger minimum-layer-time slowdown or fan boost, contaminating the result. Make the bands wide enough, add copies, or set the layer-time threshold and min-fan threshold so the slicer leaves fan and speed alone. Report the layer time actually used.
- With `fan_speedup_time` enabled, fan commands are shifted earlier. Custom per-band M106 in layer-change G-code acts as a barrier, so explicit tower G-code stays where it is placed.
- For ABS/ASA, pair the overhang tower with a simple layer-adhesion check (e.g. snap a thin-walled band by hand at each fan setting). Report the hood/enclosure state with every result.

### Gaps
- No manufacturer spec found for part-fan spin-up or spin-down time. The 1-2 s figures are user reports.
- CNC Kitchen's quantitative cooling-vs-strength results weren't retrieved; only secondary coverage was found.
- Teaching Tech's calibration site wasn't consulted, so its fan or retraction guidance isn't represented.
- No source gave recommended band heights per fan step, or print time/filament for fan towers.
