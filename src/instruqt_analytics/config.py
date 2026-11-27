"""Reads the YAML files in config/.

  config/events.yaml        events (track, window, time zone, log file)
  config/pulls.yaml         log pulls for scripts/pull-logs.sh
  config/tracks/<slug>.yaml challenge titles and time limits
  config/team-pots.yaml     team pots: contract hours, terms and dashboard readings

Also a tiny command line for scripts/pull-logs.sh, which can't read YAML:
  python3 -m instruqt_analytics.config pulls config/pulls.yaml   -> track<TAB>start<TAB>end lines
"""
import datetime as dt
import os
import sys

import yaml


def _utc(v):
    """YAML turns timestamps into datetimes; we keep them as ISO strings with Z."""
    if isinstance(v, dt.datetime):
        v = v.astimezone(dt.timezone.utc) if v.tzinfo else v
        return v.strftime("%Y-%m-%dT%H:%M:%SZ")
    return str(v) if v is not None else ""


def read(path):
    with open(path) as f:
        return yaml.safe_load(f)


def events(root="."):
    out = []
    for e in read(os.path.join(root, "config/events.yaml")) or []:
        tz = e.get("timezone") or {}
        out.append(dict(key=str(e["key"]), track=str(e["track"]), title=str(e.get("title") or e["key"]),
                        start=_utc(e["start"]), end=_utc(e["end"]), tz_label=str(tz.get("label", "UTC")),
                        tz_hours=float(tz.get("offset_hours", 0)), log=str(e["log"]),
                        team_pot=str(e["team_pot"]) if e.get("team_pot") else None,
                        session_start=_utc((e.get("session") or {}).get("start")) or None,
                        session_end=_utc((e.get("session") or {}).get("end")) or None))
        # Facilitator, presenter and test sandboxes: left out of the event's numbers.
        ex = [x if isinstance(x, dict) else {"id": x} for x in e.get("exclude_sandboxes") or []]
        out[-1]["exclude"] = [str(x["id"]) for x in ex]
        out[-1]["exclude_reasons"] = {str(x["id"]): str(x.get("reason") or "") for x in ex}
    return out


def track(slug, root="."):
    p = os.path.join(root, "config/tracks", slug + ".yaml")
    if not os.path.exists(p):
        return None
    t = read(p) or {}
    for c in t.get("challenges", []):
        c["id"] = str(c["id"])
    return t


def _strs(d, keys=("start", "end", "date")):
    for k in keys:
        if k in d and d[k] is not None:
            d[k] = str(d[k])
    return d


def team_pots(root="."):
    p = os.path.join(root, "config/team-pots.yaml")
    d = read(p) if os.path.exists(p) else {}
    for pot in d.get("pots", []):
        _strs(pot)
        pot["readings"] = sorted((_strs(r) for r in pot.get("readings") or []), key=lambda r: r["date"], reverse=True)
    return d


def team_pot(key, root="."):
    d = team_pots(root)
    key = key or d.get("default_pot")
    for pot in d.get("pots", []):
        if pot.get("key") == key:
            return pot
    return {"key": key or "unknown", "name": key or "Unknown", "track_hours": None, "hot_start_hours": None}


def branding(root="."):
    """Optional config/branding.yaml: {name, logo, mark}, with logo and mark read from their SVG files."""
    p = os.path.join(root, "config/branding.yaml")
    d = (read(p) if os.path.exists(p) else None) or {}
    out = {"name": str(d.get("name") or "")}
    for k in ("logo", "mark"):
        if d.get(k):
            with open(os.path.join(root, str(d[k])), encoding="utf-8") as f:
                out[k] = f.read().strip()
    return out


def apply_branding(page, root="."):
    """Fill the <!--brand:X-->...<!--/brand:X--> slots in web/index.html; unset ones keep their defaults."""
    import html
    import re
    b = branding(root)
    vals = {"logo": b.get("logo"), "mark": b.get("mark"), "name": html.escape(b["name"]) if b["name"] else None}
    for k, v in vals.items():
        if v:
            page = re.sub(rf"<!--brand:{k}-->.*?<!--/brand:{k}-->", lambda m: v, page, count=1, flags=re.S)
    return page


def pulls(path):
    return [dict(track=str(p["track"]), start=_utc(p["start"]), end=_utc(p.get("end")), note=p.get("note", ""))
            for p in read(path) or []]


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "pulls":
        for p in pulls(sys.argv[2]):
            print(f"{p['track']}\t{p['start']}\t{p['end']}")
    else:
        sys.exit(__doc__)
