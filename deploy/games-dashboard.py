#!/usr/bin/env python3
"""EN: Generate the Grafana dashboard "games-notify · Steam & Twitch" and upload it through the Grafana HTTP API.

  Data source: Prometheus scraping the games-notify containers, e.g.
    job games-notify-steam  -> <steam container>:9893/metrics
    job games-notify-twitch -> <twitch container>:9894/metrics
  Uses the 0.2.2+ metrics: events for 24 h / 7 d by kind and game, poll duration, digests, coverage.
  Re-running overwrites the dashboard (same uid).

  Usage:
    python3 games-dashboard.py --print                          only print the dashboard JSON
    GRAFANA_TOKEN=... python3 games-dashboard.py                create/update the dashboard
    GRAFANA_TOKEN=... python3 games-dashboard.py --check        run every panel query through the Prometheus datasource

  The Grafana token (service account, Editor role) is read from the GRAFANA_TOKEN environment variable,
  or from a file given with --token-file (either the bare token or a line TOKEN=...).
RU: Собирает дашборд Grafana "games-notify · Steam & Twitch" и загружает его через HTTP API Grafana.

  Источник данных: Prometheus, который опрашивает контейнеры games-notify, например:
    job games-notify-steam  -> <контейнер steam>:9893/metrics
    job games-notify-twitch -> <контейнер twitch>:9894/metrics
  Использует метрики версии 0.2.2 и новее: события за 24 ч / 7 дн по видам и играм, длительность опроса, сводки, охват.
  Повторный запуск перезаписывает дашборд (тот же uid).

  Использование:
    python3 games-dashboard.py --print                          только вывести JSON дашборда
    GRAFANA_TOKEN=... python3 games-dashboard.py                создать/обновить дашборд
    GRAFANA_TOKEN=... python3 games-dashboard.py --check        выполнить запрос каждой панели через источник Prometheus

  Токен Grafana (сервисный аккаунт, роль Editor) берётся из переменной окружения GRAFANA_TOKEN
  или из файла, заданного через --token-file (сам токен или строка TOKEN=...).
"""
# ruff: noqa: E501 - long Grafana JSON literals, wrapping them reads worse · длинные JSON Grafana, с переносами хуже
import argparse
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request

ap = argparse.ArgumentParser(description="Generate and upload the games-notify Grafana dashboard.")
ap.add_argument("--print", dest="print_only", action="store_true", help="only print the dashboard JSON, do not upload")
ap.add_argument("--check", action="store_true", help="run every panel query through the Prometheus datasource")
ap.add_argument("--grafana-url", default=os.environ.get("GRAFANA_URL", "http://localhost:3000"),
                help="Grafana base URL (default: $GRAFANA_URL or http://localhost:3000)")
ap.add_argument("--token-file", help="file with the Grafana API token (bare token or TOKEN=...); default: $GRAFANA_TOKEN")
ap.add_argument("--datasource-uid", default=os.environ.get("GRAFANA_DATASOURCE_UID", "prometheus"),
                help="uid of the Prometheus datasource (default: $GRAFANA_DATASOURCE_UID or 'prometheus')")
ap.add_argument("--folder", default="", help="Grafana folder title to put the dashboard in (default: General)")
ap.add_argument("--uid", default="games-notify", help="dashboard uid (default: games-notify)")
ap.add_argument("--steam-job", default="games-notify-steam", help="Prometheus job of the steam role")
ap.add_argument("--twitch-job", default="games-notify-twitch", help="Prometheus job of the twitch role")
ap.add_argument("--utc-offset", type=int, default=4, help="DISPLAY_UTC_OFFSET of the service, shown in panel hints (default: 4)")
args = ap.parse_args()

PROM = {"type": "prometheus", "uid": args.datasource_uid}
UID, TITLE = args.uid, "games-notify · Steam & Twitch"
_ctx = {}


