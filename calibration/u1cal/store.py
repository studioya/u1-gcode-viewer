"""Calibration data on disk, as plain JSON so it reads well in git diffs.

    data/heads.json           which filament is loaded in which head
    data/filaments/<id>.json  one file per filament: what it is, and its current best values
    data/printer.json         printer-level values (head offsets, skew, firmware runs)
    data/history.jsonl        every print generated and every result, one JSON object per line, append-only

A value is never changed without a history line that says why.
"""
import json
import os
import re
import threading
import uuid
from datetime import datetime

from .materials import material

DATA = os.environ.get("U1CAL_DATA") or os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data")
FIL_DIR = os.path.join(DATA, "filaments")
HISTORY = os.path.join(DATA, "history.jsonl")
LOCK = threading.Lock()
ID = re.compile(r"^[a-z0-9][a-z0-9-]{0,60}$")


def now():
    return datetime.now().isoformat(timespec="seconds")


def _read(path, default):
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except FileNotFoundError:
        return default


def _write(path, obj):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(obj, fh, indent=2, ensure_ascii=False)
        fh.write("\n")
    os.replace(tmp, path)


def slug(text):
    s = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return s[:60] or "filament"


# ----- filaments -----
def filaments():
    out = {}
    if os.path.isdir(FIL_DIR):
        for name in sorted(os.listdir(FIL_DIR)):
            if name.endswith(".json"):
                fl = _read(os.path.join(FIL_DIR, name), None)
                if fl:
                    out[fl["id"]] = fl
    return out


def filament(fid):
    if not ID.match(fid or ""):
        raise KeyError(fid)
    fl = _read(os.path.join(FIL_DIR, fid + ".json"), None)
    if fl is None:
        raise KeyError(fid)
    return fl


def save_filament(fl):
    if not ID.match(fl.get("id", "")):
        raise ValueError("bad filament id")
    fl.setdefault("values", {})
    _write(os.path.join(FIL_DIR, fl["id"] + ".json"), fl)
    return fl


def effective(fl, head=None):
    """The values to print this filament with: calibrated where known, else the material's defaults. With a head,
    a value measured on that head (pressure advance) wins over the filament's general one."""
    m = material(fl.get("material"))
    out = {k: v for k, v in m.items() if k != "ranges"}
    for k, v in (fl.get("values") or {}).items():
        if isinstance(v, dict) and v.get("value") is not None:
            out[k] = v["value"]
            ph = (v.get("per_head") or {}).get(str(head)) if head else None
            if ph is not None:
                out[k] = ph
    out["first_layer_temp"] = out["nozzle_temp"] + (m["first_layer_temp"] - m["nozzle_temp"])
    out["standby_temp"] = out["nozzle_temp"] - 40
    out.update({"id": fl["id"], "name": fl["name"], "material": fl.get("material", "PLA").upper(),
                "colour": fl.get("colour", "#888888"), "density": fl.get("density") or m["density"]})
    return out


def known(fl):
    return {k: v["value"] for k, v in (fl.get("values") or {}).items() if isinstance(v, dict) and v.get("value") is not None}


def peers(fl):
    """Average calibrated values of other filaments of the same material: the starting point for a new spool."""
    acc = {}
    for other in filaments().values():
        if other["id"] == fl["id"] or other.get("material", "").upper() != fl.get("material", "").upper():
            continue
        for k, v in known(other).items():
            if isinstance(v, (int, float)):
                acc.setdefault(k, []).append(v)
    return {k: round(sum(v) / len(v), 4) for k, v in acc.items()}


def remove_filament_file(fid):
    """Only for a rename: the filament lives on under its new id."""
    if ID.match(fid or ""):
        try:
            os.remove(os.path.join(FIL_DIR, fid + ".json"))
        except FileNotFoundError:
            pass


def resolve(fid):
    """The current id of a filament that may have been renamed (history keeps the id it had then)."""
    renames = {e["from"]: e["to"] for e in history() if e.get("kind") == "edit" and e.get("what") == "rename"}
    seen = set()
    while fid in renames and fid not in seen:
        seen.add(fid)
        fid = renames[fid]
    return fid


# ----- heads and printer -----
def heads():
    return _read(os.path.join(DATA, "heads.json"), {"1": None, "2": None, "3": None, "4": None})


def save_heads(h):
    _write(os.path.join(DATA, "heads.json"), {str(k): h.get(str(k)) for k in range(1, 5)})


def printer():
    return _read(os.path.join(DATA, "printer.json"), {"values": {}, "firmware": {}})


def save_printer(p):
    _write(os.path.join(DATA, "printer.json"), p)


# ----- history -----
def history():
    out = []
    try:
        with open(HISTORY, encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if line:
                    out.append(json.loads(line))
    except FileNotFoundError:
        pass
    return out


def append(entry):
    entry.setdefault("id", uuid.uuid4().hex[:10])
    entry.setdefault("date", now())
    os.makedirs(DATA, exist_ok=True)
    with open(HISTORY, "a", encoding="utf-8", newline="\n") as fh:
        fh.write(json.dumps(entry, ensure_ascii=False) + "\n")
    return entry
