"""What the GUI (through the launcher) and the command line both call. Every function takes and
returns plain JSON-able objects; errors raise ApiError with a message meant for a person.
"""
import os
import re
import uuid

from . import chamber, store
from .materials import COLOURS, MATERIALS, VALUE_LABELS, material
from .tests import BY_ID, FIRMWARE, TESTS, public

HOODS = ("open", "closed")
# Materials that can share a plate: the same bed temperature and chamber (ABS and ASA: 100°C, warm and closed).
PLATE_GROUPS = ({"PLA"}, {"PETG"}, {"ABS", "ASA"})


class ApiError(Exception):
    pass


def _test(tid):
    if tid not in BY_ID:
        raise ApiError(f"There's no test called {tid}.")
    return BY_ID[tid]


def _fil(fid):
    try:
        return store.filament(fid)
    except KeyError:
        raise ApiError(f"There's no filament called {fid}.")


def _num(v, what):
    try:
        return float(v)
    except (TypeError, ValueError):
        raise ApiError(f"{what} needs a number.")


def _ctx(t, fil, head):
    heads = store.heads()
    ctx = {"head": head, "mat": material(fil.get("material")) if fil else None}
    if fil:
        eff = store.effective(fil, head)
        ctx.update(fil=eff, known=store.known(fil), peers=store.peers(fil), bed=eff["bed_temp"], last=_last(t, fil))
    # every head's filament, for prints sliced by Snapmaker Orca (it wants a filament in each slot)
    ctx["slot_fils"] = [store.effective(store.filament(heads[str(h)]), h) if heads.get(str(h)) else None
                        for h in range(1, 5)]
    if t["scope"] == "printer":
        hf = {}
        for h, fid in heads.items():
            if fid:
                hf[int(h)] = store.effective(_fil(fid), int(h))
        ctx["heads_fil"] = hf
    return ctx


def _last(t, fil):
    """This filament's latest result for a test, with the params of the print it came from and whether the pick
    was the first or last value offered: {"params", "pick", "edge": "low"/"high"/None}, or None."""
    hist = store.history()
    res = next((e for e in reversed(hist) if e.get("kind") == "result" and e.get("test") == t["id"]
                and store.resolve(e.get("filament") or "") == fil["id"] and "pick" in (e.get("result") or {})), None)
    pe = res and next((e for e in hist if e.get("kind") == "print" and e["id"] == res["print_id"]), None)
    if not pe:
        return None
    pick, edge = res["result"]["pick"], None
    try:
        vals = [o["value"] for o in t["options"](pe.get("params") or {})] if "options" in t else []
        if len(vals) >= 3:
            edge = "low" if pick == min(vals) else "high" if pick == max(vals) else None
    except (ValueError, KeyError, TypeError):
        pass
    return {"params": pe.get("params") or {}, "pick": pick, "edge": edge}


def options(tid, params):
    t = _test(tid)
    return t["options"](params) if "options" in t else []


