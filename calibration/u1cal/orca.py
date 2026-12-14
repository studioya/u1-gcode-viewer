"""Trusted calibration prints, sliced by the installed Snapmaker Orca.

The temperature tower is OrcaSlicer's own model (resources/calib/temperature_tower), the one its
Calibration > Temperature menu uses. This module does what that menu does, from the command line:

1. Flatten the U1 system profiles (machine, process, and one filament per head) into complete presets,
   apply each filament's own values and colour, and fix two quirks that stop the command line.
2. Trim the tower to the chosen range and cap the cuts. Its blocks are 10mm tall with the temperature
   embossed: the bottom block reads 350 and each block up is 5C cooler.
3. Slice with Orca's Calibration settings (0.2mm layers, 5mm outer brim, no scarf seams).
4. Add the temperature steps the way Orca's GCode.cpp does for Calib_Temp_Tower:
   temperature = start - floor(print_z / 10.001) * 5, as M104 to the printing head, without waiting.

Several towers on one plate print object by object (Orca's own by-object mode, arrangement, and clearance
checks), each with its own head and range.
"""
import json
import math
import os
import re
import shutil
import struct
import subprocess
import tempfile
import uuid

ORCA_DIR = os.environ.get("U1CAL_ORCA") or r"C:\Program Files\Snapmaker_Orca"
EXE = os.path.join(ORCA_DIR, "snapmaker-orca.exe")
PROFILES = os.path.join(ORCA_DIR, "resources", "profiles")
TOWER = os.path.join(ORCA_DIR, "resources", "calib", "temperature_tower", "temperature_tower.stl")

MACHINE = "Snapmaker U1 (0.4 nozzle)"
PROCESS = "0.20mm Standard @Snapmaker U1 (0.4 nozzle)"
FILAMENT_BASE = {"PLA": "Generic PLA", "PETG": "Generic PETG", "ABS": "Generic ABS", "ASA": "Generic ASA @U1 0.4 nozzle"}

TOWER_TOP_LABEL = 350   # the bottom block of Orca's model is embossed 350
TOWER_STEP = 5
BLOCK = 10.0
TOWER_MIN_LABEL = 170   # its top block


class OrcaError(ValueError):
    pass


def available():
    return os.path.isfile(EXE) and os.path.isfile(TOWER)


# ---------------------------------------------------------------- profiles
_index_cache = {}


def _index(kind):
    if kind in _index_cache:
        return _index_cache[kind]
    out = {}
    for vendor in ("Snapmaker", "OrcaFilamentLibrary"):
        d = os.path.join(PROFILES, vendor, kind)
        for root, _, files in os.walk(d):
            for f in files:
                if f.endswith(".json"):
                    try:
                        j = json.load(open(os.path.join(root, f), encoding="utf-8-sig"))
                    except (OSError, ValueError):
                        continue
                    out.setdefault(j.get("name", f[:-5]), j)
    _index_cache[kind] = out
    return out


def _flatten(kind, name):
    idx = _index(kind)
    chain, cur = [], name
    while cur:
        if cur not in idx:
            raise OrcaError(f"Snapmaker Orca has no {kind} profile called {cur}.")
        chain.append(idx[cur])
        cur = idx[cur].get("inherits")
    merged = {}
    for j in reversed(chain):
        merged.update(j)
    # A preset the command line accepts: complete settings, named after its own system parent, so the
    # compatibility check (which compares system names) passes.
    merged.update(inherits=name, name="u1cal " + kind, **{"from": "User"})
    merged["is_custom_defined"] = "0"
    return merged


def _filament_preset(fil):
    """The U1 base profile for this filament's material, with the suite's values for it."""
    base = FILAMENT_BASE.get(fil["material"].upper())
    if not base:
        raise OrcaError(f"There's no U1 base profile for {fil['material']}.")
    f = _flatten("filament", base)
    one = lambda v: [str(v)]
    f["filament_settings_id"] = [fil["name"]]
    f["name"] = fil["name"]
    f["filament_colour"] = [fil.get("colour", "#888888")]
    f["nozzle_temperature"] = one(int(fil["nozzle_temp"]))
    f["nozzle_temperature_initial_layer"] = one(int(fil["first_layer_temp"]))
    f["filament_flow_ratio"] = one(fil["flow_ratio"])
    f["filament_max_volumetric_speed"] = one(fil["max_volumetric"])
    f["filament_retraction_length"] = one(fil["retraction_length"])
    # Print with the calibrated pressure advance instead of the U1's own measurement (which OrcaPrint takes out).
    f["enable_pressure_advance"] = one(1)
    f["pressure_advance"] = one(fil["pressure_advance"])
    bed = int(fil["bed_temp"])
    for key in ("textured_plate_temp", "textured_plate_temp_initial_layer", "hot_plate_temp",
                "hot_plate_temp_initial_layer", "cool_plate_temp", "cool_plate_temp_initial_layer",
                "eng_plate_temp", "eng_plate_temp_initial_layer"):
        if key in f:
            f[key] = one(bed)
    return f


