"""Exported event report: one self-contained HTML file per event.

Usage:
  python3 -m instruqt_analytics.report <event key> [--build internal|shareable] [--log PATH] [--out PATH] [--static]

This is also what the web app's Export menu produces. The file is the app's
interactive Overview page (web/index.html, style.css, app.js inlined) with the
event's data embedded as JSON, so it works offline from a file:// URL with no
server and makes no requests. Two builds:
  internal   sandbox IDs included, plus 5 log lines either side of each failed
             skip (only that sandbox's lines, and the raw lines)
  shareable  anonymise() is applied before embedding: sandbox IDs replaced with
             "Sandbox 1, 2, ..." and no log lines, so nothing identifying is in the file

--static writes the older non-interactive report (SVG drawn in Python) instead.
"""
import argparse
import datetime as dt
import html
import json
import os
import statistics as st

from . import config
from . import sandboxes as sb
from .data import anonymise, event_data, load_event, log_path

WEB = os.path.join(os.path.dirname(__file__), "web")
CONTEXT_LINES = 5


def esc(x):
    return html.escape(str(x))


def fmt_min(m):
    if m is None:
        return "–"
    m = round(m)
    return f"{m // 60} h {m % 60:02d} min" if m >= 60 else f"{m} min"


# ---------- SVG helpers ----------

def bar_chart(items, width=640, unit=""):
    """Horizontal bars. items: [(label, value, tooltip)]. Single series."""
    row_h, gap, left, right = 22, 12, 230, 60
    vmax = max([v for _, v, _ in items] + [1])
    h = len(items) * (row_h + gap)
    out = [f'<svg viewBox="0 0 {width} {h}" role="img" class="chart">']
    for i, (label, v, tip) in enumerate(items):
        y = i * (row_h + gap)
        w = max(2, (width - left - right) * v / vmax)
        out.append(f'<g class="hit"><title>{esc(tip)}</title>'
                   f'<text x="{left - 10}" y="{y + row_h / 2 + 5}" text-anchor="end" class="lbl">{esc(label)}</text>'
                   f'<rect x="{left}" y="{y}" width="{w:.1f}" height="{row_h}" rx="4" class="s1"/>'
                   f'<text x="{left + w + 8:.1f}" y="{y + row_h / 2 + 5}" class="val">{esc(v)}{unit}</text></g>')
    out.append("</svg>")
    return "".join(out)


def dot_chart(groups, width=640):
    """Minutes on each challenge: one dot per sandbox, median tick, time limit dashed."""
    row_h, left, right = 44, 230, 30
    vals = [v for g in groups for v in g["values"]] + [g["limit"] or 0 for g in groups]
    vmax = max(vals + [10]) * 1.05
    plot_w = width - left - right
    h = len(groups) * row_h + 30
    x = lambda v: left + plot_w * v / vmax
    out = [f'<svg viewBox="0 0 {width} {h}" role="img" class="chart">']
    step = 15 if vmax <= 120 else 30
    t = 0
    while t <= vmax:
        out.append(f'<line x1="{x(t):.1f}" x2="{x(t):.1f}" y1="0" y2="{h - 24}" class="grid"/>'
                   f'<text x="{x(t):.1f}" y="{h - 8}" text-anchor="middle" class="axis">{t}</text>')
        t += step
    for i, g in enumerate(groups):
        y = i * row_h + row_h / 2
        out.append(f'<text x="{left - 10}" y="{y + 5}" text-anchor="end" class="lbl">{esc(g["label"])}</text>')
        if g["limit"]:
            out.append(f'<g class="hit"><title>Time limit: {g["limit"]} min</title>'
                       f'<line x1="{x(g["limit"]):.1f}" x2="{x(g["limit"]):.1f}" y1="{y - 16}" y2="{y + 16}" class="limit"/></g>')
        for j, v in enumerate(sorted(g["values"])):
            jit = ((j * 7) % 5 - 2) * 3
            out.append(f'<circle cx="{x(v):.1f}" cy="{y + jit}" r="4" class="dot"><title>{v:.1f} min</title></circle>')
        if g["values"]:
            md = st.median(g["values"])
            out.append(f'<g class="hit"><title>Median {md:.1f} min (n={len(g["values"])})</title>'
                       f'<line x1="{x(md):.1f}" x2="{x(md):.1f}" y1="{y - 14}" y2="{y + 14}" class="median"/></g>')
    out.append("</svg>")
    return "".join(out)


def tz_name(hours, label):
    sign = "+" if hours >= 0 else "−"
    h = abs(hours)
    return f"{label}, UTC{sign}{int(h) if h == int(h) else h}"


def line_chart(series, t0, t1, tz, width=640, height=240, tzlabel=""):
    """Sandboxes over time. series: [(name, cls, [(t, v)])]."""
    left, right, top, bottom = 40, 16, 10, 28
    vmax = max([v for _, _, pts in series for _, v in pts] + [1])
    span = (t1 - t0).total_seconds()
    x = lambda t: left + (width - left - right) * (t - t0).total_seconds() / span
    y = lambda v: top + (height - top - bottom) * (1 - v / vmax)
    out = [f'<svg viewBox="0 0 {width} {height}" role="img" class="chart">']
    for v in range(0, int(vmax) + 1, max(1, int(vmax) // 4 or 1)):
        out.append(f'<line x1="{left}" x2="{width - right}" y1="{y(v):.1f}" y2="{y(v):.1f}" class="grid"/>'
                   f'<text x="{left - 6}" y="{y(v) + 4:.1f}" text-anchor="end" class="axis">{v}</text>')
    tick = t0.replace(minute=0, second=0, microsecond=0) + dt.timedelta(hours=1)
    last_day = None
    while tick < t1:
        lt = tick + tz
        lab = f"{lt:%a %d %b} {lt:%H:%M}" if last_day and lt.date() != last_day else f"{lt:%H:%M}"
        last_day = lt.date()
        out.append(f'<text x="{x(tick):.1f}" y="{height - 8}" text-anchor="middle" class="axis">{lab}</text>')
        tick += dt.timedelta(minutes=30)
    for name, cls, pts in series:
        d = " ".join(f"{'M' if i == 0 else 'L'}{x(t):.1f},{y(v):.1f}" for i, (t, v) in enumerate(pts))
        out.append(f'<path d="{d}" class="line {cls}"/>')
    # hover columns every 10 minutes
    t = t0
    while t < t1:
        vals = ", ".join(f"{n}: {dict(p)[t] if t in dict(p) else ''}" for n, _, p in series)
        out.append(f'<rect x="{x(t):.1f}" y="{top}" width="{max(1, x(t + dt.timedelta(minutes=10)) - x(t)):.1f}" '
                   f'height="{height - top - bottom}" class="col"><title>{(t + tz):%a %d %b %Y, %H:%M} {esc(tzlabel)} · {esc(vals)}</title></rect>')
        t += dt.timedelta(minutes=10)
    out.append("</svg>")
    return "".join(out)


# ---------- report ----------

CSS = """
:root{color-scheme:light;--bg:#fcfcfb;--card:#ffffff;--line:#e4e3df;--text:#0b0b0b;--text2:#52514e;--muted:#7a7974;
--s1:#2a78d6;--s2:#eb6834;--grid:#ecebe7;--warn:#fab219;--crit:#d03b3b}
@media (prefers-color-scheme:dark){:root:not([data-theme="light"]){color-scheme:dark;--bg:#1a1a19;--card:#232322;--line:#383835;
--text:#f0efec;--text2:#c3c2b7;--muted:#9a998f;--s1:#3987e5;--s2:#d95926;--grid:#2e2e2c}}
:root[data-theme="dark"]{color-scheme:dark;--bg:#1a1a19;--card:#232322;--line:#383835;--text:#f0efec;--text2:#c3c2b7;
--muted:#9a998f;--s1:#3987e5;--s2:#d95926;--grid:#2e2e2c}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--text);font:15px/1.5 system-ui,-apple-system,"Segoe UI",sans-serif}
main{max-width:980px;margin:0 auto;padding:32px 16px 64px}
header h1{font-size:26px;line-height:1.2;margin:0 0 4px}header p{margin:0;color:var(--text2)}
.banner{display:inline-block;margin:0 0 14px;padding:3px 10px;border-radius:999px;font-size:12px;font-weight:600;
letter-spacing:.03em;text-transform:uppercase;border:1px solid var(--line);color:var(--text2)}
.banner.internal{border-color:var(--crit);color:var(--crit)}
.tiles{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:12px;margin:24px 0}
.tile{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:14px 16px}
.tile .n{font-size:28px;font-weight:650;line-height:1.1;font-variant-numeric:tabular-nums}
.tile .k{color:var(--text2);font-size:13px;margin-top:4px}
section{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:20px;margin:16px 0}
section h2{font-size:17px;margin:0 0 4px}section .sub{color:var(--text2);margin:0 0 14px;font-size:14px}
.chart{width:100%;height:auto;display:block}
.lbl{fill:var(--text);font-size:13px}.val{fill:var(--text2);font-size:13px;font-variant-numeric:tabular-nums}
.axis{fill:var(--muted);font-size:11px}.grid{stroke:var(--grid);stroke-width:1}
.s1{fill:var(--s1)}.dot{fill:var(--s1);fill-opacity:.55;stroke:var(--card);stroke-width:1}
.median{stroke:var(--text);stroke-width:3;stroke-linecap:round}.limit{stroke:var(--crit);stroke-width:2;stroke-dasharray:4 3}
.line{fill:none;stroke-width:2;stroke-linejoin:round}.line.s1l{stroke:var(--s1)}.line.s2l{stroke:var(--s2)}
.dlabel{font-size:12px;fill:var(--text2)}.col{fill:transparent}.col:hover{fill:var(--grid);fill-opacity:.5}
.hit:hover .s1{fill-opacity:.8}
.key{display:flex;gap:18px;flex-wrap:wrap;font-size:13px;color:var(--text2);margin:0 0 10px}
.key span::before{content:"";display:inline-block;width:14px;height:3px;border-radius:2px;margin-right:6px;vertical-align:middle;background:var(--c)}
table{width:100%;border-collapse:collapse;font-size:13px;font-variant-numeric:tabular-nums}
th,td{text-align:left;padding:6px 8px;border-bottom:1px solid var(--line);vertical-align:top}th{color:var(--text2);font-weight:600}
td.num,th.num{text-align:right}.scroll{overflow-x:auto}
details summary{cursor:pointer;color:var(--text2)}
.note{color:var(--text2);font-size:13px}code{font-size:12px}
.axiscap{color:var(--muted);font-size:12px;text-align:center;margin:4px 0 0}
.defs dt{font-weight:600;margin-top:10px}.defs dd{margin:2px 0 0;color:var(--text2)}
footer{color:var(--muted);font-size:12px;margin-top:24px}
@media print{body{background:#fff}section,.tile{break-inside:avoid}}
"""


def render_static(d, build="internal"):
    """The older non-interactive report (python -m instruqt_analytics.report --static)."""
    if build == "shareable":
        d = anonymise(d)
    ev, S, C = d["event"], d["summary"], d["challenges"]
    tz = dt.timedelta(hours=ev["tz_hours"])
    X = d["sandboxes"]
    if not X:
        raise SystemExit("No sandboxes in the event window.")
    T = lambda s: sb.ts(s)
    lab = lambda c: f"{c['n']}. {c['title']}"
    tiles = [(t["value"], t["label"]) for t in d["tiles"]]
    reached = [(lab(c), c["reached"], f"{lab(c)}: {c['reached']} of {len(X)} reached") for c in C]
    groups = [dict(label=lab(c), limit=c["limit"], values=c["minutes"]) for c in C]
    pts = [(T(p["t"]), p["running"], p["in_use"]) for p in d["timeline"]]
    t0, t1 = pts[0][0], pts[-1][0]
    fail_groups = {}
    for f in d["failed_skips"]:
        k = (f["challenge"], f["exit"], f["output"][:120])
        fail_groups[k] = fail_groups.get(k, 0) + 1
    cname = {c["n"]: lab(c) for c in C}
    tzn = tz_name(ev["tz_hours"], ev["tz_label"])
    d0, d1 = f"{(t0 + tz):%a %d %b %Y}", f"{(t1 + tz):%a %d %b %Y}"
    daycap = d0 if d0 == d1 else f"{d0} to {d1}"
    when = f"{(T(X[0]['start']) + tz):%a %d %b %Y, %H:%M} to {(t1 + tz):%H:%M} {ev['tz_label']}"
    P = []
    P.append(f'<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
             f'<title>{esc(ev["title"])}: lab report</title><style>{CSS}</style></head><body><main>')
    P.append(f'<div class="banner {"internal" if build == "internal" else ""}">'
             f'{"Internal build: contains identifiers, do not send" if build == "internal" else "Shareable build: no identifiers"}</div>')
    P.append(f'<header><h1>{esc(ev["title"])}</h1><p>{esc(ev["track_title"])}</p>'
             f'<p>{esc(when)} · track <code>{esc(ev["track"])}</code></p></header>')
    P.append('<div class="tiles">' + "".join(f'<div class="tile"><div class="n">{esc(n)}</div><div class="k">{esc(k)}</div></div>'
                                          for n, k in tiles) + "</div>")
    P.append(f'<section><h2>How far people got</h2><p class="sub">Sandboxes that reached each challenge (its setup finished), out of {len(X)}.</p>'
             f'{bar_chart(reached)}</section>')
    P.append('<section><h2>Time on each challenge</h2><p class="sub">Minutes from a challenge being ready to passing, skipping or moving on. '
             'One dot per sandbox; dark tick is the median; red dashed line is the time limit. Axis in minutes.</p>'
             f'{dot_chart(groups)}</section>')
    P.append('<section><h2>Sandboxes over time</h2><p class="sub">Running sandboxes against sandboxes whose participant has not yet made '
             'their last action. The gap between the lines is time paid for after the last Check, Skip or Next (an upper bound: '
             'reading without clicking also counts as idle).</p>'
             '<div class="key"><span style="--c:var(--s1)">Running</span><span style="--c:var(--s2)">Before last action</span></div>'
             f'{line_chart([("Running", "s1l", [(t, r) for t, r, _ in pts]), ("Before last action", "s2l", [(t, u) for t, _, u in pts])], t0, t1, tz, tzlabel=tzn)}'
             f'<p class="axiscap">{esc(daycap)} · times in {esc(tzn)}</p>'
             f'<p class="note">{S["idle_hours"]:.1f} of {S["hours"]:.1f} sandbox hours ({100 * S["idle_share"]:.0f}%) came after each sandbox\'s last action.</p></section>')
    P.append('<section><h2>Per challenge</h2><div class="scroll"><table><tr><th>Challenge</th><th class="num">Reached</th>'
             '<th class="num">Passed</th><th class="num">Skipped</th><th class="num">Failed skips</th><th class="num">Checks run</th>'
             '<th class="num">Median min</th><th class="num">Limit min</th></tr>' +
             "".join(f'<tr><td>{esc(lab(c))}</td>' + "".join(f'<td class="num">{esc("–" if c[k] is None else c[k])}</td>' for k in
                     ("reached", "passed", "skipped", "skip_failed", "checks", "median", "limit")) + "</tr>" for c in C) +
             '</table></div><p class="note">Passed and skipped overlap: Instruqt runs the Check after a successful Skip.</p></section>')
    if fail_groups:
        P.append('<section><h2>Failed skips</h2><p class="sub">Solve scripts that exited with an error, grouped by the last line they printed.</p>'
                 '<div class="scroll"><table><tr><th>Challenge</th><th>Exit code</th><th>Last output</th><th class="num">Count</th></tr>' +
                 "".join(f'<tr><td>{esc(cname.get(c, "?"))}</td><td>{esc(x)}</td><td><code>{esc(o)}</code></td><td class="num">{n}</td></tr>'
                         for (c, x, o), n in sorted(fail_groups.items(), key=lambda kv: -kv[1])) + "</table></div></section>")
    P.append(f'<section><details><summary><strong>All {len(X)} sandboxes</strong></summary><div class="scroll"><table>'
             '<tr><th>Sandbox</th><th>Started</th><th class="num">Alive</th><th class="num">Boot</th><th class="num">Furthest</th>'
             '<th>Finished</th><th class="num">Idle at end</th></tr>' +
             "".join(f'<tr><td>{esc(x["id"])}</td><td>{(T(x["start"]) + tz):%H:%M}</td><td class="num">{fmt_min(x["alive_min"])}</td>'
                     f'<td class="num">{fmt_min(x["boot_s"] / 60) if x["boot_s"] is not None else "–"}</td>'
                     f'<td class="num">{x["furthest"]}</td><td>{"Yes" if x["finished"] else ""}</td>'
                     f'<td class="num">{fmt_min(x["idle_min"])}</td></tr>' for x in X) +
             "</table></div></details></section>")
    P.append('<section><h2>How these numbers are worked out</h2><dl class="defs">' +
             "".join(f'<dt>{esc(t["value"])} {esc(t["label"])}</dt><dd>{esc(t["info"])}</dd>' for t in d["tiles"]) +
             '</dl></section>')
    P.append(f'<footer>Built {esc(d["built"])} from <code>{esc(ev["log_file"])}</code> by instruqt-analytics. '
             f'Cohort: sandboxes whose first log entry falls between {esc(ev["start"])} and {esc(ev["end"])}. '
             f'Hours are measured from first to last log entry per sandbox, slightly below what Instruqt counts. Dollar figures use the average price per hour of the pot this event draws from (allocation, not cash): hours inside a prepaid pot cost nothing extra.'
             f'{" Built while the log pull was still running." if ev.get("partial") else ""}</footer>')
    P.append("</main></body></html>")
    return "".join(P)


# ---------- interactive export ----------

def add_log_context(d, root=".", n=CONTEXT_LINES, log=None):
    """Attach f["ctx"] = {"sandbox": [...], "raw": [...]} to each failed skip: n lines either
    side of the failure, only that sandbox's lines and all lines. One pass over the log.
    Same output as data.log_context(), without re-reading the file for every failure."""
    fails = [f for f in d["failed_skips"] if f.get("line")]
    if not fails:
        return d
    try:
        p = log or log_path(d["event"]["log_file"], root)
    except FileNotFoundError:
        return d
    with open(p, errors="replace") as fh:
        lines = [x.rstrip("\n") for x in fh]
    for f in fails:
        i, tag = f["line"] - 1, f" {f['sandbox']} "
        raw = [[k + 1, lines[k]] for k in range(max(0, i - n), min(len(lines), i + n + 1))]
        before, k = [], i - 1
        while k >= 0 and len(before) < n:
            if tag in lines[k]:
                before.insert(0, [k + 1, lines[k]])
            k -= 1
        after, k = [], i + 1
        while k < len(lines) and len(after) < n:
            if tag in lines[k]:
                after.append([k + 1, lines[k]])
            k += 1
        hit = [[i + 1, lines[i]]] if i < len(lines) and tag in lines[i] else []
        f["ctx"] = dict(sandbox=before + hit + after, raw=raw)
    return d


def _read(name):
    with open(os.path.join(WEB, name), encoding="utf-8") as fh:
        return fh.read()


def _swap(s, old, new):
    if s.count(old) != 1:
        raise RuntimeError(f"web/index.html changed: expected one {old!r}")
    return s.replace(old, new)


def render(d, build="internal", root=".", log=None):
    """Interactive, self-contained report: the app's Overview with the data embedded."""
    if build not in ("internal", "shareable"):
        raise ValueError(build)
    if build == "shareable":
        ids = {x["id"] for x in d["sandboxes"]} | {x["id"] for x in d.get("excluded") or []}
        d = anonymise(d)  # copies; drops failed-skip line numbers, so no log context is added
    else:
        d = add_log_context(json.loads(json.dumps(d)), root, log=log)  # copy: never touch the app's cache
    js, css, page = _read("app.js"), _read("style.css"), config.apply_branding(_read("index.html"), root)
    if "</script" in js.lower() or "</style" in css.lower():
        raise RuntimeError("app.js or style.css cannot be inlined as is")
    blob = json.dumps(dict(build=build, d=d), ensure_ascii=False, separators=(",", ":"))
    blob = blob.replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")
    page = _swap(page, "<title>Instruqt analytics</title>", f"<title>{esc(d['event']['title'])}: lab report</title>")
    page = _swap(page, '<link rel="stylesheet" href="/static/style.css">', f"<style>\n{css}</style>")
    page = _swap(page, '<script src="/static/app.js"></script>',
                 f'<script type="application/json" id="data">{blob}</script>\n<script>\n{js}</script>')
    if build == "shareable":
        leaked = sorted(i for i in ids if i in page)
        if leaked:  # never write a shareable file that still names a sandbox
            raise RuntimeError(f"shareable build still contains {len(leaked)} sandbox ID(s), e.g. {leaked[0]}")
    return page


def build(ev, log=None, build="internal", root=".", static=False):
    d = event_data(ev, root, log)
    return render_static(d, build) if static else render(d, build, root, log)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("event")
    ap.add_argument("--build", choices=["internal", "shareable"], default="internal")
    ap.add_argument("--log")
    ap.add_argument("--out")
    ap.add_argument("--static", action="store_true", help="write the older non-interactive report")
    o = ap.parse_args()
    ev = load_event(o.event)
    out = o.out or f"reports/{ev['key']}_{o.build}{'_static' if o.static else ''}.html"
    with open(out, "w", encoding="utf-8") as fh:
        fh.write(build(ev, o.log, o.build, static=o.static))
    print("wrote", out, f"({os.path.getsize(out) / 1024:.0f} KB)")


if __name__ == "__main__":
    main()
