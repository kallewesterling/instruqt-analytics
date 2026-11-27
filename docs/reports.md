# Reports

## Event reports

```
python -m instruqt_analytics.report example-conference-2026
python -m instruqt_analytics.report example-conference-2026 --build shareable
```

Writes one self-contained HTML file to `reports/<event>_<build>.html`: the web app's interactive Overview page, with the CSS, the JavaScript and the event's data inlined. It opens offline from the file, needs no server and makes no requests, so it can be kept as the record of the event. The **Export** menu in the web app produces the same file.

What works in the file: the (i) on each headline card, hover numbers on every chart, clicking a challenge to list who stopped there, clicking a dot or a table row for that sandbox's actions, sorting and filters on the sandbox table, and the failed-skip rows. It ends with "How these numbers are worked out" (the text behind each (i)) and a footer saying how it was built. To print or save as PDF, use the browser: a print stylesheet drops the menu and pop-ups and prints in light colours.

### Internal and shareable builds

- **`internal`** (default): sandbox IDs included, and 5 log lines either side of each failed skip, so the failed-skip window works offline. Not for sending outside your team.
- **`shareable`**: sandbox IDs are replaced with "Sandbox 1, 2, ..." and facilitators with "Facilitator 1, ..." before the data goes into the file, and log lines are left out, so neither is in the file at all. Clicking a failed skip says log lines are only in the internal build. The file isn't written if any sandbox ID is still in it.

### Options

- `--log <file>` reads a different log file than the event's `log:` in `config/events.yaml`.
- `--out <file>` writes somewhere other than `reports/`.
- `--static` writes an older, non-interactive report (charts drawn in Python, no JavaScript) to `reports/<event>_<build>_static.html`.

The event's track, window, time zone and log file come from `config/events.yaml`, and challenge titles and time limits from `config/tracks/<track>.yaml` if it exists. Branding comes from `config/branding.yaml` (see [Configuration](configuration.md#branding)).

## Per-sandbox table

```
python -m instruqt_analytics.sandboxes data/logs/<file>.log reports/sandboxes.csv
```

One row per sandbox in the log: start and end (UTC), minutes alive, VM and track setup time, boot to the first challenge, the furthest challenge reached, whether it finished, errors, and per challenge its Checks, pass, skip, failed skips and minutes.

It reads a CLI capture (`.log`) or a browser export (`.jsonl.gz`). Challenge positions come from the order the challenges are set up in the log, so nothing is specific to a track. The CLI format has no participant or invite fields, so `participant` and `via_invite` are blank for CLI input. Everything else matches the browser export to within a second (CLI timestamps are whole seconds).
