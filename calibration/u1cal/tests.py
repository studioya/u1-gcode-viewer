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


# ---------------------------------------------------------------- flow ratio
def flow_options(p):
    flows = seq(p["start"], p["end"], p["step"])
    cols = 3
    out = []
    for i, fl in enumerate(flows):
        r, c = divmod(i, cols)
        out.append({"value": fl, "label": f"Pad {i + 1} (row {r + 1} from the back, column {c + 1} from the left): {fl:g}"})
    return out


def flow_suggest(fil, ctx):
    a, b, step = ctx["mat"]["ranges"]["flow"]
    c = ctx["known"].get("flow_ratio") or ctx["peers"].get("flow_ratio")
    if c:
        a, b = round(c - 0.08, 2), round(c + 0.08, 2)
    return {"start": a, "end": b, "step": step}


def flow_gen(p, ctx):
    X0, Y0 = ctx.get("center", (CX, CY))
    fil, head = ctx["fil"], ctx["head"]
    flows = seq(p["start"], p["end"], p["step"])
    g = Gcode(f"Flow ratio {flows[0]:g}-{flows[-1]:g}, {fil['name']}, head {head}", {head: fil},
              [f"Pads left to right, back row first: {', '.join(f'{v:g}' for v in flows)}.",
               "The first pad has a small tab beside its back-left corner.",
               "Pick the pad whose top is smooth and closed, with no ridges between lines."],
              bed_temp=ctx["bed"], chamber=fil["chamber"])
    lw, lh, size, pitch, cols = 0.45, 0.2, 18.0, 22.0, 3
    rows = math.ceil(len(flows) / cols)
    for k in range(6):
        z = round((k + 1) * lh, 3)
        g.layer(z, lh)
        if k == 0:
            g.temp(fil["first_layer_temp"], wait=False)
        if k == 1:
            g.temp(fil["nozzle_temp"], wait=False)
            g.fan(fil["fan"])
        sp = 25 if k == 0 else 50
        for i, fl in enumerate(flows):
            r, c = divmod(i, cols)
            cx = X0 + (c - (cols - 1) / 2) * pitch
            cy = Y0 + ((rows - 1) / 2 - r) * pitch
            g.flow = fl
            walls(g, cx, cy, size, size, 2, lw, lh, sp)
            solid_fill(g, cx, cy, size, size, lw, lh, sp if k < 5 else 35, along_x=k % 2 == 0, inset=2 * lw)
            if i == 0 and k < 3:
                g.kind("Outer wall", lw)
                g.path(rect(cx - size / 2 - 2.5, cy + size / 2 - 1.5, 3, 3), lw, lh, sp, closed=True)
        g.flow = 1.0
    return g


# ---------------------------------------------------------------- pressure advance
def pa_options(p):
    vals = seq(p["start"], p["end"], p["step"])
    return [{"value": v, "label": f"Line {i + 1} from the front: {v:g}"} for i, v in enumerate(vals)]


def pa_suggest(fil, ctx):
    a, b, step = ctx["mat"]["ranges"]["pa"]
    c = ctx["known"].get("pressure_advance")
    if c is not None:
        a, b = around(c, 0.03, 0.0025, lo=0)
        step = 0.0025
    return {"start": a, "end": b, "step": step, "fast_speed": 120}


