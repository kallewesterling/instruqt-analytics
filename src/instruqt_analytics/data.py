"""Event data: everything the web app and the exported reports show, as plain dicts.

The web app serves this as JSON; report.py renders it as static HTML.
"""
import datetime as dt
import json
import os
import statistics as st

from . import config
from . import sandboxes as sb

ACTION_KINDS = (("Executing action: check", "check"), ("Executing action: solve", "skip"),
                ("Executing action: setup for challenge", "ready"), ("Executing action: cleanup", "next"))


POOL_WAIT_S = 180  # a sandbox that sat ready this long before challenge 1's setup was waiting in a Hot Start pool
GRACE_MIN = 15  # minutes after a sandbox's last action that still count as reasonable wind-down

TILE_INFO = {
    "sandboxes": "Instruqt sandboxes started during the event window: their first log entry falls between the event's "
                 "start and end. One sandbox is one person's (or one pair's) lab. Facilitator, presenter and test sandboxes "
                 "are left out when they're listed under the event's exclude_sandboxes in config/events.yaml; their hours "
                 "still count against the team pot (see Team pots).",
    "hours": "For each sandbox, the time from its first log entry (boot) to its last (teardown), added up. Includes any time "
             "in a Hot Start pool; the rest is track hours. Close to, and slightly below, what Instruqt counts.",
    "pot_share": "Track hours (sandbox hours minus Hot Start time) as a share of the track hours in the team pot this event "
                 "draws from (set per event in config/events.yaml). Instruqt's cost dashboard is the official count; see Team pots.",
    "hot_start": "Time sandboxes spent in a Hot Start pool, counted the way Instruqt does: until a participant claims the "
                 "sandbox, or its whole life if nobody does. Instruqt bills it against the pot's Hot Start hours, not its "
                 "track hours. Worked out from the logs: a sandbox that sat ready for more than 3 minutes before its first "
                 "challenge started was in a pool. Checked against Instruqt's Usage report for one pooled event: 115.1 hours from the logs, 115 reported.",
    "finishers": "Sandboxes that passed, or skipped, the track's last challenge.",
    "hours_per_finisher": "Sandbox hours divided by the number of sandboxes that finished. It spreads the hours of everyone "
                          "who didn't finish over those who did, so it reads as \"hours spent per completion\".",
    "median_boot": "Median wait for a participant: from asking for the lab to its first challenge being ready. For a "
                   "sandbox started on demand that's from its first log entry; for one claimed from a Hot Start pool it's "
                   "from the claim (when challenge 1's setup starts). Time a pooled sandbox spent waiting to be claimed is "
                   "reported separately as pool wait.",
    "idle_share": "Share of sandbox hours that came after each sandbox's last Check, Skip or Next, until it was torn down. "
                  "An upper bound: someone reading or working without clicking also looks idle.",
    "after_end": "Sandbox time after the scheduled session ended (session times are set per event in config/events.yaml), "
                 "and how many sandboxes were still running at that moment. Sandboxes started after the end count from their start.",
    "wasted": f"Sandbox hours more than {GRACE_MIN} minutes after each sandbox's last Check, Skip or Next: what stopping "
              f"sandboxes {GRACE_MIN} minutes after their last action would have saved. The first {GRACE_MIN} minutes are "
              "allowed for reading the last challenge and wrapping up. Shown against the team pot's track hours.",
}


def fmt_min(m):
    if m is None:
        return "–"
    m = round(m)
    return f"{m // 60} h {m % 60:02d} min" if m >= 60 else f"{m} min"


def tiles(S, pot):
    pct = lambda x: f"{100 * x:.0f}%" if x is not None else "–"
    return [
        dict(key="sandboxes", value=S["sandboxes"], label="sandboxes", info=TILE_INFO["sandboxes"]),
        dict(key="hours", value=f"{S['hours']:.1f}", label="sandbox hours", info=TILE_INFO["hours"]),
        dict(key="pot_share", value=pct(S.get("pot_share")),
             label=f"of the {pot['name']} team pot's {pot.get('track_hours') or '?'} track hours ({S.get('track_hours', S['hours']):.1f} h)",
             info=TILE_INFO["pot_share"]),
        *([dict(key="hot_start", value=f"{S['hot_start_hours']:.1f} h",
                label=f"Hot Start hours ({S['hs_claimed']} claimed, {S['hs_unclaimed']} never claimed)"
                      + (f", {100 * S['hot_start_pot_share']:.0f}% of the pot's {pot.get('hot_start_hours')}" if S.get("hot_start_pot_share") is not None else ""),
                info=TILE_INFO["hot_start"])] if S.get("hot_start_hours") else []),
        dict(key="finishers", value=S["finishers"], label=f"finished all {S['n_challenges']} challenges", info=TILE_INFO["finishers"]),
        dict(key="hours_per_finisher", value=f"{S['hours_per_finisher']:.1f} h" if S["hours_per_finisher"] else "–",
             label="sandbox hours per finisher", info=TILE_INFO["hours_per_finisher"]),
        dict(key="median_boot", value=fmt_min(S["median_boot_s"] / 60) if S["median_boot_s"] else "–",
             label="median boot to first challenge"
                   + (f" ({S['pooled']} from a Hot Start pool, which waited a median {fmt_min(S['median_pool_wait_min'])} to be claimed)"
                      if S.get("pooled") else ""),
             info=TILE_INFO["median_boot"]),
        dict(key="idle_share", value=pct(S.get("idle_share")), label="of hours after last action", info=TILE_INFO["idle_share"]),
        *([dict(key="after_end", value=f"{S['after_end_hours']:.1f} h",
                label=f"after the session ended ({S['running_at_end']} sandbox{'es' if S['running_at_end'] != 1 else ''} still running)",
                info=TILE_INFO["after_end"])] if S.get("after_end_hours") is not None else []),
        dict(key="wasted", value=f"{S.get('wasted_hours', 0):.1f} h",
             label=f"wasted: idle more than {GRACE_MIN} min after last action"
                   + (f" ({100 * S['wasted_pot_share']:.1f}% of the team pot)" if S.get("wasted_pot_share") is not None else ""),
             info=TILE_INFO["wasted"]),
    ]