# ----- reading -----
def state():
    fils = store.filaments()
    hist = store.history()
    results = {e["print_id"]: e for e in hist if e.get("kind") == "result"}
    skipped = {e["print_id"] for e in hist if e.get("kind") == "skip"}
    logged, live = _chamber_logs(hist), chamber.current()
    prints = []
    for e in hist:
        if e.get("kind") != "print":
            continue
        e = dict(e)
        if e.get("filament"):
            e["filament"] = store.resolve(e["filament"])  # history keeps the id it had; follow renames
        e["result"] = results.get(e["id"])
        e["skipped"] = e["id"] in skipped
        e["chamber"] = logged.get(e["id"])
        if live and e["id"] in live["print_ids"]:
            e["chamber"] = dict(live, live=True)
        e["options"] = options(e["test"], e["params"])
        prints.append(e)
    # last result per filament and test, for the sequence view
    last = {}
    for e in prints:
        if e["result"]:
            last[(e.get("filament") or "printer", e["test"])] = {"date": e["result"]["date"], "print_id": e["id"],
                                                                 "applied": e["result"].get("applied", {}),
                                                                 "hood": e["result"].get("hood")}
    out_fils = {}
    for fid, fl in fils.items():
        fl = dict(fl)
        fl["effective"] = store.effective(fl)
        fl["done"] = {tid: last.get((fid, tid)) for tid in BY_ID}
        out_fils[fid] = fl
    return {
        "materials": {k: {kk: vv for kk, vv in v.items() if kk != "ranges"} for k, v in MATERIALS.items()},
        "value_labels": VALUE_LABELS,
        "colours": COLOURS,
        "tests": [public(t) for t in TESTS],
        "firmware": FIRMWARE,
        "filaments": out_fils,
        "heads": store.heads(),
        "printer": store.printer(),
        "printer_done": {tid: last.get(("printer", tid)) for tid, t in BY_ID.items() if t["scope"] == "printer"},
        "prints": list(reversed(prints)),
        "log": list(reversed([dict(e, filament=store.resolve(e["filament"])) if e.get("filament") else e
                              for e in hist if e.get("kind") in ("firmware", "edit")])),
        "jobs_dir": JOBS_DIR,
    }


def _chamber_logs(hist):
    """The chamber log of each print's latest run (a file can be printed more than once)."""
    return {i: {k: e.get(k) for k in ("before", "cold", "min", "avg", "max", "partial")}
            for e in hist if e.get("kind") == "chamber" for i in e["print_ids"]}


def suggest(tid, fid=None, head=None, follow_edge=True):
    t = _test(tid)
    fil = _fil(fid) if t["scope"] == "filament" else None
    head = int(head or (_head_of(fid) if fid else 1) or 1)
    ctx = _ctx(t, fil, head)
    params = t["suggest"](ctx.get("fil"), ctx)
    if fil and follow_edge and not t.get("passes"):  # the last result was at the edge: suggest the re-run it called for
        hist = store.history()
        last = next((e for e in reversed(hist) if e.get("kind") == "result" and e.get("test") == tid
                     and store.resolve(e.get("filament") or "") == fil["id"] and "pick" in (e.get("result") or {})), None)
        pe = last and next((e for e in hist if e.get("kind") == "print" and e["id"] == last["print_id"]), None)
        # only for a print of the current design (an old design's range doesn't carry over)
        same = pe and set(params) <= set(pe.get("params") or {})
        rr = same and rerun_for(pe, last["result"]["pick"])
        if rr:
            params = rr["params"]
    hood = (ctx["mat"] or material("PLA"))["hood"] if fil else (
        "closed" if any(f["chamber"] == "warm" for f in ctx.get("heads_fil", {}).values()) else "open")
    return {"params": params, "options": options(tid, params) if params else [], "hood": hood}


def _head_of(fid):
    for h, f in store.heads().items():
        if f == fid:
            return int(h)
    return None


# ----- writing -----
JOBS_DIR = None  # set by the launcher or the CLI: where G-code files go


def set_jobs_dir(path):
    global JOBS_DIR
    JOBS_DIR = path