def pa_gen(p, ctx):
    X0, Y0 = ctx.get("center", (CX, CY))
    fil, head = dict(ctx["fil"]), ctx["head"]
    vals = seq(p["start"], p["end"], p["step"])
    lw, lh = 0.5, 0.2
    fast = min(p["fast_speed"], fil["max_volumetric"] / (lw * lh))
    g = Gcode(f"Pressure advance {vals[0]:g}-{vals[-1]:g}, {fil['name']}, head {head}", {head: fil},
              [f"Lines from the front: {', '.join(f'{v:g}' for v in vals)}.",
               "Every fifth line has a tab on its left end, for counting.",
               f"Each line runs slow, then fast ({fast:.0f}mm/s), then slow. The U1's own flow calibration "
               "runs first, then each line sets its own value with SET_PRESSURE_ADVANCE.",
               "Pick the line with the most even width where the speed changes: no bulge and no gap."],
              bed_temp=ctx["bed"], chamber=fil["chamber"], defect_detection=False)
    g.layer(lh, lh)
    g.p("M204 S5000")
    g.temp(fil["first_layer_temp"], wait=False)
    slow_len, fast_len, pitch = 15.0, 35.0, 2.5
    x0 = X0 - (slow_len * 2 + fast_len) / 2
    y0 = Y0 - (len(vals) - 1) * pitch / 2
    # an anchor frame primes the nozzle and holds the line ends
    g.kind("Skirt", lw)
    g.path(rect(X0, Y0, slow_len * 2 + fast_len + 10, (len(vals) - 1) * pitch + 10), lw, lh, 20, closed=True)
    for i, v in enumerate(vals):
        y = y0 + i * pitch
        g.pressure_advance(v)
        g.kind("Outer wall", lw)
        g.travel(x0, y)
        if i % 5 == 0:  # counting tab
            g.extrude(x0 - 3, y, lw, lh, 20)
            g.extrude(x0, y, lw, lh, 20)
        g.extrude(x0 + slow_len, y, lw, lh, 20)
        g.extrude(x0 + slow_len + fast_len, y, lw, lh, fast)
        g.extrude(x0 + slow_len * 2 + fast_len, y, lw, lh, 20)
    g.pressure_advance(fil["pressure_advance"])
    return g


# ---------------------------------------------------------------- retraction
def retract_options(p):
    vals = seq(p["start"], p["end"], p["step"])
    return [{"value": v, "label": f"Segment {i + 1} from the bottom: {v:g}mm"} for i, v in enumerate(vals)]


def retract_suggest(fil, ctx):
    a, b, step = ctx["mat"]["ranges"]["retraction"]
    return {"start": a, "end": b, "step": step, "speed": fil["retraction_speed"], "segment_height": 4}


def retract_gen(p, ctx):
    X0, Y0 = ctx.get("center", (CX, CY))
    fil, head = dict(ctx["fil"]), ctx["head"]
    vals = seq(p["start"], p["end"], p["step"])
    fil["retraction_speed"] = p["speed"]
    g = Gcode(f"Retraction {vals[0]:g}-{vals[-1]:g}mm, {fil['name']}, head {head}", {head: fil},
              [f"Segments from the bottom: {', '.join(f'{v:g}' for v in vals)} mm, at {p['speed']:g}mm/s.",
               "Two pillars 50mm apart; the nozzle travels between them every layer.",
               "Pick the shortest retraction with no strings and no blobs on the pillars."],
              bed_temp=ctx["bed"], chamber=fil["chamber"], defect_detection=False)
    lw, lh = 0.45, 0.2
    per = max(1, int(round(p["segment_height"] / lh)))
    for k in range(len(vals) * per):
        seg, within = divmod(k, per)
        g.layer(round((k + 1) * lh, 3), lh)
        if k == 0:
            g.temp(fil["first_layer_temp"], wait=False)
        if k == 1:
            g.temp(fil["nozzle_temp"], wait=False)
            g.fan(fil["fan"])
        if within == 0:
            g.comment(f"segment {seg + 1}: retraction {vals[seg]:g}mm")
            fil["retraction_length"] = vals[seg]
        sp = 20 if k == 0 else 40
        order = (-25, 25) if k % 2 == 0 else (25, -25)
        for dx in order:
            walls(g, X0 + dx, Y0, 9, 9, 2, lw, lh, sp)
            solid_fill(g, X0 + dx, Y0, 9, 9, lw, lh, sp, along_x=k % 2 == 0, inset=2 * lw)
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
def fan_options(p):
    return [{"value": v, "label": f"Column {i + 1} from the left: fan {v:g}%"} for i, v in enumerate(p["fans"])]


