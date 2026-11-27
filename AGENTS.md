# AGENTS.md

Guidance for coding agents (and people) working on this repo. The user-facing docs are in [docs/](docs/README.md); read [docs/configuration.md](docs/configuration.md) before changing anything config-related.

## What this is

A local tool that reads Instruqt track logs and shows who used the sandbox hours (by event, lab and team pot) and how well each lab works (drop-off, time per challenge, failed Checks, skips, boot time, idle time). It has a web app (`serve.py` + `web/`) and exports self-contained HTML reports (`report.py`). Python 3.10+, standard library plus PyYAML, vanilla JavaScript, no build step.

## Privacy rules (read first)

A clone of this repo may hold its owner's **real, private data** next to the code. All of it is git-ignored:

- `config/`: real events, contract terms, customer and partner names, track IDs, branding
- `data/`: raw Instruqt logs and CSV exports, which contain participants' names and emails
- `reports/`: reports built from them

So:

- **Never commit, quote or summarise anything from `config/`, `data/` or `reports/`** in code, comments, docs, tests, examples, commit messages, PR descriptions or issues. Don't copy real event names, people, companies, sandbox IDs, invite IDs or figures into the repo, not even as an example. Use the made-up names in `config.example/` (Example Conference 2026, Example Lab, `example-lab`).
- **Don't read those folders unless the task needs it**, and don't change or delete anything in them. Reading `config/` to reproduce a bug on the owner's data is fine; writing to it isn't.
- **Work on the example data instead.** `python scripts/demo.py` serves the app from a temporary copy using `config.example/` and a synthetic log; `python scripts/smoke_test.py` checks everything there. Neither touches `config/` or `data/`.
- **Don't run `git add -f`** on ignored paths, and don't take `config/`, `data/` or `reports/` out of `.gitignore`.
- A **pre-push hook** (`scripts/check-private-terms.sh`, installed with `--install-hook`) blocks pushes whose files or commit messages contain words from `config/private-terms.txt` or IDs from `config/*.yaml`. If it blocks a push, fix the commit; never bypass it with `--no-verify`.
- Keep the **shareable report** guarantee: `data.anonymise()` replaces sandbox IDs before the data goes into the file, `report.render()` refuses to write a shareable file that still contains one, and log lines are only in the internal build. Any new field that carries a sandbox ID, a participant or a log line must be handled in `anonymise()`.
- The web app binds to **127.0.0.1 only**, because it shows the internal view. Keep it that way.

## Commands

Run from the repo root.

```
python3 -m venv .venv && .venv/bin/pip install -e .   # once
python scripts/smoke_test.py        # the check to run after every change
python scripts/demo.py              # serve the app on the example data (port 8799)
scripts/screenshots.sh              # regenerate docs/images/ (macOS, Chrome)
python scripts/metrics-doc.py       # regenerate docs/metrics.md from data.py
scripts/check-private-terms.sh      # check HEAD for private terms (needs config/private-terms.txt)
```

On the owner's own data: `python -m instruqt_analytics.serve` (port 8765), `python -m instruqt_analytics.report <event key> [--build shareable]`, `python -m instruqt_analytics.sandboxes <log> <out.csv>`, `scripts/pull-logs.sh` (needs the signed-in `instruqt` CLI; don't run it unless asked).

There is no unit test suite. `scripts/smoke_test.py` is the test: it builds the demo, writes the CSV and every report build, checks key numbers on the example, calls every API endpoint and the exports, and parses `app.js` with node if it's installed. It must pass before you commit.

## Layout and data flow

```
log file ──> sandboxes.py ──> data.py ──┬─> serve.py ──> /api/* JSON ──> web/app.js
(CLI .log or   parse lines,    per-event, │
 .jsonl.gz)    one row per     per-lab,   └─> report.py ──> one HTML file
               sandbox         per-pot        (web/ inlined, data embedded)
                               numbers
config/*.yaml ──> config.py ──> data.py
```