def _build(tid, fid=None, head=None, params=None, center=None, draw=True):
    """Check a request and draw its G-code. Returns (test, filament, head, params, ctx, gcode).
    With draw=False only checks it (gcode is None)."""
    t = _test(tid)
    fil = _fil(fid) if t["scope"] == "filament" else None
    if fil and head is None:
        head = _head_of(fid)
        if head is None:
            raise ApiError(f"{fil['name']} isn't loaded in a head. Pick a head first.")
    head = int(head or 1)
    if not 1 <= head <= 4:
        raise ApiError("Heads are 1 to 4.")
    p = dict(suggest(tid, fid, head)["params"])
    for k, v in (params or {}).items():
        spec = next((s for s in t["params"] if s["key"] == k), None)
        if spec is None:
            continue
        if spec["type"] == "list":
            p[k] = [_num(x, spec["label"]) for x in (v if isinstance(v, list) else str(v).split(","))]
        else:
            p[k] = _num(v, spec["label"])
    for key in ("step", "band_height", "segment_height"):
        if key in p and p[key] <= 0:
            raise ApiError("Steps and heights must be more than 0.")
    if t.get("engine") == "orca":
        try:
            options(tid, p)  # the range must lie on the tower's embossed labels
        except ValueError as e:
            raise ApiError(str(e))
    if "start" in p and "step" in p and abs(p["end"] - p["start"]) / p["step"] > 40:
        raise ApiError("That's more than 40 steps. Narrow the range or take bigger steps.")
    ctx = _ctx(t, fil, head)
    if center:
        ctx["center"] = center
    if t["scope"] == "printer" and len(ctx["heads_fil"]) < 2:
        raise ApiError("Load filaments in at least two heads (head 1 and the heads to check) first.")
    if not draw:
        return t, fil, head, p, ctx, None
    try:
        g = t["gen"](p, ctx)
    except ValueError as e:  # e.g. Snapmaker Orca missing, or it refused to slice
        raise ApiError(str(e))
    return t, fil, head, p, ctx, g