def _presets(workdir, slot_fils, extra_process=None, extra_filament=None):
    """Write machine, process and four filament presets; return the command-line arguments for them."""
    m = _flatten("machine", MACHINE)
    p = _flatten("process", PROCESS)
    # Quirks of the installed profiles: this key crashes the command line, and the machine carries its
    # base profile's id, which the compatibility check reads.
    p.pop("wipe_tower_filament", None)
    m["printer_settings_id"] = m["name"]
    p["print_settings_id"] = p["name"]
    m["resonance_avoidance"] = "0"
    # What Orca's Calibration > Temperature sets (Plater::calib_temp)
    # The U1 ships with a textured PEI plate; without this the command line picks the cool plate (PLA bed at 35C).
    p["curr_bed_type"] = "Textured PEI Plate"
    m["curr_bed_type"] = "Textured PEI Plate"
    p.update({"layer_height": "0.2", "initial_layer_print_height": "0.2", "brim_type": "outer_only",
              "brim_width": "5", "brim_object_gap": "0", "alternate_extra_wall": "0", "seam_slope_type": "none",
              "overhang_reverse": "0", "precise_z_height": "0", "enable_wrapping_detection": "0"})
    p.update(extra_process or {})
    paths = {}
    for name, obj in (("machine", m), ("process", p)):
        paths[name] = os.path.join(workdir, name + ".json")
        json.dump(obj, open(paths[name], "w", encoding="utf-8"), indent=1)
    fpaths = []
    for i, fil in enumerate(slot_fils):
        fp = os.path.join(workdir, f"filament{i + 1}.json")
        json.dump(dict(_filament_preset(fil), **(extra_filament or {})), open(fp, "w", encoding="utf-8"), indent=1)
        fpaths.append(fp)
    return ["--load-settings", f"{paths['machine']};{paths['process']}", "--load-filaments", ";".join(fpaths)]


# ---------------------------------------------------------------- mesh cutting
def _read_stl(path):
    data = open(path, "rb").read()
    n = struct.unpack("<I", data[80:84])[0]
    out = []
    for i in range(n):
        v = struct.unpack("<12f", data[84 + i * 50: 84 + i * 50 + 48])
        out.append((v[3:6], v[6:9], v[9:12]))
    return out


def _write_stl(path, tris):
    with open(path, "wb") as fh:
        fh.write(b"u1cal".ljust(80, b" "))
        fh.write(struct.pack("<I", len(tris)))
        for a, b, c in tris:
            u = [b[i] - a[i] for i in range(3)]
            w = [c[i] - a[i] for i in range(3)]
            nrm = [u[1] * w[2] - u[2] * w[1], u[2] * w[0] - u[0] * w[2], u[0] * w[1] - u[1] * w[0]]
            ln = math.sqrt(sum(x * x for x in nrm)) or 1.0
            fh.write(struct.pack("<12fH", *[x / ln for x in nrm], *a, *b, *c, 0))


def _lerp(p, q, z):
    t = (z - p[2]) / (q[2] - p[2])
    return (p[0] + t * (q[0] - p[0]), p[1] + t * (q[1] - p[1]), z)


def _clip(tris, z, keep_above):
    out, segs = [], []
    side = (lambda p: p[2] >= z) if keep_above else (lambda p: p[2] <= z)
    for tri in tris:
        ins = [side(p) for p in tri]
        k = sum(ins)
        if k == 3:
            out.append(tri)
        elif k:
            for r in range(3):
                t, s = tri[r:] + tri[:r], ins[r:] + ins[:r]
                if (k == 1 and s[0]) or (k == 2 and not s[0]):
                    break
            a, b, c = t
            pab, pac = _lerp(a, b, z), _lerp(a, c, z)
            if k == 1:
                out.append((a, pab, pac))
                segs.append((pab, pac))
            else:
                out.append((pab, b, c))
                out.append((pab, c, pac))
                segs.append((pac, pab))
    return out, segs


def _loops(segs, tol=1e-4):
    key = lambda p: (round(p[0] / tol), round(p[1] / tol))
    nxt = {}
    for a, b in segs:
        if key(a) != key(b):
            nxt.setdefault(key(a), []).append((a, b))
    used, result = set(), []
    for a, b in segs:
        if (key(a), key(b)) in used or key(a) == key(b):
            continue
        loop, cur = [a], (a, b)
        while True:
            used.add((key(cur[0]), key(cur[1])))
            loop.append(cur[1])
            cands = [s for s in nxt.get(key(cur[1]), []) if (key(s[0]), key(s[1])) not in used]
            if not cands:
                break
            cur = cands[0]
            if key(cur[1]) == key(loop[0]):
                used.add((key(cur[0]), key(cur[1])))
                break
        if len(loop) >= 3:
            result.append(loop)
    return result


