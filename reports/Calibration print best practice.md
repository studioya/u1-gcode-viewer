# Fix four tests before trusting them

The suite is well built where it copies proven designs. The temperature tower, the max flow test and the shrink/skew math match OrcaSlicer and Klipper. Four tests have design problems that can give a wrong or useless answer, though. The pressure advance (PA) test runs after the U1's own automatic PA measurement, and users report the printer then ignores the G-code PA values. The cooling test switches the fan between small columns faster than a fan can respond. The flow test prints solid from the bed with a zig-zag top, so first-layer squish shows through. The retraction test starts at 0.2 mm on settings that barely ooze, which is why every step came out clean. Fixing these comes first. After that, the gains are clearer readings (picks landing on the range edge, outside-only measurements on the frame, coarse head alignment) and less time and filament (dropping the automatic PA step from every calibration print). Nothing overwrites the G-code on its way to the printer. The one risk is in our own viewer.

## Ranked findings

Ranking: correctness first, then how easy the result is to read, then time and filament.

| # | Test | Problem | Suggested change | Type |
|---|---|---|---|---|
| 1 | Pressure advance | U1 auto PA runs first and can override the test's PA values | Leave `SM_PRINT_FLOW_CALIBRATE` out of every u1cal start block | Correctness |
| 2 | Cooling | Fan changes per column inside a layer; fans lag 1-2 s | Fan tower: one fan % per height band, full layers | Correctness |
| 3 | Flow ratio | Solid from the bed plus a zig-zag top | 2 bottom layers, sparse infill, 5+ top layers, monotonic or chord top | Correctness |
| 4 | Retraction | Starts at 0.2 mm and every step is clean, so it can't choose | Start at 0, steps of 0.1, print about 10 C hotter, wipe as in real prints | Correctness |
| 5 | Pressure advance | Single first-layer line method, which Ellis now calls "no longer recommended" | Switch to the pattern (corner) test at 5000 accel | Correctness |
| 6 | All towers | Picks landing on the range edge get saved (ABS 275 C, PETG flow 1.04) | Flag an edge pick and offer a shifted re-run instead of saving | Readability |
| 7 | Flow ratio | 0.02 steps, and the refinement keeps 0.02 | First pass 0.02, refinement 0.01 or 0.005 | Readability |
| 8 | Shrink/skew frame | Outside sizes only; diagonals measured to rounded corners | Add inside spans and corner measuring tabs | Readability |
| 9 | Head alignment | 0.1 mm per line is coarser than the U1's own 0.04 mm claim | Pitch 2.0 vs 2.05 (0.05 mm per line) | Readability |
| 10 | Max flow | PLA range stops at 26, below the stock hotend's 32 rating | Extend PLA to about 36 and auto-extend if the tower never fails | Readability |
| 11 | Every print | Full start (auto PA per head, three cleans, chamber wait) on every test | Drop auto PA, skip chamber wait for PLA/PETG, batch tests per job | Efficiency |
| 12 | Viewer | "Use head's filament" rewrite would flatten all PA lines | Skip files made by u1cal | Correctness (latent) |

The temperature tower needs no change. It matches Orca's own design: 5 C blocks, hot at the bottom and cooler going up, PLA 230 to 190 ([Orca temp calib](https://www.orcaslicer.com/wiki/calibration/temp_calib.html), [calib.cpp](https://raw.githubusercontent.com/OrcaSlicer/OrcaSlicer/main/src/libslic3r/calib.cpp)). Because it uses M104 without waiting, judge the upper part of each block, not the seam between blocks.

## Correctness: four tests can mislead

