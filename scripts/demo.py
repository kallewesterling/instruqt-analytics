"""Run the app on the example data, in a temporary copy of the repo.

Usage: python scripts/demo.py [--port 8799] [--dir DIR]

Copies the repo's files (not config/, data/ or reports/) to a temporary
folder, or DIR, uses config.example/ as its config, writes the synthetic log
with examples/make_example_log.py, and serves the app from there. Your own
config/ and data/ are never read or written, so this is the safe way to look
at the app, try a change or take screenshots.

smoke_test.py uses make_demo() from here.
"""
import argparse
import os
import shutil
import subprocess
import sys
import tempfile

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PRIVATE = ("config/", "data/", "reports/")


def repo_files():
    """Tracked and new files, minus ignored ones and the private folders."""
    out = subprocess.run(["git", "ls-files", "-co", "--exclude-standard"], cwd=REPO,
                         capture_output=True, text=True, check=True).stdout.split("\n")
    return [f for f in out if f and not f.startswith(PRIVATE) and os.path.isfile(os.path.join(REPO, f))]


def make_demo(target=None):
    """Build the demo folder and return its path."""
    target = target or tempfile.mkdtemp(prefix="instruqt-analytics-demo-")
    for f in repo_files():
        os.makedirs(os.path.join(target, os.path.dirname(f)), exist_ok=True)
        shutil.copy2(os.path.join(REPO, f), os.path.join(target, f))
    shutil.copytree(os.path.join(target, "config.example"), os.path.join(target, "config"), dirs_exist_ok=True)
    os.makedirs(os.path.join(target, "reports"), exist_ok=True)
    subprocess.run([sys.executable, "examples/make_example_log.py"], cwd=target, check=True, capture_output=True)
    return target


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8799)
    ap.add_argument("--dir", help="build the demo here instead of a temporary folder")
    o = ap.parse_args()
    d = make_demo(o.dir)
    print(f"Demo folder: {d}", flush=True)
    env = dict(os.environ, PYTHONPATH=os.path.join(d, "src"))
    os.chdir(d)
    os.execvpe(sys.executable, [sys.executable, "-m", "instruqt_analytics.serve", "--port", str(o.port)], env)


if __name__ == "__main__":
    main()