def _ear_clip(poly):
    pts = list(poly)
    if sum(pts[i][0] * pts[(i + 1) % len(pts)][1] - pts[(i + 1) % len(pts)][0] * pts[i][1] for i in range(len(pts))) < 0:
        pts.reverse()

    def inside(p, a, b, c):
        s = lambda p1, p2, p3: (p1[0] - p3[0]) * (p2[1] - p3[1]) - (p2[0] - p3[0]) * (p1[1] - p3[1])
        d1, d2, d3 = s(p, a, b), s(p, b, c), s(p, c, a)
        return not ((d1 < 0 or d2 < 0 or d3 < 0) and (d1 > 0 or d2 > 0 or d3 > 0))

    tris, guard = [], 0
    while len(pts) > 3 and guard < 100000:
        guard += 1
        for i in range(len(pts)):
            a, b, c = pts[i - 1], pts[i], pts[(i + 1) % len(pts)]
            if (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0]) <= 1e-12:
                continue
            if any(inside(p, a, b, c) for p in pts if p not in (a, b, c)):
                continue
            tris.append((a, b, c))
            del pts[i]
            break
        else:
            break
    if len(pts) == 3:
        tris.append(tuple(pts))
    return tris


def _cap(segs, z, up):
    out = []
    for lp in _loops(segs):
        poly = [(p[0], p[1]) for p in (lp[:-1] if lp[0] == lp[-1] else lp)]
        for a, b, c in _ear_clip(poly):
            t = ((a[0], a[1], z), (b[0], b[1], z), (c[0], c[1], z))
            out.append(t if up else (t[0], t[2], t[1]))
    return out


def tower_blocks(start, end):
    """The labelled blocks for a range, hottest first: start and end are rounded onto Orca's 5C labels."""
    hi = max(start, end)
    lo = min(start, end)
    hi = int(round(hi / TOWER_STEP) * TOWER_STEP)
    lo = int(round(lo / TOWER_STEP) * TOWER_STEP)
    if lo < TOWER_MIN_LABEL or hi > TOWER_TOP_LABEL:
        raise OrcaError(f"Orca's tower is labelled {TOWER_MIN_LABEL}–{TOWER_TOP_LABEL}°C; pick a range inside it.")
    if hi == lo:
        raise OrcaError("The tower needs at least two temperatures.")
    return list(range(hi, lo - 1, -TOWER_STEP))


def tower_footprint(start, end):
    """The trimmed tower's footprint around its centre, brim included: (dx0, dy0, dx1, dy1), and its height."""
    temps = tower_blocks(start, end)
    w, d, brim = 44.49, 10.0, 5.0
    return (-w / 2 - brim, -d / 2 - brim, w / 2 + brim, d / 2 + brim), len(temps) * BLOCK


def cut_tower(start, end, out_path, center=None):
    """Orca's tower trimmed to the blocks from start (bottom) to end (top), caps added, and moved so its
    footprint is centred on `center` (x, y) when given."""
    temps = tower_blocks(start, end)
    z_lo = (TOWER_TOP_LABEL - temps[0]) / TOWER_STEP * BLOCK
    z_hi = (TOWER_TOP_LABEL - temps[-1]) / TOWER_STEP * BLOCK + BLOCK
    tris = _read_stl(TOWER)
    capped = []
    if z_lo > 0:
        tris, segs = _clip(tris, z_lo + 0.001, keep_above=True)
        capped += _cap(segs, z_lo + 0.001, up=False)
    tris, segs = _clip(tris, z_hi - 0.001, keep_above=False)
    capped += _cap(segs, z_hi - 0.001, up=True)
    tris = tris + capped
    if center:
        xs = [p[0] for t in tris for p in t]; ys = [p[1] for t in tris for p in t]
        dx, dy = center[0] - (min(xs) + max(xs)) / 2, center[1] - (min(ys) + max(ys)) / 2
        tris = [tuple((p[0] + dx, p[1] + dy, p[2]) for p in t) for t in tris]
    _write_stl(out_path, tris)
    return temps


