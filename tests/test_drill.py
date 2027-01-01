import gzip, hashlib, io, json, os, sqlite3, sys, tarfile, tempfile, time, zipfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
import pytest
import demo
from app.drill import drill, moment
from app.main import main, run, settings
from app.page import headline, page
from app.unpack import Broken, unpack

NOW = time.time(); MANY = 1 << 30


def zipped(path, files):
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        for k, v in files.items(): z.writestr(k, v)
    return path
def tarred(path, name="a.txt", data=b"x" * 3000, kind=tarfile.REGTYPE):
    with tarfile.open(path, "w:gz") as t: i = tarfile.TarInfo(name); i.size = len(data) if kind == tarfile.REGTYPE else 0; i.type = kind; i.linkname = "/etc/passwd"; t.addfile(i, io.BytesIO(data))
    return path
def base(path, rows=30, when=None, more=""):
    db = sqlite3.connect(path); db.executescript(f"CREATE TABLE orders (id INTEGER PRIMARY KEY, at TEXT);{more}"); db.executemany("INSERT INTO orders (at) VALUES (?)", [(when or datetime.now(timezone.utc).isoformat(),)] * rows); db.commit(); db.close(); return path
def want(folder, kind="sqlite", **o): return {"name": "x", "kind": kind, "folder": str(folder), "pattern": "*", "max_age_hours": 24, **o}
def says(r, text): return any(text in s[2] for s in r.steps)


@pytest.mark.parametrize("pack", ["db", "gz", "zip", "tgz"])
def test_a_good_database_in_every_packing(tmp_path, pack):
    b = base(tmp_path / "make"); raw = b.read_bytes(); b.unlink(); d = tmp_path / "b"; d.mkdir()
    if pack == "db": (d / "a.db").write_bytes(raw)
    elif pack == "gz": (d / "a.db.gz").write_bytes(gzip.compress(raw))
    elif pack == "zip": zipped(d / "a.zip", {"data/a.db": raw, "note.txt": "x"})
    else: tarred(d / "a.tgz", "a.db", raw)
    r = drill(want(d, tables={"orders": 30}, fresh={"table": "orders", "column": "at", "hours": 1}, back_within_minutes=1), {}); assert r.state == "ok", r.steps; assert r.counts == {"orders": 30}