def fan_suggest(fil, ctx):
    return {"fans": list(ctx["mat"]["ranges"]["fan"]), "height": 20}


def fan_gen(p, ctx):
    X0, Y0 = ctx.get("center", (CX, CY))
    fil, head = dict(ctx["fil"]), ctx["head"]
    fans = [float(v) for v in p["fans"]]
    g = Gcode(f"Cooling {'/'.join(f'{v:g}' for v in fans)}%, {fil['name']}, head {head}", {head: fil},
              [f"Columns left to right at fan {', '.join(f'{v:g}' for v in fans)}%.",
               "Each column's back wall overhangs at 40° for the first half and 60° for the second.",
               "Pick the lowest fan that keeps the 60° overhang clean; for ABS and ASA also check layer bonding "
               "by trying to snap a column."],
              bed_temp=ctx["bed"], chamber=fil["chamber"])
    lw, lh = 0.45, 0.2
    n = int(round(p["height"] / lh))
    for k in range(n):
        z = round((k + 1) * lh, 3)
        g.layer(z, lh)
        if k == 0:
            g.temp(fil["first_layer_temp"], wait=False)
        if k == 1:
            g.temp(fil["nozzle_temp"], wait=False)
        half = n // 2
        grow = (min(k, half) * lh * math.tan(math.radians(40))
                + max(0, k - half) * lh * math.tan(math.radians(60)))
        for i, v in enumerate(fans):
            cx = X0 + (i - (len(fans) - 1) / 2) * 20
            if k > 0:
                g.fan(v)
            d = 12 + grow
            cy = Y0 - 6 + d / 2
            walls(g, cx, cy, 14, d, 2, lw, lh, 20 if k == 0 else 40)
            if k < 3:
                solid_fill(g, cx, cy, 14, d, lw, lh, 30, along_x=k % 2 == 0, inset=2 * lw)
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
     "purpose": "Sets how much plastic comes out per mm, so tops close without ridges or gaps.",
     "params": [num("start", "First pad", "", 0.01), num("end", "Last pad", "", 0.01), num("step", "Step", "", 0.005)],
     "result": [{"key": "pick", "label": "Best pad", "type": "pick"}],
     "sets": "flow_ratio", "options": flow_options, "suggest": flow_suggest, "gen": flow_gen},
    {"id": "pressure_advance", "name": "Pressure advance", "scope": "filament", "order": 3,
     "purpose": "Evens out corners and speed changes. The U1 measures this on its own at every start; "
                "this print checks its value and records the best one for this filament and head.",
     "params": [num("start", "First line", "", 0.0025), num("end", "Last line", "", 0.0025),
                num("step", "Step", "", 0.0025), num("fast_speed", "Fast speed", "mm/s", 10)],
     "result": [{"key": "pick", "label": "Best line", "type": "pick"},
                num("u1_k", "U1's own K value, if you saw it on the screen or in Fluidd's console", "", 0.001)],
     "sets": "pressure_advance", "options": pa_options, "suggest": pa_suggest, "gen": pa_gen},
    {"id": "retraction", "name": "Retraction", "scope": "filament", "order": 5,
     "purpose": "Finds the shortest retraction that stops stringing. PETG needs this most.",
     "params": [num("start", "Bottom segment", "mm", 0.1), num("end", "Top segment", "mm", 0.1),
                num("step", "Step", "mm", 0.1), num("speed", "Retraction speed", "mm/s", 5),
                num("segment_height", "Segment height", "mm", 1)],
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
     "purpose": "Picks the part-fan speed. PLA wants a lot; ABS and ASA want very little or they split.",
     "params": [{"key": "fans", "label": "Fan per column", "unit": "%", "type": "list"},
                num("height", "Height", "mm", 1)],
     "result": [{"key": "pick", "label": "Best column", "type": "pick"}],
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