def token():
    if args.token_file:
        with open(args.token_file) as f:
            lines = [ln.strip() for ln in f if ln.strip()]
        tok = next((ln.split("=", 1)[1].strip() for ln in lines if ln.startswith("TOKEN=")), lines[0] if lines else "")
    else:
        tok = os.environ.get("GRAFANA_TOKEN", "").strip()
    if not tok:
        sys.exit("ERROR: no Grafana token: set GRAFANA_TOKEN or pass --token-file")
    return tok


def call(path, body=None, method=None):
    if "tok" not in _ctx:
        _ctx["tok"] = token()
    req = urllib.request.Request(args.grafana_url.rstrip("/") + path, data=None if body is None else json.dumps(body).encode(),
                                 headers={"Authorization": f"Bearer {_ctx['tok']}", "Content-Type": "application/json"},
                                 method=method or ("GET" if body is None else "POST"))
    try:
        b = urllib.request.urlopen(req).read()
        return json.loads(b) if b else {}
    except urllib.error.HTTPError as e:
        sys.exit(f"ERROR {path}: {e.code} {e.read().decode()[:300]}")
    except urllib.error.URLError as e:
        sys.exit(f"ERROR {path}: {e.reason}")


# EN: Palette: Steam blue and Twitch purple identify "who"; green/orange/red are used for state only.
# RU: Палитра: синий Steam и фиолетовый Twitch показывают, «кто это»; зелёный/оранжевый/красный - только состояние.
STEAM, TWITCH = "#66C0F4", "#9146FF"
GREEN, RED, ORANGE, YELLOW, GREY = "#56A64B", "#E02F44", "#FF9830", "#F2CC0C", "#8E8E8E"
ids = iter(range(1, 1000))
STEAM_JOB, TWITCH_JOB = f'job="{args.steam_job}"', f'job="{args.twitch_job}"'

# EN: event kind -> (label, colour); same icons as in the Telegram digest
# RU: вид события -> (подпись, цвет); те же значки, что в сводке Telegram
KINDS = {
    "build": ("🔧 builds", "#5794F2"), "patch": ("📝 patch notes", "#73BF69"), "news": ("📰 announcements", "#B877D9"),
    "dlc": ("🧩 DLC", "#FADE2A"), "discount": ("💸 discounts", "#FF9830"), "discount_end": ("⌛ discount ended", "#C4A76B"),
    "price": ("💲 prices", "#F2495C"), "new": ("🎁 new campaigns", TWITCH), "start": ("▶️ campaign started", "#CA95E5"),
    "ending": ("⏳ campaign ending", "#8F3BB8"),
}
SOURCES = {
    "BUILDS": ("🔧 builds (steamcmd)", "#5794F2"), "NEWS": ("📰 news (ISteamNews)", "#B877D9"),
    "PRICES": ("💲 prices (store)", "#F2495C"), "DLC": ("🧩 DLC (store)", "#FADE2A"),
    "CAMPAIGNS": ("🎁 Twitch Drops (GQL)", TWITCH),
}


def tgt(expr, legend="", ref="A", instant=False, fmt=None):
    t = {"datasource": PROM, "expr": expr, "legendFormat": legend, "refId": ref, "range": not instant, "instant": instant}
    if fmt:
        t["format"] = fmt
    return t


def named(mapping):
    """EN: override: series/field by name -> label and colour (for event kinds and sources).
    RU: override: ряд/поле по имени -> подпись и цвет (для видов событий и источников).
    """
    return [{"matcher": {"id": "byName", "options": k},
             "properties": [{"id": "displayName", "value": label}, {"id": "color", "value": {"mode": "fixed", "fixedColor": color}}]}
            for k, (label, color) in mapping.items()]


