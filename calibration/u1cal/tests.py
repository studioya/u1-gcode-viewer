"""The calibration prints. Each test describes itself (for the GUI and for Claude), suggests its
own parameters from what's already known, draws its G-code, and turns a reading into values.

Filament tests run on one head. Run them in this order: each one assumes the ones before it.
"""
import math

from .gcode import Gcode, rect, solid_fill, walls

CX, CY = 135.0, 150.0  # print near the middle of the bed, inside the area the mesh can probe


def seq(a, b, step):
    """Inclusive sequence from a to b (either direction)."""
    step = abs(step) or 1
    n = int(round(abs(b - a) / step)) + 1
    d = step if b >= a else -step
    return [round(a + i * d, 4) for i in range(n)]


def around(center, half, step, lo=None, hi=None):
    a, b = center - half, center + half
    if lo is not None:
        a = max(lo, a)
    if hi is not None:
        b = min(hi, b)
    return round(a / step) * step, round(b / step) * step


# ---------------------------------------------------------------- temperature tower
# OrcaSlicer's own tower, sliced by Snapmaker Orca (see orca.py). Its blocks carry their temperatures,
# embossed 5C apart, so the range snaps to multiples of 5.
def temp_options(p):
    if "segment_height" in p:  # a print of the first, retired tower: plain segments, no labels
        temps = seq(p["start"], p["end"], p["step"])
        return [{"value": t, "label": f"Segment {i + 1} from the bottom (old tower): {t:g}°C"} for i, t in enumerate(temps)]
    from . import orca
    temps = orca.tower_blocks(p["start"], p["end"])
    n = len(temps)
    nth = lambda k: f"{k}{'th' if 10 <= k % 100 <= 20 else {1: 'st', 2: 'nd', 3: 'rd'}.get(k % 10, 'th')}"
    return [{"value": t, "label": f"Block embossed {t} ({'bottom' if i == 0 else 'top' if i == n - 1 else nth(i + 1) + ' from the bottom'})"}
            for i, t in enumerate(temps)]


def temp_suggest(fil, ctx):
    hi, lo, _ = ctx["mat"]["ranges"]["temp"]
    c = ctx["known"].get("nozzle_temp") or ctx["peers"].get("nozzle_temp")
    if c:  # calibrated before: centre the range on it (the research: re-run with the best in the middle)
        span = 10 if ctx["known"].get("nozzle_temp") else 15
        hi, lo = c + span, c - span
    snap = lambda t: int(round(t / 5) * 5)
    return {"start": snap(hi), "end": snap(lo)}


def temp_footprint(p):
    from . import orca
    return orca.tower_footprint(p["start"], p["end"])


def temp_orca(p, ctx):
    """One trusted tower on ctx's head, through Snapmaker Orca."""
    from . import orca
    fil = ctx["fil"]
    slots = [ctx["slot_fils"][h] for h in range(4)] if ctx.get("slot_fils") else [None] * 4
    slots[ctx["head"] - 1] = fil
    temps = orca.tower_blocks(p["start"], p["end"])
    job = f"Temperature tower {temps[0]}-{temps[-1]}C, {fil['name']}, head {ctx['head']}"
    try:
        return orca.temperature_towers([{"head": ctx["head"], "start": p["start"], "end": p["end"], "fil": fil}], slots, job)
    except orca.OrcaError as e:
        raise ValueError(str(e))


def temp_gen_retired(p, ctx):
    """The first, self-made tower (one 45° overhang per segment). Retired: PLA prints it cleanly at every
    temperature, so it can't tell them apart. Kept only so old history entries still describe what printed."""
    X0, Y0 = ctx.get("center", (CX, CY))
    fil = dict(ctx["fil"])
    temps = seq(p["start"], p["end"], p["step"])
    fil["first_layer_temp"] = temps[0]
    fil["nozzle_temp"] = temps[0]
    head = ctx["head"]
    g = Gcode(f"Temperature tower {temps[0]:g}-{temps[-1]:g}°C, {fil['name']}, head {head}", {head: fil},
              [f"Segments from the bottom: {', '.join(f'{t:g}' for t in temps)} °C.",
               "Each segment has a 45° overhang on the right that resets at the next segment.",
               "Pick the coolest segment with clean overhang, no stringing to the pillar and good layer bonding."],
              bed_temp=ctx["bed"], chamber=fil["chamber"])
    lw, lh, sh = 0.45, 0.2, p["segment_height"]
    per = max(1, int(round(sh / lh)))
    n = len(temps) * per
    tower_w, tower_d = 26.0, 12.0
    px = X0 - tower_w / 2 - 14  # stringing pillar to the left
    for k in range(n):
        z = round((k + 1) * lh, 3)
        seg, within = divmod(k, per)
        g.layer(z, lh)
        if within == 0:
            g.comment(f"segment {seg + 1}: {temps[seg]:g}C")
            g.temp(temps[seg], wait=k > 0)
        if k == 1:
            g.fan(fil["fan"])
        sp = 20 if k == 0 else 45
        over = (within * lh) * math.tan(math.radians(45))  # right side grows 45° and resets each segment
        w = tower_w + over
        cx = X0 - tower_w / 2 + w / 2
        walls(g, cx, Y0, w, tower_d, 2, lw, lh, sp, outer_speed=sp * 0.8)
        if k < 3 or within == per - 1 and seg == len(temps) - 1:
            solid_fill(g, cx, Y0, w, tower_d, lw, lh, sp, along_x=k % 2 == 0, inset=2 * lw)
        walls(g, px, Y0, 5, 5, 2, lw, lh, sp)
        solid_fill(g, px, Y0, 5, 5, lw, lh, sp, along_x=k % 2 == 0, inset=2 * lw)
    return g


