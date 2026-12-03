"""Logs the U1's chamber temperature while a calibration print runs.

The U1 has one such sensor ("temperature_sensor cavity") and keeps only about 20 minutes of readings, so the
launcher reads it once a minute. Only prints in the calibration history are logged. Each ends as one history
line, {"kind": "chamber", "file", "print_ids", "before", "min", "avg", "max", ...}. It only ever reads from
the printer.

There's no room sensor. "before" is the last reading with the printer idle; it's close to room temperature
only if the bed was cold too ("cold": true).
"""
import http.client
import json
import os
import socket
import threading
import time
import urllib.parse

from . import store

SENSOR = "temperature_sensor cavity"
EVERY = 60.0            # seconds between readings
BEFORE_MAX_AGE = 600.0  # an idle reading older than this isn't "before the print"
COLD_BED = 30.0
LATE = 180.0            # first reading this long after the start: the print's beginning is missing
LOCK_PORT = int(os.environ.get("U1CAL_CHAMBER_PORT") or 8799)  # held by the one launcher that logs
# This computer's own files: the printer's address stays out of the repo.
LOCAL = os.environ.get("U1CAL_LOCAL") or os.path.join(
    os.environ.get("LOCALAPPDATA") or os.path.expanduser("~"), "U1 Viewer")
ADDRESS = os.path.join(LOCAL, "printer.json")
RUN = os.path.join(LOCAL, "chamber_run.json")  # the print being logged, so a restart carries on


def remember(origin):
    """Called by the launcher when a printer answers the viewer. origin: http://host[:port]"""
    if (store._read(ADDRESS, {}) or {}).get("origin") != origin:
        store._write(ADDRESS, {"origin": origin})


def _load(path):
    try:
        return store._read(path, None)
    except ValueError:
        return None


def read_printer(origin, timeout=6):
    """The chamber, bed and print state now. Raises OSError or ValueError if the printer doesn't give them."""
    u = urllib.parse.urlsplit(origin)
    cls = http.client.HTTPSConnection if u.scheme == "https" else http.client.HTTPConnection
    conn = cls(u.hostname, u.port, timeout=timeout)
    try:
        q = urllib.parse.quote(SENSOR) + "=temperature&heater_bed=temperature&print_stats=state,filename,total_duration"
        conn.request("GET", "/printer/objects/query?" + q, headers={"Accept": "application/json"})
        resp = conn.getresponse()
        body = resp.read(1_000_000)
        if resp.status != 200:
            raise OSError(f"HTTP {resp.status}")
        s = json.loads(body)["result"]["status"]
        ps = s["print_stats"]
        return {"cavity": float(s[SENSOR]["temperature"]), "bed": float(s["heater_bed"]["temperature"]),
                "state": ps["state"], "file": (ps.get("filename") or "").replace("\\", "/").rsplit("/", 1)[-1],
                "elapsed": float(ps.get("total_duration") or 0)}
    except (KeyError, TypeError, http.client.HTTPException) as e:
        raise ValueError(repr(e))
    finally:
        conn.close()


class Logger:
    def __init__(self):
        self.run = _load(RUN)
        self.idle = None    # (time, cavity, bed) with nothing printing

    def step(self, r, t):
        """One reading r (from read_printer) at time t."""
        printing = r["state"] in ("printing", "paused")
        # the same print is running if the file matches and it has been going as long as we think
        same = bool(self.run) and r["file"] == self.run["file"] and (
            not printing or r["elapsed"] >= self.run.get("elapsed", 0) and abs((t - r["elapsed"]) - self.run["began"]) < 60)
        if self.run and not (printing and same):
            self._finish(r["state"] if same and not printing else "unknown")
        if not printing:
            self.idle = (t, r["cavity"], r["bed"])
            return
        if not self.run:
            ids = [e["id"] for e in store.history() if e.get("kind") == "print" and e.get("file") == r["file"]]
            if not ids:
                return  # not one of ours
            began = t - r["elapsed"]
            fresh = self.idle and began - self.idle[0] < BEFORE_MAX_AGE
            self.run = {"file": r["file"], "print_ids": ids, "began": began, "started": store.now(),
                        "before": self.idle[1] if fresh else None,
                        "cold": (self.idle[2] < COLD_BED) if fresh else None,
                        "late": r["elapsed"] > LATE, "n": 0, "sum": 0.0, "min": r["cavity"], "max": r["cavity"]}
        self.idle = None
        c = self.run
        c["n"] += 1
        c["sum"] += r["cavity"]
        c["min"], c["max"] = min(c["min"], r["cavity"]), max(c["max"], r["cavity"])
        if c.get("last") and t - c["last"] > 5 * EVERY:
            c["gap"] = True
        c["last"], c["elapsed"] = t, r["elapsed"]
        store._write(RUN, c)

    def _finish(self, state):
        c, self.run = self.run, None
        with store.LOCK:
            store.append({"kind": "chamber", "file": c["file"], "print_ids": c["print_ids"], "started": c["started"],
                          "ended": state, "before": c["before"], "cold": c["cold"], "min": c["min"],
                          "avg": round(c["sum"] / c["n"], 1), "max": c["max"], "readings": c["n"],
                          "partial": bool(c["late"] or c.get("gap") or state == "unknown")})
        try:
            os.remove(RUN)
        except FileNotFoundError:
            pass


def current():
    """The print being logged now, for the page: {"file", "print_ids", "last reading's" stats} or None."""
    c = _load(RUN)
    if not c or time.time() - c.get("last", 0) > 5 * EVERY:
        return None
    return {"file": c["file"], "print_ids": c["print_ids"], "before": c["before"], "cold": c["cold"],
            "min": c["min"], "avg": round(c["sum"] / c["n"], 1), "max": c["max"], "partial": bool(c["late"])}


def _only_one():
    """Wait until no other launcher on this computer is logging, then hold the place."""
    while True:
        s = socket.socket()
        try:
            if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
                s.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
            s.bind(("127.0.0.1", LOCK_PORT))
            return s
        except OSError:
            s.close()
            time.sleep(EVERY)


def _loop():
    held = _only_one()  # noqa: F841  kept open for as long as the launcher runs
    log = Logger()
    while True:
        try:
            origin = (_load(ADDRESS) or {}).get("origin")
            if origin:
                log.step(read_printer(origin), time.time())
        except Exception:  # the printer is off, or a file is busy (Drive syncing): try again next minute
            pass
        time.sleep(EVERY)


def start():
    threading.Thread(target=_loop, daemon=True).start()