def stat(title, expr, x, y, w=3, h=4, unit="none", steps=None, desc="", mappings=None, no_value="0", decimals=None,
         color_mode="background", spark=False):
    d = {"unit": unit, "color": {"mode": "thresholds"}, "noValue": no_value,
         "thresholds": {"mode": "absolute", "steps": steps or [{"color": STEAM, "value": None}]}}
    if mappings:
        d["mappings"] = mappings
    if decimals is not None:
        d["decimals"] = decimals
    return {"id": next(ids), "type": "stat", "title": title, "description": desc, "datasource": PROM,
            "gridPos": {"h": h, "w": w, "x": x, "y": y}, "targets": [tgt(expr, instant=not spark)],
            "fieldConfig": {"defaults": d, "overrides": []},
            "options": {"colorMode": color_mode, "graphMode": "area" if spark else "none", "justifyMode": "center",
                        "textMode": "value", "wideLayout": True,
                        "reduceOptions": {"calcs": ["lastNotNull"], "fields": "", "values": False}}}


def ts(title, targets, x, y, w=12, h=8, unit="short", stack=False, bars=False, desc="", overrides=None, legend_calcs=None):
    return {"id": next(ids), "type": "timeseries", "title": title, "description": desc, "datasource": PROM,
            "gridPos": {"h": h, "w": w, "x": x, "y": y}, "targets": targets,
            "fieldConfig": {"defaults": {"unit": unit, "min": 0, "custom": {
                "drawStyle": "bars" if bars else "line", "lineWidth": 1 if bars else 2, "fillOpacity": 80 if bars else 12,
                "gradientMode": "none" if bars else "opacity", "barAlignment": 0,
                "stacking": {"mode": "normal" if stack else "none"}, "showPoints": "never", "spanNulls": True,
                "axisSoftMin": 0}},
                "overrides": overrides or []},
            "options": {"legend": {"displayMode": "list", "placement": "bottom", "calcs": legend_calcs or []},
                        "tooltip": {"mode": "multi", "sort": "desc"}}}


def bars(title, expr, legend, x, y, w=6, h=8, overrides=None, desc="", color=None):
    d = {"unit": "none", "decimals": 0, "min": 0, "color": {"mode": "fixed", "fixedColor": color} if color else {"mode": "palette-classic"},
         "noValue": "nothing yet"}
    return {"id": next(ids), "type": "bargauge", "title": title, "description": desc, "datasource": PROM,
            "gridPos": {"h": h, "w": w, "x": x, "y": y}, "targets": [tgt(expr, legend, instant=True)],
            "fieldConfig": {"defaults": d, "overrides": overrides or []},
            "options": {"orientation": "horizontal", "displayMode": "gradient", "valueMode": "color", "showUnfilled": True,
                        "namePlacement": "left", "sizing": "manual", "minVizHeight": 14, "maxVizHeight": 22,
                        "reduceOptions": {"calcs": ["lastNotNull"], "fields": "", "values": False}}}


def row(title, y):
    return {"id": next(ids), "type": "row", "title": title, "collapsed": False, "gridPos": {"h": 1, "w": 24, "x": 0, "y": y}}


UP = [{"type": "value", "options": {"0": {"text": "DOWN", "color": RED}, "1": {"text": "OK", "color": GREEN}}}]
BAD_IF_ANY = [{"color": GREEN, "value": None}, {"color": ORANGE, "value": 1}, {"color": RED, "value": 5}]
PENDING = [{"color": GREEN, "value": None}, {"color": STEAM, "value": 1}, {"color": ORANGE, "value": 60}]