# ---------------------------------------------------------------- slicing
def _slice(workdir, preset_args, stls, filament_ids, arrange=True):
    out = os.path.join(workdir, "out")
    os.makedirs(out, exist_ok=True)
    args = [EXE, "--slice", "0", *preset_args, "--load-filament-ids", ",".join(str(i) for i in filament_ids),
            "--arrange", "1" if arrange else "0", "--outputdir", out, "--debug", "2", *stls]
    try:
        r = subprocess.run(args, capture_output=True, text=True, errors="replace", timeout=900,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except subprocess.TimeoutExpired:
        raise OrcaError("Snapmaker Orca took more than 15 minutes to slice.")
    gfile = os.path.join(out, "plate_1.gcode")
    if r.returncode != 0 or not os.path.isfile(gfile):
        msgs = re.findall(r"\[error\]\s+(.*)", r.stdout) or [r.stdout.strip().splitlines()[-1] if r.stdout.strip() else ""]
        raise OrcaError("Snapmaker Orca couldn't slice it: " + "; ".join(m.strip() for m in msgs[-3:] if m.strip())
                        + f" (exit {r.returncode})")
    return open(gfile, encoding="utf-8", errors="replace").read()


def _add_temperature_steps(text, objects):
    """objects: {stl base name: (start temperature, tool index)}. Insert each object's block temperature
    when it starts a layer in a new block (Orca's formula), aimed at its own head."""
    lines = text.split("\n")
    out, z, last = [], 0.0, {}
    steps = {k: [] for k in objects}
    for ln in lines:
        out.append(ln)
        if ln.startswith(";Z:"):
            try:
                z = float(ln[3:])
            except ValueError:
                pass
        elif ln.startswith("EXCLUDE_OBJECT_START NAME="):
            name = ln.split("=", 1)[1]
            key = next((k for k in objects if name.startswith(k)), None)
            if key is None:
                continue
            start, tool = objects[key][:2]
            t = start - math.floor(z / 10.001) * TOWER_STEP
            if last.get(key) != t:
                out.append(f"M104 S{t} T{tool} ; temperature tower block {t}C")
                last[key] = t
                steps[key].append(t)
    return "\n".join(out), steps


def _hull(pts):
    pts = sorted(set(pts))
    if len(pts) < 3:
        return pts
    cross = lambda o, a, b: (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])
    lo, hi = [], []
    for p in pts:
        while len(lo) >= 2 and cross(lo[-2], lo[-1], p) <= 0:
            lo.pop()
        lo.append(p)
    for p in reversed(pts):
        while len(hi) >= 2 and cross(hi[-2], hi[-1], p) <= 0:
            hi.pop()
        hi.append(p)
    return lo[:-1] + hi[:-1]  # counter-clockwise


def _offset_loop(hull, d, arc_step=math.radians(20)):
    """The convex outline grown by d: each edge pushed out, corners rounded."""
    n, out = len(hull), []
    for i in range(n):
        p, a, b = hull[i], hull[i - 1], hull[(i + 1) % n]
        n1 = math.atan2(-(p[0] - a[0]), p[1] - a[1])   # outward normal of the edge a->p (CCW polygon)
        n2 = math.atan2(-(b[0] - p[0]), b[1] - p[1])   # outward normal of the edge p->b
        if n2 < n1:
            n2 += 2 * math.pi
        steps = max(1, int((n2 - n1) / arc_step))
        for k in range(steps + 1):
            ang = n1 + (n2 - n1) * k / steps
            out.append((p[0] + d * math.cos(ang), p[1] + d * math.sin(ang)))
    return out


