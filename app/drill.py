"""One drill: find the newest backup, restore it, and test what came out."""
import fnmatch, hashlib, shutil, sqlite3, subprocess, tempfile, time
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from .unpack import Broken, unpack


@dataclass
class Result:
    name: str; kind: str; file: str = ""; made: float | None = None; size: int = 0; mark: str = ""; seconds: float | None = None; steps: list[tuple[str, str, str]] = field(default_factory=list); counts: dict[str, int] = field(default_factory=dict)
    @property
    def state(self): s = {x[0] for x in self.steps}; return "no" if "no" in s else "look" if "look" in s else "ok"
    def add(self, state: str, what: str, line: str): self.steps.append((state, what, line))


def n(x: int, one: str, many: str | None = None): return f"{x:,} {one if x == 1 else many or one + 's'}"
def span(seconds: float): return "less than a second" if seconds < 1 else n(round(seconds), "second") if seconds < 90 else n(round(seconds / 60), "minute") if seconds < 5400 else n(round(seconds / 3600), "hour") if seconds < 172800 else n(round(seconds / 86400), "day")
def quote(name: str): return '"' + name.replace('"', '""') + '"'


def newest(folder: Path, pattern: str) -> Path | None:
    files = [f for f in folder.glob(pattern) if f.is_file() and not f.name.endswith((".tmp", ".part"))]; return max(files, key=lambda f: (f.stat().st_mtime, f.name), default=None)


def moment(v) -> datetime | None:
    """Reads the usual ways to store a time. Times without a zone are taken as UTC."""
    try:
        if isinstance(v, (int, float)): return datetime.fromtimestamp(v / 1000 if v > 1e11 else v, timezone.utc)
        d = datetime.fromisoformat(str(v).strip().replace("Z", "+00:00")); return d if d.tzinfo else d.replace(tzinfo=timezone.utc)
    except (ValueError, OverflowError, OSError): return None


def database(r: Result, files: list[Path], want: dict, old: dict, now: float) -> None:
    found = [f for f in files if f.open("rb").read(16) == b"SQLite format 3\0"]
    if len(found) != 1: raise Broken("There is no SQLite database in it" if not found else f"There are {len(found)} databases in it, and the drill needs exactly one")
    db = sqlite3.connect(f"{found[0].resolve().as_uri()}?mode=rw", uri=True)
    try:
        db.execute("PRAGMA trusted_schema = OFF"); bad = [str(x[0]) for x in db.execute("PRAGMA integrity_check(5)")]
        if bad != ["ok"]: raise Broken(f"The database is damaged: {bad[0][:150]}")
        r.add("ok", "Database", "It opens, and its inner check found no damage.")
        if lost := db.execute("SELECT COUNT(*) FROM pragma_foreign_key_check").fetchone()[0]: r.add("look", "Links", f"{n(lost, 'row points', 'rows point')} to something that is not there. Compare with the live database.")
        names = [x[0] for x in db.execute("SELECT name FROM sqlite_schema WHERE type = 'table' AND name NOT LIKE 'sqlite_%' AND sql NOT LIKE 'CREATE VIRTUAL%'")]
        r.counts = {t: db.execute(f"SELECT COUNT(*) FROM {quote(t)}").fetchone()[0] for t in names}; total = sum(r.counts.values())
        if not total: r.add("no", "Contents", "All tables are empty." if names else "There are no tables in it.")
        for t, least in want.get("tables", {}).items():
            if t not in r.counts: r.add("no", "Contents", f"The table {t} is missing.")
            elif r.counts[t] < least: r.add("no", "Contents", f"{t} has {n(r.counts[t], 'row')}. At least {least:,} were expected.")
        for t, before in old.items():
            if (have := r.counts.get(t)) is None: r.add("look", "Since last time", f"The table {t} was there in the last drill and is gone.")
            elif before >= 20 and have < before * 0.8: r.add("look", "Since last time", f"{t} went from {before:,} to {have:,} rows.")
        if total and not any(s[1] == "Contents" for s in r.steps): r.add("ok", "Contents", f"{n(total, 'row')} in {n(len(names), 'table')}.")
        if f := want.get("fresh"):
            try: last = moment(db.execute(f"SELECT MAX({quote(f['column'])}) FROM {quote(f['table'])} WHERE {quote(f['column'])} IS NOT NULL").fetchone()[0])
            except sqlite3.Error: last = None
            if not last: r.add("no", "Newest entry", f"No readable time was found in {f['table']}, {f['column']}.")
            else: age = now - last.timestamp(); r.add("ok" if age <= f["hours"] * 3600 else "no", "Newest entry", f"The newest entry in {f['table']} is {span(max(0, age))} old." + ("" if age <= f["hours"] * 3600 else f" The limit is {span(f['hours'] * 3600)}. Is the backup still taken from the right database?"))
    except sqlite3.DatabaseError as e: raise Broken(f"The database can't be read: {str(e)[:150]}")
    finally: db.close()


