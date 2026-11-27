"""Local web app.

Usage: python3 -m instruqt_analytics.serve [--port 8765]
Then open http://localhost:8765

Binds to 127.0.0.1 only: the app shows the internal view (identifiers
included), so it is never exposed on the network. Standard library only.
"""
import argparse
import json
import os
import re
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from . import config, data, report

WEB = os.path.join(os.path.dirname(__file__), "web")
TS = re.compile(rb"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ")
_cache = {}


def cached_event(ev):
    log, partial = data.resolve_log(ev)
    if not log:
        return None
    key = (ev["key"], log, os.path.getmtime(log), json.dumps(ev, sort_keys=True))
    if key not in _cache:
        _cache.clear() if len(_cache) > 20 else None
        _cache[key] = data.event_data(ev, log=log)
        _cache[key]["event"]["partial"] = partial
    return _cache[key]


def cached_pots():
    d = "data/logs"
    files = sorted(os.listdir(d)) if os.path.isdir(d) else []
    stamp = tuple((f, os.path.getmtime(os.path.join(d, f))) for f in files) + tuple(
        (c, os.path.getmtime(c)) for c in ("config/team-pots.yaml", "config/events.yaml") if os.path.exists(c))
    key = ("pots", stamp)
    if key not in _cache:
        _cache[key] = data.pots_usage()
    return _cache[key]


def cached_lab(track):
    d = "data/logs"
    files = sorted(f for f in os.listdir(d) if f.split("_", 1)[0] == track) if os.path.isdir(d) else []
    stamp = tuple((f, os.path.getmtime(os.path.join(d, f))) for f in files) + tuple(
        (c, os.path.getmtime(c)) for c in ("config/events.yaml", f"config/tracks/{track}.yaml") if os.path.exists(c))
    key = ("lab", track, stamp)
    if key not in _cache:
        _cache[key] = data.lab_summary(track, get=cached_event)
    return _cache[key]


def pulls():
    out = []
    d = "data/logs"
    for f in sorted(os.listdir(d)) if os.path.isdir(d) else []:
        p = os.path.join(d, f)
        with open(p, "rb") as fh:
            fh.seek(max(0, os.path.getsize(p) - 4096))
            tail = TS.findall(fh.read())
        out.append(dict(file=f.replace(".partial", ""), running=f.endswith(".partial"),
                        mb=round(os.path.getsize(p) / 1e6, 1), last=tail[-1].decode() if tail else None))
    return out


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def send(self, code, body, ctype="application/json", extra=None):
        b = body if isinstance(body, bytes) else body.encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(b)))
        self.send_header("Cache-Control", "no-store")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(b)

    def do_GET(self):
        u = urllib.parse.urlparse(self.path)
        q = urllib.parse.parse_qs(u.query)
        parts = [p for p in u.path.split("/") if p]
        try:
            if not parts:
                return self.static("index.html")
            if parts[0] == "static" and len(parts) == 2:
                return self.static(parts[1])
            if parts == ["api", "events"]:
                evs = []
                for ev in data.load_events():
                    log, partial = data.resolve_log(ev)
                    evs.append(dict(key=ev["key"], title=ev["title"], track=ev["track"], lab=ev["lab"], start=ev["start"],
                                    available=bool(log), partial=partial))
                return self.send(200, json.dumps(evs))
            if parts == ["api", "pulls"]:
                return self.send(200, json.dumps(pulls()))
            if parts == ["api", "all-events"]:
                return self.send(200, json.dumps(data.all_events(get=cached_event)))
            if parts == ["api", "labs"]:
                return self.send(200, json.dumps(data.labs()))
            if parts == ["api", "lab"]:
                track = (q.get("track") or [""])[0]
                return self.send(200, json.dumps(cached_lab(track)))
            if parts == ["api", "compare"]:
                track = (q.get("track") or [""])[0]
                return self.send(200, json.dumps(data.compare(track, get=cached_event)))
            if parts == ["api", "pots"]:
                return self.send(200, json.dumps(cached_pots()))
            if parts == ["api", "log"]:
                f = (q.get("file") or [""])[0]
                n = lambda k, dflt: int((q.get(k) or [dflt])[0])
                if q.get("line"):
                    r = data.log_context(f, n("line", 1), n("n", 5), (q.get("sandbox") or [None])[0] or None)
                elif q.get("q"):
                    r = data.log_lines(f, q=q["q"][0], offset=n("offset", 0), limit=min(n("limit", 500), 2000))
                else:
                    start = n("start", 1)
                    r = data.log_lines(f, start, start + min(n("limit", 500), 2000) - 1)
                return self.send(200, json.dumps(r))
            if len(parts) == 3 and parts[:2] == ["api", "event"]:
                d = cached_event(data.load_event(parts[2]))
                return self.send(200, json.dumps(d)) if d else self.send(404, '{"error":"no log file yet"}')
            if len(parts) == 2 and parts[0] == "export":
                build = (q.get("build") or ["internal"])[0]
                if build not in ("internal", "shareable"):
                    return self.send(400, "bad build")
                ev = data.load_event(parts[1])
                d = cached_event(ev)
                if not d:
                    return self.send(404, "no log file yet", "text/plain")
                htmlb = report.render(d, build)
                extra = {} if q.get("view") else {
                    "Content-Disposition": f'attachment; filename="{ev["key"]}_{build}.html"'}
                return self.send(200, htmlb, "text/html; charset=utf-8", extra)
            self.send(404, "not found", "text/plain")
        except KeyError:
            self.send(404, '{"error":"unknown event"}')
        except FileNotFoundError as e:
            self.send(404, json.dumps({"error": f"not found: {e}"}))
        except Exception as e:  # show the error in the UI rather than hanging
            self.send(500, json.dumps({"error": f"{type(e).__name__}: {e}"}))

    def static(self, name):
        p = os.path.join(WEB, os.path.basename(name))
        if not os.path.exists(p):
            return self.send(404, "not found", "text/plain")
        ctype = {"html": "text/html", "js": "text/javascript", "css": "text/css"}.get(p.rsplit(".", 1)[-1], "text/plain")
        body = open(p, "rb").read()
        if p.endswith("index.html"):
            body = config.apply_branding(body.decode("utf-8")).encode("utf-8")
        self.send(200, body, ctype + "; charset=utf-8")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8765)
    o = ap.parse_args()
    srv = ThreadingHTTPServer(("127.0.0.1", o.port), H)
    print(f"instruqt-analytics on http://localhost:{o.port}  (Ctrl-C to stop)")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