def _add_brims(text, objects, width=0.5, layer=0.2, brim=5.0):
    """Orca prints every object's brim at the start of a by-object plate, with the first head. Instead, print
    each tower's own 5mm brim with its own head as that tower starts: loops around its first-layer outline,
    inside the tower's object block (so cancelling a tower cancels its brim too)."""
    lines = text.split("\n")
    out, i = [], 0
    area = (width - layer) * layer + math.pi * (layer / 2) ** 2   # Orca's extrusion cross-section
    e_per_mm = {k: area / (math.pi * 0.875 ** 2) * v[2] for k, v in objects.items()}
    done = set()
    while i < len(lines):
        ln = lines[i]
        out.append(ln)
        if ln.startswith("EXCLUDE_OBJECT_START NAME="):
            name = ln.split("=", 1)[1]
            key = next((k for k in objects if name.startswith(k)), None)
            if key and key not in done:
                done.add(key)
                # the object's first layer: its outer-wall points, up to the end of its block
                pts, j, kind = [], i + 1, None
                start_xy, unretract_at = None, None
                while j < len(lines) and not lines[j].startswith("EXCLUDE_OBJECT_END"):
                    l2 = lines[j]
                    if l2.startswith(";TYPE:"):
                        kind = l2[6:]
                    m = re.match(r"G1 X([-\d.]+) Y([-\d.]+)(.*)", l2)
                    if m:
                        if start_xy is None:
                            start_xy = (float(m.group(1)), float(m.group(2)))
                        if kind == "Outer wall" and " E" in m.group(3):
                            pts.append((float(m.group(1)), float(m.group(2))))
                    if unretract_at is None and re.match(r"G1 E[\d.]+ F", l2):
                        unretract_at = j
                    j += 1
                hull = _hull(pts)
                if len(hull) >= 3 and unretract_at is not None and start_xy:
                    loops = [_offset_loop(hull, width * (k + 1)) for k in range(int(round(brim / width)))]
                    g = [";TYPE:Brim", f";WIDTH:{width}"]
                    for lp in loops:
                        g.append(f"G1 X{lp[0][0]:.3f} Y{lp[0][1]:.3f} F6000")
                        for a, b in zip(lp, lp[1:] + lp[:1]):
                            seg = math.hypot(b[0] - a[0], b[1] - a[1])
                            g.append(f"G1 X{b[0]:.3f} Y{b[1]:.3f} E{seg * e_per_mm[key]:.5f} F3000")
                    g += ["G1 E-.8 F1800", f"G1 X{start_xy[0]:.3f} Y{start_xy[1]:.3f} F30000", "G1 E.8 F1800",
                          f";TYPE:Outer wall"]
                    # copy through to Orca's un-retract, then the brim, then the rest
                    out += lines[i + 1: unretract_at + 1]
                    out += [f"; brim for {key}, printed by its own head"] + g
                    i = unretract_at + 1
                    continue
        i += 1
    return "\n".join(out), done


def _with_notes(text, job, notes):
    head = [f"; job: {job}"] + [f"; note: {n}" for n in notes]
    marker = "; HEADER_BLOCK_END"
    i = text.find(marker)
    if i < 0:
        return "\n".join(head) + "\n" + text
    j = text.find("\n", i) + 1
    return text[:j] + "\n".join(head) + "\n" + text[j:]


class OrcaPrint:
    """A sliced print, shaped like gcode.Gcode where the suite reads it."""

    def __init__(self, text, notes, heads, bbox, max_z):
        # The U1's own pressure advance measurement would replace the calibrated value the filament preset sets.
        text = re.sub(r"^SM_PRINT_FLOW_CALIBRATE\b[^\n]*\n", "", text, flags=re.M)
        self._text, self.notes = text, notes
        self.layers = len(re.findall(r"^;LAYER_CHANGE", text, re.M))
        self.swaps = len(re.findall(r"^; Change Tool", text, re.M))
        self.bbox, self.max_z = bbox, max_z
        self.heads = heads
        self.engine = "orca"

    def label(self, name):
        pass  # Orca labels its objects itself

    def text(self):
        return self._text


def _bbox(text):
    m = re.search(r"EXCLUDE_OBJECT_DEFINE .*POLYGON=\[(.*)\]", text)
    if not m:
        return [0, 0, 0, 0]
    pts = [tuple(map(float, p.split(","))) for p in re.findall(r"\[([-\d.]+,[-\d.]+)\]", m.group(0))]
    return [min(p[0] for p in pts), min(p[1] for p in pts), max(p[0] for p in pts), max(p[1] for p in pts)]


