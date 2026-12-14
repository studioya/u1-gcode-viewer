"""Several calibration prints on one plate, printed one object after another.

Each object is printed from its first layer to its last before the next one starts, so a plate
of four needs at most three tool swaps instead of three per layer. The cost is clearance: once an
object is finished, the head and the gantry have to pass it while the next one is printed low
down. The rules follow Snapmaker Orca's by-object check for the U1:

- Clearance radius 72.5mm: the head's footprint around the nozzle. Two objects' footprints, each
  grown by half of it, must not touch (their rectangles are at least 72.5mm apart).
- Height to rod 26mm: the X gantry rod sits 27.05mm above the nozzle tip (Snapmaker's CAD), less a
  1mm margin. A finished object taller than that must stay out of the band of Y the rod sweeps while
  any later object prints: that object's Y range grown by 41.2mm (the U1's distance to rod).
- Between objects the head lifts 3mm above the tallest finished object before it moves or swaps.

If you've measured how far the lowest part of the head (the fan duct) sits above the nozzle tip,
store it as printer value `head_clearance` (mm): finished objects lower than that, less 0.5mm, are
then exempt from the radius rule, which lets flat prints such as pressure advance lines sit closer.
"""
import itertools
import math

from .gcode import Gcode, f

RADIUS = 72.5
ROD_HEIGHT = 26.0
ROD_BAND = 41.2
LIFT = 3.0
AREA = (20.0, 55.0, 250.0, 256.0)  # where objects may go: the area the bed mesh probes, plus 10mm
GRID = 10.0
NODE_LIMIT = 3000000


def rect_at(item, cx, cy):
    dx0, dy0, dx1, dy1 = item["rel"]
    return (cx + dx0, cy + dy0, cx + dx1, cy + dy1)


def gap(a, b):
    dx = max(0.0, a[0] - b[2], b[0] - a[2])
    dy = max(0.0, a[1] - b[3], b[1] - a[3])
    return math.hypot(dx, dy)


def conflict(earlier, later, head_clearance=None):
    """Why `later` can't be printed after `earlier` where they are, or None."""
    a, b = earlier["rect"], later["rect"]
    low = head_clearance is not None and earlier["height"] < head_clearance - 0.5
    if not low and gap(a, b) < RADIUS - 1e-6:
        return f"{gap(a, b):.0f}mm apart; the head needs {RADIUS:g}mm"
    if earlier["height"] > ROD_HEIGHT and a[1] < b[3] + ROD_BAND and a[3] > b[1] - ROD_BAND:
        return f"{earlier['height']:.0f}mm tall, above the {ROD_HEIGHT:g}mm rod, and in the rod's path"
    return None


def candidates(item):
    dx0, dy0, dx1, dy1 = item["rel"]
    xs = [AREA[0] - dx0 + i * GRID for i in range(int((AREA[2] - AREA[0] - (dx1 - dx0)) / GRID) + 1)]
    ys = [AREA[1] - dy0 + i * GRID for i in range(int((AREA[3] - AREA[1] - (dy1 - dy0)) / GRID) + 1)]
    xs.append(AREA[2] - dx1)  # flush with the far edges too, which a coarse grid can miss
    ys.append(AREA[3] - dy1)
    out = list(dict.fromkeys((round(x, 2), round(y, 2)) for y in ys for x in xs))
    # try the corners and edges first: they leave the most room for the rest
    mx, my = (AREA[0] + AREA[2]) / 2, (AREA[1] + AREA[3]) / 2
    out.sort(key=lambda c: -(abs(c[0] - mx) + abs(c[1] - my)))
    return out