- `sandboxes.py`: reads both log formats into entries `{ts, sandbox, severity, message, challenge, ...}`, infers each CLI entry's challenge from the preceding `Executing action: <action> for challenge: <id>` line, orders challenges by when sandboxes set them up, and builds one row per sandbox (`build_rows`). Its CSV columns are part of the documented output (docs/reports.md).
- `data.py`: everything the app shows, as plain dicts. `event_data()` (one event: tiles, challenges, sandboxes, timeline, failures), `lab_summary()` (one lab across events), `compare()`, `all_events()`, `pots_usage()` (team pots from every file in `data/logs/`), `anonymise()` (shareable build), and the log viewer helpers. `TILE_INFO` and `LAB_INFO` hold the explanation behind each (i) button.
- `config.py`: reads the YAML files, and `apply_branding()` fills the `<!--brand:X-->…<!--/brand:X-->` slots in `web/index.html` from `config/branding.yaml`.
- `serve.py`: a standard-library HTTP server. Routes are in `H.do_GET`; results are cached by log file modification time.
- `report.py`: `render()` inlines `web/style.css` and `web/app.js` into `web/index.html` with the event's data as JSON. It replaces three exact strings in `index.html` (the `<title>`, the stylesheet `<link>` and the `<script src>`), and fails loudly if one changes; keep them as they are or update `render()` too. `render_static()` is the older report with charts drawn in Python.
- `web/app.js`: one file, no framework. Each page has a function (`render` for Overview, `compareLab`/`allEvents` for Compare, `pots`, `labPage`, `pulls`) and charts are hand-built SVG (`svg()`, `el()`). When `EMBED` is set (an exported report) it reads the embedded data and fetches nothing.
- `sources.py`: optional, reads logs that a CTF leaderboard repo kept. Read-only by design.
- `examples/make_example_log.py`: writes the synthetic log, with a fixed random seed.

### What the parser relies on in the logs

CLI lines are `TIMESTAMP SANDBOX SEVERITY: message`. The analysis keys on these messages, so a change in Instruqt's wording breaks it: `Setting up environment`, `Running terraform apply`, `Terraform apply has been successful`, `executing track lifecycle script`, `Executing action: <setup|check|solve|cleanup> for challenge: <id>`, `All scripts completed for action: <action>`, `script was aborted` (a failed Check), `solve failed` (a failed skip) and `Terraform destroy succeeded`. Lines of the form `<script-name>: ...` are script output (`is_script_output()`); a failed Check's message is the `FAIL:` line before `script was aborted`.

### Known limitations

- **Hot Start detection is a heuristic** (`hot_start()` in data.py): a sandbox that sat ready more than `POOL_WAIT_S` (3 minutes) before challenge 1's setup was pooled. An on-demand sandbox whose player never opened the first challenge looks the same as an unclaimed pool sandbox, so it's counted as one. The example data shows this (see `EXPECT` in `smoke_test.py`).
- CLI logs have no participant or invite fields, so facilitators can't be told from players automatically; events list them under `exclude_sandboxes`.
- Team pot totals only cover the logs that were pulled.

## Conventions

- **Dependencies:** standard library plus PyYAML. Don't add a dependency (Python or a JavaScript library or CDN) without asking; exported reports must work offline with nothing fetched.
- **Shell scripts** must run on macOS's bash 3.2 (no associative arrays, no `mapfile`, no `${var,,}`).
- **Times** are UTC everywhere in data and config (`2026-03-10T13:00:00Z`); an event's `timezone` only affects display.
- **UI text** is plain, short sentences that say what a number is and how it's worked out. Explanations behind (i) buttons live in `TILE_INFO` and `LAB_INFO` in data.py; after changing them, run `python scripts/metrics-doc.py` (don't edit docs/metrics.md by hand).
- **CSS** uses the custom properties at the top of `web/style.css`, with light and dark values; add new colours there, for both themes, and to the print block. `report.py`'s static CSS has its own copy.
- **Config:** a new field goes in `config.py` (if it needs parsing), in `config.example/`, and in docs/configuration.md.
- Keep the app working with no `config/branding.yaml`, no `team-pots.yaml`, no track file and no session times: all of them are optional.

## Before you commit

1. `python scripts/smoke_test.py` passes.
2. If you changed the example generator or the analysis and the numbers moved on purpose, update `EXPECT` and `CSV_ROWS` in `smoke_test.py`, and say why in the commit message.
3. If you changed what a page looks like, run `scripts/screenshots.sh` (or say that the screenshots need regenerating).
4. If you changed an explanation in `TILE_INFO` or `LAB_INFO`, run `python scripts/metrics-doc.py`.
5. Update the docs in `docs/` that describe what you changed.
6. Nothing from `config/`, `data/` or `reports/` is in the diff or the commit message.