# ---------------------------------------------------------------- shared shapes
def circle_pts(cx, cy, r, seg=0.8):
    """A circle as a closed polyline (the first point is not repeated)."""
    n = max(12, int(2 * math.pi * r / seg))
    return [(cx + r * math.cos(2 * math.pi * i / n), cy + r * math.sin(2 * math.pi * i / n)) for i in range(n)]


def spiral_pts(cx, cy, r_out, pitch, outward=True, seg=0.8):
    """An Archimedean spiral from the centre to r_out, one line width (pitch) between turns."""
    r0 = pitch / 2
    turns = (r_out - r0) / pitch
    th_end = turns * 2 * math.pi
    pts, th = [], 0.0
    while th < th_end:
        r = r0 + pitch * th / (2 * math.pi)
        pts.append((cx + r * math.cos(th), cy + r * math.sin(th)))
        th += seg / max(r, pitch)
    pts.append((cx + r_out * math.cos(th_end), cy + r_out * math.sin(th_end)))
    return pts if outward else pts[::-1]


def round_walls(g, cx, cy, r, n, lw, lh, speed_outer, speed_inner):
    """n circular perimeters inside radius r, inner first, outer last."""
    for i in reversed(range(n)):
        g.kind("Outer wall" if i == 0 else "Inner wall", lw)
        g.path(circle_pts(cx, cy, r - lw / 2 - i * lw), lw, lh, speed_outer if i == 0 else speed_inner, closed=True)


def chords(g, cx, cy, r, lw, lh, speed, spacing, along_x=True):
    """Straight lines across a disc of radius r, `spacing` apart, back and forth (sparse or solid infill)."""
    n = int(2 * r / spacing)
    first = True
    for k in range(n + 1):
        u = -r + (k + 0.5) * (2 * r / (n + 1))
        half = math.sqrt(max(0.0, r * r - u * u))
        if half < 1.0:
            continue
        a, b = (-half, half) if k % 2 == 0 else (half, -half)
        p, q = ((cx + a, cy + u), (cx + b, cy + u)) if along_x else ((cx + u, cy + a), (cx + u, cy + b))
        if first:
            g.travel(*p)
            first = False
        else:  # join to the last line along the edge, as a slicer's rectilinear infill does
            g.extrude(*p, lw, lh, speed)
        g.extrude(*q, lw, lh, speed)


# ---------------------------------------------------------------- flow ratio
# Round pads built like a real part (research: Ellis' extrusion multiplier guide, Orca's YOLO test): two solid bottom
# layers, sparse infill, then five top layers. The sparse middle keeps first-layer squish from reaching the top, and
# the top is one Archimedean spiral (no turn-arounds, so pressure advance can't fake a flow error): a gap between two
# turns of the spiral is under-extrusion, a raised ridge over-extrusion.
def flow_options(p):
    flows = seq(p["start"], p["end"], p["step"])
    cols = 3
    out = []
    for i, fl in enumerate(flows):
        r, c = divmod(i, cols)
        out.append({"value": fl, "label": f"Pad {i + 1} (row {r + 1} from the back, column {c + 1} from the left): {fl:g}"})
    return out


FLOW_COARSE, FLOW_FINE = 0.03, 0.01  # pass 1: 9 pads 3% apart (±12%); pass 2: 9 pads 1% apart (±4%)


def flow_suggest(fil, ctx):
    """Coarse, then fine (Orca's two-pass test, Ellis' 1-2% then 0.5%). A fine pass only follows a coarse pass of
    this design whose pick was inside its range; anything else (no result yet, an edge pick, a result from the
    retired square pads) starts with a coarse pass."""
    last = ctx.get("last")
    trusted = last and last["params"].get("design") == "spiral"
    if trusted and not last["edge"] and last["params"].get("step", 1) >= 0.02 - 1e-9:
        c, step, half = last["pick"], FLOW_FINE, 4 * FLOW_FINE      # pass 2 around the coarse pick
    elif trusted and not last["edge"]:
        c, step, half = last["pick"], 0.005, 4 * 0.005              # after a fine pass: only finer if wanted
    else:
        c = last["pick"] if trusted and last["edge"] else (ctx["peers"].get("flow_ratio") or ctx["mat"]["flow_ratio"])
        step, half = FLOW_COARSE, 4 * FLOW_COARSE                   # pass 1
    return {"start": round(c - half, 3), "end": round(c + half, 3), "step": step, "design": "spiral"}


