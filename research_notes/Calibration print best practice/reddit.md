# Reddit evidence (read 2026-12-14 via Reddit API)

## U1 automatic PA ("dynamic flow calibration")
- https://www.reddit.com/r/snapmaker/comments/1xw6jqu/ (2026-11-14): auto calibration measures PA only (eddy-current sensor), not flow ratio. OP: auto gave 0.015 for a matte PLA, manual tower 0.024 (60% more), corner blobs with auto. Several commenters agree manual differs a lot from auto, "in the ballpark"; it sometimes fails and falls back to a default (PLA 0.02). Single reports, consistent direction.
- https://www.reddit.com/r/snapmaker/comments/1wtz5x6/ (2026-09-30): values per head saved in flow_calibrator.json on the printer (Fluidd > Configuration > Snapmaker); one user averages 3+ readings per filament and fixes PA in the profile. Calibration sometimes fails silently and uses a default.
- https://www.reddit.com/r/snapmaker/comments/1x94t5e/ (2026-10-18): common U1 workflow: temp tower, flow ratio, leave PA to dynamic flow calibration. Order quoted: temperature, flow ratio, PA, retraction, then max flow. Same filament on another identical head needs no recalibration.
- https://www.reddit.com/r/snapmaker/comments/1uhkg38/ (2026-06-28): dynamic flow calibration is a print-task option (print_task.json), toggled on the screen.

## PA test design
- https://www.reddit.com/r/3Dprinting/comments/1u46ro3/ (2026-06-12): line gave 0.019, pattern 0.025-0.030. Upvoted advice: trust the pattern; thin single-layer lines are affected by the textured plate. Some still trust the tower.
- https://www.reddit.com/r/klippers/comments/1e3fuc4/ (2024-07): line 0.12, pattern 0.104, tower 0.07 on same printer; replies prefer pattern; link to Ellis' guide.
- https://www.reddit.com/r/klippers/comments/tet8jc/ (2022): lines faster and easier to read than Klipper's box; others got different values from each.

## Flow ratio
- https://www.reddit.com/r/3Dprinting/comments/1vt7mij/ (2026-08-20): a flow test printed solid straight onto the bed is confounded by the first layer / Z offset; test surfaces should sit on sparse infill, away from the bed.
- https://www.reddit.com/r/OrcaSlicer/comments/1mvdv87/ (2025-08): reading tips: score and snap and look at the edge, Sharpie over the top, fingernail and raking light; prefer slightly under to over. Newer YOLO test clearer.
- https://www.reddit.com/r/snapmaker/comments/1tgbx9n/ (2026-05): YOLO (Archimedean chords) on U1: pick no gaps between chords with least over-extrusion; easier to read than plain pads.
- https://www.reddit.com/r/snapmaker/comments/1rqb83w/ (2026-03): PETG flow pass tests on U1 peeled / split layers; PETG temp tower snapped off; bed 75-80C issues.

## Max volumetric speed
- https://www.reddit.com/r/OrcaSlicer/comments/1s5pnvl/ (2026-03): measure where quality first starts to suffer, not where it looks best. Orca defaults (5-20) are low for PLA/PETG; one user runs 15/20 to 40 step 0.5, gaps at 25-30 for PLA.
- https://www.reddit.com/r/snapmaker/comments/1xygvva/ (2026-11-17): Phaetus high-flow nozzle on U1: PETG 30 mm³/s reliable. Many swapping to HF hotends.

## Cooling
- https://www.reddit.com/r/prusa3d/comments/1w56gq5/ (2026-09-02): Fan Tower design: fan steps per height band, with a thin pillar beside it so the head travels each layer (one tower, fan changes by height, not per column).

## Retraction / stringing on U1
- https://www.reddit.com/r/snapmaker/comments/1ydh5nf/ (2026-12-05): end-of-print string is a known U1 firmware issue (recent update), not a retraction setting.
- https://www.reddit.com/r/snapmaker/comments/1yhlc3d/ (2026-12-10): PETG on U1: 235-240C, fan 30%, wipe while retracting 1-2mm, low z-hop 0.2 spiral, travel 250-300 mm/s cut stringing. Single report.
- https://www.reddit.com/r/snapmaker/comments/1tg89mx/ (2026-05): stringing most often wet filament, then temp.

## Shrinkage / accuracy
- https://www.reddit.com/r/snapmaker/comments/1y2k91w/ (2026-11-22): XY compensation is for squish, shrinkage separate; suggested PLA 99.9%, PETG 99.7%; small cubes prone to measurement error.