def temperature_towers(towers, slot_fils, job):
    """towers: [{"head": 1-4, "start": C, "end": C, "fil": effective filament}], printed object by object
    when there are several. slot_fils: effective filament per head 1-4 (None for unused heads)."""
    if not available():
        raise OrcaError(f"Snapmaker Orca wasn't found at {ORCA_DIR}. Install it, or set U1CAL_ORCA to its folder.")
    work = tempfile.mkdtemp(prefix="u1cal_orca_")
    try:
        filler = next(f for f in slot_fils if f)
        slots = []
        for h in range(4):
            f = slot_fils[h] or filler
            # the head's preheat and swap temperature is its tower's start
            t = next((tw for tw in towers if tw["head"] == h + 1), None)
            if t:
                f = dict(f, nozzle_temp=tower_blocks(t["start"], t["end"])[0],
                         first_layer_temp=tower_blocks(t["start"], t["end"])[0])
            slots.append(f)
        stls, ids, objects, notes, max_z = [], [], {}, [], 0.0
        for k, tw in enumerate(towers):
            name = f"tower{k + 1}_h{tw['head']}"
            path = os.path.join(work, name + ".stl")
            temps = cut_tower(tw["start"], tw["end"], path, tw.get("center"))
            stls.append(path)
            ids.append(tw["head"])
            objects[name] = (temps[0], tw["head"] - 1, float(tw["fil"]["flow_ratio"]))
            max_z = max(max_z, len(temps) * BLOCK)
            notes.append(f"Head {tw['head']}, {tw['fil']['name']}: blocks embossed {temps[0]} (bottom) to {temps[-1]} (top), "
                         f"{TOWER_STEP}C apart.")
        # On a plate Orca would print every brim first with head 1; each tower gets its own brim below instead.
        extra = {"print_sequence": "by object", "brim_type": "no_brim"} if len(towers) > 1 else {}
        placed = all(tw.get("center") for tw in towers)
        text = _slice(work, _presets(work, slots, extra), stls, ids, arrange=not placed)
        missing = [n for n in objects if f"NAME={n}.stl" not in text]
        if missing:
            raise OrcaError("Snapmaker Orca left " + ", ".join(missing) + " off the plate (its clearance rules); "
                            "the file wasn't saved.")
        text, steps = _add_temperature_steps(text, objects)
        if len(towers) > 1:
            text, brimmed = _add_brims(text, objects)
            if set(brimmed) != set(objects):
                raise OrcaError("Couldn't add a brim to " + ", ".join(sorted(set(objects) - set(brimmed)))
                                + "; the file wasn't saved.")
        for name, (start, *_rest) in objects.items():
            if len(steps[name]) < 2:
                raise OrcaError(f"The temperature steps didn't land in {name}; the file wasn't saved.")
        notes += ["OrcaSlicer's own temperature tower, sliced by Snapmaker Orca with its Calibration settings.",
                  "Pick the hottest block that still looks clean (overhangs, bridges, strings), then snap blocks "
                  "with pliers: the one that resists most has the best layer bonding."]
        if len(towers) > 1:
            notes.append("Printed object by object: each tower is finished before the next starts.")
        text = _with_notes(text, job, notes)
        heads = {tw["head"]: tw["fil"] for tw in towers}
        return OrcaPrint(text, notes, heads, _bbox(text), max_z)
    finally:
        shutil.rmtree(work, ignore_errors=True)


# ---------------------------------------------------------------- max volumetric flow
# Orca's Calibration > Max flowrate (Plater::calib_max_vol_speed), from the command line. Its model,
# resources/calib/volumetric_speed/SpeedTestStructure.step, is a STEP file the command line can't read, so
# the comb is rebuilt here from that file's own outline: three 20mm fingers 20mm apart, joined by a spine,
# with 10mm round ends and 20mm round corners; 180x100mm, straight walls. Nothing else on it changes the print
# (the ticks every 2mm are face splits, not geometry).
MVS_LINE = 0.4 * 1.75    # Orca: line width = nozzle x 1.75
MVS_LAYER = 0.4 * 0.8    # layer height = nozzle x 0.8
MVS_BRIM = 8.0    # Orca uses 5; see max_flow
# (centre, radius, from angle, to angle, +1 convex / -1 concave), counter-clockwise; straight walls join them
COMB_ARCS = [((190, 70), 10, -90, 90, 1), ((50, 90), 10, -90, -270, -1), ((190, 110), 10, -90, 90, 1),
             ((50, 130), 10, -90, -270, -1), ((190, 150), 10, -90, 90, 1), ((40, 140), 20, 90, 180, 1),
             ((40, 80), 20, 180, 270, 1)]
COMB_MID = (110.0, 110.0)
COMB_SIZE = (180.0, 100.0)


def comb_outline(d=0.0, center=(0.0, 0.0), step_deg=5):
    """The comb's outline grown by d (mm), counter-clockwise, centred on `center`."""
    pts = []
    for (cx, cy), r, a0, a1, sense in COMB_ARCS:
        rr = r + d * sense
        n = max(2, int(abs(a1 - a0) / step_deg))
        for k in range(n + 1):
            a = math.radians(a0 + (a1 - a0) * k / n)
            pts.append((cx - COMB_MID[0] + center[0] + rr * math.cos(a), cy - COMB_MID[1] + center[1] + rr * math.sin(a)))
    return pts


def mvs_height(start, end, step):
    """How tall Orca cuts the model: (end - start + 1) / step mm, where step is mm³/s per mm of height."""
    return (end - start + 1) / step


def mvs_footprint(start, end, step):
    w, d = COMB_SIZE
    return (-w / 2 - MVS_BRIM, -d / 2 - MVS_BRIM, w / 2 + MVS_BRIM, d / 2 + MVS_BRIM), mvs_height(start, end, step)


def mvs_mm3_per_mm(flow_ratio):
    """Orca's Flow(width, height).mm3_per_mm() for the test's lines, times the filament's flow ratio."""
    w, h = MVS_LINE, MVS_LAYER
    return ((w - h) * h + math.pi * (h / 2) ** 2) * flow_ratio


