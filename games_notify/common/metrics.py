"""EN: Prometheus metrics and /healthz on METRICS_PORT (meant for an internal network; do not publish it to the internet).
RU: Метрики Prometheus и /healthz на METRICS_PORT (для внутренней сети; не публикуйте его в интернет).
"""

import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HELP = {
    "games_notify_poll_total": ("counter", "Source polls by result"),
    "games_notify_events_total": ("counter", "Created events by source"),
    "games_notify_digest_parts_total": ("counter", "Digest parts: ok / rejected / retry"),
    "games_notify_last_poll_ok_timestamp": ("gauge", "Time of the last successful poll of a source"),
    "games_notify_pending_events": ("gauge", "Events waiting for the digest"),
    "games_notify_alerts_total": ("counter", "Urgent alerts that bypass the digest (token, API change) by result"),
    "games_notify_info": ("gauge", "Version and role"),
    # EN: 0.2.2, for the Grafana dashboard: poll duration, events from the database per window, digests, coverage
    # RU: 0.2.2, для дашборда Grafana: длительность опроса, события из базы за период, сводки, охват
    "games_notify_poll_duration_seconds": ("gauge", "Duration of the last poll of a source"),
    "games_notify_recent_events": ("gauge", "Events in the database for the window period (24h / 7d) by kind"),
    "games_notify_recent_events_by_game": ("gauge", "Events in the database for 7 days by game"),
    "games_notify_last_digest_timestamp": ("gauge", "Time of the last digest part accepted by the alert gateway"),
    "games_notify_next_digest_timestamp": ("gauge", "Time of the next digest"),
    "games_notify_tracked": ("gauge", "What is tracked: games in total and per event kind"),
}


class Metrics:
    def __init__(self):
        self.lock = threading.Lock()
        self.values = {}
        self.heartbeat = time.time()

    def _key(self, name, labels):
        return name, tuple(sorted((labels or {}).items()))

    def inc(self, name, labels=None, by=1):
        with self.lock:
            k = self._key(name, labels)
            self.values[k] = self.values.get(k, 0) + by

    def set(self, name, value, labels=None):
        with self.lock:
            self.values[self._key(name, labels)] = value

    def clear(self, name):
        """EN: Drop all series of a metric (for values recomputed from the database: a vanished label must not keep a stale value).
        RU: Убрать все ряды метрики (для значений, пересчитанных из базы: исчезнувшая метка не должна держать старое число).
        """
        with self.lock:
            for k in [k for k in self.values if k[0] == name]:
                del self.values[k]

    def render(self):
        lines = []
        with self.lock:
            items = sorted(self.values.items())
        done = set()
        for (name, labels), v in items:
            if name not in done and name in HELP:
                typ, text = HELP[name]
                lines += ["# HELP %s %s" % (name, text), "# TYPE %s %s" % (name, typ)]
                done.add(name)
            lab = ",".join('%s="%s"' % (k, str(val).replace('"', "'")) for k, val in labels)
            lines.append("%s%s %s" % (name, "{%s}" % lab if lab else "", v))
        return "\n".join(lines) + "\n"


def serve(metrics, port, stale_after=180):
    class H(BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path == "/metrics":
                body, code = metrics.render().encode(), 200
            elif self.path == "/healthz":
                ok = time.time() - metrics.heartbeat < stale_after  # the main loop is alive · главный цикл жив
                body, code = (b"ok\n", 200) if ok else (b"main loop stalled\n", 503)
            else:
                body, code = b"not found\n", 404
            self.send_response(code)
            self.send_header("Content-Type", "text/plain; version=0.0.4; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *a):
            pass

    srv = ThreadingHTTPServer(("0.0.0.0", port), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv
