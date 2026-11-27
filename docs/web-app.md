# The web app

```
python -m instruqt_analytics.serve [--port 8765]
```

Then open http://localhost:8765. The app only listens on 127.0.0.1, because it shows the internal view, with sandbox IDs and log lines. It reads `config/` and `data/logs/` on every request, so a new log pull or a config change shows up when you reload.

The screenshots below are from the [example data](getting-started.md#try-it-with-the-example).

## Overview

Pick an event at the top. Every headline card has an (i) that says how the number is worked out (the same text as [How the numbers are worked out](metrics.md)). Click the sandboxes card to jump to the sandbox table.

![Overview: headline cards, how far people got, time on each challenge, and sandboxes over time](images/overview.png)

- **How far people got:** how many sandboxes reached each challenge. Click a challenge to list who stopped there.
- **Time on each challenge:** one dot per sandbox, the room's median as a tick and the time limit as red dashes. Click a dot to open that sandbox.
- **Sandboxes over time:** sandboxes running, against those still before their last action. The gap between the lines is time after the last action, which is where idle and wasted hours come from.

Further down are the views a CTF leaderboard shows, built from the same log:

![Standings and progress over time](images/overview-progress.png)

- **Standings:** ranked by challenges solved, then by time to the last solve, with a pip per challenge (hatched when skipped).
- **Progress over time:** one row per sandbox, showing which challenge was open, solves, skips and failed Checks.

![Stage by stage, and where people got stuck](images/overview-stuck.png)

- **Stage by stage:** reached, solved and skipped per challenge, median minutes against the limit, and first-try passes.
- **Where people got stuck:** each failed Check's FAIL message, grouped when only a typed value, digest or number differs. Click one to see which sandboxes hit it.

At the bottom are the **sandbox table** (sortable, with filters for finished, idle and errors) and **failed skips**: solve scripts that exited with an error, grouped by their last line. Click a failed skip to read the log 5 lines either side of each failure. Click any sandbox anywhere on the page for a panel with every step it took, the time since it started, and the FAIL message of each failed Check.

**Export** downloads the event as a single HTML file, in the internal or the shareable build. See [Reports](reports.md).

## Compare

![Compare: all events, and one lab's events side by side](images/compare.png)

- **All events:** a sortable table across every event: sandboxes, hours, Hot Start hours, finishers, time after the last action, and wasted hours with their share of the pot. Click a row to open the event.
- **One lab, event by event:** pick a lab to see every event run on it side by side, with charts of how far each room got, time on each challenge, sandboxes over time lined up on the session start, and per-challenge reach, solve and median-time curves.

## Team pots

![Team pots: each allowance against the dashboard and the pulled logs](images/pots.png)

Each pot from `config/team-pots.yaml`: its terms, the latest Instruqt dashboard reading against its track and Hot Start hours, the hours found in the pulled logs, and where those hours went, event by event. **What the logs cover** lists each log file's first and last entry, so you can see whether the pulls are complete.

Reports show hours and shares of a pot rather than dollars: the hours are prepaid, so an event costs nothing extra until its pot runs out.

## Labs

![Labs: a lab's whole cost and where it loses people](images/labs.png)

One lab across all its events, build and testing included. Each card and chart says why it matters. The cards cover events run, finish rate, hours per stage passed, the hardest stage, total hours, the share spent on build and testing, and hours per event. Below them:

- **Where the hours went:** participants at events, facilitators and tests, and build and testing, by month.
- **Stages, every event pooled:** passed, skipped and stopped per stage, with first-check passes and time over the limit.
- **Getting started, still playing over time, sandboxes nobody used,** and a table of events.

## Logs

Lists the files in `data/logs/`, with pulls still running marked as such. Click one to read it 1,000 lines a page, with search.