def flow_gen(p, ctx):
    X0, Y0 = ctx.get("center", (CX, CY))
    fil, head = ctx["fil"], ctx["head"]
    flows = seq(p["start"], p["end"], p["step"])
    lw, lh, dia, pitch, cols = 0.45, 0.2, 22.0, 26.0, 3
    bottom, sparse, top = 2, 3, 5
    g = Gcode(f"Flow ratio {flows[0]:g}-{flows[-1]:g}, {fil['name']}, head {head}", {head: fil},
              [f"Round pads left to right, back row first: {', '.join(f'{v:g}' for v in flows)}.",
               "The first pad has a small tab beside its back-left edge.",
               f"Each pad: {bottom} solid layers, {sparse} of sparse infill, {top} top layers; the top is one spiral, printed "
               f"with {fil['name']}'s calibrated temperature and pressure advance.",
               "Look at the middle of each top in light from the side, and run a fingernail over it. Pick the pad where the "
               "spiral's turns just touch: no gaps between them and no raised ridges. Between two, take the higher.",
               "Light or glossy filament hides it: rub a marker over every top and wipe it off with a dry cloth. Ink stays "
               "in the gaps of under-extruded pads; over-extruded tops are rough and smeared. The first pad with no ink "
               "left in it is the one.",
               "If the best pad is the first or the last, the right value is past the range: run it again shifted."],
              bed_temp=ctx["bed"], chamber=fil["chamber"])
    rows = math.ceil(len(flows) / cols)
    r = dia / 2
    n = bottom + sparse + top
    sp = g.speed  # real print speeds, held under max flow (Ellis: flow drops off at speed, so tune at the speed you print)
    for k in range(n):
        g.layer(round((k + 1) * lh, 3), lh)
        if k == 0:
            g.temp(fil["first_layer_temp"], wait=False)
        if k == 1:
            g.temp(fil["nozzle_temp"], wait=False)
            g.fan(fil["fan"])
        last = k == n - 1
        for i, fl in enumerate(flows):
            rr, c = divmod(i, cols)
            cx = X0 + (c - (cols - 1) / 2) * pitch
            cy = Y0 + ((rows - 1) / 2 - rr) * pitch
            g.flow = fl
            round_walls(g, cx, cy, r, 2, lw, lh, sp("Outer wall"), sp("Inner wall"))
            inner = r - 2 * lw + lw * 0.15  # the fill overlaps the inner wall by 15% of a line, as Orca does
            if bottom <= k < bottom + sparse:
                g.kind("Sparse infill", lw)
                chords(g, cx, cy, inner - lw / 2, lw, lh, sp("Sparse infill"), spacing=lw / 0.2, along_x=k % 2 == 0)
            else:
                name = "Top surface" if last else "Solid infill"
                g.kind(name, lw)
                pts = spiral_pts(cx, cy, inner - lw / 2, lw, outward=k % 2 == 0)
                g.path(pts, lw, lh, sp(name))
            if i == 0 and k < 3:
                g.kind("Outer wall", lw)
                g.path(rect(cx - r - 2.5, cy + r - 1.5, 3, 3), lw, lh, sp("Outer wall"), closed=True)
        g.flow = None
    return g


# ---------------------------------------------------------------- pressure advance
# The pattern method (Ellis' Print Tuning Guide, OrcaSlicer's PA Pattern): nested 90° corners, one per value, printed
# four layers tall at the U1 profile's outer-wall speed and acceleration. The corner tip shows pressure advance
# far better than a single first-layer line, which the textured plate and first-layer squish disturb.
PA_ARM, PA_WALLS, PA_GAP, PA_LAYERS = 18.0, 3, 1.6, 4


def pa_options(p):
    vals = seq(p["start"], p["end"], p["step"])
    if p.get("design") != "pattern":  # a print of the first, retired line test
        return [{"value": v, "label": f"Line {i + 1} from the front: {v:g}"} for i, v in enumerate(vals)]
    return [{"value": v, "label": f"Corner {i + 1} from the left: {v:g}"} for i, v in enumerate(vals)]


def pa_suggest(fil, ctx):
    """Pass 1 over the material's whole range in 0.005 steps; pass 2, ±0.02 in 0.002 steps, only around a pick from
    a pattern print that was inside its range (not one from the retired line test, or an edge pick)."""
    a, b, step = ctx["mat"]["ranges"]["pa"]
    last = ctx.get("last")
    if last and last["params"].get("design") == "pattern" and not last["edge"]:
        a, b = around(last["pick"], 0.02, 0.002, lo=0)
        step = 0.002
    elif last and last["params"].get("design") == "pattern" and last["edge"]:
        half = (b - a) / 2
        a, b = around(last["pick"], half, step, lo=0)
    return {"start": a, "end": b, "step": step, "design": "pattern"}


def pa_footprint(n, lw=0.45):
    pitch = PA_WALLS * lw * math.sqrt(2) + PA_GAP
    return n * pitch + PA_ARM * math.sqrt(0.5), 2 * PA_ARM * math.sqrt(0.5)


