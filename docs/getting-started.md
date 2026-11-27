# Getting started

## Install

Needs Python 3.10 or later. Install into a virtual environment in the repo (`.venv/` is git-ignored):

```
python3 -m venv .venv
.venv/bin/pip install -e .
```

Then either run commands with `.venv/bin/python`, or activate the environment first with `source .venv/bin/activate` and use `python`. Every command below assumes you run it from the repo root.

## Try it with the example

`config.example/` describes a made-up lab, two events run on it and two team pots. `examples/make_example_log.py` writes a synthetic log to match: build and testing sandboxes, a Hot Start pool, cold starts, a facilitator, failed Checks, skips and people who stop early. None of it is real.

```
cp -r config.example config
python examples/make_example_log.py
python -m instruqt_analytics.serve
```

Open http://localhost:8765 and pick an event. The screenshots in [the web app guide](web-app.md) come from this example.

## Use your own data

1. **Describe your tracks.** Add a file per track to `config/tracks/` with its challenge titles and time limits (see [Configuration](configuration.md#tracks)). The logs only carry challenge IDs, so without this file challenges are numbered rather than named.
2. **Pull the logs.** Sign in to the Instruqt CLI (`instruqt auth login`), list your tracks in `config/pulls.yaml`, and run `scripts/pull-logs.sh --batch config/pulls.yaml`. Logs land in `data/logs/`. See [Pulling logs](pulling-logs.md).
3. **Describe your events.** Add each event to `config/events.yaml`: the track, the time window, the time zone and the log file. Sandboxes whose first log entry falls in the window are the event's cohort.
4. **Set up team pots** (optional). If your Instruqt hours come in separate allowances, list them in `config/team-pots.yaml` and name one per event.
5. **Open the app**, or export a report for an event (see [Reports](reports.md)).

`config/`, `data/` and `reports/` are git-ignored, because your config describes real events and contracts, and Instruqt exports and anything built from them can contain participants' names and emails.

### Keeping private words out of commits

Even with `config/` ignored, a real name can slip into a commit: an example in the docs, a comment, a commit message. To catch that before it reaches GitHub, list the words in `config/private-terms.txt` (names, customers, internal tools, contract figures; one per line) and install the pre-push check:

```
scripts/check-private-terms.sh --install-hook
```

From then on, every push checks each commit's files and message against those words, plus every 12-character ID in `config/*.yaml`, and stops the push if any turn up. Run `scripts/check-private-terms.sh` by itself to check the current commit.

## What's in the repo

| Path | Holds |
| --- | --- |
| `src/instruqt_analytics/` | The package: `sandboxes.py` (log parsing), `data.py` (event and lab numbers), `report.py` (exported HTML), `serve.py` and `web/` (the web app), `sources.py` (reading a CTF leaderboard's logs), `config.py` (the YAML files) |
| `scripts/` | `pull-logs.sh` (bounded log pulls), `demo.py` (the app on the example data, in a temporary copy), `smoke_test.py` (end-to-end check on the example), `screenshots.sh` (regenerates `docs/images/`), `metrics-doc.py` (writes `docs/metrics.md`), `check-private-terms.sh` (a pre-push check, see below) |
| `config/` | Your inputs (create it from `config.example/`) |
| `config.example/` | A made-up set of the same files |
| `examples/` | `make_example_log.py` |
| `data/` | Raw inputs (git-ignored) |
| `reports/` | Generated reports (git-ignored) |
