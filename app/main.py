"""python -m app.main drill.json --html report.html"""
import argparse, json, os, sys, time
from datetime import datetime
from pathlib import Path, PurePath
from .drill import drill
from .page import page, words


def settings(path: Path) -> dict:
    def no(t): raise ValueError(f"{path.name}: {t}")
    try: d = json.loads(path.read_text("utf-8-sig"))
    except FileNotFoundError: raise ValueError(f"{path} was not found. Copy drill.example.json and change it.")
    except ValueError as x: no(f"it can't be read: {x}")
    if not isinstance(d, dict) or not isinstance(d.get("backups"), list) or not d["backups"]: no('a list named "backups" is missing')
    number = lambda v: type(v) in (int, float) and v > 0; seen = set(); known = {"name", "kind", "folder", "pattern", "max_age_hours", "back_within_minutes", "tables", "fresh", "needs", "min_files", "try", "try_seconds", "max_gb"}
    for b in d["backups"]:
        if not isinstance(b, dict) or not isinstance(b.get("name"), str) or not b["name"]: no("a backup has no name")
        w = b["name"]
        if w in seen: no(f"{w} is there twice")
        seen.add(w)
        if x := b.keys() - known: no(f"{w}: unknown setting {', '.join(sorted(x))}")
        if b.get("kind") not in ("sqlite", "files"): no(f"{w}: kind must be sqlite or files")
        if not all(isinstance(b.get(k), str) and b[k] for k in ("folder", "pattern")): no(f"{w}: folder and pattern are needed")
        if PurePath(b["pattern"]).is_absolute() or ".." in PurePath(b["pattern"]).parts: no(f"{w}: the pattern must stay in the folder")
        if not number(b.get("max_age_hours")) or not all(number(b[k]) for k in ("back_within_minutes", "min_files", "try_seconds", "max_gb") if k in b): no(f"{w}: the numbers must be more than 0, and max_age_hours is needed")
        if not isinstance(b.get("tables", {}), dict) or not all(type(v) is int and v >= 0 for v in b.get("tables", {}).values()): no(f"{w}: tables must look like {{\"orders\": 100}}")
        if "fresh" in b and not (isinstance(b["fresh"], dict) and all(isinstance(b["fresh"].get(k), str) for k in ("table", "column")) and number(b["fresh"].get("hours"))): no(f"{w}: fresh needs table, column and hours")
        for k in ("needs", "try"):
            if k in b and not (isinstance(b[k], list) and b[k] and all(isinstance(x, str) for x in b[k])): no(f"{w}: {k} must be a list of texts")
        if b["kind"] == "files" and ("tables" in b or "fresh" in b) or b["kind"] == "sqlite" and ("needs" in b or "min_files" in b): no(f"{w}: some settings do not belong to the kind {b['kind']}")
        b["folder"] = str(path.parent / b["folder"])
    return d


def run(file: Path, html: Path | None = None, now: float | None = None):
    d = settings(file); past = file.with_name(f"{file.stem}-history.json"); history = []
    if past.exists():
        try: history = json.loads(past.read_text("utf-8")); assert isinstance(history, list) and all(isinstance(h["backups"], dict) for h in history)
        except (ValueError, AssertionError, KeyError, TypeError): raise ValueError(f"{past.name} can't be read. Move it away to start a new history.")
    # Compared with the last time it worked, so a bad drill does not become the new measure.
    last = lambda name: next((h["backups"][name]["counts"] for h in reversed(history) if h["backups"].get(name, {}).get("state") == "ok"), {})
    results = [drill(b, last(b["name"]), now) for b in d["backups"]]; at = time.time() if now is None else now
    if html: html.write_text(page(str(d.get("title") or "Backups"), results, history, datetime.fromtimestamp(at).astimezone()), "utf-8")
    history = [*history, {"at": at, "backups": {r.name: {"state": r.state, "file": r.file, "mark": r.mark, "seconds": r.seconds, "counts": r.counts} for r in results}}][-200:]; new = past.with_suffix(".new"); new.write_text(json.dumps(history, indent=1), "utf-8"); os.replace(new, past); return results


def main(args: list[str] | None = None) -> int:
    a = argparse.ArgumentParser(prog="python -m app.main", description="Restores the newest backups in a separate place and tests them."); a.add_argument("settings", type=Path, nargs="?", default=Path("drill.json")); a.add_argument("--html", type=Path, help="also write the report as a page"); o = a.parse_args(args)
    try: r = run(o.settings, o.html)
    except (ValueError, OSError) as e: print(e, file=sys.stderr); return 2
    print(words(r)); return 1 if any(x.state == "no" for x in r) else 0


if __name__ == "__main__":
    for s in (sys.stdout, sys.stderr): s.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main())