def plain(r: Result, files: list[Path], room: Path, want: dict, old: dict) -> None:
    names = [f.relative_to(room).as_posix() for f in files]; empty = [x for f, x in zip(files, names) if f.stat().st_size == 0]; r.counts = {"files": len(files)}
    if not files: r.add("no", "Contents", "There are no files in it."); return
    for p in want.get("needs", []):
        if not any(fnmatch.fnmatch(x.lower(), p.lower()) for x in names): r.add("no", "Contents", f"{p} is missing.")
    if len(files) < want.get("min_files", 1): r.add("no", "Contents", f"It has {n(len(files), 'file')}. At least {want['min_files']:,} were expected.")
    if empty: r.add("look", "Empty files", f"{n(len(empty), 'file is', 'files are')} empty, such as {empty[0]}.")
    if (before := old.get("files", 0)) >= 20 and len(files) < before * 0.8: r.add("look", "Since last time", f"It went from {before:,} to {len(files):,} files.")
    if not any(s[1] == "Contents" for s in r.steps): r.add("ok", "Contents", f"{n(len(files), 'file')} came out whole.")


def sums(r: Result, files: list[Path], room: Path) -> None:
    """If the backup holds a list named SHA256SUMS, every file is compared with it."""
    lists = [f for f in files if f.name == "SHA256SUMS"]
    if not lists: return
    base, bad, count = lists[0].parent, [], 0
    for line in lists[0].read_text("utf-8", "replace").splitlines():
        mark, _, name = line.strip().partition(" "); name = name.strip().lstrip("*")
        if not name: continue
        count += 1; f = base / name
        if room.resolve() not in f.resolve().parents or not f.is_file() or hashlib.sha256(f.read_bytes()).hexdigest() != mark.lower(): bad.append(name)
    r.add("no" if bad else "ok", "Fingerprints", f"{n(len(bad), 'file does', 'files do')} not match the list, such as {bad[0][:80]}." if bad else f"{n(count, 'file matches', 'files match')} the list made with the backup.")


def drill(want: dict, old: dict, now: float | None = None, work: Path | None = None) -> Result:
    now = time.time() if now is None else now; r = Result(want["name"], want["kind"]); folder = Path(want["folder"])
    if not folder.is_dir(): r.add("no", "Backup", "The backup folder was not found."); return r
    backup = newest(folder, want["pattern"])
    if not backup: r.add("no", "Backup", f"There is no file like {want['pattern']} in the folder."); return r
    s = backup.stat(); r.file, r.made, r.size = backup.name, s.st_mtime, s.st_size; age = now - s.st_mtime; limit = want["max_age_hours"] * 3600
    r.add("ok" if age <= limit else "no", "Age", f"The newest backup is {span(max(0, age))} old." + ("" if age <= limit else f" The limit is {span(limit)}."))
    begun = time.perf_counter()
    with tempfile.TemporaryDirectory(prefix="backup-drill-", dir=work, ignore_cleanup_errors=True) as t:
        room = Path(t) / "restored"
        try:
            with open(backup, "rb") as f: r.mark = hashlib.file_digest(f, "sha256").hexdigest()
            files = unpack(backup, room, int(want.get("max_gb", 20) * (1 << 30))); r.add("ok", "Restore", "It was put back in a separate place."); sums(r, files, room)
            database(r, files, want, old, now) if want["kind"] == "sqlite" else plain(r, files, room, want, old)
            if c := want.get("try"):
                try: p = subprocess.run([x.replace("{folder}", str(room)) for x in c], capture_output=True, text=True, errors="replace", timeout=want.get("try_seconds", 120), cwd=room); r.add("no" if p.returncode else "ok", "Own test", f"It ended with code {p.returncode}: {((p.stderr or p.stdout).strip().splitlines() or ['no words'])[-1][:200]}" if p.returncode else "The program's own test passed with the restored copy.")
                except (OSError, subprocess.TimeoutExpired) as e: r.add("no", "Own test", "It took too long." if isinstance(e, subprocess.TimeoutExpired) else f"It could not be started: {e.strerror}")
        except Broken as e: r.add("no", "Restore", f"{e}.")
        except OSError as e: r.add("no", "Restore", f"It could not be read or written: {e.strerror or e}.")
        r.seconds = time.perf_counter() - begun
    if r.state != "no" and (m := want.get("back_within_minutes")): r.add("ok" if r.seconds <= m * 60 else "no", "Time", f"Restoring and testing took {span(r.seconds)}." + ("" if r.seconds <= m * 60 else f" The limit is {n(m, 'minute')}."))
    return r
