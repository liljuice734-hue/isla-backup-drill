"""Makes five invented backups in demo/, four of which look fine from outside, and tests them."""
import gzip, io, json, os, random, shutil, sqlite3, sys, tarfile, time, zipfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from app.main import run
from app.page import words


def shop(path: Path, orders: int, last: datetime) -> bytes:
    path.unlink(missing_ok=True); db = sqlite3.connect(path); r = random.Random(4)
    db.executescript("CREATE TABLE customers (id INTEGER PRIMARY KEY, name TEXT); CREATE TABLE orders (id INTEGER PRIMARY KEY, customer INTEGER REFERENCES customers, total INTEGER, created TEXT)")
    if orders: db.executemany("INSERT INTO customers VALUES (?, ?)", [(i, f"Customer {i}") for i in range(1, 181)]); db.executemany("INSERT INTO orders VALUES (?, ?, ?, ?)", [(i, r.randint(1, 180), r.randint(20, 900) * 100, (last - timedelta(minutes=37 * (orders - i))).isoformat()) for i in range(1, orders + 1)])
    db.commit(); db.close(); data = path.read_bytes(); path.unlink(); return data


def build(top: Path) -> Path:
    for d in ("shop", "bookings", "photos", "documents", "old"): (top / d).mkdir(parents=True, exist_ok=True)
    now = datetime.now(timezone.utc); tmp = top / "make.db"; night = now.timestamp() - 5 * 3600; stamp = f"{now:%Y-%m-%d}"
    def age(p: Path, t: float): os.utime(p, (t, t))
    good = top / "shop" / f"shop-{stamp}.db.gz"; good.write_bytes(gzip.compress(shop(tmp, 2400, now - timedelta(hours=6)))); age(good, night)
    empty = top / "bookings" / f"bookings-{stamp}.db"; empty.write_bytes(shop(tmp, 0, now)); age(empty, night)  # the nightly job says "done", but it saved an empty database
    r = random.Random(1); b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        for i in range(60): z.writestr(f"photos/{i:03d}.jpg", r.randbytes(4000))
        z.writestr("catalogue.csv", "photo,product\n")
    data = bytearray(b.getvalue()); data[len(data) // 2] ^= 0xFF; photos = top / "photos" / f"photos-{stamp}.zip"; photos.write_bytes(data); age(photos, night)  # one wrong byte
    papers = top / "documents" / f"documents-{stamp}.tar.gz"
    with tarfile.open(papers, "w:gz") as t:
        for i in range(24): i_ = tarfile.TarInfo(f"contracts/contract-{i + 1:02d}.txt"); text = f"Contract {i + 1} (invented)\n".encode() * 20; i_.size = len(text); t.addfile(i_, io.BytesIO(text))
    age(papers, night); old = top / "old" / "payroll-export.zip"
    with zipfile.ZipFile(old, "w") as z: z.writestr("staff.csv", "name,start\n")
    age(old, now.timestamp() - 41 * 86400)
    s = top / "drill.json"; s.write_text(json.dumps({"title": "Mosi Trading", "backups": [{"name": "Shop database", "kind": "sqlite", "folder": "shop", "pattern": "shop-*.db.gz", "max_age_hours": 26, "back_within_minutes": 10, "tables": {"orders": 1000, "customers": 100}, "fresh": {"table": "orders", "column": "created", "hours": 48}}, {"name": "Bookings database", "kind": "sqlite", "folder": "bookings", "pattern": "*.db", "max_age_hours": 26, "tables": {"orders": 1}}, {"name": "Product photos", "kind": "files", "folder": "photos", "pattern": "*.zip", "max_age_hours": 170, "needs": ["catalogue.csv"], "min_files": 50}, {"name": "Contracts", "kind": "files", "folder": "documents", "pattern": "*.tar.gz", "max_age_hours": 170, "needs": ["contracts/*.txt"]}, {"name": "Staff list", "kind": "files", "folder": "old", "pattern": "*.zip", "max_age_hours": 720}]}, indent=2), "utf-8"); return s


if __name__ == "__main__":
    for s in (sys.stdout, sys.stderr): s.reconfigure(encoding="utf-8", errors="replace")
    f = build(Path("demo")); page = f.with_name("report.html"); print(words(run(f, page))); print(f"\nReport: {page.resolve()}")