def _write(base, text):
    if not JOBS_DIR:
        raise ApiError("No U1 jobs folder is set.")
    stamp = store.now().replace(":", "").replace("-", "")[:15]
    name = re.sub(r"[^A-Za-z0-9 _.()-]", "_", f"{base}_{stamp}.gcode")
    os.makedirs(JOBS_DIR, exist_ok=True)
    n = 2
    while os.path.exists(os.path.join(JOBS_DIR, name)):  # never overwrite a file
        name = re.sub(r"(_v\d+)?\.gcode$", f"_v{n}.gcode", name)
        n += 1
    with open(os.path.join(JOBS_DIR, name), "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)
    return name


USED_KEYS = ("nozzle_temp", "flow_ratio", "pressure_advance", "retraction_length", "fan", "max_volumetric")


def generate(tid, fid=None, head=None, params=None):
    t, fil, head, p, ctx, g = _build(tid, fid, head, params)
    g.label(f"{tid}_h{head}" if fil else tid)
    name = _write(f"cal_{tid}_{fil['id']}_h{head}" if fil else f"cal_{tid}", g.text())
    entry = store.append({"kind": "print", "test": tid, "filament": fil["id"] if fil else None, "head": head,
                          "params": p, "file": name, "notes": g.notes, "engine": t.get("engine", "u1cal"),
                          "values_used": {k: ctx["fil"][k] for k in USED_KEYS} if fil else None,
                          "layers": g.layers, "swaps": g.swaps})
    return {"entry": entry, "file": name, "options": options(tid, p)}


# ----- plates: up to four filament prints on one plate, printed one object after another -----
def _plate_items(jobs):
    if not jobs or len(jobs) > 4:
        raise ApiError("A plate holds 1 to 4 prints.")
    items, built = [], []
    for j in jobs:
        t = _test(j.get("test"))
        if t["scope"] != "filament":
            raise ApiError(f"{t['name']} prints with every head at once, so it can't share a plate.")
        if t.get("engine") == "orca":
            b = _build(j["test"], j.get("filament"), j.get("head"), j.get("params"), draw=False)
            rel, height = t["footprint"](b[3])
        else:
            b = _build(j["test"], j.get("filament"), j.get("head"), j.get("params"))
            g = b[5]
            cx, cy = b[4].get("center", (135.0, 150.0))
            rel, height = (g.bbox[0] - cx, g.bbox[1] - cy, g.bbox[2] - cx, g.bbox[3] - cy), g.max_z
        items.append({"rel": rel, "height": height, "name": f"{t['name']}, {b[1]['name']}, head {b[2]}"})
        built.append(b)
    engines = {b[0].get("engine", "u1cal") for b in built}
    if len(built) > 1 and any(b[0]["id"] == "max_flow" for b in built):
        raise ApiError("Max flow's comb is 180x100mm, so it takes a plate of its own.")
    if len(engines) > 1 or ("orca" in engines and len({b[0]["id"] for b in built}) > 1):
        raise ApiError("The Orca-sliced tests (temperature tower, max flow) share a plate only with more of the "
                       "same test for now.")
    mats = {b[1]["material"].upper() for b in built}
    if not any(mats <= g for g in PLATE_GROUPS):
        raise ApiError(", ".join(sorted(mats)) + " can't share a plate: they want different bed temperatures or "
                       "chambers. A plate holds one material, or ABS and ASA together.")
    beds = [b[4]["fil"]["bed_temp"] for b in built]
    if max(beds) - min(beds) > 10:
        raise ApiError("These filaments want different bed temperatures (" + ", ".join(f"{x:g}°C" for x in beds)
                       + "). Put one material on a plate.")
    on_head = {}
    for b in built:
        if on_head.setdefault(b[2], b[1]["id"]) != b[1]["id"]:
            raise ApiError(f"Head {b[2]} can't print two different filaments on one plate.")
    return items, built


def _to_load(built):
    heads = store.heads()
    return [f"Load {b[1]['name']} into head {b[2]} first." for b in built if heads.get(str(b[2])) != b[1]["id"]]


def plan_plate(jobs):
    from . import plate
    items, built = _plate_items(jobs)
    hc = (store.printer().get("values", {}).get("head_clearance") or {}).get("value")
    r = plate.plan(items, hc)
    r["objects"] = [{"name": it["name"], "height": round(it["height"], 1),
                     "size": [round(it["rel"][2] - it["rel"][0], 1), round(it["rel"][3] - it["rel"][1], 1)]}
                    for it in items]
    if r["ok"]:
        for i, c in enumerate(r["centers"]):
            r["objects"][i].update(center=[round(c[0], 1), round(c[1], 1)], where=plate.where(c),
                                   rect=[round(v, 1) for v in plate.rect_at(items[i], *c)],
                                   printed=r["order"].index(i) + 1)
    r["load"] = list(dict.fromkeys(_to_load(built)))
    r["rules"] = {"radius": plate.RADIUS, "rod_height": plate.ROD_HEIGHT, "rod_band": plate.ROD_BAND,
                  "area": plate.AREA, "head_clearance": hc}
    return r


def generate_plate(jobs):
    from . import plate
    r = plan_plate(jobs)
    if not r["ok"]:
        raise ApiError("These don't fit on one plate printed object by object. " + " ".join(r["reasons"]))
    if all(_test(j["test"]).get("engine") == "orca" for j in jobs):
        return _generate_orca_plate(jobs, r)
    built = []
    for k, i in enumerate(r["order"]):
        j = jobs[i]
        t, fil, head, p, ctx, g = _build(j["test"], j.get("filament"), j.get("head"), j.get("params"),
                                          center=tuple(r["centers"][i]))
        g.label(f"o{k + 1}_{t['id']}_h{head}")
        built.append((i, t, fil, head, p, ctx, g))
    heads_fil = {b[3]: b[6].heads[b[3]] for b in built}
    bed = max(b[5]["fil"]["bed_temp"] for b in built)
    chamber = "warm" if any(b[5]["fil"]["chamber"] == "warm" for b in built) else "cool"
    notes = [f"Object {k + 1}, {r['objects'][i]['where']}, head {head}: {t['name']}, {fil['name']}."
             for k, (i, t, fil, head, p, ctx, g) in enumerate(built)]
    notes.append("Printed object by object: each one is finished before the next starts.")
    notes += r["load"]
    mats = "-".join(sorted({b[2]["material"].lower() for b in built}))
    master = plate.compose(f"Calibration plate, {len(built)} prints, {mats.upper()}", [b[6] for b in built],
                           heads_fil, bed, chamber, notes)
    name = _write(f"cal_plate_{mats}", master.text())
    plate_id = store.now().replace(":", "").replace("-", "") + "-" + uuid.uuid4().hex[:4]  # unique even within a second
    out = []
    for k, (i, t, fil, head, p, ctx, g) in enumerate(built):
        out.append(store.append({
            "kind": "print", "test": t["id"], "filament": fil["id"], "head": head, "params": p, "file": name,
            "notes": [f"Object {k + 1} of {len(built)} on the plate, {r['objects'][i]['where']}."] + g.notes,
            "values_used": {kk: ctx["fil"][kk] for kk in USED_KEYS}, "layers": g.layers, "swaps": g.swaps,
            "plate": {"id": plate_id, "object": k + 1, "of": len(built), "where": r["objects"][i]["where"],
                      "center": r["centers"][i]}}))
    return {"file": name, "entries": out, "plan": r, "swaps": master.swaps, "layers": master.layers}


def _generate_orca_plate(jobs, r):
    """Several trusted temperature towers, placed by the planner and sliced by Snapmaker Orca object by object."""
    from . import orca
    if len(jobs) == 1 and jobs[0]["test"] != "temp_tower":  # e.g. one max-flow comb: the whole plate is that print
        j = jobs[0]
        res = generate(j["test"], j.get("filament"), j.get("head"), j.get("params"))
        e = res["entry"]
        return {"file": res["file"], "entries": [e], "plan": r, "swaps": e["swaps"], "layers": e["layers"]}
    built = []
    for i in r["order"]:
        j = jobs[i]
        built.append((i,) + _build(j["test"], j.get("filament"), j.get("head"), j.get("params"), draw=False)[:5])
    towers = [{"head": head, "start": p["start"], "end": p["end"], "fil": ctx["fil"], "center": tuple(r["centers"][i])}
              for i, t, fil, head, p, ctx in built]
    slots = list(built[0][5]["slot_fils"])
    for i, t, fil, head, p, ctx in built:
        slots[head - 1] = ctx["fil"]
    mats = "-".join(sorted({b[2]["material"].lower() for b in built}))
    try:
        g = orca.temperature_towers(towers, slots, f"Calibration plate, {len(built)} temperature towers, {mats.upper()}")
    except orca.OrcaError as e:
        raise ApiError(str(e))
    name = _write(f"cal_plate_{mats}", g.text())
    plate_id = store.now().replace(":", "").replace("-", "") + "-" + uuid.uuid4().hex[:4]
    out = []
    for k, (i, t, fil, head, p, ctx) in enumerate(built):
        out.append(store.append({
            "kind": "print", "test": t["id"], "filament": fil["id"], "head": head, "params": p, "file": name,
            "engine": "orca", "notes": [f"Object {k + 1} of {len(built)} on the plate, {r['objects'][i]['where']}."]
            + [n for n in g.notes if n.startswith(f"Head {head},")] + g.notes[len(built):],
            "values_used": {kk: ctx["fil"][kk] for kk in USED_KEYS}, "layers": g.layers, "swaps": g.swaps,
            "plate": {"id": plate_id, "object": k + 1, "of": len(built), "where": r["objects"][i]["where"],
                      "center": r["centers"][i]}}))
    return {"file": name, "entries": out, "plan": r, "swaps": g.swaps, "layers": g.layers}


# Hard limits a pick can sit on without the real value lying past it.
BOUNDS = {"temp_tower": (170, 350), "pressure_advance": (0, None), "retraction": (0, None), "flow": (0.5, 1.5),
          "max_flow": (1, None), "cooling": (0, 100)}


def streak(pe):
    """How many results in a row, up to this print's, were picked at the edge of their range on the same side."""
    hist = store.history()
    prints = {e["id"]: e for e in hist if e.get("kind") == "print"}
    res = [e for e in hist if e.get("kind") == "result" and e.get("test") == pe["test"]
           and store.resolve(e.get("filament") or "") == store.resolve(pe.get("filament") or "")
           and "pick" in (e.get("result") or {})]
    n, side = 0, None
    for e in reversed(res):
        pr = prints.get(e["print_id"])
        if not pr:
            break
        try:
            vals = [o["value"] for o in options(pr["test"], pr.get("params") or {})]
        except (ValueError, KeyError, TypeError):
            break
        pick = e["result"]["pick"]
        here = "low" if pick == min(vals) else "high" if pick == max(vals) else None
        if here is None or (side and here != side):
            break
        side, n = here, n + 1
    return n


def rerun_for(pe, pick):
    """If a pick is the first or last value a print offered, the best value may lie past the range. Returns the
    params of a re-run with the range moved so the pick sits in its middle, or None."""
    tid, p = pe["test"], pe.get("params") or {}
    try:
        vals = [o["value"] for o in options(tid, p)]
    except (ValueError, KeyError, TypeError):
        return None
    if len(vals) < 3 or pick not in (min(vals), max(vals)):
        return None
    lo_b, hi_b = BOUNDS.get(tid, (None, None))
    low = pick == min(vals)
    if (low and lo_b is not None and pick <= lo_b) or (not low and hi_b is not None and pick >= hi_b):
        return None  # it's on a hard limit: nothing lies past it
    side = "lowest" if low else "highest"
    try:
        base = dict(suggest(tid, pe.get("filament"), pe.get("head"), follow_edge=False)["params"])
    except ApiError:
        return None
    if _test(tid).get("passes"):  # the test plans its own passes from this result (it's recorded by now)
        return {"side": side, "params": base,
                "why": f"{pick:g} was the {side} value this print offered, so the best may lie past it. The next "
                       "print is a coarse pass with the range moved around it."}
    if tid == "cooling":
        span = max(vals) - min(vals)
        a, b = (max(0, pick - span), pick) if low else (pick, min(100, pick + span))
        n = len(vals)
        base["fans"] = sorted({int(round((a + (b - a) * i / (n - 1)) / 5) * 5) for i in range(n)})
    elif "start" in p and "end" in p:
        half = abs(p["end"] - p["start"]) / 2
        step = p.get("step") or base.get("step") or 1
        # Two edge picks in a row on the same side: the picks are walking, or the steps are too fine to read.
        # Widen the range and double the step, so the difference between neighbours is easy to see.
        if streak(pe) >= 2 and not _test(tid).get("passes"):
            half, step = half * 2, step * 2
        a, b = pick - half, pick + half
        if lo_b is not None:
            a, b = max(lo_b, a), max(lo_b, b)
        if hi_b is not None:
            a, b = min(hi_b, a), min(hi_b, b)
        snap = lambda v: round(round(v / step) * step, 4)
        if tid == "temp_tower":  # hottest at the bottom, in the tower's 5°C blocks
            a, b = int(round(b / 5) * 5), int(round(a / 5) * 5)
        else:
            a, b = snap(a), snap(b)
        base.update(start=a, end=b)
        if "step" in p:
            base["step"] = step
    else:
        return None
    return {"side": side, "params": base,
            "why": f"{pick:g} was the {side} value this print offered, so the best may lie past it. "
                   "Run it again with the range moved so it sits in the middle."}


def record(print_id, result, hood, notes="", apply=True):
    """Record what a calibration print showed. hood (open/closed) is required on every result."""
    if hood not in HOODS:
        raise ApiError("Say whether the hood was open or closed during the print.")
    hist = store.history()
    pe = next((e for e in hist if e.get("kind") == "print" and e["id"] == print_id), None)
    if pe is None:
        raise ApiError("That print isn't in the history.")
    t = _test(pe["test"])
    clean = {}
    for spec in t["result"]:
        v = (result or {}).get(spec["key"])
        if v in (None, ""):
            continue
        clean[spec["key"]] = _num(v, spec["label"])
    if not clean:
        raise ApiError("Enter at least one reading.")
    applied = {}
    if pe.get("filament"):
        pe = dict(pe, filament=store.resolve(pe["filament"]))  # it may have been renamed since
    if apply and pe.get("filament"):
        fil = _fil(pe["filament"])
        new = {}
        if "pick" in clean and t.get("sets"):
            new[t["sets"]] = round(clean["pick"] * t.get("apply_scale", 1), 4)
        if "apply" in t:
            new.update(t["apply"](pe["params"], clean, fil))
        vals = fil.setdefault("values", {})
        for k, v in new.items():
            old = (vals.get(k) or {}).get("value")
            vals[k] = {"value": v, "date": store.now(), "test": t["id"], "print_id": print_id,
                       "head": pe["head"], "hood": hood}
            if k == "pressure_advance":
                vals[k]["per_head"] = dict((vals.get(k) or {}).get("per_head") or {}, **{str(pe["head"]): v})
            applied[k] = {"from": old, "to": v}
        store.save_filament(fil)
    if apply and "printer" in t:
        pr = store.printer()
        for k, v in t["printer"](pe["params"], clean).items():
            old = (pr["values"].get(k) or {}).get("value")
            pr["values"][k] = {"value": v, "date": store.now(), "test": t["id"], "print_id": print_id, "hood": hood}
            applied["printer." + k] = {"from": old, "to": v}
        store.save_printer(pr)
    entry = store.append({"kind": "result", "print_id": print_id, "test": t["id"], "filament": pe.get("filament"),
                          "head": pe["head"], "result": clean, "hood": hood, "notes": notes, "applied": applied,
                          "chamber": _chamber_logs(hist).get(print_id)})
    if "pick" in clean:
        rr = rerun_for(pe, clean["pick"])
        if rr:
            entry = dict(entry, rerun=rr)
    return entry


def skip(print_id, notes=""):
    return store.append({"kind": "skip", "print_id": print_id, "notes": notes})


HEX = re.compile(r"^#[0-9a-fA-F]{6}$")


def filament_id(brand, material, colour_name, colour):
    """A filament is its brand, material and colour: snapmaker-pla-red. Without a colour name, the hex."""
    return store.slug("-".join(p for p in (brand, material, colour_name or colour.lstrip("#")) if p))


def save_filament(data):
    """Add a filament, or change one. The id comes from brand, material and colour, so changing any of
    them renames the filament; its history follows it through a rename entry."""
    mat = (data.get("material") or "").upper()
    if mat not in MATERIALS:
        raise ApiError(f"Material must be one of {', '.join(MATERIALS)}.")
    brand = (data.get("brand") or "").strip()
    colour = (data.get("colour") or "").strip()
    if not HEX.match(colour):
        raise ApiError("Pick the filament's colour.")
    colour = colour.upper()
    colour_name = (data.get("colour_name") or "").strip()
    name = (data.get("name") or "").strip() or " ".join(p for p in (brand, mat, colour_name) if p)
    new_id = filament_id(brand, mat, colour_name, colour)
    old_id = data.get("id")
    fils = store.filaments()
    if new_id in fils and new_id != old_id:
        raise ApiError(f"You already have {fils[new_id]['name']} ({new_id}). Pick another colour, or give "
                       "this colour a different name.")
    if old_id:
        if old_id not in fils:
            raise ApiError(f"There's no filament called {old_id}.")
        fl, is_new = fils[old_id], False
    else:
        fl, is_new = {"values": {}, "created": store.now()}, True
    fl.update(id=new_id, name=name, brand=brand, material=mat, colour=colour, colour_name=colour_name)
    if "notes" in data:
        fl["notes"] = str(data["notes"]).strip()
    if data.get("density"):
        fl["density"] = _num(data["density"], "Density")
    store.save_filament(fl)
    if old_id and old_id != new_id:
        store.remove_filament_file(old_id)
        heads = store.heads()
        if old_id in heads.values():
            store.save_heads({h: (new_id if f == old_id else f) for h, f in heads.items()})
        store.append({"kind": "edit", "what": "rename", "from": old_id, "to": new_id})
    store.append({"kind": "edit", "what": "filament", "filament": new_id, "new": is_new,
                  "fields": {k: fl.get(k) for k in ("name", "brand", "material", "colour", "colour_name")}})
    return fl


def set_value(fid, key, value, hood=None, notes=""):
    """Set a filament value by hand (from experience, a datasheet, or a print outside the suite)."""
    if key not in VALUE_LABELS:
        raise ApiError(f"{key} isn't a filament value.")
    fil = _fil(fid)
    vals = fil.setdefault("values", {})
    old = (vals.get(key) or {}).get("value")
    if value in (None, ""):
        vals.pop(key, None)
        v = None
    else:
        v = _num(value, VALUE_LABELS[key][0])
        if hood not in HOODS:
            raise ApiError("Say whether the hood was open or closed when this value was found.")
        vals[key] = {"value": v, "date": store.now(), "test": "manual", "hood": hood}
    store.save_filament(fil)
    store.append({"kind": "edit", "what": "value", "filament": fid, "key": key, "from": old, "to": v,
                  "hood": hood, "notes": notes})
    return fil


def set_heads(mapping):
    fils = store.filaments()
    h = {}
    for k in ("1", "2", "3", "4"):
        v = (mapping or {}).get(k) or None
        if v and v not in fils:
            raise ApiError(f"There's no filament called {v}.")
        h[k] = v
    old = store.heads()
    store.save_heads(h)
    store.append({"kind": "edit", "what": "heads", "from": old, "to": h})
    return h


def log_firmware(item, values=None, notes="", hood=None):
    if item not in {f["id"] for f in FIRMWARE}:
        raise ApiError(f"{item} isn't a firmware routine.")
    if hood not in HOODS:
        raise ApiError("Say whether the hood was open or closed.")
    pr = store.printer()
    pr.setdefault("firmware", {})[item] = {"date": store.now(), "values": values or {}, "notes": notes, "hood": hood}
    store.save_printer(pr)
    return store.append({"kind": "firmware", "item": item, "values": values or {}, "notes": notes, "hood": hood})


# ----- routing for the launcher -----
def handle(method, path, body):
    b = body or {}
    if method == "GET" and path == "/api/cal/state":
        return state()
    if method != "POST":
        raise ApiError("Not found.")
    routes = {
        "/api/cal/suggest": lambda: suggest(b.get("test"), b.get("filament"), b.get("head")),
        "/api/cal/plate/plan": lambda: plan_plate(b.get("jobs")),
        "/api/cal/plate/generate": lambda: generate_plate(b.get("jobs")),
        "/api/cal/generate": lambda: generate(b.get("test"), b.get("filament"), b.get("head"), b.get("params")),
        "/api/cal/record": lambda: record(b.get("print_id"), b.get("result"), b.get("hood"), b.get("notes", ""),
                                          b.get("apply", True)),
        "/api/cal/skip": lambda: skip(b.get("print_id"), b.get("notes", "")),
        "/api/cal/filament": lambda: save_filament(b),
        "/api/cal/value": lambda: set_value(b.get("filament"), b.get("key"), b.get("value"), b.get("hood"),
                                            b.get("notes", "")),
        "/api/cal/heads": lambda: set_heads(b.get("heads")),
        "/api/cal/firmware": lambda: log_firmware(b.get("item"), b.get("values"), b.get("notes", ""), b.get("hood")),
    }
    if path not in routes:
        raise ApiError("Not found.")
    with store.LOCK:
        return routes[path]()
