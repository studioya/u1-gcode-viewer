# Snapmaker U1: specifics that matter for filament calibration prints

Researched 2026-12-14. Sources: Snapmaker forum, Snapmaker spec pages and blog, the HelixScreen project's U1 notes, and the Snapmaker Orca profiles installed on this PC (OTA profile bundle "Snapmaker" version 02.03.04.05, at `%APPDATA%\Snapmaker_Orca\ota\profiles\profiles\Snapmaker\`). The Snapmaker wiki pages (wiki.snapmaker.com) render with JavaScript and came back empty to the fetch tool, so wiki content is cited only from search snippets. Reddit search via the Reddit API was rate limited (HTTP 429) on every try, so no Reddit threads are in these notes.

## 1. Automatic "Dynamic Flow Calibration" (SM_PRINT_FLOW_CALIBRATE) and pressure advance

### Takeaway
The U1's automatic "flow calibration" measures only pressure advance (K), not flow ratio. It runs per head at print start, before the bed mesh. The measured K is lost when the filament is unloaded. If the Orca filament profile has "Enable pressure advance" on, the slicer's SET_PRESSURE_ADVANCE overrides the measured K. Users report auto K roughly 0.017 (PLA) and 0.027–0.033 (PETG), while manual tests often find higher values for PETG (0.040–0.051).