def pa_gen(p, ctx):
    X0, Y0 = ctx.get("center", (CX, CY))
    fil, head = dict(ctx["fil"]), ctx["head"]
    vals = seq(p["start"], p["end"], p["step"])
    lw, lh = 0.45, 0.2
    s45 = math.sqrt(0.5)
    step_x = lw * math.sqrt(2)               # one line width square to a 45° arm
    pitch = PA_WALLS * step_x + PA_GAP
    w, h = pa_footprint(len(vals), lw)
    x0, y_mid = X0 - w / 2, Y0
    g = Gcode(f"Pressure advance {vals[0]:g}-{vals[-1]:g}, {fil['name']}, head {head}", {head: fil},
              [f"Corners from the left: {', '.join(f'{v:g}' for v in vals)}.",
               "A tick above every fifth corner, for counting (corners 1, 6, 11 ...).",
               f"Each corner is {PA_WALLS} lines wide and {PA_LAYERS} layers tall, printed at the U1 profile's outer-wall "
               "speed and acceleration (5000) with its own SET_PRESSURE_ADVANCE. The U1's automatic measurement is "
               "left out so it can't replace these values.",
               "Look at the tips from above and the side. Too low: the tip bulges and the arms thin after it. Too high: "
               "the tip is rounded or gappy and the arms bulge after it. Pick the sharpest tip with even arms.",
               "If the best corner is the first or the last, run it again shifted."],
              bed_temp=ctx["bed"], chamber=fil["chamber"], defect_detection=False)
    g.min_layer_time = 0  # the speed is the test: never slow it down
    for k in range(PA_LAYERS):
        g.layer(round((k + 1) * lh, 3), lh)
        if k == 0:
            g.temp(fil["first_layer_temp"], wait=False)
        if k == 1:
            g.temp(fil["nozzle_temp"], wait=False)
            g.fan(fil["fan"])
        sp = g.speed("Outer wall")
        for i, v in enumerate(vals):
            g.pressure_advance(v)
            g.kind("Outer wall", lw)  # 5000 mm/s², the U1 profile's outer-wall acceleration (500 on the first layer)
            for j in range(PA_WALLS):  # a serpentine: up an arm to the tip and down the other, then the next line
                bx = x0 + i * pitch + j * step_x
                tip = (bx + PA_ARM * s45, y_mid)
                lo, hi = (bx, y_mid - PA_ARM * s45), (bx, y_mid + PA_ARM * s45)
                a, b = (lo, hi) if j % 2 == 0 else (hi, lo)
                if j == 0:
                    g.travel(*a)
                else:
                    g.extrude(*a, lw, lh, sp)
                g.extrude(*tip, lw, lh, sp)
                g.extrude(*b, lw, lh, sp)
            if i % 5 == 0 and k < 2:  # counting tick above the corner's upper arm
                tx = x0 + i * pitch
                g.travel(tx, y_mid + PA_ARM * s45 + 1.5)
                g.extrude(tx, y_mid + PA_ARM * s45 + 4.0, lw, lh, min(sp, 50))
    g.pressure_advance(fil["pressure_advance"])
    return g


# ---------------------------------------------------------------- retraction
# Built to make it string (research: Orca's retraction test, Ellis' retraction guide): from no retraction at all, in
# 0.1mm steps, about 10°C hotter than the calibrated temperature, with the U1 profile's wipe and z-hop, and three
# crossings between the pillars on every layer. The shortest clean segment, plus one step, is the setting.
def retract_options(p):
    vals = seq(p["start"], p["end"], p["step"])
    return [{"value": v, "label": f"Segment {i + 1} from the bottom: {v:g}mm"} for i, v in enumerate(vals)]


def retract_suggest(fil, ctx):
    a, b, step = ctx["mat"]["ranges"]["retraction"]
    return {"start": a, "end": b, "step": step, "speed": fil["retraction_speed"], "segment_height": 2, "hotter": 10}


def retract_gen(p, ctx):
    X0, Y0 = ctx.get("center", (CX, CY))
    fil, head = dict(ctx["fil"]), ctx["head"]
    vals = seq(p["start"], p["end"], p["step"])
    fil["retraction_speed"] = p["speed"]
    hot = fil["nozzle_temp"] + p.get("hotter", 0)
    g = Gcode(f"Retraction {vals[0]:g}-{vals[-1]:g}mm, {fil['name']}, head {head}", {head: fil},
              [f"Segments from the bottom: {', '.join(f'{v:g}' for v in vals)} mm, at {p['speed']:g}mm/s, "
               f"{p['segment_height']:g}mm each.",
               f"Printed at {hot:g}°C, {p.get('hotter', 0):g}°C hotter than {fil['name']}'s calibrated "
               f"{fil['nozzle_temp']:g}°C, so it strings sooner than a real print. Wipe {fil.get('wipe', 0):g}mm and "
               "z-hop as the U1 profile prints.",
               "Two hollow pillars 50mm apart; the nozzle crosses between them three times every layer.",
               "The bottom segment has no retraction and should string. Find the lowest segment with no strings and no "
               "blobs, and pick the one above it, for margin."],
              bed_temp=ctx["bed"], chamber=fil["chamber"], defect_detection=False)
    lw, lh, size = 0.45, 0.2, 10.0
    per = max(1, int(round(p["segment_height"] / lh)))
    for k in range(len(vals) * per):
        seg, within = divmod(k, per)
        g.layer(round((k + 1) * lh, 3), lh)
        if k == 0:
            g.temp(fil["first_layer_temp"], wait=False)
        if k == 1:
            g.temp(hot, wait=False)
            g.fan(fil["fan"])
        if within == 0:
            g.comment(f"segment {seg + 1}: retraction {vals[seg]:g}mm")
            fil["retraction_length"] = vals[seg]
        A, B = (X0 - 25, Y0), (X0 + 25, Y0)
        if k % 2:
            A, B = B, A
        solid = k < 3
        for c, i in ((A, 1), (B, 1), (A, 0), (B, 0)):  # inner walls, then outer walls: three crossings
            g.kind("Outer wall" if i == 0 else "Inner wall", lw)
            g.path(rect(c[0], c[1], size - lw - 2 * i * lw, size - lw - 2 * i * lw), lw, lh,
                   g.speed("Outer wall" if i == 0 else "Inner wall"), closed=True)
            if solid and i == 0:
                solid_fill(g, c[0], c[1], size, size, lw, lh, g.speed("Solid infill"), along_x=k % 2 == 0, inset=2 * lw)
    return g