def plan(items, head_clearance=None):
    """items: [{"rel": (dx0, dy0, dx1, dy1) around the centre, "height": mm}].
    Returns {"ok", "order", "centers"} or {"ok": False, "reasons"}."""
    n = len(items)
    for it in items:
        w, d = it["rel"][2] - it["rel"][0], it["rel"][3] - it["rel"][1]
        if w > AREA[2] - AREA[0] or d > AREA[3] - AREA[1]:
            return {"ok": False, "reasons": [f"{it.get('name', 'An object')} is too big for the plate."]}
    cands = [candidates(it) for it in items]
    # shortest first and tallest last is the usual order; the others are tried after it
    orders = sorted(itertools.permutations(range(n)),
                    key=lambda o: sum(abs(items[o[k]]["height"] - sorted(i["height"] for i in items)[k]) for k in range(n)))
    nodes = 0
    for order in orders:
        placed = []

        def place(k):
            nonlocal nodes
            if k == n:
                return True
            it = items[order[k]]
            for c in cands[order[k]]:
                nodes += 1
                if nodes > NODE_LIMIT:
                    return False
                cur = {"rect": rect_at(it, *c), "height": it["height"]}
                if all(conflict(p, cur, head_clearance) is None for p in placed):
                    placed.append(dict(cur, center=c, index=order[k]))
                    if place(k + 1):
                        return True
                    placed.pop()
            return False

        if place(0):
            centers = {p["index"]: p["center"] for p in placed}
            return {"ok": True, "order": list(order), "centers": [centers[i] for i in range(n)]}
        if nodes > NODE_LIMIT:
            break
    tall = [it for it in items if it["height"] > ROD_HEIGHT]
    reasons = []
    if len(tall) > 1:
        reasons.append(f"{len(tall)} objects are taller than the {ROD_HEIGHT:g}mm gantry rod. All but the last one "
                       f"printed need a band of Y to themselves, {ROD_BAND:g}mm clear of every later object.")
    reasons.append(f"The objects can't be spread {RADIUS:g}mm apart within the plate's probed area.")
    return {"ok": False, "reasons": reasons}


def where(c):
    x, y = c
    fb = "front" if y < 120 else "back" if y > 185 else "middle"
    lr = "left" if x < 105 else "right" if x > 165 else "centre"
    return f"{fb}-{lr}" if fb != "middle" or lr != "centre" else "centre"


def compose(job, objects, heads_fil, bed_temp, chamber, notes):
    """objects: generated Gcode objects in print order, each already labelled. Returns one Gcode."""
    master = Gcode(job, heads_fil, notes, bed_temp=bed_temp, chamber=chamber,
                   defect_detection=all(o.defect for o in objects))
    master.first_head = objects[0].head_start
    master.head = objects[0].head_start
    top = 0.0
    for sub in objects:
        if hasattr(sub, "finish"):
            sub.finish()
    for k, sub in enumerate(objects):
        first_xy = next((ln for ln in sub.body if ln.startswith("G1 X")), None)
        xy = " ".join(t for t in first_xy.split() if t[0] in "XY") if first_xy else None
        if k > 0:
            master.retract()
            safe = min(268.0, top + LIFT)
            master.p(f"; ----- object {k + 1} of {len(objects)} -----")
            master.p(f"G1 Z{f(safe)} F1200")
            master.z = safe
            if sub.head_start != master.head:
                master.tool(sub.head_start, park_off=all(o.head_start != master.head for o in objects[k:]))
                master.need_z = False
            master.p("M106 S0")
            if xy:
                master.p(f"G1 {xy} F18000")
            fil = heads_fil[sub.head_start]
            master.p(f"M109 S{int(fil['first_layer_temp'])}")
            master.seconds += 20
        elif xy:
            master.p(f"G1 {xy} F18000")
        offset = master.layers
        # warm the next object's head about 150s before this object ends, so the swap doesn't wait
        nxt = objects[k + 1] if k + 1 < len(objects) else None
        warm_at = None
        if nxt is not None and nxt.head_start != sub.head:
            layer_lines = [i for i, ln in enumerate(sub.body) if ln == ";LAYER_CHANGE"]
            if layer_lines:
                frac = max(0.0, 1 - 150 / max(sub.seconds, 1))
                warm_at = layer_lines[min(len(layer_lines) - 1, int(frac * len(layer_lines)))]
        for i, ln in enumerate(sub.body):
            if i == warm_at:
                master.body.append(f"M104 T{nxt.head_start - 1} S{int(heads_fil[nxt.head_start]['nozzle_temp'])} "
                                   "; warm the next object's head")
            if ln.startswith("SET_PRINT_STATS_INFO CURRENT_LAYER="):
                ln = f"SET_PRINT_STATS_INFO CURRENT_LAYER={offset + int(ln.split('=')[1])}"
            master.body.append(ln)
        master.layers += sub.layers
        master.swaps += sub.swaps
        master.seconds += sub.seconds
        for h, e in sub.e_used.items():
            master.e_used[h] = master.e_used.get(h, 0) + e
        b = master.bbox
        b[0], b[1], b[2], b[3] = min(b[0], sub.bbox[0]), min(b[1], sub.bbox[1]), max(b[2], sub.bbox[2]), max(b[3], sub.bbox[3])
        master.objects += sub.objects
        master.max_z = max(master.max_z, sub.max_z)
        top = max(top, sub.max_z)
        master.head, master.retracted, master.z = sub.head, sub.retracted, sub.z
    master.retract()
    master.p(f"G1 Z{f(min(268.0, top + LIFT))} F1200")
    return master