def failure_kind(message):
    """Group failure messages that only differ in a value someone typed, an image digest or a number.
    Same idea as the leaderboard's ctf_report.failure_kind (first sentence, quoted values elided)."""
    import re
    first = re.split(r"(?<=[.!?])\s", message, maxsplit=1)[0]
    first = re.sub(r"'[^']*'", "'…'", first)
    first = re.sub(r'"[^"]*"', '"…"', first)
    first = re.sub(r"sha256:[0-9a-f]{8,}", "sha256:…", first)
    return re.sub(r"\b\d+\b", "N", first)


def iso(t):
    return t.strftime("%Y-%m-%dT%H:%M:%SZ") if t else None


def lab_name(slug, root="."):
    t = config.track(slug, root) or {}
    return t.get("short_title") or t.get("title") or slug


def load_events(root="."):
    evs = config.events(root)
    for e in evs:
        e["lab"] = lab_name(e["track"], root)
    return evs


def load_event(key, root="."):
    for e in load_events(root):
        if e["key"] == key:
            return e
    raise KeyError(key)


def load_track(slug, root="."):
    return config.track(slug, root)


def resolve_log(ev, root="."):
    """The event's log file, or its .partial while a pull is still running."""
    p = os.path.join(root, ev["log"])
    if os.path.exists(p):
        return p, False
    if os.path.exists(p + ".partial"):
        return p + ".partial", True
    return None, False


def analyse(ev, log):
    events = list(sb.infer_challenges(sb.read_any(log)))
    order = sb.challenge_order(events)
    rows = {r["sandbox"]: r for r in sb.build_rows(events)}
    first, last_action, end, recent, fails, actions, last_solve = {}, {}, {}, {}, [], {}, {}
    attempts, open_check, cur, last_seen, first_setup, pre_ready = {}, {}, {}, {}, {}, {}
    for e in events:
        s, t, m = e["sandbox"], sb.ts(e["ts"]), e["message"]
        first.setdefault(s, t)
        last_seen[s] = t
        if sb.is_script_output(m):
            r = recent.setdefault(s, [])
            r.append(m)
            del r[:-3]
            a = open_check.get(s)
            if a is not None and not a["message"]:
                body = m.split(": ", 1)[1].strip()
                if body.startswith("FAIL: ") or body.startswith("FAIL:"):
                    a["message"] = body[5:].strip()[:400]
            continue
        if m.startswith("Executing action: setup for challenge"):
            cur[s] = order.get(e["challenge"])
            first_setup.setdefault(s, t)
        if s not in first_setup and (m == "Terraform apply has been successful"
                                     or (m == "All scripts completed for action: setup" and not e["challenge"])):
            pre_ready[s] = t  # VM up, track setup done: ready to hand to a participant
        if m.startswith("Executing action: check for challenge"):
            a = dict(t=iso(t), challenge=order.get(e["challenge"]), result="running", message="", line=e.get("line"))
            attempts.setdefault(s, []).append(a)
            open_check[s] = a
        elif m == "All scripts completed for action: check" and open_check.get(s):
            open_check[s]["result"] = "pass"
            open_check.pop(s)
        elif m == "script was aborted" and open_check.get(s):
            open_check[s]["result"] = "fail"
            open_check[s]["message"] = open_check[s]["message"] or "The check failed without a message"
            open_check.pop(s)
        for prefix, kind in ACTION_KINDS:
            if m.startswith(prefix):
                actions.setdefault(s, []).append(dict(t=iso(t), kind=kind, challenge=order.get(e["challenge"])))
        if m == "All scripts completed for action: check":
            actions.setdefault(s, []).append(dict(t=iso(t), kind="pass", challenge=None))
        if m == "script was aborted":
            actions.setdefault(s, []).append(dict(t=iso(t), kind="fail", challenge=None))
        if m.startswith("Executing action: solve for challenge"):
            last_solve[s] = order.get(e["challenge"])
        if m.startswith("solve failed"):
            actions.setdefault(s, []).append(dict(t=iso(t), kind="skip failed", challenge=last_solve.get(s)))
            out = recent.get(s) or []
            fails.append(dict(sandbox=s, challenge=last_solve.get(s), exit=m.rsplit(" ", 1)[-1], t=iso(t),
                              line=e.get("line"), output=out[-2].split(": ", 1)[-1][:160] if len(out) > 1 else ""))
        if m == "Terraform destroy succeeded":
            end[s] = t
    # setup-for-challenge counts as an action too (it is triggered by Next)
    for s, acts in actions.items():
        ts_ = [sb.ts(a["t"]) for a in acts if a["kind"] in ("check", "skip", "ready", "next")]
        if ts_:
            last_action[s] = max(ts_)
    lo, hi = sb.ts(ev["start"]), sb.ts(ev["end"])
    skip = set(ev.get("exclude") or [])
    in_window = sorted((s for s in rows if lo <= first[s] < hi), key=lambda s: first[s])
    cohort = [s for s in in_window if s not in skip]
    return dict(order=order, rows=rows, first=first, last_action=last_action, end=end, actions=actions,
                attempts=attempts, last_seen=last_seen, first_setup=first_setup, pre_ready=pre_ready, cohort=cohort, excluded=[s for s in in_window if s in skip],
                fails=[f for f in fails if f["sandbox"] in cohort])


def hot_start(a, sid):
    """Hot Start time for one sandbox, as Instruqt counts it: a pooled sandbox until it's claimed (challenge 1's
    setup starts), an unclaimed one for its whole life. Returns (hours, kind) with kind "claimed", "unclaimed" or None.
    Matched Instruqt's Usage report for a 60-sandbox pool (115.1 h from the logs, 115 h reported)."""
    first = a["first"][sid]
    end = a["end"].get(sid) or a["last_seen"].get(sid) or first
    fs, pr = a["first_setup"].get(sid), a["pre_ready"].get(sid)
    if fs is None and pr is not None and (end - pr).total_seconds() > POOL_WAIT_S:
        return (end - first).total_seconds() / 3600, "unclaimed"
    if fs and pr and (fs - pr).total_seconds() > POOL_WAIT_S:
        return (fs - first).total_seconds() / 3600, "claimed"
    return 0.0, None