**1. The U1's auto PA fights the PA test.** Our PA print runs `SM_PRINT_FLOW_CALIBRATE` before its `SET_PRESSURE_ADVANCE` lines. Forum users report that during a print with automatic calibration the printer ignores PA from the G-code, and Snapmaker staff said the priority "needs to be clearer" ([Snapmaker forum 41169](https://forum.snapmaker.com/t/wie-man-dynamic-flow-calibration-wirklich-nutzt/41169), [HelixScreen U1 notes](https://helixscreen.org/dev/printers/snapmaker-u1/)). If that report holds, every line of the test prints with the same PA and the pick means nothing. **Change:** remove `SM_PRINT_FLOW_CALIBRATE` from the start block of all u1cal prints, and tell the user to leave "Dynamic Flow Calibration" unticked on the screen.

**2. The cooling test can't work as built.** Part fans take about 1-2 s to change speed, and a 14 mm column takes less than that to print, so each column is cooled by the previous column's setting ([Duet forum](https://forum.duet3d.com/post/267659)). The accepted design is a fan tower that changes speed by height band, with the slicer's own fan control turned off ([Printables 88112](https://www.printables.com/model/88112-fan-bridging-tower), [Reddit r/prusa3d](https://www.reddit.com/r/prusa3d/comments/1w56gq5/)). Small columns also print layers too fast to cool ([Ellis: cooling](https://ellis3dp.com/Print-Tuning-Guide/articles/cooling_and_layer_times.html)). **Change:** one tower with 3-5 mm bands per fan %, overhangs at 40 and 60 degrees in each band, a thin second pillar or a minimum layer time of about 8 s (15 s for ABS). For ABS/ASA add a snap test per band, since more fan weakens layers.

**3. The flow pads measure the first layer, not the flow.** Our pads are solid from the bed up with a plain zig-zag top. Ellis says tests with solid fill carry first-layer squish to the top, and uses 2 bottom layers, at least 30% infill and about 10 top layers ([Ellis: extrusion multiplier](https://ellis3dp.com/Print-Tuning-Guide/articles/extrusion_multiplier.html), [Reddit r/3Dprinting](https://www.reddit.com/r/3Dprinting/comments/1vt7mij/)). Orca moved its default top pattern from lines to Archimedean chords because chords show over- and under-extrusion more clearly ([Orca flow calib](https://www.orcaslicer.com/wiki/calibration/flow_ratio_calib.html), [Reddit r/snapmaker on YOLO](https://www.reddit.com/r/snapmaker/comments/1tgbx9n/)). **Change:** 2 bottom layers, sparse infill, 5-8 top layers, and a monotonic (one-direction) or chord top at real top-surface speed.

**4. The retraction test can't tell settings apart.** It starts at 0.2 mm, prints at normal temperature with fast travel and a 0.4 mm z-hop, and crosses once each way per layer. So every step came out clean on PETG (code audit). Orca and Ellis start at 0 mm in 0.1 mm steps, and Ellis prints about 10 C above normal to provoke stringing ([Orca retraction](https://github.com/OrcaSlicer/OrcaSlicer/wiki/retraction_calib), [Ellis: retraction](https://ellis3dp.com/Print-Tuning-Guide/articles/retraction.html)). Our test also has wipe off, while the U1 profile prints with a 2 mm wipe, and Orca counts wipe as part of retraction ([Snapmaker U1 profile notes](https://github.com/Snapmaker/OrcaSlicer)). **Change:** 0 to 1 mm in 0.1 steps (to 2 mm for PETG/TPU), about 10 C hotter or two towers 10 C apart, 2-3 travels per layer, wipe and z-hop as in real prints. Pick the shortest clean value plus one step.

**5. The PA line test is the least trusted design.** Ellis marks the line method "no longer recommended" and recommends the corner pattern. Orca says the line's accuracy "depends heavily on first-layer quality" ([Ellis: PA](https://ellis3dp.com/Print-Tuning-Guide/articles/pressure_linear_advance/introduction.html), [Orca PA calib](https://www.orcaslicer.com/wiki/calibration/pressure_advance_calib.html)). Users see lines read lower than patterns on textured plates ([Reddit r/3Dprinting](https://www.reddit.com/r/3Dprinting/comments/1u46ro3/), [Reddit r/klippers](https://www.reddit.com/r/klippers/comments/1e3fuc4/)). Our 5000 accel is right, because it matches the U1's outer-wall acceleration. **Change:** print a pattern of nested corners, 3-4 layers, at outer-wall speed and 5000 accel. Keep 0 to 0.08 in 0.005 steps, then refine plus or minus 0.01 in 0.001-0.002 steps ([Ellis: pattern](https://ellis3dp.com/Print-Tuning-Guide/articles/pressure_linear_advance/pattern_method.html)).

## Readability: results that are easy to misjudge

**6. Edge picks are saved as if they were answers.** The ABS tower picked 275 C, the top of its range, and PETG flow picked 1.04, also the top (code audit). An edge pick only says "at least this much", so the real best value can sit outside the test. **Change:** when the pick is the first or last step, show a warning and offer a re-run with the range shifted, instead of saving. Also save the hood state with every result. The ABS tower was printed with the hood open, and ABS behaves differently when enclosed ([Ellis: cooling](https://ellis3dp.com/Print-Tuning-Guide/articles/cooling_and_layer_times.html)).

**7. Flow refinement never gets finer.** Ellis uses 1-2% steps and then 0.5%. Orca's default uses 0.01 steps, with a 0.005 "Perfectionist" mode ([Ellis](https://ellis3dp.com/Print-Tuning-Guide/articles/extrusion_multiplier.html), [Orca](https://www.orcaslicer.com/wiki/calibration/flow_ratio_calib.html)). Our refinement keeps 0.02. **Change:** refinement pass at 0.01 over plus or minus 0.04, with 0.005 as an option.

**8. The frame measures only outside sizes.** Outside spans include wall bulge from flow and line width. Calistar pairs each outside span with an inside one, so averaging the two cancels that error ([Calistar wiki](https://github.com/dirtdigger/fleur_de_cali/wiki/Measuring)). Our skew formula is right and matches Klipper's. The signal is small, though: 0.1 degrees of skew changes a 100 mm square's diagonals by only about 0.25 mm, so a rounded corner can swamp it ([Klipper skew](https://www.klipper3d.org/Skew_Correction.html)). **Change:** add inside X and Y spans and use the average. Add small flats or tabs at the corners to measure diagonals between. Measure after the part is cold and off the bed. PLA shrinks about 0.3% at most and PETG about 0.8% ([Calistar dimensionality](https://github.com/dirtdigger/fleur_de_cali/wiki/Dimensionality)).

**9. Head alignment is coarser than the printer's own calibration.** Our combs give 0.1 mm per line. Snapmaker claims its automatic offset calibration gets within 0.04 mm ([Snapmaker U1](https://www.snapmaker.com/en-US/snapmaker-u1)), and Prusa's XL comb reads to 0.05 mm by averaging two equal lines ([Prusa XL](https://help.prusa3d.com/article/multi-tool-manual-calibration-xl_470560)). **Change:** use pitches 2.0 and 2.05 (0.05 mm per line, 21 lines for plus or minus 0.5 mm), print a high-contrast colour pair, and treat the print as a check on the auto calibration, not a replacement.

**10. The max flow range is low for the U1.** The design matches Orca, and our 0.9 safety factor fits Orca's 10-20% margin ([Orca MVS](https://github.com/OrcaSlicer/OrcaSlicer/wiki/volumetric_speed_calib)). But Snapmaker rates the stock hotend at 32 mm³/s for PLA, and users find Orca's defaults too low ([U1 specs](https://www.snapmaker.com/snapmaker-u1/specs), [Reddit r/OrcaSlicer](https://www.reddit.com/r/OrcaSlicer/comments/1s5pnvl/)). **Change:** PLA range up to about 36, and if the tower reaches the top without failing, warn and offer a taller re-run. Read the point where quality first drops, not where it fails.

## Efficiency: the start sequence costs more than some tests

**11. Every test pays the full U1 start.** Feed, homing, mesh, cleaning and purging took about 4-6 minutes in one logged print, before counting the auto PA step ([HelixScreen U1 notes](https://helixscreen.org/dev/printers/snapmaker-u1/)). Users skip auto PA because it "wastes time and filament" ([Snapmaker forum 40576](https://forum.snapmaker.com/t/pressure-advanced-setting-automatic-flow-calibration/40576)). **Change:** drop `SM_PRINT_FLOW_CALIBRATE` (finding 1 already requires this), skip the 180 s chamber wait for PLA and PETG, and keep the mesh limited to the print area, as now. Where heads hold different filaments, run the same test on several heads in one job, each with its own PA line, so the start is paid once. The time estimate also ignores acceleration, so it reads short for small parts with many corners.

## Recommended test order

Orca orders the tests temperature, max flow, PA, flow, retraction. Ellis puts PA before flow and cooling before retraction ([Orca calibration guide](https://www.orcaslicer.com/wiki/guides/calibration_guide), [Ellis guide](https://ellis3dp.com/Print-Tuning-Guide/)). Our order already matches Orca. Two changes are worth making. First, check head alignment before anything else, because bad head offsets on the U1 have shown up as flow faults on heads 2-4 ([Snapmaker forum 41170](https://forum.snapmaker.com/t/clear-extrusion-flow-calibration-cant-get-toolhead-2-3-4-to-print-well/41170)). Second, print cooling before retraction.

| Step | Test | When |
|---|---|---|
| 0 | Head alignment (after the U1 auto offset calibration), skew from the frame | Once per printer, and after moving it or swapping a hotend |
| 1 | Temperature tower | Per filament |
| 2 | Max volumetric flow, at the chosen temperature | Per filament |
| 3 | Pressure advance (pattern), auto PA off | Per filament, per head type |
| 4 | Flow ratio, then a quick PA re-check if flow moved more than 2-3% | Per filament |
| 5 | Cooling (fan tower) | Per filament, hood state recorded |
| 6 | Retraction | Per filament, only if stringing shows in real prints |
| 7 | Shrinkage from the frame | Per filament and colour, hood state recorded |

Ellis also says to recheck PA after any big temperature change ([Ellis: PA/EM oddities](https://ellis3dp.com/Print-Tuning-Guide/articles/pa_em_oddities.html)).

## Nothing overwrites the G-code, with one latent risk

The retraction, flow and PA files downloaded back from the printer match what u1cal wrote, line for line. The only difference is the thumbnail block the viewer adds on send. There are no firmware retraction commands (G10/G11), and the retraction file has all 80 retractions per segment at the intended lengths (code audit). That rules out the printer or viewer as the reason the retraction test looked clean. The test design is the cause (finding 4). Two things still need care. The viewer's "use head's filament" rewrite (`applyFilament` in index.html) would set every `SET_PRESSURE_ADVANCE` line to one value if a PA calibration file were moved to another head, so it should skip u1cal files. And on the printer side, the auto PA step can make the firmware ignore G-code PA ([Snapmaker forum 41169](https://forum.snapmaker.com/t/wie-man-dynamic-flow-calibration-wirklich-nutzt/41169)). That one is handled by finding 1.

## Conclusion

The problems come from shortcuts, not from bad engineering: one-layer lines, columns side by side, solid pads. Each saves print time but measures something other than the target setting. The proven designs isolate one variable per height band or per region and give the hardware time to settle. Dropping the U1's auto PA step pays for most of the extra time those designs need. Two claims stay uncertain. Whether the firmware really ignores G-code PA after auto calibration rests on forum reports, and Snapmaker has not confirmed it. Nobody has published how large the line-versus-pattern PA gap is on the U1. A cheap way to settle both is one PA pattern printed twice, with and without the auto step.