def test_one_wrong_byte_is_found_in_each_packing(tmp_path):
    for i, (name, data) in enumerate((("a.zip", zipped(tmp_path / "z", {"a.bin": os.urandom(9000)}).read_bytes()), ("a.tar.gz", tarred(tmp_path / "t", data=os.urandom(9000)).read_bytes()), ("a.gz", gzip.compress(os.urandom(9000))))):
        d = tmp_path / f"d{i}"; d.mkdir(); b = bytearray(data); b[len(b) // 2] ^= 1; (d / name).write_bytes(b); assert drill(want(d, "files"), {}).state == "no", name
def test_a_cut_off_file(tmp_path):
    for name, data in (("a.zip", zipped(tmp_path / "z", {"a": os.urandom(5000)}).read_bytes()), ("a.tar.gz", tarred(tmp_path / "t", data=os.urandom(5000)).read_bytes()), ("a.gz", gzip.compress(os.urandom(5000)))):
        d = tmp_path / name[2:]; d.mkdir(); (d / name).write_bytes(data[:-900]); assert drill(want(d, "files"), {}).state == "no", name
def test_a_damaged_database(tmp_path):
    d = tmp_path / "b"; d.mkdir(); b = bytearray(base(tmp_path / "x", 5000).read_bytes()); b[4096 * 3:4096 * 4] = os.urandom(4096); (d / "a.db").write_bytes(b); r = drill(want(d), {}); assert r.state == "no" and (says(r, "damaged") or says(r, "can't be read"))
def test_empty_short_and_missing_tables(tmp_path):
    base(tmp_path / "a.db", 0); r = drill(want(tmp_path, tables={"orders": 1, "people": 1}), {}); assert r.state == "no" and says(r, "All tables are empty") and says(r, "orders has 0 rows") and says(r, "people is missing")
def test_old_entries_in_a_new_file(tmp_path): base(tmp_path / "a.db", when="2026-01-01"); r = drill(want(tmp_path, fresh={"table": "orders", "column": "at", "hours": 48}), {}); assert r.state == "no" and says(r, "right database"); assert drill(want(tmp_path, fresh={"table": "orders", "column": "nope", "hours": 48}), {}).state == "no"
def test_rows_lost_since_last_time_and_broken_links(tmp_path):
    base(tmp_path / "a.db", 30, more="CREATE TABLE a (x INTEGER REFERENCES orders (id)); INSERT INTO a VALUES (999);"); r = drill(want(tmp_path), {"orders": 100, "gone": 5}); assert r.state == "look" and says(r, "from 100 to 30") and says(r, "gone was there") and says(r, "1 row points"); assert not says(drill(want(tmp_path), {"orders": 35}), "went from")
def test_age_missing_folder_and_half_written_files(tmp_path):
    assert drill(want(tmp_path / "no"), {}).state == "no"; assert drill(want(tmp_path), {}).state == "no"; (tmp_path / "a.part").write_text("x"); assert says(drill(want(tmp_path), {}), "no file like")
    f = base(tmp_path / "a.db"); os.utime(f, (NOW - 90000, NOW - 90000)); r = drill(want(tmp_path), {}); assert r.state == "no" and says(r, "limit is 24 hours") and says(r, "no damage")
def test_the_newest_file_is_used(tmp_path): base(tmp_path / "z-old.db", 5); os.utime(tmp_path / "z-old.db", (NOW - 9000, NOW - 9000)); base(tmp_path / "a-new.db", 7); assert drill(want(tmp_path), {}).counts["orders"] == 7
def test_the_backup_is_not_changed_and_nothing_stays_behind(tmp_path):
    d, w = tmp_path / "b", tmp_path / "w"; d.mkdir(); w.mkdir(); f = base(d / "a.db"); db = sqlite3.connect(f); db.execute("PRAGMA journal_mode = WAL"); db.close(); before = (f.read_bytes(), f.stat().st_mtime_ns); assert drill(want(d), {}, work=w).state == "ok"; assert (f.read_bytes(), f.stat().st_mtime_ns) == before and [x.name for x in d.iterdir()] == ["a.db"] and not list(w.iterdir())
@pytest.mark.parametrize("name", ["../evil", "/evil", "a/../../evil", "C:/evil", "..\\evil", "\\\\pc\\evil", "a:stream"])
def test_names_that_try_to_leave_the_folder(tmp_path, name):
    f = zipped(tmp_path / "a.zip", {name.replace("\\", "|"): "x"}); f.write_bytes(f.read_bytes().replace(b"|", b"\\")) 
    with pytest.raises(Broken, match="unsafe"): unpack(f, tmp_path / "in" / "room", MANY)
    with pytest.raises(Broken, match="unsafe"): unpack(tarred(tmp_path / "a.tgz", name), tmp_path / "in2" / "room", MANY)
    assert not list(tmp_path.rglob("evil"))
def test_links_and_very_large_contents(tmp_path):
    with pytest.raises(Broken, match="link"): unpack(tarred(tmp_path / "a.tgz", kind=tarfile.SYMTYPE), tmp_path / "1", MANY)
    with pytest.raises(Broken, match="larger"): unpack(zipped(tmp_path / "a.zip", {"a": b"0" * 3_000_000, "b": b"0" * 3_000_000}), tmp_path / "2", 5_000_000)
def test_needed_files_counts_empty_files_and_fingerprints(tmp_path):
    good = {"a/1.txt": "one", "b.txt": "", "SHA256SUMS": f"{hashlib.sha256(b'one').hexdigest()}  a/1.txt\n"}; zipped(tmp_path / "a.zip", good); r = drill(want(tmp_path, "files", needs=["A/*.txt"], min_files=3), {}); assert r.state == "look" and says(r, "1 file matches") and says(r, "b.txt")
    zipped(tmp_path / "a.zip", {**good, "a/1.txt": "two"}); r = drill(want(tmp_path, "files", needs=["c.txt"], min_files=9), {}); assert r.state == "no" and says(r, "1 file does not match") and says(r, "c.txt is missing") and says(r, "At least 9")
def test_own_test(tmp_path):
    base(tmp_path / "a.db"); go = lambda code, **o: drill(want(tmp_path, **{"try": [sys.executable, "-c", code, "{folder}"]}, **o), {}); assert go("import sys, pathlib; assert pathlib.Path(sys.argv[1], 'a.db').exists()").state == "ok"; r = go("raise SystemExit('no stock table')"); assert r.state == "no" and says(r, "no stock table"); assert says(go("import time; time.sleep(9)", try_seconds=.5), "too long"); assert drill(want(tmp_path, **{"try": ["no-such-program-x"]}), {}).state == "no"
def test_times(): assert moment(1_800_000_000) == moment(1_800_000_000_000) == moment("2027-01-15T08:00:00Z") == moment("2027-01-15 10:00:00+02:00") and moment("x") is None and moment("2027-01-15").hour == 0
def test_history_compares_with_the_last_good_drill(tmp_path):
    (tmp_path / "b").mkdir(); s = tmp_path / "drill.json"; s.write_text(json.dumps({"backups": [{"name": "x", "kind": "sqlite", "folder": "b", "pattern": "*.db", "max_age_hours": 24}]})); f = tmp_path / "b/a.db"
    def go(rows): f.unlink(missing_ok=True); base(f, rows); return run(s, tmp_path / "r.html")[0]
    assert go(100).state == "ok"; assert go(40).state == "look"; assert go(40).state == "look"; assert go(95).state == "ok"; assert len(json.loads((tmp_path / "drill-history.json").read_text())) == 4 and "Earlier drills" in (tmp_path / "r.html").read_text("utf-8")
    (tmp_path / "drill-history.json").write_text("{"); assert main([str(s)]) == 2
def test_demo_finds_exactly_the_three_bad_ones(tmp_path):
    r = run(demo.build(tmp_path), tmp_path / "r.html"); assert {x.name: x.state for x in r} == {"Shop database": "ok", "Bookings database": "no", "Product photos": "no", "Contracts": "ok", "Staff list": "no"}; assert headline(r) == "3 of 5 backups can't be trusted"; assert main([str(tmp_path / "drill.json")]) == 1
def test_names_in_the_page_are_only_text(): r = drill(want("no-such-folder") | {"name": "<script>x"}, {}); assert "<script>" not in page("<b>", [r], [], datetime.now())
@pytest.mark.parametrize("m", [{"kind": "mysql"}, {"folder": ""}, {"pattern": "../*"}, {"max_age_hours": 0}, {"max_age_hours": True}, {"tables": {"a": -1}}, {"fresh": {"table": "a"}}, {"try": "dir"}, {"needs": ["a"]}, {"max_gb": 0}, {"naem": 1}])
def test_wrong_settings(tmp_path, m):
    f = tmp_path / "s.json"; f.write_text(json.dumps({"backups": [want("b") | m]}))
    with pytest.raises(ValueError): settings(f)
def test_example_settings(): assert len(settings(Path(__file__).parents[1] / "drill.example.json")["backups"]) == 2
