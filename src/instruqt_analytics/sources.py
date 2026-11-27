"""Log sources other than our own pulls: an optional CTF leaderboard's recorded runs.

A leaderboard repo (one that scores Instruqt CTFs from the live log) keeps a copy of the log for
each CTF it scored, in three places:

  reports/<run>/log.txt   saved `instruqt track logs` output (same line format as ours)
  runs/<run>/log.txt      the same, for runs saved from the live board
  ctf.db                  SQLite, table `log` (ctf, t, p, s, m): every line the
                          board streamed, per CTF slug

This module lists those runs and exports one as a CLI-format log that
sandboxes.read_cli reads. The repo is never written to: ctf.db is copied to a
temporary folder and the copy opened read-only (sqlite URI with mode=ro).

Where the repo is: $INSTRUQT_LEADERBOARD, else `leaderboard.path` in
config/sources.yaml. With neither set, this module has nothing to read.

Exports go to data/imports/ by default, not data/logs/: team pots add up every
file in data/logs, so a leaderboard copy of a window we also pulled would count
its hours twice. Point an event's `log:` at the exported file to use it.

Usage (from the repo root):
  PYTHONPATH=src python3 -m instruqt_analytics.sources list
  PYTHONPATH=src python3 -m instruqt_analytics.sources show <run>
  PYTHONPATH=src python3 -m instruqt_analytics.sources import <run> [--to DIR]
  PYTHONPATH=src python3 -m instruqt_analytics.sources compare <run> [our log]

<run> is an id from `list`: reports/<name>, runs/<name> or db/<slug>.
"""
import collections
import glob
import json
import os
import re
import shutil
import sqlite3
import sys
import tempfile
from pathlib import Path

from . import config

IMPORT_DIR = "data/imports"
# The leaderboard's own line pattern (ctf_report.LINE), plus ANSI stripping.
LINE = re.compile(r"^(\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d)(?:\.\d+)?Z\s+(\S+)\s+([A-Z]+):\s?(.*)$")
ANSI = re.compile(r"\x1b\[[0-9;]*m")
WORKDIR = re.compile(r"/terraform/([a-z0-9]+)/")


# ---------- where things are ----------

def leaderboard_path(root="."):
    p = os.environ.get("INSTRUQT_LEADERBOARD")
    if not p:
        cfg = os.path.join(root, "config/sources.yaml")
        d = config.read(cfg) if os.path.exists(cfg) else {}
        p = ((d or {}).get("leaderboard") or {}).get("path")
    if not p:
        raise FileNotFoundError("No leaderboard repo configured (set INSTRUQT_LEADERBOARD or leaderboard.path in config/sources.yaml)")
    return Path(os.path.expanduser(str(p)))


def _connect_ro(db):
    """Read-only connection to a snapshot of ctf.db.

    Even a mode=ro connection rewrites the -shm (WAL index) file next to a WAL
    database, so the database and its -wal file are copied to a temporary
    folder first and the copy is opened with mode=ro. Nothing in the
    leaderboard repo is opened for writing.
    """
    tmp = tempfile.mkdtemp(prefix="leaderboard-db-")
    copy = Path(tmp) / "ctf.db"
    shutil.copyfile(db, copy)
    if Path(str(db) + "-wal").is_file():
        shutil.copyfile(str(db) + "-wal", str(copy) + "-wal")
    conn = sqlite3.connect(copy.as_uri() + "?mode=ro", uri=True)
    conn.execute("SELECT 1 FROM sqlite_master LIMIT 1")
    return _Closing(conn, tmp)


class _Closing:
    """A connection that removes its snapshot folder when closed."""

    def __init__(self, conn, tmp):
        self.conn, self.tmp = conn, tmp

    def execute(self, *a):
        return self.conn.execute(*a)

    def close(self):
        self.conn.close()
        shutil.rmtree(self.tmp, ignore_errors=True)


def track_ids(root="."):
    """Instruqt track id -> track slug, from config/tracks/*.yaml."""
    out = {}
    for f in glob.glob(os.path.join(root, "config/tracks/*.yaml")):
        t = config.read(f) or {}
        if t.get("track_id"):
            out[str(t["track_id"])] = str(t.get("slug") or Path(f).stem)
    return out


