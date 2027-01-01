"""Puts a backup back into an empty folder. It reads the backup and never changes it."""
import gzip, shutil, tarfile, zipfile, zlib
from pathlib import Path, PurePosixPath, PureWindowsPath

ENDS = (".zip", ".tar.gz", ".tgz", ".tar", ".gz")


class Broken(Exception): "The backup can't be restored. The text says why."


def safe(folder: Path, name: str) -> Path:
    """A name inside an archive must stay inside the folder."""
    w = PureWindowsPath(name); p = PurePosixPath(name.replace("\\", "/"))
    if p.is_absolute() or w.drive or w.root or ".." in p.parts or ":" in name: raise Broken(f'It holds a file with an unsafe name: "{name[:80]}"')
    return folder / p


def pour(src, to: Path, left: int) -> int:
    to.parent.mkdir(parents=True, exist_ok=True); n = 0
    with open(to, "xb") as out:
        while part := src.read(1 << 20):
            n += len(part)
            if n > left: raise Broken("It is larger than the limit in the settings (max_gb), or larger than the free space")
            out.write(part)
    return n


def unpack(backup: Path, folder: Path, limit: int) -> list[Path]:
    """Returns the restored files. "limit" is the most bytes that may be written."""
    folder.mkdir(parents=True, exist_ok=True); limit = min(limit, shutil.disk_usage(folder).free - (200 << 20)); name, out = backup.name.lower(), []
    try:
        if name.endswith(".zip"):
            with zipfile.ZipFile(backup) as z:
                for i in z.infolist():
                    if i.is_dir(): continue
                    if i.flag_bits & 1: raise Broken("It is locked with a password. Restore it by hand, or store the key where the drill can use it")
                    to = safe(folder, i.filename)
                    with z.open(i) as src: limit -= pour(src, to, limit); out.append(to)
        elif name.endswith((".tar", ".tar.gz", ".tgz")):
            with tarfile.open(backup) as t:
                for i in t:
                    if i.isdir(): continue
                    if not i.isfile(): raise Broken(f'It holds a link or a special file, which this drill does not restore: "{i.name[:80]}"')
                    to = safe(folder, i.name); src = t.extractfile(i); limit -= pour(src, to, limit); out.append(to)
                    if to.stat().st_size != i.size: raise Broken(f"{i.name} is cut off")
                if name.endswith("gz"):  # the check number of gzip stands at the very end
                    with gzip.open(backup) as g:
                        while g.read(1 << 20): pass
        elif name.endswith(".gz"):
            to = folder / backup.name[:-3]
            with gzip.open(backup) as src: pour(src, to, limit); out.append(to)
        else:
            to = folder / backup.name
            with open(backup, "rb") as src: pour(src, to, limit); out.append(to)
    except FileExistsError as e: raise Broken(f"Two files in it have the same name: {Path(e.filename).name}")
    except (zipfile.BadZipFile, tarfile.TarError, gzip.BadGzipFile, zlib.error, EOFError, NotImplementedError) as e: raise Broken(f"It is damaged: {str(e)[:150] or type(e).__name__}")
    return out