def rows_last(rows, sid, a):
    """Last log time for a sandbox without a teardown line."""
    return a["last_seen"].get(sid) or a["first"][sid]


def event_data(ev, root=".", log=None):
    partial = False
    if not log:
        log, partial = resolve_log(ev, root)
    if not log:
        raise FileNotFoundError(f"No log file for {ev['key']}: {ev['log']}")
    a = analyse(ev, log)
    track = load_track(ev["track"], root)
    order, rows, cohort = a["order"], a["rows"], a["cohort"]
    n_ch = len(order)
    meta = {}
    if track:
        for i, c in enumerate(track["challenges"]):
            meta[order.get(c["id"], i + 1)] = c
    R = [rows[s] for s in cohort]

    def num(v):
        return None if v in ("", None) else float(v)

    sandboxes = []
    for r in R:
        s = r["sandbox"]
        endt = a["end"].get(s)
        raw_boot = num(r["boot_to_c1_ready_seconds"])
        fs, pr = a["first_setup"].get(s), a["pre_ready"].get(s)
        wait_s = (fs - pr).total_seconds() if fs and pr and fs > pr else 0
        pooled = wait_s > POOL_WAIT_S
        # Boot as the participant sees it: from asking for the lab (the first log entry, or the claim for a
        # pooled sandbox, which is when challenge 1's setup starts) to challenge 1 being ready.
        boot = (raw_boot - (fs - a["first"][s]).total_seconds()) if (pooled and raw_boot is not None) else raw_boot
        hs_h, hs_kind = hot_start(a, s)
        sandboxes.append(dict(
            id=s, start=iso(a["first"][s]), end=iso(endt), alive_min=num(r["minutes_alive"]),
            hot_start_min=round(hs_h * 60, 1), hot_start=hs_kind,
            boot_s=round(boot) if boot is not None else None, pooled=pooled,
            pool_wait_min=round(wait_s / 60, 1) if pooled else None, furthest=int(r["furthest_challenge_ready"]),
            finished=bool(r["finished_track"]), errors=int(r["errors"]),
            idle_min=round(((endt - a["last_action"].get(s, a["first"][s])).total_seconds()) / 60, 1) if endt else None,
            minutes={n: num(r.get(f"c{n}_minutes")) for n in range(1, n_ch + 1)},
            passed={n: r[f"c{n}_passed"] for n in range(1, n_ch + 1)},
            skipped={n: r[f"c{n}_skipped"] for n in range(1, n_ch + 1)},
            actions=a["actions"].get(s, [])))

    # Progress and standings: per sandbox, when each challenge was open, every Check with its
    # result and FAIL message, first pass and skip per challenge.
    for x in sandboxes:
        sid = x["id"]
        acts = x["actions"]
        readies = [(ac["challenge"], ac["t"]) for ac in acts if ac["kind"] == "ready" and ac["challenge"]]
        last_t = x["end"] or iso(rows_last(rows, sid, a))
        segs = []
        for i, (c, t) in enumerate(readies):
            segs.append([c, t, readies[i + 1][1] if i + 1 < len(readies) else last_t])
        x["segments"] = segs
        x["attempts"] = [dict(t=at["t"], challenge=at["challenge"], result=at["result"], message=at["message"])
                         for at in a["attempts"].get(sid, [])]
        passes, skips = {}, {}
        for at in x["attempts"]:
            if at["result"] == "pass" and at["challenge"] and at["challenge"] not in passes:
                passes[at["challenge"]] = at["t"]
        for ac in acts:
            if ac["kind"] == "skip" and ac["challenge"] and ac["challenge"] not in skips:
                skips[ac["challenge"]] = ac["t"]
        x["passes"], x["skips"] = passes, skips
        solved = {c for c in passes if c not in skips}
        x["solved_n"] = len(solved)
        x["skipped_n"] = len(skips)
        last_solve = max((passes[c] for c in solved), default=None)
        x["elapsed_min"] = round((sb.ts(last_solve) - sb.ts(x["start"])).total_seconds() / 60, 1) if last_solve else None
        x["failed_checks"] = sum(at["result"] == "fail" for at in x["attempts"])
    order_key = lambda x: (-x["solved_n"], x["elapsed_min"] if x["elapsed_min"] is not None else 1e9, x["start"])
    for rank, x in enumerate(sorted(sandboxes, key=order_key), 1):
        x["rank"] = rank

    challenges = []
    for n in range(1, n_ch + 1):
        mins = [x["minutes"][n] for x in sandboxes if x["minutes"][n] is not None]
        challenges.append(dict(
            n=n, title=meta.get(n, {}).get("title") or f"Challenge {n}", limit=meta.get(n, {}).get("time_limit_min"),
            reached=sum(x["furthest"] >= n for x in sandboxes),
            stopped_here=sum(x["furthest"] == n and not (n == n_ch and x["finished"]) for x in sandboxes),
            passed=sum(r[f"c{n}_passed"] for r in R), skipped=sum(r[f"c{n}_skipped"] for r in R),
            skip_failed=sum(int(r[f"c{n}_skip_failed"]) for r in R), checks=sum(int(r[f"c{n}_checks"]) for r in R),
            median=round(st.median(mins), 1) if mins else None, minutes=mins))
        tries = [(x, at) for x in sandboxes for at in x["attempts"] if at["challenge"] == n and at["result"] in ("pass", "fail")]
        firsts = []
        for x in sandboxes:
            mine = [at for at in x["attempts"] if at["challenge"] == n and at["result"] in ("pass", "fail")]
            if mine:
                firsts.append(mine[0]["result"] == "pass")
        kinds = {}
        for x, at in tries:
            if at["result"] != "fail":
                continue
            k = kinds.setdefault(failure_kind(at["message"]), dict(count=0, sandboxes=[], example=at["message"]))
            k["count"] += 1
            if x["id"] not in k["sandboxes"]:
                k["sandboxes"].append(x["id"])
        challenges[-1].update(
            solved=sum(n in x["passes"] and n not in x["skips"] for x in sandboxes),
            failed_checks=sum(at["result"] == "fail" for _, at in tries),
            first_try=sum(firsts), with_checks=len(firsts),
            failures=sorted(kinds.values(), key=lambda k: (-k["count"], -len(k["sandboxes"])))[:10])

    hours = sum(x["alive_min"] or 0 for x in sandboxes) / 60
    idle_h = sum(x["idle_min"] or 0 for x in sandboxes) / 60
    wasted_h = sum(max(0, (x["idle_min"] or 0) - GRACE_MIN) for x in sandboxes) / 60
    after_end_h, running_at_end = None, None
    if ev.get("session_end"):
        se = sb.ts(ev["session_end"])
        after_end_h, running_at_end = 0.0, 0
        for x in sandboxes:
            stop = sb.ts(x["end"]) if x["end"] else rows_last(rows, x["id"], a)
            if stop > se:
                after_end_h += (stop - max(se, sb.ts(x["start"]))).total_seconds() / 3600
                if sb.ts(x["start"]) <= se:
                    running_at_end += 1
    finishers = sum(x["finished"] for x in sandboxes)
    boots = [x["boot_s"] for x in sandboxes if x["boot_s"] is not None]

    timeline = []
    if cohort:
        t0 = min(a["first"][s] for s in cohort).replace(second=0, microsecond=0)
        t1 = max(a["end"].get(s, a["first"][s]) for s in cohort)
        t = t0
        while t <= t1 + dt.timedelta(minutes=5):
            timeline.append(dict(
                t=iso(t),
                running=sum(a["first"][s] <= t < a["end"].get(s, t1) for s in cohort),
                in_use=sum(a["first"][s] <= t <= a["last_action"].get(s, a["first"][s]) for s in cohort)))
            t += dt.timedelta(minutes=5)

    pot = config.team_pot(ev.get("team_pot"), root)
    allowance = pot.get("track_hours")
    hs_hours = sum(x["hot_start_min"] for x in sandboxes) / 60
    track_h = hours - hs_hours
    hs_allow = pot.get("hot_start_hours")
    potd = dict(key=pot["key"], name=pot["name"], kind=pot.get("kind"), track_hours=allowance, hot_start_hours=hs_allow)
    summary = dict(sandboxes=len(sandboxes), hours=round(hours, 2),
                   pot_share=round(track_h / allowance, 4) if allowance else None,
                   track_hours=round(track_h, 2), hot_start_hours=round(hs_hours, 2),
                   hot_start_pot_share=round(hs_hours / hs_allow, 4) if hs_allow else None,
                   hs_claimed=sum(x["hot_start"] == "claimed" for x in sandboxes),
                   hs_unclaimed=sum(x["hot_start"] == "unclaimed" for x in sandboxes),
                   finishers=finishers, hours_per_finisher=round(hours / finishers, 2) if finishers else None,
                   median_boot_s=st.median(boots) if boots else None, idle_hours=round(idle_h, 2),
                   pooled=sum(x["pooled"] for x in sandboxes),
                   median_pool_wait_min=st.median([x["pool_wait_min"] for x in sandboxes if x["pooled"]]) if any(x["pooled"] for x in sandboxes) else None,
                   idle_share=round(idle_h / hours, 3) if hours else None, n_challenges=n_ch,
                   wasted_hours=round(wasted_h, 2), grace_min=GRACE_MIN,
                   session_end=ev.get("session_end"), session_start=ev.get("session_start"),
                   after_end_hours=round(after_end_h, 2) if after_end_h is not None else None,
                   running_at_end=running_at_end,
                   wasted_pot_share=round(wasted_h / allowance, 4) if allowance else None,
                   excluded_count=len(a["excluded"]))
    reasons = ev.get("exclude_reasons") or {}
    excluded = [dict(id=s, reason=reasons.get(s, ""), start=iso(a["first"][s]),
                     hours=round(float(rows[s]["minutes_alive"]) / 60, 2)) for s in a["excluded"]]
    return dict(
        tiles=tiles(summary, potd),
        event=dict(ev, track_title=track["title"] if track else ev["track"], log_file=os.path.basename(log),
                   partial=partial),
        team_pot=potd,
        summary=summary,
        challenges=challenges, timeline=timeline, sandboxes=sandboxes,
        failed_skips=a["fails"], excluded=excluded, built=iso(dt.datetime.now(dt.timezone.utc)))


