# Isla Backup Drill

Many backups are only found to be broken on the day they are needed. This tool restores the newest backups into a separate place, tests what comes out, and says which ones can be trusted.

This is a demo project by IslaTech. The business and its backups in the demo are invented.

## What it does

- Takes the newest backup in each folder and checks its age
- Restores it into an empty folder and measures the time. The backup itself is only read
- For SQLite databases: looks for damage, counts the rows, and checks that the newest entry is recent. This finds the backup that ran every night but saved an empty or an old database
- For files in `.zip`, `.tar`, `.tar.gz` or `.gz`: reads every byte back, and checks needed files and fingerprints
- Compares with the last good drill and names large losses
- Can run your own test on the restored copy
- Writes a page to print and keep

## Try it

Needs Python 3.12. Nothing else has to be installed.

```powershell
py -3.12 demo.py
```

Three of the five backups in the demo are bad, each in another way.

## Use it

1. Copy `drill.example.json` to `drill.json` and change it.
2. Run:

```powershell
py -3.12 -m app.main drill.json --html report.html
```

| Setting | Meaning |
| --- | --- |
| `max_age_hours` | How old the newest backup may be |
| `back_within_minutes` | How long restoring may take |
| `tables`, `fresh` | The least rows for each table, and how new the newest entry must be |
| `needs`, `min_files` | Files that must be there, and how many at least |
| `try` | A program of your own, such as `["python", "C:/shop/check.py", "{folder}"]`. It runs on this computer, so use only programs you trust |

It ends with code 1 when a backup can't be trusted, so a weekly scheduled task can notice it. Results are kept in `drill-history.json`.

## Good to know

- A drill shows that this copy works today. It does not show that every entry in it is right.
- If the backup lies on the same disk as the original, both can be lost together. The drill can't see that.
- Restored data lies in the temporary folder during the drill and is then deleted. It is not wiped in a special way.
- It does not open backups with a password, and it does not restore PostgreSQL or MySQL. A dump in `.gz` is only checked for damage.
- The time is measured on this computer. A real emergency takes longer, because people have to find and decide things.

## Tests

```powershell
py -3.12 -m pip install -r requirements-dev.txt
py -3.12 -m pytest
```