# ---------- reading ----------

def parse_text(text):
    """Entries ({t, p, s, m}) from saved CLI output or an Instruqt JSON log export, as the leaderboard reads them."""
    if text.lstrip().startswith("{"):
        out = []
        for e in json.loads(text).get("entries", []):
            pid = e.get("sandboxId") or (e.get("payload") or {}).get("participant_id", "")
            out.append(dict(t=e["timestamp"][:19] + "Z", p=pid, s=e.get("severity", "INFO").replace("SEVERITY_", ""),
                            m=e.get("message", "")))
        return out
    out = []
    for line in text.splitlines():
        m = LINE.match(ANSI.sub("", line).strip())
        if m:
            out.append(dict(t=m[1] + "Z", p=m[2], s=m[3], m=m[4]))
    return out


def read_run(run, root="."):
    """All entries of a run, in time order."""
    lb = leaderboard_path(root)
    kind, _, name = run.partition("/")
    if kind in ("reports", "runs"):
        p = lb / kind / name / "log.txt"
        if not p.is_file():
            raise FileNotFoundError(p)
        entries = parse_text(p.read_text(errors="replace"))
    elif kind == "db":
        conn = _connect_ro(lb / "ctf.db")
        try:
            entries = [dict(t=t, p=p, s=s, m=m) for t, p, s, m in conn.execute(
                "SELECT t, p, s, m FROM log WHERE ctf = ? ORDER BY t, rowid", (name,))]
        finally:
            conn.close()
        if not entries:
            raise KeyError(f"No log lines for CTF {name!r} in ctf.db")
    else:
        raise ValueError(f"Unknown run {run!r}: use reports/<name>, runs/<name> or db/<slug>")
    entries.sort(key=lambda e: e["t"])  # stable: keeps file order within a second
    return entries


def _track_of(entries, ids):
    seen = collections.Counter()
    for e in entries:
        m = WORKDIR.search(e["m"])
        if m:
            seen[m[1]] += 1
    tid = seen.most_common(1)[0][0] if seen else None
    return tid, ids.get(tid) if tid else None


def summary(run, entries, ids, extra=None):
    tid, slug = _track_of(entries, ids)
    d = dict(id=run, lines=len(entries), sandboxes=len({e["p"] for e in entries}),
             first=entries[0]["t"] if entries else None, last=entries[-1]["t"] if entries else None,
             track_id=tid, track=slug)
    d.update(extra or {})
    return d


def list_runs(root="."):
    """Every run the leaderboard repo holds a log for."""
    lb = leaderboard_path(root)
    if not lb.is_dir():
        raise FileNotFoundError(f"Leaderboard repo not found at {lb} (set INSTRUQT_LEADERBOARD or config/sources.yaml)")
    ids = track_ids(root)
    out = []
    for kind in ("reports", "runs"):
        for p in sorted((lb / kind).glob("*/log.txt")):
            run = f"{kind}/{p.parent.name}"
            out.append(summary(run, read_run(run, root), ids, dict(source=str(p.relative_to(lb)))))
    db = lb / "ctf.db"
    if db.is_file():
        conn = _connect_ro(db)
        try:
            cfgs = {s: json.loads(c) for s, c in conn.execute("SELECT slug, config FROM ctfs")}
            slugs = [r[0] for r in conn.execute("SELECT DISTINCT ctf FROM log ORDER BY ctf")]
        finally:
            conn.close()
        for s in slugs:
            cfg = cfgs.get(s, {})
            out.append(summary(f"db/{s}", read_run(f"db/{s}", root), ids, dict(
                source="ctf.db", title=cfg.get("title"), mode=cfg.get("mode"), since=cfg.get("since"),
                configured_track=cfg.get("track"))))
    return out


# ---------- writing ----------

def to_cli(entries, header=None):
    """Lines in `instruqt track logs` format: TIMESTAMP SANDBOX SEVERITY: message."""
    lines = [f"==> {header}"] if header else []
    lines += [f"{e['t']} {e['p']} {e['s']}: {e['m']}" for e in entries if e["p"]]
    return "\n".join(lines) + "\n"