# ---------------------------------------------------------------- max volumetric flow
def mvs_suggest(fil, ctx):
    a, b, _ = ctx["mat"]["ranges"]["mvs"]
    c = ctx["known"].get("max_volumetric")
    if c:  # calibrated before (the stored value is 90% of what printed clean): centre on what printed clean
        clean = c / 0.9
        a, b = max(2, round(clean - 8)), round(clean + 8)
    return {"start": a, "end": b, "step": 1}


def mvs_bands(p):
    flows = seq(p["start"], p["end"], p["step"])
    return [(round(1.2 + i * p["band_height"], 2), round(1.2 + (i + 1) * p["band_height"], 2), fl)
            for i, fl in enumerate(flows)]


def mvs_options(p):
    if "band_height" in p:  # a print of the first, retired box
        return [{"value": fl, "label": f"Band {i + 1}, {a:g}–{b:g}mm up (old box): {fl:g}mm³/s"}
                for i, (a, b, fl) in enumerate(mvs_bands(p))]
    from . import orca
    top = orca.mvs_height(p["start"], p["end"], p["step"])
    out, h = [], 1
    while h <= top + 1e-6:
        fl = round(p["start"] + h * p["step"], 2)
        out.append({"value": fl, "label": f"Clean up to {h}mm: {fl:g}mm³/s"})
        h += 1
    return out


def mvs_footprint(p):
    from . import orca
    return orca.mvs_footprint(p["start"], p["end"], p["step"])


def mvs_orca(p, ctx):
    """OrcaSlicer's max flowrate comb on ctx's head, through Snapmaker Orca."""
    from . import orca
    if p["end"] <= p["start"]:
        raise ValueError("The end flow must be higher than the start.")
    fil = ctx["fil"]
    slots = [ctx["slot_fils"][h] for h in range(4)] if ctx.get("slot_fils") else [None] * 4
    job = f"Max volumetric flow {p['start']:g}-{p['end']:g}mm³/s, {fil['name']}, head {ctx['head']}"
    try:
        return orca.max_flow({"head": ctx["head"], "start": p["start"], "end": p["end"], "step": p["step"], "fil": fil,
                              "center": ctx.get("center")}, slots, job)
    except orca.OrcaError as e:
        raise ValueError(str(e))


def mvs_gen_retired(p, ctx):
    """The first, self-made box (speed bands every 2mm). Retired for Orca's own comb; kept so old history
    entries still describe what printed."""
    X0, Y0 = ctx.get("center", (CX, CY))
    fil, head = dict(ctx["fil"]), ctx["head"]
    bands = mvs_bands(p)
    lw, lh = 0.6, 0.3
    g = Gcode(f"Max volumetric flow {bands[0][2]:g}-{bands[-1][2]:g}mm³/s, {fil['name']}, head {head}", {head: fil},
              [f"A single-wall box; the speed steps up every {p['band_height']:g}mm from 1.2mm: "
               + ", ".join(f"{fl:g}" for _, _, fl in bands) + " mm³/s.",
               "Find the first band where the wall turns thin, gappy or rough (or the extruder clicks). "
               "Pick the band below it."],
              bed_temp=ctx["bed"], chamber=fil["chamber"], defect_detection=False)
    z, k = 0.0, 0
    top = bands[-1][1]
    while z < top - 1e-6:
        h = 0.3
        z = round(z + h, 3)
        g.layer(z, h)
        if k == 0:
            g.temp(fil["first_layer_temp"], wait=False)
        if k == 1:
            g.temp(fil["nozzle_temp"], wait=False)
            g.fan(fil["fan"])
        if z <= 1.2:
            walls(g, X0, Y0, 70, 30, 3, 0.45, h, 25)
            solid_fill(g, X0, Y0, 70, 30, 0.45, h, 40, along_x=k % 2 == 0, inset=3 * 0.45)
        else:
            fl = next((b[2] for b in bands if b[0] <= z - h / 2 < b[1]), bands[-1][2])
            if abs(z - h - next(b[0] for b in bands if b[2] == fl)) < 1e-6:
                g.comment(f"band {fl:g} mm3/s")
            speed = fl / (lw * h)
            g.kind("Outer wall", lw)
            g.path(rect(X0, Y0, 70 - 0.45, 30 - 0.45), lw, h, speed, closed=True)
        k += 1
    return g


# ---------------------------------------------------------------- cooling and overhangs
# One tower, the fan stepping up a band at a time (research: fan towers; a part fan takes 1-2s to change speed, so
# switching it between small columns within a layer never reaches the set speed). Each band's back wall overhangs at
# 40° for its lower half and 60° for its upper half, then steps back in. The filament's minimum layer time applies,
# as in a real print, so the tower doesn't cool better than a part would.
FAN_BASE = 1.0  # mm of plain tower under the first band


def fan_options(p):
    fans = p["fans"]
    if "band_height" not in p:  # a print of the first, retired side-by-side columns
        return [{"value": v, "label": f"Column {i + 1} from the left: fan {v:g}%"} for i, v in enumerate(fans)]
    bh = p["band_height"]
    return [{"value": v, "label": f"Band {i + 1} from the bottom ({FAN_BASE + i * bh:g}-{FAN_BASE + (i + 1) * bh:g}mm): "
                                  f"fan {v:g}%"} for i, v in enumerate(fans)]


def fan_suggest(fil, ctx):
    return {"fans": list(ctx["mat"]["ranges"]["fan"]), "band_height": 5}