def anonymise(d):
    """Shareable copy: sandbox IDs replaced with 'Sandbox N'."""
    names = {x["id"]: f"Sandbox {i + 1}" for i, x in enumerate(d["sandboxes"])}
    d = json.loads(json.dumps(d))
    for x in d["sandboxes"]:
        x["id"] = names[x["id"]]
    for f in d["failed_skips"]:
        f["sandbox"] = names.get(f["sandbox"], "Sandbox")
        f.pop("line", None)
    for c in d.get("challenges") or []:
        for k in c.get("failures") or []:
            k["sandboxes"] = [names.get(i, "Sandbox") for i in k["sandboxes"]]
    for i, x in enumerate(d.get("excluded") or []):
        x["id"] = f"Facilitator {i + 1}"
    # The event's own config lists the excluded IDs; drop them.
    ev = d.get("event") or {}
    for k in ("exclude", "exclude_reasons"):
        ev.pop(k, None)
    return d


# ---------- team pots ----------

LOG_DIR = "data/logs"


def _sandbox_hours(log):
    """(first entry, hours alive) per sandbox in a log file."""
    rows = sb.build_rows(sb.read_any(log))
    out = {}
    for r in rows:
        out[r["sandbox"]] = (r["start_utc"], float(r["minutes_alive"]) / 60)
    return out


