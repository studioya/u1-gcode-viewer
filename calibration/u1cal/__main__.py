"""Command line for the calibration suite (what Claude uses; the GUI calls the same functions).

    python -m u1cal status
    python -m u1cal suggest <test> [--filament ID] [--head N]
    python -m u1cal generate <test> [--filament ID] [--head N] [--set key=value ...]
    python -m u1cal record <print id> --hood open|closed [--set key=value ...] [--notes TEXT] [--no-apply]
    python -m u1cal value <filament> <key> <value> --hood open|closed [--notes TEXT]
    python -m u1cal plate <test>:<filament>[:<head>] ... [--plan]   up to four prints, one object after another

Run it from the calibration folder. Output is JSON.
"""
import argparse
import json
import os
import sys

from . import api


def jobs_dir():
    """The launcher's U1 jobs folder, so files land where the viewer opens them."""
    import importlib.machinery
    import importlib.util
    repo = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    path = os.path.join(repo, "launcher", "u1_viewer.pyw")
    spec = importlib.util.spec_from_loader("u1_viewer", importlib.machinery.SourceFileLoader("u1_viewer", path))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return next((d for d in mod.JOBS_DIRS if os.path.isdir(d)), mod.JOBS)


def kv(pairs):
    out = {}
    for p in pairs or []:
        k, _, v = p.partition("=")
        out[k] = v.split(",") if "," in v else v
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(prog="u1cal")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("status")
    for name in ("suggest", "generate"):
        s = sub.add_parser(name)
        s.add_argument("test")
        s.add_argument("--filament")
        s.add_argument("--head", type=int)
        s.add_argument("--set", nargs="*")
    r = sub.add_parser("record")
    r.add_argument("print_id")
    r.add_argument("--hood", choices=api.HOODS, required=True)
    r.add_argument("--set", nargs="*")
    r.add_argument("--notes", default="")
    r.add_argument("--no-apply", action="store_true")
    v = sub.add_parser("value")
    v.add_argument("filament")
    v.add_argument("key")
    v.add_argument("value")
    v.add_argument("--hood", choices=api.HOODS, required=True)
    v.add_argument("--notes", default="")
    pl = sub.add_parser("plate")
    pl.add_argument("jobs", nargs="+", help="test:filament[:head]")
    pl.add_argument("--plan", action="store_true", help="only check the layout")
    a = ap.parse_args(argv)
    api.set_jobs_dir(jobs_dir())
    try:
        if a.cmd == "status":
            s = api.state()
            out = {"heads": s["heads"], "printer": s["printer"],
                   "filaments": {k: {"name": f["name"], "material": f["material"], "values": f.get("values"),
                                     "done": {t: d["date"] for t, d in f["done"].items() if d}}
                                 for k, f in s["filaments"].items()},
                   "awaiting_results": [{"id": p["id"], "test": p["test"], "filament": p["filament"], "file": p["file"],
                                         "date": p["date"]} for p in s["prints"]
                                        if not p["result"] and not p["skipped"]]}
        elif a.cmd == "suggest":
            out = api.suggest(a.test, a.filament, a.head)
        elif a.cmd == "generate":
            out = api.generate(a.test, a.filament, a.head, kv(a.set))
        elif a.cmd == "record":
            out = api.record(a.print_id, kv(a.set), a.hood, a.notes, not a.no_apply)
        elif a.cmd == "plate":
            jobs = []
            for j in a.jobs:
                parts = j.split(":")
                jobs.append({"test": parts[0], "filament": parts[1], "head": int(parts[2]) if len(parts) > 2 else None,
                             "params": {"size": 60} if parts[0] == "dimensions" and len(a.jobs) > 1 else {}})
            out = api.plan_plate(jobs) if a.plan else api.generate_plate(jobs)
        else:
            out = api.set_value(a.filament, a.key, a.value, a.hood, a.notes)
    except api.ApiError as e:
        print(json.dumps({"error": str(e)}))
        return 1
    print(json.dumps(out, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