def fan_gen(p, ctx):
    X0, Y0 = ctx.get("center", (CX, CY))
    fil, head = dict(ctx["fil"]), ctx["head"]
    fans = [float(v) for v in p["fans"]]
    bh = p["band_height"]
    g = Gcode(f"Cooling {'/'.join(f'{v:g}' for v in fans)}%, {fil['name']}, head {head}", {head: fil},
              [f"One tower; bands from the bottom at fan {', '.join(f'{v:g}' for v in fans)}%, {bh:g}mm each, over a "
               f"{FAN_BASE:g}mm base.",
               "The back wall of each band overhangs at 40° for its lower half and 60° for its upper half.",
               f"{fil['name']}'s minimum layer time ({fil.get('min_layer_time', 0):g}s) applies, as in a real print.",
               "Judge the upper part of each band (the fan takes a moment to change). Pick the lowest fan that keeps the "
               "60° overhang clean. For ABS and ASA also snap the tower at each band: the fan that still holds is the "
               "most you can use."],
              bed_temp=ctx["bed"], chamber=fil["chamber"])
    lw, lh, wx, d0 = 0.45, 0.2, 20.0, 10.0
    base = int(round(FAN_BASE / lh))
    per = int(round(bh / lh))
    n = base + per * len(fans)
    t40, t60 = math.tan(math.radians(40)), math.tan(math.radians(60))
    for k in range(n):
        z = round((k + 1) * lh, 3)
        g.layer(z, lh)
        if k == 0:
            g.temp(fil["first_layer_temp"], wait=False)
        if k == 1:
            g.temp(fil["nozzle_temp"], wait=False)
            g.fan(fil["fan"])
        grow = 0.0
        if k >= base:
            band, within = divmod(k - base, per)
            if within == 0:
                g.comment(f"band {band + 1}: fan {fans[band]:g}%")
                g.fan(fans[band])
            half = per // 2
            grow = min(within, half) * lh * t40 + max(0, within - half) * lh * t60
        d = d0 + grow
        cy = Y0 - d0 / 2 + d / 2
        walls(g, X0, cy, wx, d, 2, lw, lh, g.speed("Inner wall"), outer_speed=g.speed("Outer wall"))
        if k < 3:
            solid_fill(g, X0, cy, wx, d, lw, lh, g.speed("Solid infill"), along_x=k % 2 == 0, inset=2 * lw)
    return g


# ---------------------------------------------------------------- dimensions, shrink and skew
def dim_suggest(fil, ctx):
    return {"size": 100, "height": 4}


def dim_gen(p, ctx):
    X0, Y0 = ctx.get("center", (CX, CY))
    fil, head = dict(ctx["fil"]), ctx["head"]
    s = p["size"]
    g = Gcode(f"{s:g}mm XY frame, {fil['name']}, head {head}", {head: fil},
              [f"A {s:g}mm square frame, 6mm wide. Measure outside to outside along X and Y at the middle, "
               "and both diagonals corner to corner.",
               "Corners: A front-left (with a tab inside it), B front-right, C back-right, D back-left. "
               "AC is A to C, BD is B to D.",
               "Let it cool on the plate for 10 minutes before you take it off; ABS and ASA keep shrinking while warm."],
              bed_temp=ctx["bed"], chamber=fil["chamber"])
    lw, lh, band = 0.45, 0.2, 6.0
    n = int(round(p["height"] / lh))
    for k in range(n):
        g.layer(round((k + 1) * lh, 3), lh)
        if k == 0:
            g.temp(fil["first_layer_temp"], wait=False)
        if k == 1:
            g.temp(fil["nozzle_temp"], wait=False)
            g.fan(fil["fan"])
        sp = 20 if k == 0 else 50
        # outer and inner perimeters of the frame, then fill the band between them
        for i in reversed(range(3)):
            g.kind("Outer wall" if i == 0 else "Inner wall", lw)
            inset = lw / 2 + i * lw
            g.path(rect(X0, Y0, s - 2 * inset, s - 2 * inset), lw, lh, sp * (0.7 if i == 0 else 1), closed=True)
        for i in range(3):
            inset = band - lw / 2 - i * lw
            g.kind("Inner wall", lw)
            g.path(rect(X0, Y0, s - 2 * inset, s - 2 * inset), lw, lh, sp, closed=True)
        g.kind("Solid infill", lw)
        mid0 = 3 * lw + lw / 2
        mid1 = band - 3 * lw - lw / 2
        d = mid0
        while d <= mid1 + 1e-6:
            g.path(rect(X0, Y0, s - 2 * d, s - 2 * d), lw, lh, sp, closed=True)
            d += lw
        if k < 4:  # a tab inside corner A
            g.kind("Outer wall", lw)
            g.path(rect(X0 - s / 2 + band + 3, Y0 - s / 2 + band + 3, 3, 3), lw, lh, sp, closed=True)
    return g


def dim_apply(p, r, fil):
    s = p["size"]
    out = {}
    mx, my = r.get("measured_x"), r.get("measured_y")
    if mx and my:
        avg = (mx + my) / 2
        out["shrink_xy"] = round((s / avg - 1) * 100, 2)
    return out


def dim_printer(p, r):
    s, ac, bd = p["size"], r.get("diag_ac"), r.get("diag_bd")
    mx, my = r.get("measured_x") or s, r.get("measured_y") or s
    if ac and bd:
        c = (ac ** 2 - bd ** 2) / (4 * mx * my)
        c = max(-1, min(1, c))
        return {"skew_deg": round(90 - math.degrees(math.acos(c)), 3)}
    return {}