def pots_usage(root="."):
    """Hours each team pot has used, from every log in data/logs, plus the pots' own terms and readings.

    A sandbox counts against an event's pot when it starts inside that event's
    window. Everything else in the logs (testing, development, people outside
    an event) counts against the track's pot (`team_pot:` in its tracks/ file),
    or the default pot.
    """
    tp = config.team_pots(root)
    default = tp.get("default_pot")
    events = load_events(root)
    pots = {p["key"]: dict(p, by_event=[], outside_hours=0.0, log_hours=0.0, facilitator_hours=0.0)
            for p in tp.get("pots", [])}
    coverage, track_pot = [], {}
    d = os.path.join(root, LOG_DIR)
    for f in sorted(os.listdir(d)) if os.path.isdir(d) else []:
        path = os.path.join(d, f)
        evs = []
        for ev in events:
            log, _ = resolve_log(ev, root)
            if log and os.path.abspath(log) == os.path.abspath(path):
                evs.append(ev)
        slug = f.split("_", 1)[0]
        if slug not in track_pot:
            t = config.track(slug, root) or {}
            track_pot[slug] = t.get("team_pot")
        events_all = list(sb.read_any(path))
        if not events_all:
            continue
        coverage.append(dict(file=f.replace(".partial", ""), first=events_all[0]["ts"], last=events_all[-1]["ts"]))
        rows = sb.build_rows(events_all)
        whole = analyse(dict(start="0001-01-01T00:00:00Z", end="9999-12-31T00:00:00Z"), path)
        hs_of = {sid: hot_start(whole, sid)[0] for sid in whole["first"]}
        first = {}
        for e in events_all:
            first.setdefault(e["sandbox"], e["ts"])
        per_event = {ev["key"]: 0.0 for ev in evs}
        # Facilitator and test sandboxes (exclude_sandboxes): not participants, but their hours still count.
        per_event_fac = {ev["key"]: 0.0 for ev in evs}
        for r in rows:
            h = float(r["minutes_alive"]) / 60
            t = first[r["sandbox"]]
            ev = next((ev for ev in evs if ev["start"] <= t < ev["end"]), None)
            k_hs = (ev.get("team_pot") if ev else None) or track_pot.get(slug) or default
            if k_hs in pots:
                pots[k_hs]["hot_start_log_hours"] = pots[k_hs].get("hot_start_log_hours", 0.0) + hs_of.get(r["sandbox"], 0.0)
            if ev and r["sandbox"] in (ev.get("exclude") or []):
                per_event_fac[ev["key"]] += h
            elif ev:
                per_event[ev["key"]] += h
            else:
                k = track_pot.get(slug) or default
                pots.setdefault(k, dict(key=k, name=k, by_event=[], outside_hours=0.0, log_hours=0.0,
                                        facilitator_hours=0.0))
                pots[k]["outside_hours"] += h
                pots[k]["log_hours"] += h
        for ev in evs:
            k = ev.get("team_pot") or default
            if k in pots:
                pots[k]["by_event"].append(dict(key=ev["key"], title=ev["title"], hours=round(per_event[ev["key"]], 2),
                                                facilitator_hours=round(per_event_fac[ev["key"]], 2)))
                pots[k]["log_hours"] += per_event[ev["key"]] + per_event_fac[ev["key"]]
                pots[k]["facilitator_hours"] += per_event_fac[ev["key"]]
    for p in pots.values():
        p["log_hours"] = round(p["log_hours"], 2)
        p["outside_hours"] = round(p["outside_hours"], 2)
        p["facilitator_hours"] = round(p.get("facilitator_hours", 0.0), 2)
        p["hot_start_log_hours"] = round(p.get("hot_start_log_hours", 0.0), 2)
        p["track_log_hours"] = round(p["log_hours"] - p["hot_start_log_hours"], 2)
    return dict(default_pot=default, pots=list(pots.values()), coverage=coverage,
                built=iso(dt.datetime.now(dt.timezone.utc)))


# ---------- reading log files ----------

def log_path(name, root="."):
    """Path of a log in data/logs by file name; refuses anything else."""
    base = os.path.basename(name)
    for cand in (base, base + ".partial"):
        p = os.path.join(root, LOG_DIR, cand)
        if os.path.isfile(p):
            return p
    raise FileNotFoundError(name)


def log_lines(name, start=1, end=None, q=None, offset=0, limit=500, root="."):
    """Lines start..end (1-based, inclusive), or a page of lines matching q."""
    p = log_path(name, root)
    out, total = [], 0
    with open(p, errors="replace") as f:
        for n, line in enumerate(f, 1):
            line = line.rstrip("\n")
            if q is not None:
                if q.lower() in line.lower():
                    if offset <= total < offset + limit:
                        out.append([n, line])
                    total += 1
            else:
                total = n
                if n >= start and (end is None or n <= end) and len(out) < limit:
                    out.append([n, line])
    return dict(file=os.path.basename(p).replace(".partial", ""), lines=out, total=total)


def log_context(name, line, n=5, sandbox=None, root="."):
    """n lines either side of `line`. With `sandbox`, only that sandbox's lines."""
    p = log_path(name, root)
    if not sandbox:
        return log_lines(name, max(1, line - n), line + n, root=root)
    before, after, hit = [], [], None
    tag = f" {sandbox} "
    with open(p, errors="replace") as f:
        for k, text in enumerate(f, 1):
            if tag not in text:
                continue
            text = text.rstrip("\n")
            if k < line:
                before.append([k, text])
                del before[:-n]
            elif k == line:
                hit = [k, text]
            elif len(after) < n:
                after.append([k, text])
            else:
                break
    return dict(file=os.path.basename(p).replace(".partial", ""), lines=before + ([hit] if hit else []) + after, total=None)


# ---------- comparing events of one lab ----------