def write_comb(out_path, height, center=(0.0, 0.0)):
    poly = comb_outline(0.0, center)
    tris = []
    n = len(poly)
    for i in range(n):
        a, b = poly[i], poly[(i + 1) % n]
        a0, b0, a1, b1 = (a[0], a[1], 0.0), (b[0], b[1], 0.0), (a[0], a[1], height), (b[0], b[1], height)
        tris += [(a0, b0, b1), (a0, b1, a1)]
    for a, b, c in _ear_clip(poly):
        tris.append(((a[0], a[1], height), (b[0], b[1], height), (c[0], c[1], height)))
        tris.append(((a[0], a[1], 0.0), (c[0], c[1], 0.0), (b[0], b[1], 0.0)))
    _write_stl(out_path, tris)


def _set_flow_speeds(text, objects, first_layer):
    """objects: {stl base name: (start, step, mm³ per mm)}. Orca's GCode.cpp for Calib_Vol_speed_Tower sets the
    outer-wall speed on every layer to round((start + print_z * step) / mm³ per mm) mm/s; the first layer keeps
    its own slow speed. Here every extruding move of the object's later layers gets that speed."""
    out, z, cur = [], 0.0, None
    steps = {k: [] for k in objects}
    move = re.compile(r"^G1 (?=[^;]*[XY])(?=[^;]*E\.?\d)([^;]*?)(?: F[\d.]+)?(\s*;.*)?$")
    for ln in text.split("\n"):
        if ln.startswith(";Z:"):
            try:
                z = float(ln[3:])
            except ValueError:
                pass
        elif ln.startswith("EXCLUDE_OBJECT_START NAME="):
            name = ln.split("=", 1)[1]
            cur = next((k for k in objects if name.startswith(k)), None)
        elif ln.startswith("EXCLUDE_OBJECT_END"):
            cur = None
        elif cur and z > first_layer + 1e-6:
            m = move.match(ln)
            if m and " E-" not in ln:
                start, step, mm3 = objects[cur]
                speed = round((start + z * step) / mm3)
                ln = f"G1 {m.group(1).strip()} F{speed * 60}" + (m.group(2) or "")
                if not steps[cur] or steps[cur][-1][0] != z:
                    steps[cur].append((z, round(speed * mm3, 2)))
        out.append(ln)
    return "\n".join(out), steps


def _add_inner_brim(text, name, center, flow_ratio, brim=3.0, layer=0.2):
    """Orca only puts brims inside holes, and the comb has none. Print loops inside its outline just before the
    first layer's wall, each next to the last, starting beside the wall (so nothing needs a retraction)."""
    w = MVS_LINE
    gap = w - layer * (1 - math.pi / 4)  # Orca's spacing between lines of this width
    e_mm = ((w - layer) * layer + math.pi * (layer / 2) ** 2) * flow_ratio / (math.pi * 0.875 ** 2)
    lines = text.split("\n")
    i = next((k for k, ln in enumerate(lines) if ln.startswith(f"EXCLUDE_OBJECT_START NAME={name}")), None)
    if i is None:
        raise OrcaError("Couldn't find the comb's first layer; the file wasn't saved.")
    start, j = None, i
    while not lines[j].startswith(";TYPE:Outer wall"):
        m = re.match(r"G1 X([-\d.]+) Y([-\d.]+)", lines[j])
        if m:
            start = (float(m.group(1)), float(m.group(2)))
        j += 1
        if j >= len(lines) or lines[j].startswith("EXCLUDE_OBJECT_END"):
            raise OrcaError("Couldn't find the comb's first wall; the file wasn't saved.")
    if start is None:
        raise OrcaError("Couldn't find where the comb's first wall starts; the file wasn't saved.")
    # past Orca's un-retract, if it did one, to the first extruding move
    while not re.match(r"G1 X[-\d.]+ Y[-\d.]+ E", lines[j]):
        if re.match(r"G1 F", lines[j]):
            break
        j += 1
    g = ["; brim inside the comb", ";TYPE:Brim", f";WIDTH:{w:g}"]
    for k in range(1, int(brim / gap + 0.5) + 1):
        lp = comb_outline(-(w / 2 + k * gap), center)
        at = min(range(len(lp)), key=lambda q: math.hypot(lp[q][0] - start[0], lp[q][1] - start[1]))
        lp = lp[at:] + lp[:at]
        g.append(f"G1 X{lp[0][0]:.3f} Y{lp[0][1]:.3f} F6000")
        for a, b in zip(lp, lp[1:] + lp[:1]):
            g.append(f"G1 X{b[0]:.3f} Y{b[1]:.3f} E{math.hypot(b[0] - a[0], b[1] - a[1]) * e_mm:.5f} F1500")
    g += [f"G1 X{start[0]:.3f} Y{start[1]:.3f} F6000", ";TYPE:Outer wall", f";WIDTH:{w:g}"]
    return "\n".join(lines[:j] + g + lines[j:])