# ---------------------------------------------------------------- head alignment (printer)
def align_gen(p, ctx):
    X0, Y0 = ctx.get("center", (CX, CY))
    heads = ctx["heads_fil"]
    ref = 1
    others = [h for h in sorted(heads) if h != ref]
    g = Gcode("Head alignment verniers, heads " + ", ".join(str(h) for h in sorted(heads)), heads,
              ["Head 1 prints the long reference combs; each other head prints a comb at a 2.1mm pitch next to it.",
               "For each head, find the line pair that lines up best in the X comb (left of the pair) and the Y comb "
               "(right). Line 6, the centre, means no offset; each line away is 0.1mm.",
               "Contrasting colours in heads 1 and 2-4 make it much easier to read."],
              bed_temp=max(fl["bed_temp"] for fl in heads.values()),
              chamber="warm" if any(fl["chamber"] == "warm" for fl in heads.values()) else "cool")
    lw, lh = 0.45, 0.2
    pitch_ref, pitch = 2.0, 2.1
    row_gap = 22.0

    def comb_x(cx, cy, step, y_from, y_to, sp):  # vertical lines spaced along X
        for i in range(11):
            x = cx + (i - 5) * step
            a, b = (y_from, y_to) if i % 2 == 0 else (y_to, y_from)
            g.travel(x, a)
            g.extrude(x, b, lw, lh, sp)
        if step == pitch_ref:  # a short stub below the reference comb marks the centre line
            g.travel(cx, y_from - 1.2)
            g.extrude(cx, y_from - 3.5, lw, lh, sp)

    def comb_y(cx, cy, step, x_from, x_to, sp):  # horizontal lines spaced along Y
        for i in range(11):
            y = cy + (i - 5) * step
            a, b = (x_from, x_to) if i % 2 == 0 else (x_to, x_from)
            g.travel(a, y)
            g.extrude(b, y, lw, lh, sp)

    rows = {h: Y0 + (len(others) - 1) / 2 * row_gap - j * row_gap for j, h in enumerate(others)}
    for k in range(2):
        g.layer(round((k + 1) * lh, 3), lh)
        order = [ref] + others if k == 0 else list(reversed(others)) + [ref]
        for h in order:
            g.tool(h)
            if g.layers == 1 and h == ref:
                g.temp(heads[h]["first_layer_temp"], wait=False)
            # a small prime pad per head takes the ooze from the swap before the combs
            px = X0 - 45 + (h - 1) * 30
            py = min(rows.values()) - 26
            g.kind("Prime tower", lw)
            walls(g, px, py, 10, 10, 3, lw, lh, 20, kind=False)
            g.kind("Outer wall", lw)
            for o in others:
                y = rows[o]
                xc, yc = X0 - 30, X0 + 30
                if h == ref:
                    comb_x(xc, y, pitch_ref, y - 7, y, 20)
                    comb_y(yc, y, pitch_ref, yc - 14, yc, 20)
                elif h == o:
                    comb_x(xc, y, pitch, y, y + 7, 20)
                    comb_y(yc, y, pitch, yc, yc + 14, 20)
    return g


def align_printer(p, r):
    out = {}
    for h in (2, 3, 4):
        x, y = r.get(f"head{h}_x"), r.get(f"head{h}_y")
        if x is not None or y is not None:
            out[f"head{h}_offset"] = {"x": x, "y": y}
    return out


# ---------------------------------------------------------------- the list
def num(key, label, unit="", step=None, help=None):
    return {"key": key, "label": label, "unit": unit, "type": "number", "step": step, "help": help}


