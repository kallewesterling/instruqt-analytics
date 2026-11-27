"""Per-sandbox table from Instruqt logs.

Reads either log format:
  - a browser export: gzipped JSONL, one entry per line, with participant,
    challenge, action and invite fields in `payload`;
  - a CLI capture: `instruqt track logs ... > file.log`, one line per entry,
    `TIMESTAMP SANDBOX SEVERITY: message`. The CLI drops participant, challenge,
    action and invite, so challenge is inferred from the "Executing action"
    lines, and participant and invite are left blank.

Usage: python3 -m instruqt_analytics.sandboxes <log file> <out.csv>

Challenge positions come from the order challenges are set up in the logs.
"""
import collections
import csv
import datetime as dt
import gzip
import json
import re
import sys

CLI_LINE = re.compile(r"^(\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d+)?Z) (\S+) ([A-Z]+): ?(.*)$")
ACTION_FOR = re.compile(r"^Executing action: (\w+) for challenge: (\w+)")


def ts(s):
    s = s.rstrip("Z")
    a, _, b = s.partition(".")
    return dt.datetime.fromisoformat(a + "." + (b[:6] or "0").ljust(6, "0"))


def is_script_output(m):
    c = m.find(": ")
    if c <= 0:
        return False
    head = m[:c]
    return all(ch.isalnum() or ch in "_.-" for ch in head) and not head.endswith(" failed")


def read_jsonl(path):
    with gzip.open(path, "rt") if path.endswith(".gz") else open(path) as f:
        rows = [json.loads(line) for line in f if line.strip()]
    rows.sort(key=lambda x: x["timestamp"])
    for x in rows:
        p = x.get("payload") or {}
        yield dict(ts=x["timestamp"], sandbox=x.get("sandboxId"), severity=x["severity"].replace("SEVERITY_", ""),
                   message=x["message"], challenge=p.get("challenge"), participant=p.get("participant_id"),
                   invite=p.get("invite_id"), invite_name=p.get("share_name"), line=None)


def read_cli(path):
    with open(path, errors="replace") as f:
        for n, line in enumerate(f, 1):
            m = CLI_LINE.match(line.rstrip("\n"))
            if m:  # header lines ("==> ...") and anything else are skipped
                yield dict(ts=m[1], sandbox=m[2], severity=m[3], message=m[4], challenge=None,
                           participant=None, invite=None, invite_name=None, line=n)


def read_any(path):
    if path.endswith(".gz") or path.endswith(".jsonl"):
        return read_jsonl(path)
    return read_cli(path)


def infer_challenges(events):
    """Fill in `challenge` for CLI entries from the preceding "Executing action" line."""
    ctx = {}
    for e in events:
        if e["challenge"] is None:
            m = ACTION_FOR.match(e["message"])
            if m:
                ctx[e["sandbox"]] = (m[1], m[2])
                e["challenge"] = m[2]
            elif e["message"] == "executing track lifecycle script":
                ctx[e["sandbox"]] = None
            elif e["message"].startswith("All scripts completed for action: "):
                c = ctx.get(e["sandbox"])
                if c and c[0] == e["message"].rsplit(" ", 1)[1]:
                    e["challenge"] = c[1]
        yield e