def compare(track, root=".", get=None):
    """Side-by-side numbers for every event of one track. `get(ev)` returns event_data (lets the server cache)."""
    get = get or (lambda ev: event_data(ev, root))
    rows = []
    for ev in load_events(root):
        if ev["track"] != track or not resolve_log(ev, root)[0]:
            continue
        d = get(ev)
        S, X = d["summary"], d["sandboxes"]
        n = len(X) or 1
        first = min((x["start"] for x in X), default=ev["start"])
        rows.append(dict(
            key=ev["key"], title=ev["title"], start=first, tz_label=ev["tz_label"], tz_hours=ev["tz_hours"],
            team_pot=d["team_pot"]["name"], sandboxes=S["sandboxes"], excluded=S.get("excluded_count", 0),
            hours=S["hours"], hours_per_sandbox=round(S["hours"] / n, 2), pot_share=S.get("pot_share"),
            finishers=S["finishers"], finish_rate=round(S["finishers"] / n, 3) if X else None,
            hours_per_finisher=S["hours_per_finisher"], median_boot_s=S["median_boot_s"],
            pooled=S.get("pooled"), median_pool_wait_min=S.get("median_pool_wait_min"),
            hot_start_hours=S.get("hot_start_hours"), track_hours=S.get("track_hours"),
            idle_share=S["idle_share"], wasted_hours=S.get("wasted_hours"),
            failed_checks=sum(x.get("failed_checks", 0) for x in X),
            challenges=[dict(n=c["n"], title=c["title"], limit=c["limit"],
                             reached=round(c["reached"] / n, 3) if X else None,
                             solved=round(c.get("solved", 0) / n, 3) if X else None,
                             skipped=round(c["skipped"] / n, 3) if X else None,
                             median=c["median"], first_try=c.get("first_try"), with_checks=c.get("with_checks"),
                             reached_n=c["reached"], minutes=c["minutes"])
                        for c in d["challenges"]],
            timeline=_relative_timeline(d, ev)))
    rows.sort(key=lambda r: r["start"])
    return dict(track=track, lab=lab_name(track, root), events=rows)


def _relative_timeline(d, ev):
    """Running sandboxes against minutes since the session start (or the first sandbox, if no session is set)."""
    pts = d["timeline"]
    if not pts:
        return dict(origin=None, points=[])
    origin = ev.get("session_start") or pts[0]["t"]
    o = sb.ts(origin)
    return dict(origin=origin, from_session=bool(ev.get("session_start")),
                session_len=round((sb.ts(ev["session_end"]) - o).total_seconds() / 60) if ev.get("session_end") and ev.get("session_start") else None,
                points=[[round((sb.ts(p["t"]) - o).total_seconds() / 60), p["running"]] for p in pts])


LATE_MIN = 15  # an arrival more than this many minutes after the session start counts as late

LAB_INFO = {
    "events": "Events of this lab in config/events.yaml that have a log file. Why it matters: the more events, the more the lab-wide numbers below can be trusted; with one or two, treat them as anecdotes.",
    "sandboxes": "Participants' sandboxes across every event of this lab. Facilitator and test sandboxes are left out. Why it matters: the sample size behind every rate on this page.",
    "finish_rate": "Share of sandboxes that started the first challenge and went on to finish every challenge, across all "
                   "events. Sandboxes that never started (unclaimed Hot Starts, say) are left out of the share. Why it matters: the simplest test of whether the lab fits the time and the room it is run in. Low across several events means the lab is too long or too hard for the slot, not that one room struggled.",
    "per_stage": "Event sandbox hours divided by the stages passed without skipping, across all events. Unlike hours per "
                 "finisher, it still means something when few people, or nobody, finish. Why it matters: it is the lab's efficiency in one number, comparable across labs and events even when nobody finishes. Rising means hours bought less progress.",
    "total": "Every sandbox hour in this lab's logs: participants at events, facilitator and test sandboxes at events, and "
             "build and testing (any sandbox that started outside an event window). All of it counts against a team pot. Why it matters: this is what the lab really costs, not just what its events cost.",
    "build_share": "Hours from sandboxes that started outside any event window of this lab, as a share of the lab's total: "
                   "building, testing, dry runs and other plays. Only as complete as the log pulls (see Team pots). Why it matters: build and testing is a fixed cost; every reuse spreads it thinner. A high share on a new lab is normal, a high share on an old one means a lot of rework.",
    "per_event": "The lab's total hours, build and testing included, divided by the events it has run. It falls each time "
                 "the lab is reused. Why it matters: the honest price of running the lab once, and the case for reusing labs rather than building new ones.",
    "hardest": "The stage with the lowest share of sandboxes passing it without skipping, among those that reached it "
               "(stages reached by at least 3 sandboxes). Why it matters: one stage that most people can't pass caps the whole lab, because everything after it goes unplayed. It is the first place to rework content, hints or the time limit.",
    "unused": "Hours in event sandboxes where nobody pressed Check, Skip or Next, plus sandboxes that never reached the first "
              "challenge (unclaimed Hot Starts, abandoned starts). Facilitators are left out. Why it matters: these hours "
              "bought nothing. A lot here points at the setup: too big a Hot Start pool, invites opened twice, or people who "
              "opened the lab and left. Unclaimed Hot Start sandboxes draw on the Hot Start allowance rather than track hours.",
    "start_gap": "For each event with session times (config/events.yaml), the median time from the session start to a "
                 "sandbox reaching the first challenge; this is the median across events. Why it matters: it is how much of "
                 "the slot goes on the introduction, sign-up and boot before anyone plays. Thirty minutes of a 90-minute "
                 "slot is a third of the lab's time gone, and the lab has to fit in what is left.",
    "late": "Sandboxes that reached the first challenge more than 15 minutes after their event's median arrival. Only "
            "events with session times count. Why it matters: stragglers have less time than the rest of the room, so "
            "they finish less, and they usually need a facilitator to catch them up while everyone else plays.",
}


def spans(X):
    """(reached the first challenge, last press of Check, Skip or Next) per sandbox that reached it."""
    for x in X:
        acts = x.get("actions") or []
        r1 = next((ac["t"] for ac in acts if ac["kind"] == "ready" and ac["challenge"] == 1), None)
        if not r1:
            continue
        last = max((ac["t"] for ac in acts if ac["kind"] in ("check", "skip", "next")), default=r1)
        yield sb.ts(r1), sb.ts(max(last, r1))