TESTS = [
    {"id": "temp_tower", "name": "Temperature tower", "scope": "filament", "order": 1,
     "purpose": "OrcaSlicer's own temperature tower: each 10mm block has 30°, 45° and 60° overhangs, two bridges, "
                "a stringing cone and its temperature embossed. Look at it, then snap the blocks.",
     "params": [num("start", "Bottom block (hottest)", "°C", 5), num("end", "Top block (coolest)", "°C", 5)],
     "result": [{"key": "looks", "label": "Best-looking block (overhangs, bridges, strings)", "type": "pick", "optional": True},
                {"key": "strongest", "label": "Strongest block when snapped with pliers", "type": "pick", "optional": True},
                {"key": "pick", "label": "Temperature to use: usually the hottest block that still looks clean",
                 "type": "pick"}],
     "sets": "nozzle_temp", "options": temp_options, "suggest": temp_suggest, "gen": temp_orca, "engine": "orca",
     "footprint": temp_footprint},
    {"id": "flow", "name": "Flow ratio", "scope": "filament", "order": 4,
     "purpose": "Sets how much plastic comes out per mm, so tops close without ridges or gaps. Round pads with "
                "sparse infill under a spiral top, so the first layer doesn't show through.",
     "params": [num("start", "First pad", "", 0.005), num("end", "Last pad", "", 0.005), num("step", "Step", "", 0.005)],
     "result": [{"key": "pick", "label": "Best pad", "type": "pick"}],
     "sets": "flow_ratio", "options": flow_options, "suggest": flow_suggest, "gen": flow_gen, "passes": True},
    {"id": "pressure_advance", "name": "Pressure advance", "scope": "filament", "order": 3,
     "purpose": "Evens out corners and speed changes. Nested corners, one per value, at real outer-wall speed. "
                "The U1's own automatic measurement reads low for some filaments and would override the file, so "
                "every calibration print leaves it out and sets this value instead.",
     "params": [num("start", "First corner", "", 0.001), num("end", "Last corner", "", 0.001),
                num("step", "Step", "", 0.001)],
     "result": [{"key": "pick", "label": "Sharpest corner", "type": "pick"},
                num("u1_k", "U1's own K value, if you saw it on the screen or in Fluidd's console", "", 0.001)],
     "sets": "pressure_advance", "options": pa_options, "suggest": pa_suggest, "gen": pa_gen, "passes": True},
    {"id": "retraction", "name": "Retraction", "scope": "filament", "order": 5,
     "purpose": "Finds the shortest retraction that stops stringing. Starts from none and prints hotter than usual, "
                "so it strings where a real print might. PETG needs this most.",
     "params": [num("start", "Bottom segment", "mm", 0.1), num("end", "Top segment", "mm", 0.1),
                num("step", "Step", "mm", 0.1), num("speed", "Retraction speed", "mm/s", 5),
                num("segment_height", "Segment height", "mm", 1),
                num("hotter", "Hotter than the calibrated temperature", "°C", 5)],
     "result": [{"key": "pick", "label": "Best segment", "type": "pick"}],
     "sets": "retraction_length", "options": retract_options, "suggest": retract_suggest, "gen": retract_gen},
    {"id": "max_flow", "name": "Max volumetric flow", "scope": "filament", "order": 2,
     "purpose": "OrcaSlicer's own max flowrate test: a 180x100mm comb printed as one wall in vase mode, faster "
                "every layer. Where the wall first goes wrong, the hot end can't melt any more: that caps print speed.",
     "params": [num("start", "Flow at the bottom", "mm³/s", 1), num("end", "Flow near the top", "mm³/s", 1),
                num("step", "Flow added per 1mm of height", "mm³/s", 0.5)],
     "result": [{"key": "pick", "label": "Highest height where the wall is still clean (measure with calipers)",
                 "type": "pick"}],
     "sets": "max_volumetric", "options": mvs_options, "suggest": mvs_suggest, "gen": mvs_orca, "engine": "orca",
     "footprint": mvs_footprint, "apply_scale": 0.9},
    {"id": "cooling", "name": "Cooling and overhangs", "scope": "filament", "order": 6,
     "purpose": "Picks the part-fan speed. One tower, the fan stepping up band by band. PLA wants a lot; ABS and "
                "ASA want very little or they split.",
     "params": [{"key": "fans", "label": "Fan per band, from the bottom", "unit": "%", "type": "list"},
                num("band_height", "Band height", "mm", 1)],
     "result": [{"key": "pick", "label": "Best band", "type": "pick"}],
     "sets": "fan", "options": fan_options, "suggest": fan_suggest, "gen": fan_gen},
    {"id": "dimensions", "name": "Shrink and skew frame", "scope": "filament", "order": 7,
     "purpose": "Measures how much the part shrinks as it cools (most of all ABS and ASA) and whether the "
                "frame is square. Corner lift shows warping.",
     "params": [num("size", "Frame size", "mm", 10), num("height", "Height", "mm", 1)],
     "result": [num("measured_x", "Measured along X", "mm", 0.01), num("measured_y", "Measured along Y", "mm", 0.01),
                num("diag_ac", "Diagonal A to C", "mm", 0.01, "optional, for skew"),
                num("diag_bd", "Diagonal B to D", "mm", 0.01, "optional, for skew"),
                num("corner_lift", "Worst corner lift", "mm", 0.1, "0 if flat")],
     "sets": "shrink_xy", "suggest": dim_suggest, "gen": dim_gen, "apply": dim_apply, "printer": dim_printer},
    {"id": "head_alignment", "name": "Head alignment", "scope": "printer", "order": 1,
     "purpose": "Checks the X and Y offsets between head 1 and heads 2-4 to 0.1mm, after the U1's own "
                "offset calibration. Needs all four heads loaded.",
     "params": [],
     "result": [num(f"head{h}_{a}", f"Head {h} {a.upper()} offset", "mm", 0.1,
                    "line that lines up: centre 0, each line 0.1mm") for h in (2, 3, 4) for a in ("x", "y")],
     "suggest": lambda fil, ctx: {}, "gen": align_gen, "printer": align_printer},
]

BY_ID = {t["id"]: t for t in TESTS}

# Firmware routines the printer runs itself. The suite only logs them.
FIRMWARE = [
    {"id": "input_shaper", "name": "Input shaper", "how": "Run vibration compensation from the screen (or "
     "SM_FAST_SHAPER_CALIBRATE in Fluidd's console). Note the shaper type and frequency for X and Y.",
     "fields": ["shaper_x", "freq_x", "shaper_y", "freq_y"]},
    {"id": "xyz_offset", "name": "Head offsets", "how": "Run the head offset calibration from the screen (or "
     "XYZ_OFFSET_CALIBRATE_ALL). Then print Head alignment to check it.", "fields": []},
    {"id": "bed_level", "name": "Bed levelling", "how": "Run bed levelling from the screen after moving the "
     "printer or changing the plate. Note the mesh range if it shows one.", "fields": ["mesh_range"]},
    {"id": "pid", "name": "Hot end PID", "how": "PID_CALIBRATE HEATER=extruder TARGET=<print temp> in Fluidd's "
     "console, per head, then SAVE_CONFIG. Only after swapping a hot end or heater.", "fields": ["heads"]},
]


def public(t):
    """A test's description without the functions, for the GUI."""
    return {k: v for k, v in t.items() if not callable(v)}
