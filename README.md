# instruqt-analytics

Turns [Instruqt](https://instruqt.com) track logs into answers to two questions:

1. **Who used the hours?** Sandbox hours per event, per lab and per team pot (the separate allowances of hours on a contract), including build, testing and Hot Start pools, against the Instruqt dashboard.
2. **How well do the labs work?** How far people got, time on each challenge against its limit, failed Checks and their messages, broken skips, boot time, idle and wasted sandbox time, and hours per finisher.

It runs as a local web app, and exports any event as a single self-contained HTML report, in an internal build or a shareable one with identifiers removed.

![The Overview page for an example event](docs/images/overview.png)

<sub>All screenshots use the made-up example data that ships with the repo.</sub>

## Quick start

Needs Python 3.10 or later.

```
python3 -m venv .venv
.venv/bin/pip install -e .
source .venv/bin/activate

cp -r config.example config
python examples/make_example_log.py
python -m instruqt_analytics.serve
```

Then open http://localhost:8765. To use your own tracks and events, see [Getting started](docs/getting-started.md#use-your-own-data).

## What you get

| | |
| --- | --- |
| **Overview** of one event: headline numbers, drop-off, time per challenge, standings, progress over time, where people got stuck, every sandbox's steps | ![Standings and progress over time](docs/images/overview-progress.png) |
| **Compare** every event, and every run of one lab side by side | ![Compare](docs/images/compare.png) |
| **Labs:** one lab's whole cost, build and testing included, and where it loses people | ![Labs](docs/images/labs.png) |
| **Team pots:** each allowance against the Instruqt dashboard and the pulled logs | ![Team pots](docs/images/pots.png) |

More in [the web app guide](docs/web-app.md).

## Documentation

- [Getting started](docs/getting-started.md)
- [The web app](docs/web-app.md)
- [Configuration](docs/configuration.md)
- [Pulling logs](docs/pulling-logs.md)
- [Reports](docs/reports.md)
- [How the numbers are worked out](docs/metrics.md)

## Privacy

Instruqt exports and logs can contain participants' names and emails, so `data/` and `reports/` are git-ignored, and the web app only listens on 127.0.0.1. The shareable report build replaces sandbox IDs and leaves out log lines before the data goes into the file.

## Status

Early, and built for one team's use first. Issues and pull requests are welcome: [AGENTS.md](AGENTS.md) covers how the code fits together, the privacy rules and the checks to run, for people and coding agents alike.

## License

MIT. See [LICENSE](LICENSE).