### Cited Findings
- Official FAQ (Sept 11, 2025, updated Sept 15): "The automatic calibration only covers Press Advance Calibration". Official Snapmaker filaments have flow ratios preset in the slicer, and third-party filaments need manual flow adjustment — [Snapmaker forum, U1 FAQ – Official Info Summary](https://forum.snapmaker.com/t/u1-faq-official-info-summary/39648)
- How to turn it on: on the touchscreen, Start → Next → Print Preferences → tick "Dynamic Flow Calibration". Only the heads used by the print are calibrated, so a 1-colour print calibrates one head and a 4-colour print calibrates four — [Snapmaker FAQ via search snippet](https://wiki.snapmaker.com/en/FAQ/u1); [forum FAQ page 2](https://forum.snapmaker.com/t/u1-faq-official-info-summary/39648?page=2)
- Results are stored for the loaded filament, and the value resets to the default K once the filament is unloaded. A new spool of the same brand and type still needs calibrating, because loading a spool resets to the type's default — [Snapmaker wiki/FAQ via search snippet](https://wiki.snapmaker.com/en/FAQ/u1)
- Mechanism: each head has an eddy-current inductance coil (`[inductance_coil extruder{N}]`), not a load cell. `SM_PRINT_FLOW_CALIBRATE EXTRUDER=N` is called from the start G-code once per active extruder, after auto feed and before the bed mesh. It returns silently when no print task is running and is gated by the task's `flow_calibrate` flag. Defaults: 0.8 mm/s slow, 8 mm/s fast, 200 mm/s² acceleration, 14 loops. The solver is `LINEAR_FITTING` (default, np.polyfit over about 5 points) or `DICHOTOMY`. Results are saved to `flow_calibrator.json`. It aborts on runout, tangle, cancel or out-of-range and falls back to the filament default K. Console lines: `measure k: <v>`, `Got pressure advance: <v>`, `flow k is out of range, use default value:<v>` — [HelixScreen dev docs: Snapmaker U1](https://helixscreen.org/dev/printers/snapmaker-u1/) (accessed 2026-12-14)
- A standalone `FLOW_CALIBRATE TEMP=<c>` exists, registered by the flow-calibrator extra rather than as a gcode_macro. It homes XY, moves to the discard position, heats, purges about 5 candidates, then applies and saves — [HelixScreen docs](https://helixscreen.org/dev/printers/snapmaker-u1/); [helixscreen issue #1452, Sep 4–26, 2026](https://github.com/prestonbrown/helixscreen/issues/1452)
- Per candidate K, the firmware purges in a repeating slow/fast pattern. A native solver returns a signed flow mismatch, and the firmware root-finds the zero crossing — [helixscreen issue #1452](https://github.com/prestonbrown/helixscreen/issues/1452)
- Override behaviour: if Orca's "Enable pressure advance" is ON, Orca injects SET_PRESSURE_ADVANCE and overrides the measured K. If it is OFF, the measured K holds. HelixScreen notes that Snapmaker's shipped default was unconfirmed — [HelixScreen docs](https://helixscreen.org/dev/printers/snapmaker-u1/)
- User ni42 (Dec 1, 2025) says the measured K overrides the slicer value, "Confirmed this in the logs". User Wombley says that on unload the printer discards the measured PA and reverts to the slicer value or the default — [forum: Pressure Advanced setting & Automatic flow calibration](https://forum.snapmaker.com/t/pressure-advanced-setting-automatic-flow-calibration/40576)
- Conflicting user report (Kaese666, Feb 7, 2026): during a print that uses automatic calibration, the printer ignores G-code PA commands. Wombley says all PA G-code is ignored for the first print and that he had raised this with the engineers. Snapmaker staff (Simon_Zhi, Feb 6, 2026) said "this priority needs to be clearer" and passed it to the software team — [forum: Wie man Dynamic Flow Calibration wirklich nutzt](https://forum.snapmaker.com/t/wie-man-dynamic-flow-calibration-wirklich-nutzt/41169)
- Measured values (users): PLA Matte auto 0.0169 vs manual about 0.0175–0.018. PETG auto 0.033 vs Orca PA test 0.051 (Kaese666, Feb 5, 2026). Other users (tonsofbuns, Mec02) found auto differed from manual, and Mec02's manual value printed better. Wombley found cornering tests suggested about 25% higher K than the U1 measured. flueqel notes K varies with flow rate and speed — [forum thread 41169](https://forum.snapmaker.com/t/wie-man-dynamic-flow-calibration-wirklich-nutzt/41169)
- Another user: auto 0.027 for white PETG vs manual best at 0.040. "Typical" values were quoted as about 0.02 PLA and 0.04 PETG — [search summary of Snapmaker forum threads](https://forum.snapmaker.com/t/clear-extrusion-flow-calibration-cant-get-toolhead-2-3-4-to-print-well/41170)
- Many users run the calibration once per filament, save the K in the slicer profile and then leave auto calibration off, to save time and filament (ni42, Dec 1, 2025). Kaese666 (Feb 2, 2026) concluded the setting "must definitely be disabled" — [forum thread 40576](https://forum.snapmaker.com/t/pressure-advanced-setting-automatic-flow-calibration/40576)
- The temperature during calibration: some users saw 250 °C. This comes from the Orca start script, which can be edited (abbat, Feb 15, 2026). Another user corrected it to the print temperature — [forum thread 41169](https://forum.snapmaker.com/t/wie-man-dynamic-flow-calibration-wirklich-nutzt/41169)
- A case where heads 2–4 printed badly after flow calibration turned out to be bad toolhead offsets. Re-running offset calibration fixed it (Feb 3, 2026) — [forum thread 41170](https://forum.snapmaker.com/t/clear-extrusion-flow-calibration-cant-get-toolhead-2-3-4-to-print-well/41170)

### Inferences
- For a PA calibration print, keep "Dynamic Flow Calibration" unticked on the screen. Then the only K in force is the one the G-code sets. With auto calibration on, there are reports that G-code PA is ignored for that print, which would make a PA tower meaningless.
- Even with auto calibration off, the start G-code still contains `SM_PRINT_FLOW_CALIBRATE`. It is gated by the task flag, so it should be a no-op, but a calibration generator can also simply leave it out of its own start block.
- PETG auto K tends to come out lower than manual tests. A manual PA test for PETG is still worth doing. For PLA the auto and manual values agree closely.

### Gaps
- No official Snapmaker statement on the exact priority between measured K and a later SET_PRESSURE_ADVANCE (staff said it "needs to be clearer"). The user reports conflict.
- The candidate-K range the solver searches and the "out of range" band are not published.
- No Reddit data (API rate limited).

## 2. Snapmaker Orca U1 profile defaults

### Takeaway
Read directly from the installed Snapmaker Orca OTA profile bundle (v02.03.04.05). Filament settings that have two values are [standard hotend, Liber high-flow hotend]. The 0.4 machine profile sets retraction to 1.5 mm at 30 mm/s, 0.4 mm Auto Lift z-hop, a 10 mm toolchange retraction and wipe on. Generic profiles keep PA off with K 0.02 (PLA) and 0.04 (PETG), and set max volumetric speed to 12 mm³/s for both PLA and PETG.

### Cited Findings
All from local files under `%APPDATA%\Snapmaker_Orca\ota\profiles\profiles\Snapmaker\` (bundle "Snapmaker" version 02.03.04.05, read 2026-12-14). Upstream repository: [github.com/Snapmaker/OrcaSlicer](https://github.com/Snapmaker/OrcaSlicer). Its `resources/profiles/Snapmaker` folder has no U1 JSONs on `main`, only images and the bed model, so U1 profiles appear to arrive by OTA.
- Machine "Snapmaker U1 (0.4 nozzle)" (inherits fdm_U1 → fdm_toolchanger), `machine/Snapmaker U1 (0.4 nozzle).json`:
  - retraction_length 1.5, retraction_speed 30, deretraction_speed 30, retraction_minimum_travel 1
  - wipe 1, wipe_distance 2, retract_before_wipe 0%
  - z_hop 0.4, z_hop_types "Auto Lift", retract_lift_below 269, travel_slope 3
  - retract_length_toolchange 10, retract_when_changing_layer 1
  - nozzle_type hardened_steel, nozzle_volume 143, machine_tool_change_time 5 s
  - printer_flow_support ["standard","high_flow"], auxiliary_fan 1
  - ramming_pressure_advance_value 0.02, default bed Textured PEI Plate, printable area 270 × 270 × 270 mm
  - Base fdm_U1 has retraction 0.8, retract_length_toolchange 2, z_hop Normal Lift, auxiliary_fan 0. The 0.4 profile overrides these.
- Machine limits (resolved): max acceleration X / extruding / travel 20000, retracting 5000, max speed X 500, jerk X 9, gcode_flavor klipper.
- Process "0.20mm Standard @Snapmaker U1 (0.4 nozzle)":
  - Accelerations: default 10000, outer wall 5000, top surface 2000, initial layer 500
  - Speeds [standard, high-flow]: outer wall 200/500, inner wall 300/600, sparse infill 270/600, internal solid 250/600 mm/s
  - Top surface 200, initial layer 50, travel 500 mm/s
  - Line width 0.42, first-layer line width 0.5, first-layer height 0.25
  - Prime tower on (30 mm wide), prime_volume 45
  - ooze_prevention 1 with standby_temperature_delta −150 (idle heads drop 150 °C), arc fitting off
- Filament defaults (U1 0.4). Where two values appear, they are [standard, high-flow]. "nil" means the machine value applies.

| Profile | Flow ratio | PA enabled / K | Max vol. speed (mm³/s) | Nozzle °C | Bed °C | Part fan min–max % | Aux fan % | Retraction | Fan off first N layers |
|---|---|---|---|---|---|---|---|---|---|
| Generic PLA | 0.98 | off / 0.02 | 12 | 220 | 65 | 100–100 | 70 | machine (1.5) | 1 |
| Generic PLA High Speed | 0.98 | off / 0.02 | 18 | 220 | 65 | 100–100 | 70 | machine | 1 |
| Snapmaker PLA Basic | 0.98 | off / 0.02 | 15 | 220 | 65 | 100 | 70 | machine | 1 |
| Snapmaker PLA SnapSpeed | 0.966 | off/on, 0.02/0.024 | 20/40 | 220 | 65 | 100 | 70 | 1.2, Slope Lift z-hop 0.4 | 1 |
| Snapmaker PLA Matte | 1.0/0.99 | off/on, 0.02/0.024 | 22/40 | 215/220 | 65 | 100 | 80/100 | nil/1.0 | 1 |
| Generic PETG | 0.95 | off / 0.04 | 12 | 255 | 80 | 40–90 | 0 | machine | 3 |
| Generic PETG HF | 0.95 | off / 0.04 | 16 | 230 | 80 | 20–40 | 0 | machine | 3 |
| Snapmaker PETG HF | 0.95/0.955 | off/on, 0.02/0.035 | 20/30 | 245 | 70 | 20–40 / 30–60 | 10/0 | nil/0.8 | 3 |
| Generic TPU | 1.0 | off / 0.4 (as stored) | 3.2 | 240 | 35 | 100 | 70 | 1.5 | 1 |

- Other filament fields: filament_minimal_purge_on_wipe_tower 15 for all of the above. PLA slow_down_layer_time is 4–8 s, PETG 10–25 s. Exhaust fan during print is 70 (PLA profiles), activate_air_filtration 0.
- Start G-code (dated 20260128 in the profile; full text read from the resolved machine profile):
  - `PRINT_START`, then bed heat, and the nozzle heats to 140 °C
  - `SET_PURIFIER_MODE` chosen by `chamber_cooling_mode` (0 = keep warm, MODE=3 DESIRE_TEMP=45; 2 = strong cooling, MODE=1 DESIRE_TEMP=42; otherwise weak cooling, MODE=1 DESIRE_TEMP=45), FAN_SPEED=0.6
  - `G28 X Y`, `DEFECT_DETECTION_DETECT_BED`, `SM_PRINT_CHECK_SWITCH_EXTRUDER`
  - For each head 0–3: `SM_PRINT_EXTRUDER_PREHEAT` (140 °C) → `SM_PRINT_AUTO_FEED EXTRUDER=n` → `SM_PRINT_FLOW_CALIBRATE EXTRUDER=n`
  - `SM_PRINT_PREEXTRUDE_FILAMENT`
  - Clean and home: `ROUGHLY_CLEAN_NOZZLE_WITH_DISCARD` at T−90, `G28 Z I140 J140`, `DETECT_BED_PLATE`, then `ROUGHLY_CLEAN_NOZZLE` + `FINELY_CLEAN_NOZZLE_STAGE_1/2` at T−50 / T−90
  - `M190` bed wait, `WAIT_CHAMBER_TEMP TIMEOUT=180`, `G28 Z` (Z_OFFSET −0.07 on High Temp / Graphic Effect plates)
  - `BED_MESH_CALIBRATE PROBE_COUNT=11,11` (Z_OFFSET=-0.07 on Smooth PEI / Graphic Effect), then a purge line `G1 X185 E15 F360` at Z0.2 from X85 Y1
  - Fan commands seen: `M106 S255` (part fan), `M106 P2 S0` / `M107 P2` (fan index 2, likely aux/side)
- Toolchange G-code (dated 20261003):
  - Z hop +1.5 mm, travel at min(travel_speed, 350 mm/s)
  - `M109 S<temp> T<n>` waits for the next head to reach temperature
  - `M400`, `T<n>`, then `SM_PRINT_PREEXTRUDE_FILAMENT INDEX=<n>` for heads other than the initial one; PVA gets `SET_VELOCITY_LIMIT ACCEL=3000`
- End G-code ends with `PRINT_END` and `TIMELAPSE_STOP`.

### Inferences
- The 2-value arrays line up with `printer_flow_support = ["standard","high_flow"]`. So index 0 is the stock hotend and index 1 the Liber high-flow hotend. I inferred this from the key names; no document states it.
- Stock generic profiles ship with PA off, so the printer's own default or measured K is used. A calibration print should write its own SET_PRESSURE_ADVANCE explicitly.
- `ooze_prevention` with −150 °C standby means idle heads are nearly cold and must reheat at each toolchange (the toolchange G-code waits with M109). Calibration prints that switch heads will spend reheat time at every change.
- Generic PETG at 255 °C / max fan 90% is notably hotter than Snapmaker PETG HF (245 °C, fan 20–40%). A temperature tower is worth running for third-party PETG.

### Gaps
- No official documentation of these defaults. The profiles may change with OTA updates.
- The firmware-side default K per filament type (used when the profile has PA off) was not found.
- The TPU K of 0.4 looks unusually high and may be a placeholder. Unverified.

## 3. Start-sequence duration, shortening it, and batching tests

### Takeaway
A full start runs, in order: home XY, bed foreign-object scan, per-head auto feed (about 1.5–2 min per head reported) plus optional flow calibration, several nozzle-cleaning passes, a wait for chamber temperature (up to 180 s), Z homing, and an 11×11 bed mesh. One logged print spent about 67 s homing, 74 s on the mesh, 18 s cleaning and 17 s purging, plus 94–115 s of feed wait. The main things to shorten are turning off Dynamic Flow Calibration and editing or removing the mesh and cleaning lines in the start G-code. Nothing official exists on batching.

### Cited Findings
- Logged phase times (one test print, 2026-10-17): feed nozzle wait 94–115 s, HOMING 67 s, BED_MESH 74 s, CLEANING 18 s, PURGING 17 s. No timing was recorded for flow calibration — [HelixScreen docs](https://helixscreen.org/dev/printers/snapmaker-u1/)
- The start sequence observed by HelixScreen: `G28 X Y`, `DEFECT_DETECTION_DETECT_BED`, `SM_PRINT_AUTO_FEED`, `ROUGHLY_CLEAN_NOZZLE_WITH_DISCARD`, `G28 Z I140 J140`, `DETECT_BED_PLATE`, `ROUGHLY_CLEAN_NOZZLE`, `FINELY_CLEAN_NOZZLE_STAGE_1/2`, `M190`, `G28 Z`, purge — [HelixScreen docs](https://helixscreen.org/dev/printers/snapmaker-u1/)
- Snapmaker's wiki shows the Orca-generated G-code lines `G28 Z` and `BED_MESH_CALIBRATE PROBE_COUNT=11,11` (lines 145 and 151 in their example) as the Z-home and pre-print auto leveling. Snapmaker recommends always keeping heated-bed leveling enabled, because otherwise the updated z_offset can't be verified — [Snapmaker wiki: nozzle scraping the build plate (search snippet)](https://wiki.snapmaker.com/en/snapmaker_u1/troubleshooting/nozzle_scraping_the_build_plate)
- Dynamic Flow Calibration is optional per print (Print Preferences checkbox) and only calibrates the heads in use — [forum FAQ](https://forum.snapmaker.com/t/u1-faq-official-info-summary/39648?page=2)
- Users skip auto flow calibration because it "wastes time and filament" (ni42, Dec 1, 2025) — [forum thread 40576](https://forum.snapmaker.com/t/pressure-advanced-setting-automatic-flow-calibration/40576)
- One toolhead switch takes about 5 s (official FAQ, July 24, 2025) — [forum FAQ](https://forum.snapmaker.com/t/u1-faq-official-info-summary/39648)
- Reported hazard: a second, erroneous nozzle clean at the bed edge during max-flow calibration damaged a build plate — [forum: U1 nozzle cleaning path on bed plate](https://forum.snapmaker.com/t/u1-nozzle-cleaning-path-on-bed-plate/42582)
- A third-party tip sheet (Feb 24, 2026) suggests cutting the wipe-tower minimal purge from 60 mm³ to 10 mm³ and the prime volume to 15–18 mm³ to save time and material. Note that the current OTA profiles already use 15 for the minimal purge — [printer-hub.com: Snapmaker U1 problems and fixes](https://printer-hub.com/posts/snapmaker-u1-problems-and-fixes)

### Inferences
- Batching several calibration tests into one print (one head each, or several tests on one plate) pays the roughly 4–6 min start overhead once. On the U1, heads can run tests in parallel within one job, each with its own SET_PRESSURE_ADVANCE (Klipper's `EXTRUDER=extruderN` form).
- The bed mesh is 11×11 (121 points), unlike the 4×4 non-adaptive block seen in the HelixScreen trace. Bed mesh is the biggest single fixed cost that can be cut safely for small calibration prints, for example with an adaptive or smaller mesh. Snapmaker advises against skipping it entirely.
- The auto-feed step runs for every head in the start block. The firmware probably skips heads the job doesn't use, but I did not verify this.

### Gaps
- No measured duration for SM_PRINT_FLOW_CALIBRATE per head.
- No official or community guide to batching calibration tests on the U1.

## 4. Known U1 problems relevant to calibration

### Takeaway
The main ones are: ooze and degraded filament on idle heads (handled by the prime tower and cooling idle heads to −150 °C), stringing with the stock profiles, PETG auto-K under-estimation, and wrong per-head XY/Z offsets producing bad first layers or colour misalignment. The stock hotend is rated 32 mm³/s (PLA). The Liber high-flow hotend claims +66% PLA, +87% ABS and +43% PETG HF. Part cooling uses a 5015 fan plus an auxiliary fan.

### Cited Findings
- Ooze/toolchange: a prime tower clears degraded filament from idle hotends, preventing oozing and poor layer bonding (official FAQ, July 24, 2025) — [forum FAQ](https://forum.snapmaker.com/t/u1-faq-official-info-summary/39648)
- Stringing: a reviewer found "almost all of the prints had stringing", blaming the lack of good profiles for common filaments — [Tom's Hardware U1 review (via search snippet)](https://www.tomshardware.com/uk/3d-printing/snapmaker-u1-review)
- Snapmaker's stringing/oozing troubleshooting page exists for the U1. Its content was not retrievable (JS-rendered) — [wiki: stringing_or_oozing](https://wiki.snapmaker.com/en/snapmaker_u1/troubleshooting/stringing_or_oozing)
- Liber high-flow hotend (Snapmaker blog, Sep 22, 2026): +66% PLA, +87% ABS, +43% PETG HF volumetric flow vs the stock stainless hotend "under matched energy-use conditions", and "reduced stringing and oozing". No absolute numbers or test details — [Snapmaker blog](https://www.snapmaker.com/blog/introducing-the-snapmaker-x-phaetus-libertm-high-flow-hotend-for-u1/)
- Stock hotend max flow is 32 mm³/s, footnoted to PLA with a 0.4 standard-flow nozzle at 0.2 mm layers — [Snapmaker U1 specs](https://www.snapmaker.com/snapmaker-u1/specs). No independent user-measured max-flow numbers were found. A forum user set max volumetric speed to 21 mm³/s for both filaments — [forum: Druckzeit U1 vs P1S](https://forum.snapmaker.com/t/druckzeit-u1-vs-p1s/41096)
- A MakerWorld post argues the U1 is strong for PLA and same-temperature materials. The weak point is low-temperature material waiting in a high-temperature environment — [MakerWorld post](https://makerworld.com/sv/community/post/1805934)
- Overhangs: Snapmaker's wiki recommends slowing overhangs and raising the auxiliary part cooling fan under Filament > Cooling — [wiki: poor overhang quality (search snippet)](https://wiki.snapmaker.com/en/snapmaker_u1/troubleshooting/poor_overhang_quality). The replacement part-cooling fan is a 5015, 7200 rpm at 24 V — [Snapmaker shop](https://us.snapmaker.com/products/part-cooling-fan-for-snapmaker-u1)
- HelixScreen lists per-head fans `e1_fan`, `e2_fan`, `e3_fan`, and a `527 CAVITY` chamber temperature sensor — [HelixScreen docs](https://helixscreen.org/dev/printers/snapmaker-u1/)
- Offsets: each head can be recalibrated for XYZ offset (FAQ, Aug 12, 2025). Clean the hotend tips first for accuracy (July 24, 2025) — [forum FAQ](https://forum.snapmaker.com/t/u1-faq-official-info-summary/39648). The wiki ties colour gaps and overlaps to inaccurate offset data or mechanics. It says to re-run "Multi-toolhead Offset Calibration" after moving the printer, changing a hotend, or maintenance, and to check with a four-colour test model — [wiki: multi-color misalignment (search snippet)](https://wiki.snapmaker.com/en/snapmaker_u1/troubleshooting/multi-color_misalignment)
- Offsets in firmware: each head keeps its own `base_position`, re-applied on every toolchange with an absolute `SET_GCODE_OFFSET X= Y= Z=`. Babystep (live Z) adjustments last only until the next toolchange or the end of the print and are not persisted — [HelixScreen docs](https://helixscreen.org/dev/printers/snapmaker-u1/)
- Bad per-head offsets produced bad first layers on heads 2–4, fixed by re-running offset calibration (Feb 3, 2026) — [forum thread 41170](https://forum.snapmaker.com/t/clear-extrusion-flow-calibration-cant-get-toolhead-2-3-4-to-print-well/41170)
- After a hardened-steel hotend swap, calibration error 0003-0530-0002-0008 went away after 2–3 cleaning prints and a full bed calibration — [forum post](https://forum.snapmaker.com/t/snapmaker-u1-error-0003-0530-0002-0008-calibration-anomaly-after-a-hotend-swap-how-i-fixed-it/40565)
- Bed: 6.5 mm thick heated bed, PID controlled, mesh variation kept within 0.4 mm (FAQ, Aug 28, 2025) — [forum FAQ](https://forum.snapmaker.com/t/u1-faq-official-info-summary/39648)
- Adhesion tips (third party, Feb 24, 2026): clean the PEI with IPA, adjust Z-offset in steps of at most 0.05 mm, keep first-layer speed at or below 20 mm/s. A VFA test in Orca across 100–300 mm/s gave about 210 mm/s walls. Changing z-hop type from Auto to Normal stops a knocking noise — [printer-hub.com](https://printer-hub.com/posts/snapmaker-u1-problems-and-fixes)

### Inferences
- If a calibration print uses several heads, a per-head XY or Z offset error can look like a flow or PA fault. Run or verify offset calibration before trusting cross-head comparisons.
- Live-Z babysteps vanish on toolchange. A first-layer or Z calibration print that switches heads cannot rely on babystepping.

### Gaps
- No credible user-measured max-flow numbers for the stock or Liber hotends.
- No numeric XY offset accuracy figure (for example ±0.05 mm) from Snapmaker or users.
- PETG-specific U1 failure reports (lifting, ooze on idle heads) were not found beyond general advice. Reddit was unavailable.
- Part-fan airflow or weak-cooling reports for the U1 specifically were not found. One weak-cooling thread that surfaced was about the F350, not the U1.

## 5. Snapmaker's own calibration guidance for the U1

### Takeaway
Snapmaker's wiki has a U1 "parameter calibration" section with pressure advance, flow ratio and temperature pages, all done with Snapmaker Orca's built-in Calibration menu. It also covers device calibration (home and manual leveling, heated-bed leveling, Dynamic Flow Calibration, Multi-toolhead Offset Calibration, vibration compensation). For third-party filament it says to calibrate temperature and flow on top of a generic profile.

### Cited Findings
- Wiki pages: [pressure advance calibration](https://wiki.snapmaker.com/en/snapmaker_u1/print_quality/parameter_calibration/pressure_advance_calibration), [flow ratio calibration](https://wiki.snapmaker.com/en/snapmaker_u1/print_quality/parameter_calibration/flow_ratio_calibration), [U1 under-extrusion](https://wiki.snapmaker.com/en/snapmaker_u1/u1_under_extrusion). Their bodies were not retrievable (JS-rendered).
- From search summaries: the PA procedure is Snapmaker Orca → Calibration → Pressure Advance, print the line pattern, pick the most uniform line, then enter it under Filament → "Flow ratio and Pressure Advance" — [wiki PA page (snippet)](https://wiki.snapmaker.com/en/snapmaker_u1/print_quality/parameter_calibration/pressure_advance_calibration)
- Third-party filament: "perform temperature and flow calibration on top of the generic filament profile". Best temperature varies per filament, so test the specific filament — [wiki: blob troubleshooting (snippet)](https://wiki.snapmaker.com/en/snapmaker_u1/troubleshooting/blob)
- Retraction is set per filament through the filament's Setting Overrides (retraction length, Z-hop height, Z-hop type, retraction speed) — [wiki: seam (snippet)](https://wiki.snapmaker.com/en/snapmaker_u1/troubleshooting/seam)
- The device calibration section covers home calibration and manual leveling, Dynamic Flow Calibration, Multi-toolhead Offset Calibration and Vibration Compensation — [Snapmaker support: Calibration](https://support.snapmaker.com/hc/en-us/sections/36143450884119-Calibration)
- Clean the nozzles before device calibration — [wiki: multi-color misalignment (snippet)](https://wiki.snapmaker.com/en/snapmaker_u1/troubleshooting/multi-color_misalignment)
- Users recommend Snapmaker Orca's calibration steps ("Snapmaker Orca Calibration Steps Are Worth It") — [forum thread](https://forum.snapmaker.com/t/snapmaker-orca-calibration-steps-are-worth-it/40000)

### Inferences
- Snapmaker's guidance is the standard Orca workflow: temperature, flow ratio and PA, stored per filament. Nothing U1-specific beyond the auto PA and the offset calibration.

### Gaps
- Exact step values and ranges in Snapmaker's wiki PA and flow pages (for example their suggested PA start/end/step) could not be read because the pages are JS-rendered.
