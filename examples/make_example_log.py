"""Write a synthetic Instruqt CLI log for the example config.

Usage: python examples/make_example_log.py [out file]
Default: data/logs/example-lab_2026-03-01_2026-03-31.log

Everything in it is made up: a 4-challenge track, build and testing
sandboxes, and two events. The first has a Hot Start pool of 10 (8 claimed,
2 left unclaimed), 6 cold starts and a facilitator; the second has 9 cold
starts. Players fail Checks, skip (sometimes unsuccessfully) and stop early. It has the same
line format as `instruqt track logs`, so it exercises every page of the app.
"""
import datetime as dt
import os
import random
import string
import sys

TRACK = "examp1etrack"
SLUG = "example-org/example-lab"
CHALLENGES = ["ch1aaaaaaaaa", "ch2bbbbbbbbb", "ch3ccccccccc", "ch4ddddddddd"]
FAILS = {
    "ch1aaaaaaaaa": ["FAIL: the file hello.txt doesn't exist yet."],
    "ch2bbbbbbbbb": ["FAIL: the image isn't tagged as app:v1.", "FAIL: the build hasn't been run."],
    "ch3ccccccccc": ["FAIL: the service is still answering on port 8080."],
    "ch4ddddddddd": ["FAIL: the health check still returns 500.", "FAIL: the config file has a syntax error."],
}
T0 = dt.datetime(2026, 3, 10, 12, 40)  # pool boot, UTC

rnd = random.Random(7)
lines = []


def sid():
    return "".join(rnd.choice(string.ascii_lowercase + string.digits) for _ in range(12))


def emit(t, s, msg, sev="INFO"):
    lines.append((t, f"{t:%Y-%m-%dT%H:%M:%SZ} {s} {sev}: {msg}"))


def script(t, s, action, cid=None, fail=None, sev_fail=False, secs=None):
    """One lifecycle action; returns the time it finished."""
    emit(t, s, "executing challenge lifecycle script" if cid else "executing track lifecycle script")
    if cid:
        emit(t, s, f"Executing action: {action} for challenge: {cid}")
    name = f"{action}-workstation"
    emit(t, s, f"Starting script: {name}")
    t += dt.timedelta(seconds=secs or rnd.randint(1, 4))
    if fail and action == "check":
        emit(t, s, f"{name}: {fail}")
        emit(t, s, "script was aborted")
        return t
    if fail and action == "solve":
        emit(t, s, f"{name}: Job for app.service failed because the control process exited with error code.")
        emit(t, s, f"{name}: Error running script: script exited non-zero: exit status 1", "ERROR")
        emit(t, s, "solve failed: script exited non-zero: exit status 1", "ERROR")
        return t
    emit(t, s, f"Finished running script: {name}")
    emit(t, s, f"All scripts completed for action: {action}")
    return t


def boot(t, s):
    emit(t, s, "Setting up environment")
    wd = f"/terraform/{TRACK}/{s}/plans/core"
    emit(t + dt.timedelta(seconds=1), s, f"Running terraform init; workdir: {wd}")
    emit(t + dt.timedelta(seconds=4), s, "Terraform has been successfully initialised.")
    emit(t + dt.timedelta(seconds=4), s, f"Running terraform apply; workdir: {wd}")
    t += dt.timedelta(seconds=rnd.randint(55, 80))
    emit(t, s, "Terraform apply has been successful")
    t += dt.timedelta(seconds=6)
    return script(t, s, "setup", secs=rnd.randint(60, 150))


def teardown(t, s):
    wd = f"/terraform/{TRACK}/{s}/plans/core"
    emit(t, s, "executing track lifecycle script")
    emit(t, s, f"Running terraform init; workdir: {wd}")
    emit(t + dt.timedelta(seconds=3), s, "Terraform has been successfully initialised.")
    emit(t + dt.timedelta(seconds=3), s, f"Running terraform destroy; workdir: {wd}")
    emit(t + dt.timedelta(seconds=40), s, "Terraform destroy succeeded")