def _playing(X, o):
    """[minutes from o, sandboxes still in play] every 5 minutes."""
    S = list(spans(X))
    if not S:
        return []
    t, t1, out = min(a for a, _ in S).replace(second=0, microsecond=0), max(b for _, b in S), []
    while t <= t1 + dt.timedelta(minutes=5):
        out.append([round((t - o).total_seconds() / 60), sum(a <= t <= b for a, b in S)])
        t += dt.timedelta(minutes=5)
    return out


def lab_summary(track, root=".", get=None):
    """One lab across all its events: totals, the build and testing hours, and every stage pooled."""
    get = get or (lambda ev: event_data(ev, root))
    evs = [ev for ev in load_events(root) if ev["track"] == track and resolve_log(ev, root)[0]]
    tr = load_track(track, root) or {}
    events, stages, all_x = [], {}, []
    for ev in evs:
        d = get(ev)
        S, X = d["summary"], d["sandboxes"]
        solved = sum(x.get("solved_n", 0) for x in X)
        fac = sum(x["hours"] for x in d.get("excluded") or [])
        events.append(dict(key=ev["key"], title=ev["title"], start=min((x["start"] for x in X), default=ev["start"]),
                           tz_hours=ev["tz_hours"], sandboxes=S["sandboxes"], hours=S["hours"], facilitator_hours=round(fac, 2),
                           finishers=S["finishers"], stages_solved=solved,
                           hours_per_stage=round(S["hours"] / solved, 2) if solved else None))
        all_x += X
        # Arrivals, sandboxes nobody used, and who was still playing, against the session start.
        ss = ev.get("session_start")
        o = sb.ts(ss) if ss else None
        arr, unused_n, unused_h, never_n, never_h = [], 0, 0.0, 0, 0.0
        for x in X:
            acts = x.get("actions") or []
            ready1 = next((ac["t"] for ac in acts if ac["kind"] == "ready" and ac["challenge"] == 1), None)
            pressed = any(ac["kind"] in ("check", "skip", "next") for ac in acts)
            h = (x["alive_min"] or 0) / 60
            if not ready1:
                never_n += 1; never_h += h
            elif not pressed:
                unused_n += 1; unused_h += h
            if ready1 and o:
                arr.append(round((sb.ts(ready1) - o).total_seconds() / 60, 1))
        events[-1].update(
            session_start=ss, session_len=round((sb.ts(ev["session_end"]) - o).total_seconds() / 60) if (o and ev.get("session_end")) else None,
            arrivals=sorted(arr), arrival_median=round(st.median(arr), 1) if arr else None,
            late=sum(a > st.median(arr) + LATE_MIN for a in arr) if arr else 0, unused=unused_n, unused_hours=round(unused_h, 2),
            never_started=never_n, never_started_hours=round(never_h, 2),
            playing=_playing(X, o) if o else [], players=sum(1 for _ in spans(X)))
        for c in d["challenges"]:
            g = stages.setdefault(c["n"], dict(n=c["n"], title=c["title"], limit=c["limit"], reached=0, solved=0,
                                                skipped=0, first_try=0, with_checks=0, failed_checks=0, minutes=[], events=0))
            g["events"] += 1
            for k in ("reached", "solved", "skipped", "first_try", "with_checks", "failed_checks"):
                g[k] += c.get(k) or 0
            g["minutes"] += c["minutes"]
    events.sort(key=lambda e: e["start"])
    st_rows = []
    for n in sorted(stages):
        g = stages[n]
        m = g.pop("minutes")
        g.update(median=round(st.median(m), 1) if m else None,
                 solve_rate=round(g["solved"] / g["reached"], 3) if g["reached"] else None,
                 skip_rate=round(g["skipped"] / g["reached"], 3) if g["reached"] else None,
                 first_try_rate=round(g["first_try"] / g["with_checks"], 3) if g["with_checks"] else None,
                 fails_per_solve=round(g["failed_checks"] / g["solved"], 1) if g["solved"] else None,
                 over_limit=round(sum(v > g["limit"] for v in m) / len(m), 3) if (m and g["limit"]) else None,
                 timed=len(m))
        st_rows.append(g)

    # Every sandbox in the lab's logs, deduplicated across files: in an event (participant or facilitator), or not.
    seen = {}
    d_ = os.path.join(root, LOG_DIR)
    for f in sorted(os.listdir(d_)) if os.path.isdir(d_) else []:
        if f.split("_", 1)[0] != track:
            continue
        events_all = list(sb.read_any(os.path.join(d_, f)))
        first = {}
        for e in events_all:
            first.setdefault(e["sandbox"], e["ts"])
        for r in sb.build_rows(events_all):
            h = float(r["minutes_alive"]) / 60
            if h >= seen.get(r["sandbox"], (None, -1))[1]:
                seen[r["sandbox"]] = (first[r["sandbox"]], h)
    ev_h = fac_h = out_h = 0.0
    months = {}
    for sid, (t, h) in seen.items():
        ev = next((ev for ev in evs if ev["start"] <= t < ev["end"]), None)
        kind = "build" if not ev else ("facilitator" if sid in (ev.get("exclude") or []) else "event")
        if kind == "event":
            ev_h += h
        elif kind == "facilitator":
            fac_h += h
        else:
            out_h += h
        m = months.setdefault(t[:7], dict(month=t[:7], event=0.0, facilitator=0.0, build=0.0))
        m[kind] += h
    total = ev_h + fac_h + out_h
    solved = sum(e["stages_solved"] for e in events)
    n_x = len(all_x)
    started = sum(x["furthest"] >= 1 for x in all_x)
    finishers = sum(x["finished"] for x in all_x)
    boots = [x["boot_s"] for x in all_x if x["boot_s"] is not None]
    cand = [g for g in st_rows if g["reached"] >= 3 and g["solve_rate"] is not None]
    hardest = min(cand, key=lambda g: (g["solve_rate"], -g["reached"])) if cand else None
    summary = dict(events=len(events), sandboxes=n_x, finishers=finishers,
                   started=started, finish_rate=round(finishers / started, 3) if started else None,
                   event_hours=round(ev_h, 2), facilitator_hours=round(fac_h, 2), build_hours=round(out_h, 2),
                   total_hours=round(total, 2), build_share=round(out_h / total, 3) if total else None,
                   stages_solved=solved, hours_per_stage=round(ev_h / solved, 2) if solved else None,
                   hours_per_event=round(total / len(events), 1) if events else None,
                   median_boot_s=st.median(boots) if boots else None,
                   hardest=dict(n=hardest["n"], title=hardest["title"], solved=hardest["solved"], reached=hardest["reached"]) if hardest else None,
                   logs_from=min((t for t, _ in seen.values()), default=None))
    unused_h = sum(e["unused_hours"] + e["never_started_hours"] for e in events)
    arr_all = [a for e in events for a in e["arrivals"]]
    meds = [e["arrival_median"] for e in events if e["arrival_median"] is not None]
    late_n = sum(e["late"] for e in events)
    summary.update(unused=sum(e["unused"] for e in events), never_started=sum(e["never_started"] for e in events),
                   unused_hours=round(unused_h, 2), unused_share=round(unused_h / ev_h, 3) if ev_h else None,
                   arrivals=len(arr_all), late=late_n, late_share=round(late_n / len(arr_all), 3) if arr_all else None,
                   start_gap=round(st.median(meds), 1) if meds else None,
                   late_min=LATE_MIN)
    pct = lambda x: f"{100 * x:.0f}%" if x is not None else "–"
    hd = summary["hardest"]
    tiles_ = [
        dict(key="events", value=summary["events"], label="events run", info=LAB_INFO["events"]),
        dict(key="sandboxes", value=n_x, label="participants' sandboxes" + (f" ({n_x - started} never started)" if n_x - started else ""),
             info=LAB_INFO["sandboxes"]),
        dict(key="finish_rate", value=pct(summary["finish_rate"]), label=f"finished every challenge ({finishers})", info=LAB_INFO["finish_rate"]),
        dict(key="per_stage", value=f"{summary['hours_per_stage']:.1f} h" if summary["hours_per_stage"] else "–",
             label=f"sandbox hours per stage passed ({solved} passed)", info=LAB_INFO["per_stage"]),
        dict(key="hardest", value=hd["title"] if hd else "–",
             label=f"hardest stage: {hd['solved']} of {hd['reached']} passed" if hd else "hardest stage", info=LAB_INFO["hardest"]),
        dict(key="total", value=f"{total:.1f} h", label="in all, build and testing included", info=LAB_INFO["total"]),
        dict(key="build_share", value=pct(summary["build_share"]), label=f"build and testing ({out_h:.1f} h)", info=LAB_INFO["build_share"]),
        dict(key="per_event", value=f"{summary['hours_per_event']:.1f} h" if summary["hours_per_event"] else "–",
             label="per event, build and testing included", info=LAB_INFO["per_event"]),
        dict(key="unused", value=f"{unused_h:.1f} h", label=f"in sandboxes nobody used ({summary['unused'] + summary['never_started']}), {pct(summary['unused_share'])} of event hours",
             info=LAB_INFO["unused"]),
        dict(key="start_gap", value=f"{summary['start_gap']:.0f} min" if meds else "–",
             label="from the session start to the room's typical first challenge" if meds else "to get started (no session times set)",
             info=LAB_INFO["start_gap"]),
        dict(key="late", value=pct(summary["late_share"]) if arr_all else "–",
             label=f"stragglers: more than {LATE_MIN} min after the rest of their room ({late_n} of {len(arr_all)})" if arr_all else "stragglers (no session times set)",
             info=LAB_INFO["late"]),
    ]
    pot = config.team_pot(tr.get("team_pot"), root) if tr.get("team_pot") else None
    return dict(track=track, lab=lab_name(track, root), title=tr.get("title") or track, team_pot=pot["name"] if pot else None,
                tiles=tiles_, summary=summary, events=events, stages=st_rows,
                months=[dict(m, event=round(m["event"], 2), facilitator=round(m["facilitator"], 2), build=round(m["build"], 2))
                        for _, m in sorted(months.items())])


