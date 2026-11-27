# Pulling logs

The app reads Instruqt track logs in either of two formats:

- **CLI captures** (`.log`): the output of `instruqt track logs`, one line per entry (`TIMESTAMP SANDBOX SEVERITY: message`). `scripts/pull-logs.sh` makes these.
- **Browser exports** (`.jsonl.gz`): downloaded from the track's logs in the Instruqt UI, one JSON entry per line. These also carry participant and invite fields, which the CLI drops.

Put them in `data/logs/` (git-ignored). The Team pots page adds up every file there.

## scripts/pull-logs.sh

`instruqt track logs` starts at `--since` and then follows new entries forever, and it can go quiet for minutes while it works through weeks with no activity. The script runs it in the background and stops it when:

- it prints an entry past the end time (default: now), or
- nothing new has arrived for 15 minutes, or
- you press Ctrl-C.

Entries after the end time are trimmed. You need the `instruqt` CLI on your `PATH`, signed in with `instruqt auth login`.

One track, from a start time to now, or to an end time:

```
scripts/pull-logs.sh example-lab 2026-03-01T00:00:00Z
scripts/pull-logs.sh example-lab 2026-03-10T12:00:00Z 2026-03-10T16:00:00Z
```

Every track in `config/pulls.yaml`, in parallel:

```
scripts/pull-logs.sh --batch config/pulls.yaml
```

Files land in `data/logs/<slug>_<start date>_<end date>.log`, as `.partial` while the pull runs (the app shows those as still running). Times are UTC.

Settings, as environment variables:

| Variable | Default | What it does |
| --- | --- | --- |
| `SEVERITY` | `INFO` | Passed to `instruqt track logs --severity` |
| `IDLE_SECONDS` | `900` | Stop after this long with nothing new |
| `POLL_SECONDS` | `15` | How often to check progress |
| `OUT_DIR` | `data/logs` | Where files go |

After two quiet minutes the script prints a hint. If the last entry it shows looks like the track's latest activity, press **Ctrl-C**: the pull finishes cleanly (trimmed, renamed, summary printed) instead of waiting out the 15 minutes. The CLI can go quiet for 3 to 4 minutes over empty weeks mid-pull, so don't stop it while the last entry is still well in the past.

If the script says it stopped before reaching the end time, either the track had no activity after the last entry, or the pull stalled. Run it again from the last timestamp to check.

## A CTF leaderboard's logs

If you run CTFs with a leaderboard that streams the track log and keeps its own copy, `instruqt_analytics.sources` can read it, as a cross-check on your pulls or to fill a gap in them. It expects:

- `reports/<run>/log.txt` and `runs/<run>/log.txt`: saved `instruqt track logs` output
- `ctf.db`: SQLite, a table `log` with columns `ctf, t, p, s, m` (CTF slug, timestamp, sandbox, severity, message)

Set the path in `config/sources.yaml` or `INSTRUQT_LEADERBOARD`. The leaderboard is only read: `ctf.db` is copied to a temporary folder and the copy opened read-only.

```
python -m instruqt_analytics.sources list
python -m instruqt_analytics.sources show <run>
python -m instruqt_analytics.sources import <run> [--to DIR]
python -m instruqt_analytics.sources compare <run> [our log]
```

`<run>` is an ID from `list`: `reports/<name>`, `runs/<name>` or `db/<slug>`. `import` writes a CLI-format log to `data/imports/`, not `data/logs/`, so a window you also pulled isn't counted twice in the team pots. Point an event's `log:` at the imported file to use it.
