"""End-to-end check on the example data. Run it after any change.

Usage: python scripts/smoke_test.py

Builds the demo (see demo.py) in a temporary folder, so your own config/ and
data/ are never touched, then checks that:
  - the per-sandbox CSV, both report builds and the static report are written;
  - the shareable report holds no sandbox ID;
  - the example's key numbers come out as expected (the log is generated
    with a fixed seed, so they only change if the analysis or the generator does);
  - every page's API endpoint answers with JSON, and the app's index and
    exports are served;
  - app.js parses (if node is installed).
Exits non-zero, with what failed, on the first problem.
"""
import csv
import json
import os
import shutil
import socket
import subprocess
import sys
import time
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from demo import make_demo  # noqa: E402

LOG = "data/logs/example-lab_2026-03-01_2026-03-31.log"
# Expected example numbers: (sandboxes, finishers, Hot Start claimed, never claimed, excluded).
# "Never claimed" includes on-demand sandboxes whose player never opened the
# first challenge: from the logs they look like unclaimed pool sandboxes (see
# hot_start() in data.py). The conference has 2 real ones plus 1 such; the
# meetup, with no pool, has 3 such.
EXPECT = {"example-conference-2026": (16, 8, 8, 3, 1), "example-meetup-2026": (9, 2, 0, 3, 0)}
CSV_ROWS = 28  # every sandbox in the log, build and testing included

failures = []


def check(ok, what):
    print(("  ok   " if ok else "  FAIL ") + what)
    if not ok:
        failures.append(what)


def run(d, *args):
    env = dict(os.environ, PYTHONPATH=os.path.join(d, "src"))
    return subprocess.run([sys.executable, *args], cwd=d, env=env, capture_output=True, text=True)


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def get(port, path):
    with urllib.request.urlopen(f"http://127.0.0.1:{port}{path}", timeout=60) as r:
        return r.status, r.read()


def main():
    d = make_demo()
    print(f"Demo folder: {d}")
    rows = []
    try:
        print("Command line")
        r = run(d, "-m", "instruqt_analytics.sandboxes", LOG, "reports/sandboxes.csv")
        check(r.returncode == 0, "sandboxes CSV written" + (f": {r.stderr.strip()[-300:]}" if r.returncode else ""))
        if r.returncode == 0:
            rows = list(csv.DictReader(open(os.path.join(d, "reports/sandboxes.csv"))))
            check(len(rows) == CSV_ROWS, f"CSV has {CSV_ROWS} sandboxes (got {len(rows)})")
        for ev in EXPECT:
            for args, out in (([], f"{ev}_internal.html"), (["--build", "shareable"], f"{ev}_shareable.html"),
                              (["--static"], f"{ev}_internal_static.html")):
                r = run(d, "-m", "instruqt_analytics.report", ev, *args)
                check(r.returncode == 0 and os.path.exists(os.path.join(d, "reports", out)),
                      f"report {out}" + (f": {r.stderr.strip()[-300:]}" if r.returncode else ""))
        ids = {row["sandbox"] for row in rows} if rows else set()
        page = open(os.path.join(d, "reports/example-conference-2026_shareable.html"), encoding="utf-8").read()
        check(not any(i in page for i in ids), "shareable report holds no sandbox ID")

        print("Numbers")
        r = run(d, "-c", "import json; from instruqt_analytics import data; "
                     "print(json.dumps({k: data.event_data(data.load_event(k))['summary'] for k in %r}))" % list(EXPECT))
        check(r.returncode == 0, "event_data runs" + (f": {r.stderr.strip()[-300:]}" if r.returncode else ""))
        if r.returncode == 0:
            got = json.loads(r.stdout)
            for ev, (n, fin, hs_c, hs_u, ex) in EXPECT.items():
                S = got[ev]
                have = (S["sandboxes"], S["finishers"], S.get("hs_claimed", 0), S.get("hs_unclaimed", 0), S.get("excluded_count", 0))
                check(have == (n, fin, hs_c, hs_u, ex),
                      f"{ev}: sandboxes, finishers, Hot Start claimed/unclaimed, excluded = {(n, fin, hs_c, hs_u, ex)} (got {have})")

        print("Web app")
        port = free_port()
        env = dict(os.environ, PYTHONPATH=os.path.join(d, "src"))
        srv = subprocess.Popen([sys.executable, "-m", "instruqt_analytics.serve", "--port", str(port)], cwd=d, env=env,
                               stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
        try:
            for _ in range(50):
                try:
                    get(port, "/api/events")
                    break
                except OSError:
                    time.sleep(0.2)
            status, body = get(port, "/")
            check(status == 200 and b"Instruqt analytics" in body, "index page")
            for path in ("/api/events", "/api/pulls", "/api/all-events", "/api/labs", "/api/lab?track=example-lab",
                         "/api/compare?track=example-lab", "/api/pots", "/api/event/example-conference-2026",
                         "/api/event/example-meetup-2026", f"/api/log?file={os.path.basename(LOG)}&start=1&limit=10"):
                try:
                    status, body = get(port, path)
                    j = json.loads(body)
                    check(status == 200 and not (isinstance(j, dict) and "error" in j), f"GET {path}")
                except Exception as e:  # noqa: BLE001
                    check(False, f"GET {path}: {e}")
            for b in ("internal", "shareable"):
                status, body = get(port, f"/export/example-conference-2026?build={b}&view=1")
                check(status == 200 and body.startswith(b"<!doctype html"), f"export {b}")
        finally:
            srv.terminate()
            srv.wait(timeout=10)

        print("JavaScript")
        if shutil.which("node"):
            r = subprocess.run(["node", "--check", os.path.join(d, "src/instruqt_analytics/web/app.js")],
                               capture_output=True, text=True)
            check(r.returncode == 0, "app.js parses" + (f": {r.stderr.strip()[-300:]}" if r.returncode else ""))
        else:
            print("  skip node isn't installed")
    finally:
        shutil.rmtree(d, ignore_errors=True)

    print()
    if failures:
        print(f"{len(failures)} check(s) failed.")
        sys.exit(1)
    print("All checks passed.")


if __name__ == "__main__":
    main()