def labs(root="."):
    """Tracks with events, and how many events each has."""
    out = {}
    for ev in load_events(root):
        o = out.setdefault(ev["track"], dict(track=ev["track"], lab=ev["lab"], events=0))
        o["events"] += 1
    return sorted(out.values(), key=lambda o: (-o["events"], o["lab"]))


def all_events(root=".", get=None):
    """One row per event with a log: the numbers to compare across every workshop."""
    get = get or (lambda ev: event_data(ev, root))
    rows = []
    for ev in load_events(root):
        if not resolve_log(ev, root)[0]:
            continue
        d = get(ev)
        S, X = d["summary"], d["sandboxes"]
        rows.append(dict(
            key=ev["key"], title=ev["title"], lab=ev["lab"], track=ev["track"],
            start=min((x["start"] for x in X), default=ev["start"]), tz_hours=ev["tz_hours"],
            team_pot=d["team_pot"]["name"], pot_hours=d["team_pot"]["track_hours"],
            sandboxes=S["sandboxes"], excluded=S.get("excluded_count", 0), hours=S["hours"],
            track_hours=S.get("track_hours"), hot_start_hours=S.get("hot_start_hours"),
            finishers=S["finishers"], idle_hours=S["idle_hours"], idle_share=S["idle_share"],
            wasted_hours=S.get("wasted_hours"), wasted_pot_share=S.get("wasted_pot_share"),
            after_end_hours=S.get("after_end_hours"), running_at_end=S.get("running_at_end"),
            session_end=S.get("session_end")))
    rows.sort(key=lambda r: r["start"])
    return dict(events=rows, grace_min=GRACE_MIN)