def challenge_order(events):
    """Position of each challenge, from the order sandboxes set them up."""
    seen = collections.defaultdict(list)
    for e in events:
        m = ACTION_FOR.match(e["message"])
        if m and m[1] == "setup" and m[2] not in seen[e["sandbox"]]:
            seen[e["sandbox"]].append(m[2])
    ranks = collections.defaultdict(list)
    for order in seen.values():
        for i, c in enumerate(order):
            ranks[c].append(i)
    ordered = sorted(ranks, key=lambda c: (sorted(ranks[c])[len(ranks[c]) // 2], -len(ranks[c])))
    return {c: i + 1 for i, c in enumerate(ordered)}


def build_rows(events):
    events = list(infer_challenges(events))
    CH = challenge_order(events)
    n_ch = len(CH)
    S = {}
    for e in events:
        m, t, sid = e["message"], ts(e["ts"]), e["sandbox"]
        s = S.setdefault(sid, dict(id=sid, pid=None, first=t, last=t, tfS=None, tfE=None, tsS=None, tsE=None,
                                   end=None, invite=False, errs=0, ch={}, lastCheck=None, lastSolve=None))
        s["last"] = t
        s["pid"] = s["pid"] or e["participant"]
        if e["invite"] or e["invite_name"]:
            s["invite"] = True
        if e["severity"] == "ERROR":
            s["errs"] += 1
        if is_script_output(m):
            continue
        cn = CH.get(e["challenge"])

        def g(n):
            return s["ch"].setdefault(n, dict(ready=None, checks=0, passes=0, fails=0, solveS=0, solveOk=0,
                                              solveFail=0, left=None, passT=None, solvedT=None))
        if m == "Setting up environment":
            pass
        elif m.startswith("Running terraform apply"):
            s["tfS"] = t
        elif m == "Terraform apply has been successful":
            s["tfE"] = t
        elif m == "executing track lifecycle script" and not s["tsS"]:
            s["tsS"] = t
        elif m == "All scripts completed for action: setup" and not cn and not s["tsE"]:
            s["tsE"] = t
        elif m.startswith("Executing action: setup for challenge"):
            g(cn)
        elif m == "All scripts completed for action: setup" and cn:
            g(cn)["ready"] = t
        elif m.startswith("Executing action: check for challenge"):
            s["lastCheck"] = cn
            g(cn)["checks"] += 1
        elif m == "All scripts completed for action: check":
            c = g(cn or s["lastCheck"])
            c["passes"] += 1
            c["passT"] = c["passT"] or t
        elif m == "script was aborted":
            g(s["lastCheck"])["fails"] += 1
        elif m.startswith("Executing action: solve for challenge"):
            s["lastSolve"] = cn
            g(cn)["solveS"] += 1
        elif m == "All scripts completed for action: solve":
            c = g(cn or s["lastSolve"])
            c["solveOk"] += 1
            c["solvedT"] = c["solvedT"] or t
        elif m.startswith("solve failed"):
            g(s["lastSolve"])["solveFail"] += 1
        elif m.startswith("Executing action: cleanup for challenge"):
            g(cn)["left"] = t
        elif m == "Terraform destroy succeeded":
            s["end"] = t

    def sec(a, b):
        return round((b - a).total_seconds()) if a and b else None

    rows = []
    for s in S.values():
        reached = max([n for n, c in s["ch"].items() if n and c["ready"]] or [0])
        last_c = s["ch"].get(n_ch, {})
        r = dict(sandbox=s["id"], participant=s["pid"] or "", via_invite=s["invite"],
                 day_utc=s["first"].date().isoformat(),
                 start_utc=s["first"].strftime("%Y-%m-%d %H:%M"),
                 end_utc=s["end"].strftime("%Y-%m-%d %H:%M") if s["end"] else "",
                 minutes_alive=round(sec(s["first"], s["end"] or s["last"]) / 60, 1),
                 vm_seconds=sec(s["tfS"], s["tfE"]), track_setup_seconds=sec(s["tsS"], s["tsE"]),
                 boot_to_c1_ready_seconds=sec(s["first"], s["ch"].get(1, {}).get("ready")),
                 furthest_challenge_ready=reached,
                 finished_track=bool(last_c.get("passes") or last_c.get("solveOk")), errors=s["errs"])
        for n in range(1, n_ch + 1):
            c = s["ch"].get(n, {})
            done = c.get("passT") or c.get("solvedT") or c.get("left")
            r[f"c{n}_checks"] = c.get("checks", 0)
            r[f"c{n}_passed"] = c.get("passes", 0) > 0
            r[f"c{n}_skipped"] = c.get("solveS", 0) > 0
            r[f"c{n}_skip_failed"] = c.get("solveFail", 0)
            r[f"c{n}_minutes"] = round(sec(c["ready"], done) / 60, 1) if c.get("ready") and done else ""
        rows.append(r)
    rows.sort(key=lambda r: (r["start_utc"], r["sandbox"]))
    return rows


def main(src, outcsv):
    rows = build_rows(read_any(src))
    with open(outcsv, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    print(len(rows), "sandboxes")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