def play(t, s, stop_after, skill):
    """Work through the challenges; stop_after = how many to attempt."""
    for i, cid in enumerate(CHALLENGES[:stop_after]):
        t = script(t, s, "setup", cid, secs=rnd.randint(2, 30))
        t += dt.timedelta(minutes=rnd.uniform(4, 14) / skill)
        solved = False
        for _ in range(rnd.randint(0, 3) if skill < 1.3 else rnd.randint(0, 1)):
            t = script(t, s, "check", cid, fail=rnd.choice(FAILS[cid]))
            t += dt.timedelta(minutes=rnd.uniform(1, 5) / skill)
        if rnd.random() < 0.15:  # skip instead of passing
            t = script(t, s, "solve", cid, fail=(cid == "ch3ccccccccc" and rnd.random() < 0.5), secs=rnd.randint(20, 60))
            solved = True
        if not solved:
            t = script(t, s, "check", cid)
        if i < stop_after - 1 or stop_after == len(CHALLENGES):
            t = script(t, s, "cleanup", cid)
    return t


def event(day, pool=0, unclaimed=0, cold=0, facilitator=None, straggler=True):
    """One event on `day` (a datetime at the session start, UTC)."""
    if facilitator:  # starts early, clicks through everything, stays up to the end
        t = boot(day - dt.timedelta(minutes=25), facilitator)
        play(t + dt.timedelta(minutes=1), facilitator, 4, 3.0)
        teardown(day + dt.timedelta(minutes=130), facilitator)
    boot_at = day - dt.timedelta(minutes=20)
    for k in range(pool):  # a Hot Start pool, booted together
        s = sid()
        boot(boot_at + dt.timedelta(seconds=rnd.randint(0, 40)), s)
        if k >= pool - unclaimed:  # never claimed: the pool expires them after an hour
            teardown(boot_at + dt.timedelta(minutes=62), s)
            continue
        claim = day + dt.timedelta(minutes=5 + rnd.uniform(0, 12))
        end = play(claim, s, rnd.choice([1, 2, 3, 4, 4, 4]), rnd.uniform(0.8, 1.8))
        teardown(end + dt.timedelta(minutes=rnd.uniform(1, 40)), s)
    for k in range(cold):  # started on demand, some late
        s = sid()
        t = boot(day + dt.timedelta(minutes=rnd.uniform(0, 45)), s)
        end = play(t + dt.timedelta(seconds=rnd.randint(5, 40)), s, rnd.choice([0, 1, 2, 3, 4, 4, 4]), rnd.uniform(0.8, 1.6))
        teardown(end + dt.timedelta(minutes=(75 if straggler and k == 0 else rnd.uniform(1, 25))), s)


# Build and testing before the first event: counts against the track's pot.
for day in (dt.datetime(2026, 3, 4, 9, 0), dt.datetime(2026, 3, 6, 14, 0)):
    s = sid()
    t = boot(day, s)
    teardown(play(t + dt.timedelta(minutes=2), s, 4, 2.5) + dt.timedelta(minutes=10), s)

# Example Conference 2026: Hot Start pool of 10 (8 claimed), 6 cold starts, a facilitator.
event(dt.datetime(2026, 3, 10, 13, 0), pool=10, unclaimed=2, cold=6, facilitator="facil1tat0r0")
# Example Meetup: smaller, no pool, everyone starts on demand.
event(dt.datetime(2026, 3, 24, 17, 0), cold=9, straggler=False)

out = sys.argv[1] if len(sys.argv) > 1 else "data/logs/example-lab_2026-03-01_2026-03-31.log"
os.makedirs(os.path.dirname(out) or ".", exist_ok=True)
with open(out, "w") as fh:
    fh.write(f"==> Finding track by slug: {SLUG} \n==> Tailing logs for track '{SLUG}' (ID: {TRACK})\n")
    for _, line in sorted(lines, key=lambda x: x[0]):
        fh.write(line + "\n")
print("wrote", out, f"({len(lines)} lines)")
