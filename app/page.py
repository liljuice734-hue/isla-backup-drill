"""The report as one page that can be printed and kept."""
from datetime import datetime
from html import escape as e
from .drill import Result, n, span

WORD = {"ok": "Works", "look": "Look at this", "no": "Can't be trusted"}; MARK = {"ok": "✓", "look": "?", "no": "!"}
CSS = """:root{--ink:#1f2420;--soft:#5d665f;--line:#d8ddd8;--ok:#1b6b3a;--look:#8a5a00;--no:#a3231b;font:17px/1.5 "Segoe UI",system-ui,Roboto,sans-serif;color:var(--ink);background:#fff}*{box-sizing:border-box}body{max-width:56rem;margin:0 auto;padding:2.5rem 1.2rem 4rem}h1{font-size:2rem;line-height:1.2;margin:0 0 1.5rem}h2{font-size:1.25rem;margin:0}p{margin:0 0 .6rem}.soft,small{color:var(--soft)}section{border-top:3px solid var(--ink);padding:1rem 0 1.6rem;break-inside:avoid}.top{display:flex;flex-wrap:wrap;justify-content:space-between;gap:.2rem 1rem;align-items:baseline}.state{font-weight:700}.ok{color:var(--ok)}.look{color:var(--look)}.no{color:var(--no)}ul{list-style:none;margin:.7rem 0 0;padding:0}li{display:grid;grid-template-columns:1.6rem 9.5rem 1fr;gap:0 .6rem;border-top:1px solid var(--line);padding:.5rem 0}li b{text-align:center}small{display:block;overflow-wrap:anywhere}table{width:100%;border-collapse:collapse}th,td{text-align:left;padding:.45rem .6rem .45rem 0;border-bottom:1px solid var(--line)}@media(max-width:560px){li{grid-template-columns:1.6rem 1fr}li span:last-child{grid-column:2}}@media print{@page{margin:16mm}body{padding:0}}"""


def headline(all: list[Result]) -> str:
    bad, look = (sum(r.state == s for r in all) for s in ("no", "look"))
    if bad: return f"{bad} of {n(len(all), 'backup')} can't be trusted"
    return "All backups could be restored" + (f", {look} {'needs' if look == 1 else 'need'} a look" if look else "") if len(all) > 1 else "The backup could be restored" + (", but look at the notes" if look else "")


def page(title: str, all: list[Result], history: list[dict], now: datetime) -> str:
    at = lambda t: f"{t.day} {t:%B %Y at %H:%M}"; size = lambda b: f"{b / 1e9:.1f} GB" if b >= 1e9 else f"{b / 1e6:.1f} MB" if b >= 1e6 else f"{max(1, round(b / 1000))} KB"
    def one(r: Result): return f'<section><div class="top"><h2>{e(r.name)}</h2><span class="state {r.state}">{WORD[r.state]}</span></div>' + (f'<small>{e(r.file)}, {size(r.size)}, made on {at(datetime.fromtimestamp(r.made).astimezone())}</small><small>Fingerprint {r.mark[:16]}</small>' if r.file else "") + "<ul>" + "".join(f'<li><b class="{s}" aria-hidden="true">{MARK[s]}</b><span>{e(w)}</span><span>{e(t)}</span></li>' for s, w, t in r.steps) + "</ul></section>"
    past = "".join(f'<tr><td>{e(at(datetime.fromtimestamp(h["at"]).astimezone()))}</td><td>{sum(x["state"] != "no" for x in h["backups"].values())} of {len(h["backups"])} restored</td></tr>' for h in reversed(history[-10:]))
    return f'<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><meta http-equiv="Content-Security-Policy" content="default-src \'none\'; style-src \'unsafe-inline\'"><title>{e(title)}: backup drill</title><style>{CSS}</style></head><body><p class="soft">{e(title)}, backup drill on {at(now)}</p><h1>{headline(all)}</h1>{"".join(one(r) for r in sorted(all, key=lambda r: ("no", "look", "ok").index(r.state)))}' + (f"<section><h2>Earlier drills</h2><table>{past}</table></section>" if past else "") + '<p class="soft">Each backup was restored into an empty folder, tested there, and the copy was deleted. The backups themselves were only read. A drill shows that this copy works today. It does not show that every entry in it is right.</p></body></html>'


def words(all: list[Result]) -> str: return "\n".join([headline(all), *(line for r in sorted(all, key=lambda r: ("no", "look", "ok").index(r.state)) for line in ["", f"{r.name}: {WORD[r.state]}" + (f" ({r.file}, {span(r.seconds)})" if r.seconds is not None else ""), *(f"  {MARK[s]} {w}: {t}" for s, w, t in r.steps)])])
