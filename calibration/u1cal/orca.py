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
    bed = int(fil["bed_temp"])
    for key in ("textured_plate_temp", "textured_plate_temp_initial_layer", "hot_plate_temp",
                "hot_plate_temp_initial_layer", "cool_plate_temp", "cool_plate_temp_initial_layer",
                "eng_plate_temp", "eng_plate_temp_initial_layer"):
        if key in f:
            f[key] = one(bed)
    return f


def _presets(workdir, slot_fils, extra_process=None):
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
        json.dump(_filament_preset(fil), open(fp, "w", encoding="utf-8"), indent=1)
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
            start, tool = objects[key]
            t = start - math.floor(z / 10.001) * TOWER_STEP
            if last.get(key) != t:
                out.append(f"M104 S{t} T{tool} ; temperature tower block {t}C")
                last[key] = t
                steps[key].append(t)
    return "\n".join(out), steps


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
            objects[name] = (temps[0], tw["head"] - 1)
            max_z = max(max_z, len(temps) * BLOCK)
            notes.append(f"Head {tw['head']}, {tw['fil']['name']}: blocks embossed {temps[0]} (bottom) to {temps[-1]} (top), "
                         f"{TOWER_STEP}C apart.")
        extra = {"print_sequence": "by object"} if len(towers) > 1 else {}
        placed = all(tw.get("center") for tw in towers)
        text = _slice(work, _presets(work, slots, extra), stls, ids, arrange=not placed)
        missing = [n for n in objects if f"NAME={n}.stl" not in text]
        if missing:
            raise OrcaError("Snapmaker Orca left " + ", ".join(missing) + " off the plate (its clearance rules); "
                            "the file wasn't saved.")
        text, steps = _add_temperature_steps(text, objects)
        for name, (start, _) in objects.items():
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