panels = [
    row("Now", 0),
    stat("Steam", f'max(up{{{STEAM_JOB}}})', 0, 1, mappings=UP, no_value="DOWN",
         desc="The steam role container answers Prometheus scrapes"),
    stat("Twitch Drops", f'max(up{{{TWITCH_JOB}}})', 3, 1, mappings=UP, no_value="not deployed",
         steps=[{"color": GREY, "value": None}],
         desc="The twitch role runs once a Twitch Android client token is configured (README, \"Twitch token\")"),
    stat("Games tracked", 'max(games_notify_tracked{what="apps"})', 6, 1, decimals=0, color_mode="value",
         desc="Steam: games from STEAM_APPS / STEAM_APPS_*"),
    stat("Events, 24 h", 'sum(games_notify_recent_events{period="24h"})', 9, 1, decimals=0, color_mode="value",
         desc="Everything that went (or will go) into the hourly digests over the last day"),
    stat("Events, 7 days", 'sum(games_notify_recent_events{period="7d"})', 12, 1, decimals=0, color_mode="value"),
    stat("Waiting for digest", 'sum(games_notify_pending_events)', 15, 1, decimals=0, steps=PENDING,
         desc="Accumulated since the last digest; sent at the top of the hour"),
    stat("Next digest in", 'min(games_notify_next_digest_timestamp) - time()', 18, 1, unit="s", decimals=0,
         color_mode="value", desc="Digests are sent hourly at :00 (GMT%+d)" % args.utc_offset),
    stat("Poll failures, 24 h", 'sum(increase(games_notify_poll_total{result="error"}[24h])) or vector(0)', 21, 1,
         decimals=0, steps=BAD_IF_ANY, desc="Failed source polls; the next poll retries automatically"),

    row("Events", 5),
    ts("New events by source",
       [tgt('sum by (source) (increase(games_notify_events_total[$__interval]))', "{{source}}")],
       0, 6, w=12, h=8, bars=True, stack=True, overrides=named(SOURCES), legend_calcs=["sum"],
       desc="How many events a source added to the digest queue. The first pass after installation is silent (it records the baseline)"),
    bars("By kind · 7 days", 'sum by (kind) (games_notify_recent_events{period="7d"})', "{{kind}}", 12, 6,
         overrides=named(KINDS)),
    bars("Most active games · 7 days", 'topk(10, sum by (game) (games_notify_recent_events_by_game))', "{{game}}", 18, 6,
         color=STEAM),

    row("Sources and digests", 14),
    {"id": next(ids), "type": "table", "title": "Sources", "datasource": PROM,
     "description": "When a source was last polled successfully, how long the poll took, successful and failed polls over the last day",
     "gridPos": {"h": 7, "w": 12, "x": 0, "y": 15},
     "targets": [tgt('time() - max by (source) (games_notify_last_poll_ok_timestamp)', ref="A", instant=True, fmt="table"),
                 tgt('max by (source) (games_notify_poll_duration_seconds)', ref="B", instant=True, fmt="table"),
                 tgt('sum by (source) (increase(games_notify_poll_total{result="ok"}[24h]))', ref="C", instant=True, fmt="table"),
                 tgt('sum by (source) (increase(games_notify_poll_total{result="error"}[24h])) or sum by (source) (games_notify_last_poll_ok_timestamp) * 0',
                     ref="D", instant=True, fmt="table")],
     "transformations": [{"id": "merge", "options": {}},
                         {"id": "organize", "options": {"excludeByName": {"Time": True},
                                                        "indexByName": {"source": 0, "Value #A": 1, "Value #B": 2, "Value #C": 3, "Value #D": 4},
                                                        "renameByName": {"source": "source", "Value #A": "polled ago",
                                                                         "Value #B": "duration", "Value #C": "ok, 24 h",
                                                                         "Value #D": "failed, 24 h"}}}],
     "fieldConfig": {"defaults": {"decimals": 0, "custom": {"align": "auto", "cellOptions": {"type": "auto"}}}, "overrides": [
         {"matcher": {"id": "byName", "options": "source"}, "properties": [{"id": "mappings", "value": [
             {"type": "value", "options": {k: {"text": v[0]} for k, v in SOURCES.items()}}]}, {"id": "custom.width", "value": 210}]},
         {"matcher": {"id": "byName", "options": "polled ago"}, "properties": [
             {"id": "unit", "value": "s"}, {"id": "custom.cellOptions", "value": {"type": "color-text"}},
             {"id": "thresholds", "value": {"mode": "absolute", "steps": [
                 {"color": GREEN, "value": None}, {"color": ORANGE, "value": 7200}, {"color": RED, "value": 21600}]}}]},
         {"matcher": {"id": "byName", "options": "duration"}, "properties": [{"id": "unit", "value": "s"}, {"id": "decimals", "value": 1}]},
         {"matcher": {"id": "byName", "options": "failed, 24 h"}, "properties": [
             {"id": "custom.cellOptions", "value": {"type": "color-background", "mode": "basic"}},
             {"id": "thresholds", "value": {"mode": "absolute", "steps": BAD_IF_ANY}}]}]},
     "options": {"showHeader": True, "cellHeight": "sm", "sortBy": [{"displayName": "source", "desc": False}]}},
    ts("Poll duration", [tgt('max by (source) (games_notify_poll_duration_seconds)', "{{source}}")],
       12, 15, w=6, h=7, unit="s", overrides=named(SOURCES),
       desc="steamcmd (builds) is the slowest: 1-3 min, the first pass up to 7 min"),
    ts("Telegram digests (parts)", [
        tgt('sum by (result) (increase(games_notify_digest_parts_total[$__interval]))', "{{result}}"),
        tgt('sum(games_notify_pending_events)', "waiting for digest", "B")],
       18, 15, w=6, h=7, bars=False, legend_calcs=["sum"],
       overrides=[{"matcher": {"id": "byName", "options": "ok"}, "properties": [
                      {"id": "displayName", "value": "accepted by gateway"}, {"id": "color", "value": {"mode": "fixed", "fixedColor": GREEN}},
                      {"id": "custom.drawStyle", "value": "bars"}, {"id": "custom.fillOpacity", "value": 80}]},
                  {"matcher": {"id": "byName", "options": "retry"}, "properties": [
                      {"id": "displayName", "value": "gateway unavailable"}, {"id": "color", "value": {"mode": "fixed", "fixedColor": ORANGE}},
                      {"id": "custom.drawStyle", "value": "bars"}]},
                  {"matcher": {"id": "byName", "options": "rejected"}, "properties": [
                      {"id": "displayName", "value": "rejected"}, {"id": "color", "value": {"mode": "fixed", "fixedColor": RED}},
                      {"id": "custom.drawStyle", "value": "bars"}]},
                  {"matcher": {"id": "byName", "options": "waiting for digest"}, "properties": [
                      {"id": "color", "value": {"mode": "fixed", "fixedColor": STEAM}}, {"id": "custom.lineStyle", "value": {"fill": "dash", "dash": [6, 4]}}]}],
       desc="Hourly digest parts accepted by the alert gateway, and the event queue between digests"),
]

