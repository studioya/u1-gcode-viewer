# How our suite builds each print (read from calibration/u1cal/*.py, 2026-12-14)

Shared (gcode.py): every print runs the full Snapmaker Orca U1 start: auto feed + SM_PRINT_FLOW_CALIBRATE (the U1's own PA measurement) per used head, three nozzle cleans, bed heat, chamber wait (180s), bed mesh limited to the print area. Estimate adds 420s for it. Travels >1mm retract + 0.4mm z-hop. Accel 10000 (M204) from the start; PA test sets 5000. Time estimate ignores acceleration.

1. Temperature tower (order 1): OrcaSlicer's own tower model sliced by Snapmaker Orca, 10mm blocks, 5C steps, M104 no-wait like Orca. Default PLA range 230->190 (9 blocks, 90mm); after a value is known: +-10 (5 blocks). Good.
2. Max volumetric flow (order 2): Orca's comb rebuilt, vase mode, 0.7mm wall, 0.32 layers, flow climbs per mm. Stored value = 0.9 x clean value. Step 1 mm³/s per mm. PLA range 6-26 (21mm tall). Good; note Orca default ranges low.
3. Pressure advance (order 3): hand-written single-layer LINE test on the first layer (0.2mm, 0.5 wide), slow 20 / fast up to 120 mm/s / slow 20, accel 5000. PLA range 0-0.08 step 0.005 (17 lines); refine +-0.03 step 0.0025. The U1 dynamic flow calibration still runs before it (wasted on this print). Pick the even line.
4. Flow ratio (order 4): hand-written 3x3 grid of 18mm pads, 6 solid layers from the bed (solid all the way down), plain zigzag top at 35mm/s, flow multiplier per pad. Range 0.90-1.06 step 0.02 PLA; refinement keeps 0.02 step and +-0.08. History: PETG picked 1.04 = top edge of its 0.88-1.04 range.
5. Retraction (order 5): two 9x9mm pillars 50mm apart, SOLID filled every layer, 4mm per step, 0.2-2.0 step 0.2 = 10 steps, 40mm tall; z-hop 0.4 on travel; no wipe.
6. Cooling (order 6): 4 columns side by side, each with its own fan %, fan command switched before each column within every layer (M106 per column per layer). Overhang 40 then 60 deg. 20mm tall. Columns small (14mm wide), no min layer time.
7. Shrink/skew frame (order 7): 100mm square frame 6mm band, 4mm tall. Measures OUTSIDE X and Y and corner-to-corner diagonals AC, BD; skew = 90 - acos((AC²-BD²)/(4XY)). Shrink from outside dims only. Minor fill gap: concentric fill loops leave a ~0.15mm gap next to the inner walls.
8. Head alignment: vernier combs, head 1 pitch 2.0, others 2.1 => 0.1mm resolution, 11 lines (+-0.5mm). 2 layers, prime pad per head.

History notes: ABS temp tower picked 275 = top edge of range (275-235) and printed with hood OPEN. PETG flow pick at range edge.

## Yarden's observation (2026-12-14): "the retraction test came out super clean" (every segment, PETG head 2)
Likely causes in our design: range starts at 0.2mm (never 0, so no "strings" baseline); printed at the normal temp, not hotter (Ellis tests ~10C above normal to provoke stringing); travel 300mm/s plus 0.4mm z-hop leaves little time to ooze; only one travel each way per layer. A test where every step is clean can't discriminate; it only says "0.2mm is enough at these settings". Fix ideas: start at 0, add a hotter tower, or several travels per layer.

## Checked: is anything overwriting the G-code? (2026-12-14)
No. Retraction, flow and PA files downloaded back from the printer (Moonraker) match the files u1cal wrote line for line, except the thumbnail block the viewer adds on send. The retraction file has 80 retractions per segment at 0.2...2.0mm. No G10/G11 firmware retraction. Separately: the viewer's "use head's filament" rewrite (index.html applyFilament) would set every SET_PRESSURE_ADVANCE line to one value if someone moved a PA calibration file to another head; it should skip u1cal calibration files. Also open: one forum report says the U1 ignores G-code PA during a print that runs auto flow calibration; our PA test runs SM_PRINT_FLOW_CALIBRATE before its SET_PRESSURE_ADVANCE lines.
