# Configuration

Everything you maintain lives in `config/`, as YAML. Start from `config.example/`:

```
cp -r config.example config
```

| File | What it's for | Needed? |
| --- | --- | --- |
| [`events.yaml`](#events) | Each event: track, time window, time zone, log file | Yes |
| [`tracks/<slug>.yaml`](#tracks) | Challenge titles and time limits per track | Recommended |
| [`team-pots.yaml`](#team-pots) | Separate allowances of Instruqt hours | Optional |
| [`pulls.yaml`](#pulls) | Which tracks `scripts/pull-logs.sh --batch` pulls, from when | Optional |
| [`branding.yaml`](#branding) | Your logo and name in the app and reports | Optional |
| [`sources.yaml`](#sources) | Where a CTF leaderboard's logs are | Optional |

Times are UTC everywhere in the config, written like `2026-03-10T13:00:00Z`. Each event's `timezone` only changes how times are shown.

## Events

`config/events.yaml` is a list, one entry per event:

```yaml
- key: example-conference-2026        # short ID, used in URLs and file names
  track: example-lab                  # track slug; matches config/tracks/example-lab.yaml
  title: Example Conference 2026      # shown in the app and the reports
  start: 2026-03-10T12:30:00Z         # event window, UTC
  end: 2026-03-10T15:00:00Z
  timezone:
    label: Example City (CET)         # shown next to times
    offset_hours: 1                   # from UTC
  log: data/logs/example-lab_2026-03-01_2026-03-31.log
  team_pot: main                      # optional; default_pot in team-pots.yaml otherwise
  session:                            # optional: the scheduled lab time, UTC
    start: 2026-03-10T13:00:00Z
    end: 2026-03-10T15:00:00Z
  exclude_sandboxes:                  # optional
    - id: facil1tat0r0
      reason: "Facilitator's screen, started before the players."
```

- **The window decides the cohort.** Every sandbox whose first log entry falls between `start` and `end` belongs to the event. Make the window start before a Hot Start pool boots, so the pool's sandboxes (and their hours) are in, and end it late enough to catch late joiners. Several events can share one log file.
- **`session`** is the time the lab was scheduled for. With it, the app shows how long people took to get started, who arrived late, and how many sandboxes were still running, and for how long, after the session ended.
- **`exclude_sandboxes`** takes facilitator, presenter and test sandboxes out of the event's numbers. Their hours still count against the team pot, as facilitator and test hours. Note the evidence in `reason`, for whoever reads the config next. The CLI log format has no invite or participant fields, so the app can't tell a facilitator from a player by itself.

## Tracks

`config/tracks/<slug>.yaml`, one file per track. The logs only carry challenge IDs, so this is where titles and time limits come from:

```yaml
slug: example-lab
org: example-org                      # your Instruqt organization (for your reference)
track_id: "examp1etrack"              # for your reference
team_pot: main                        # pot for hours outside any event window (build, testing)
title: "Example Lab: Four Small Steps"
short_title: Example Lab              # used in menus; title otherwise

challenges:
  - id: "ch1aaaaaaaaa"                # the challenge ID, as it appears in the log
    slug: getting-started
    title: Getting Started
    time_limit_min: 15                # optional
```

Challenges are matched to the log by `id`, falling back to their order in the list. Without a track file, challenges are numbered in the order sandboxes set them up and shown as "Challenge 1", "Challenge 2" and so on.

To find the IDs, look for `Executing action: setup for challenge: <id>` lines in a log. Time limits are the `timelimit` values (in seconds) in each challenge's `assignment.md`.

## Team pots

`config/team-pots.yaml`. If your Instruqt hours come in separate allowances, for example a base contract and a top-up one team paid for, each is a pot:

```yaml
default_pot: main

pots:
  - key: main
    name: Main
    kind: Base contract               # optional, shown under the name
    price_usd: 5000                   # optional
    start: 2026-01-01
    end: 2026-12-31
    track_hours: 500
    hot_start_hours: 100
    status: ...                       # optional note, shown under the name
    terms:                            # optional, shown under "Contract terms"
      - Consumption of Tracks up to 500 hours.
    readings:                         # optional: Instruqt dashboard readings, any order
      - date: 2026-03-25
        track_hours_used: 31.5
        hot_start_hours_used: 6.4
        note: Example reading.
```

- Each event draws on the pot named by its `team_pot`, or `default_pot`.
- Sandboxes outside every event window (building, testing, dry runs) draw on their track's `team_pot`, or `default_pot`.
- The **Team pots** page compares the latest reading with the hours found in the pulled logs. The logs only see what you've pulled, so pull every track from the start of the contract to get a full count.

## Pulls

`config/pulls.yaml`, the tracks `scripts/pull-logs.sh --batch` pulls:

```yaml
- track: example-lab
  start: 2026-03-01T00:00:00Z         # UTC
  end: 2026-03-31T00:00:00Z           # optional; now if left out
  note: For humans.
```

See [Pulling logs](pulling-logs.md).

## Branding

`config/branding.yaml`. Without it, the menu shows a plain "Instruqt analytics" wordmark.

```yaml
name: Instruqt analytics              # caption under the logo
logo: config/branding/logo.svg        # top of the menu
mark: config/branding/mark.svg        # shown when the menu is collapsed
```

The SVGs are inlined into the page and into every exported report. Use `fill="currentColor"` in them, so they follow the light and dark themes.

## Sources

`config/sources.yaml`, only if you run CTFs with a leaderboard that keeps its own copy of the log. See [Pulling logs](pulling-logs.md#a-ctf-leaderboards-logs).

```yaml
leaderboard:
  path: ~/code/my-ctf-leaderboard     # or set INSTRUQT_LEADERBOARD
```