dash = {"uid": UID, "title": TITLE, "tags": ["games", "steam", "twitch", "games-notify"], "timezone": "browser",
        "refresh": "5m", "time": {"from": "now-7d", "to": "now"}, "schemaVersion": 39, "panels": panels,
        "description": "games-notify: Steam game changes (builds, patch notes, DLC, prices) and Twitch Drops; hourly digests through the alert gateway."}

if args.print_only:
    print(json.dumps(dash, ensure_ascii=False, indent=1))
    sys.exit(0)

if args.check:
    bad = 0
    for p in panels:
        for t in p.get("targets", []):
            q = t["expr"].replace("$__interval", "5m")
            r = call("/api/datasources/proxy/uid/%s/api/v1/query?%s" % (PROM["uid"], urllib.parse.urlencode({"query": q})))
            n = len(r.get("data", {}).get("result", []))
            if r.get("status") != "success":
                bad += 1
            print("%-38s %-2s %s %d" % (p["title"][:38], t["refId"], r.get("status"), n))
    sys.exit(1 if bad else 0)

fuid = None
if args.folder:
    folders = call("/api/folders?limit=200")
    fuid = next((f["uid"] for f in folders if f["title"] == args.folder), None)
    if fuid is None:
        sys.exit(f"ERROR: Grafana folder {args.folder!r} not found")
res = call("/api/dashboards/db", {"dashboard": dash, "folderUid": fuid, "overwrite": True, "message": "games-dashboard.py"})
print("dashboard:", res.get("url"))