def import_run(run, out_dir=IMPORT_DIR, root="."):
    """Write a run's log as a CLI-format file; returns its path (relative to root)."""
    entries = read_run(run, root)
    if not entries:
        raise ValueError(f"{run} has no log lines")
    _, slug = _track_of(entries, track_ids(root))
    name = "{}_{}_{}_leaderboard-{}.log".format(slug or "unknown-track", entries[0]["t"][:10], entries[-1]["t"][:10],
                                                 run.replace("/", "-"))
    rel = os.path.join(out_dir, name)
    os.makedirs(os.path.join(root, out_dir), exist_ok=True)
    with open(os.path.join(root, rel), "w") as f:
        f.write(to_cli(entries, f"Imported from the leaderboard: {run} ({leaderboard_path(root)})"))
    return rel


# ---------- comparing with our pulls ----------

def _our_log(slug, root="."):
    cands = sorted(glob.glob(os.path.join(root, "data/logs", f"{slug}_*.log")))
    return cands[-1] if cands else None


def compare(run, log=None, root="."):
    """Entry counts for the run's time span: the leaderboard's copy against one of our logs.

    Counts every line in [first, last] of the run, then only the run's sandboxes,
    then distinct (time, sandbox, message), which is how ctf.db stores lines
    (trailing spaces ignored, as the leaderboard strips them).
    """
    from . import sandboxes as sb
    theirs = read_run(run, root)
    _, slug = _track_of(theirs, track_ids(root))
    log = log or (slug and _our_log(slug, root))
    if not log:
        raise FileNotFoundError(f"No log in data/logs for track {slug!r}; pass one")
    lo, hi = theirs[0]["t"], theirs[-1]["t"]
    ours = [dict(t=e["ts"][:19] + "Z", p=e["sandbox"], s=e["severity"], m=e["message"])
            for e in sb.read_cli(log) if lo <= e["ts"][:19] + "Z" <= hi]
    boxes = {e["p"] for e in theirs}
    ours_b = [e for e in ours if e["p"] in boxes]
    key = lambda e: (e["t"], e["p"], e["m"].rstrip())  # the leaderboard strips trailing spaces
    k_t, k_o = collections.Counter(map(key, theirs)), collections.Counter(map(key, ours_b))
    only_t, only_o = set(k_t) - set(k_o), set(k_o) - set(k_t)
    per_box = []
    for b in sorted(boxes | {e["p"] for e in ours}):
        a, c = sum(e["p"] == b for e in theirs), sum(e["p"] == b for e in ours)
        if a != c:
            per_box.append((b, a, c))
    return dict(run=run, log=os.path.relpath(log, root), first=lo, last=hi,
                leaderboard_lines=len(theirs), our_lines=len(ours), our_lines_same_sandboxes=len(ours_b),
                leaderboard_sandboxes=len(boxes), our_sandboxes=len({e["p"] for e in ours}),
                leaderboard_distinct=len(k_t), our_distinct=len(k_o),
                only_in_leaderboard=len(only_t), only_in_ours=len(only_o),
                sandboxes_that_differ=per_box)


# ---------- command line ----------

def main(argv):
    if not argv or argv[0] not in ("list", "show", "import", "compare"):
        sys.exit(__doc__)
    cmd, args = argv[0], argv[1:]
    if cmd == "list":
        print(f"Leaderboard: {leaderboard_path()}")
        for r in list_runs():
            print(f"{r['id']:<36} {r['lines']:>6} lines {r['sandboxes']:>4} sandboxes  {r['first']} to {r['last']}  "
                  f"{r['track'] or r['track_id'] or '?'}")
    elif cmd == "show" and args:
        e = read_run(args[0])
        print(json.dumps(summary(args[0], e, track_ids()), indent=2))
    elif cmd == "import" and args:
        out = args[args.index("--to") + 1] if "--to" in args else IMPORT_DIR
        print(import_run(args[0], out))
    elif cmd == "compare" and args:
        print(json.dumps(compare(args[0], args[1] if len(args) > 1 else None), indent=2))
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main(sys.argv[1:])