def max_flow(spec, slot_fils, job):
    """spec: {"head", "start", "end", "step", "fil", "center" (optional)}: one comb, one head."""
    if not available():
        raise OrcaError(f"Snapmaker Orca wasn't found at {ORCA_DIR}. Install it, or set U1CAL_ORCA to its folder.")
    work = tempfile.mkdtemp(prefix="u1cal_orca_")
    try:
        filler = next(f for f in slot_fils if f)
        slots = [slot_fils[h] or filler for h in range(4)]
        fil = spec["fil"]
        slots[spec["head"] - 1] = fil
        height = mvs_height(spec["start"], spec["end"], spec["step"])
        name = f"maxflow_h{spec['head']}"
        path = os.path.join(work, name + ".stl")
        center = spec.get("center") or (135.0, 135.0)
        write_comb(path, height, center)
        mm3 = mvs_mm3_per_mm(float(fil["flow_ratio"]))
        # What Plater::calib_max_vol_speed sets
        extra = {"wall_loops": "1", "alternate_extra_wall": "0", "top_shell_layers": "0", "bottom_shell_layers": "0",
                 "sparse_infill_density": "0%", "outer_wall_line_width": f"{MVS_LINE:g}",
                 "layer_height": f"{MVS_LAYER:g}", "brim_type": "outer_and_inner", "brim_width": f"{MVS_BRIM:g}",
                 "brim_object_gap": "0", "precise_z_height": "0", "spiral_mode": "1",
                 "spiral_starting_flow_ratio": "1", "max_volumetric_extrusion_rate_slope": "0",
                 "enable_wrapping_detection": "0"}
        # Where this leaves Orca's test, all below the wall: the first comb printed peeled off its brim at 5mm.
        # The profile's 0.15mm elephant-foot compensation left a 0.13mm gap between the brim and the wall's first
        # layer, which was only a 0.5mm line under the 0.7mm wall. So: no compensation, a first layer as wide as
        # the wall, laid slowly, a wider brim, and a 3mm brim inside the wall too. The side fan
        # (the usual advice for lifting on the U1) is off, and the bed is never below the U1 profile's.
        extra.update({"elefant_foot_compensation": "0", "initial_layer_line_width": f"{MVS_LINE:g}",
                      "initial_layer_speed": "25", "initial_layer_infill_speed": "50"})
        extra_fil = {"filament_max_volumetric_speed": ["200"], "slow_down_layer_time": ["0"],
                     "additional_cooling_fan_speed": ["0"]}
        base = _flatten("filament", FILAMENT_BASE[fil["material"].upper()])
        bed = int(float((base.get("textured_plate_temp") or [0])[0]))
        if bed > float(fil["bed_temp"]):
            slots = [dict(f, bed_temp=bed) for f in slots]
        text = _slice(work, _presets(work, slots, extra, extra_fil), [path], [spec["head"]], arrange=False)
        if f"NAME={name}.stl" not in text:
            raise OrcaError("Snapmaker Orca left the comb off the plate; the file wasn't saved.")
        first = float(re.search(r"^;Z:([\d.]+)", text, re.M).group(1))
        text, steps = _set_flow_speeds(text, {name: (spec["start"], spec["step"], mm3)}, first)
        if len(steps[name]) < 5:
            raise OrcaError("The flow steps didn't land in the comb; the file wasn't saved.")
        text = _add_inner_brim(text, name, center, float(fil["flow_ratio"]))
        lo, hi = steps[name][0][1], steps[name][-1][1]
        notes = [f"Head {spec['head']}, {fil['name']}: flow climbs from {lo:g} to {hi:g}mm³/s, {spec['step']:g}mm³/s "
                 f"for every 1mm of height ({height:g}mm tall), at {int(fil['nozzle_temp'])}C.",
                 "OrcaSlicer's own max flowrate test: its comb, printed as one 0.7mm wall in vase mode, 0.32mm layers. The base "
                 "is stronger than Orca's, so it stays on the plate: an 8mm brim outside and a 3mm one inside, both joined to the wall.",
                 f"Flow at a height h (mm) is {spec['start']:g} + h x {spec['step']:g} mm³/s. Find where the wall first "
                 "goes wrong (thin, gappy, matte or rough, or the extruder clicks), measure that height with calipers "
                 "from the plate, and pick the height just below it."]
        text = _with_notes(text, job, notes)
        return OrcaPrint(text, notes, {spec["head"]: fil}, _bbox(text), height)
    finally:
        shutil.rmtree(work, ignore_errors=True)
