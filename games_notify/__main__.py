"""EN: games-notify: python -m games_notify <role> [command]

  Roles:    steam  - steamdb-updates-notify (Steam: builds, patch notes, DLC, prices, discounts);
            twitch - twitch-drops-notify (Twitch Drops campaigns for the configured games).
  Commands: run (default) | once (one pass + digest; use with DRY_RUN=1 for testing) | check-config |
            send-test (a test digest with every notification kind - sent through the alert gateway).
  Also:     python -m games_notify healthcheck  - for the container HEALTHCHECK (port from METRICS_PORT).
RU: games-notify: python -m games_notify <роль> [команда]

  Роли:     steam  - steamdb-updates-notify (Steam: билды, патчноуты, DLC, цены, скидки);
            twitch - twitch-drops-notify (кампании Twitch Drops по заданным играм).
  Команды:  run (по умолчанию) | once (один проход + сводка; для проверки вместе с DRY_RUN=1) | check-config |
            send-test (тестовая сводка со всеми видами уведомлений - уходит через шлюз алертов).
  Ещё:      python -m games_notify healthcheck  - для HEALTHCHECK контейнера (порт из METRICS_PORT).
"""

import importlib
import logging
import os
import signal
import sys
import time
import urllib.request

from . import __version__
from .common import metrics as m
from .common import stopping, visord
from .common.base import ConfigError, Interrupted
from .common.store import Store

ROLES = ("steam", "twitch")


def next_digest_at(now, interval):
    # EN: Aligned to the top of the hour (interval=3600): the digest arrives at :00, not "an hour after a restart".
    # RU: По началу часа (interval=3600): сводка приходит в :00, а не «через час после перезапуска».
    return (int(now) // interval + 1) * interval


def refresh_stats(st, metrics, now=None, namer=str):
    """EN: Events for the last 24 h / 7 d by kind and for 7 d by game - read from the database, so they survive restarts.
      namer: grp -> game name (steam stores the appid, twitch already stores the name).
    RU: События за последние 24 ч / 7 дн по видам и за 7 дн по играм - читаются из базы, поэтому переживают перезапуск.
      namer: grp -> название игры (steam хранит appid, twitch - уже название).
    """
    now = now or time.time()
    week = st.stats(now - 7 * 86400)
    day = st.stats(now - 86400)
    for name in ("games_notify_recent_events", "games_notify_recent_events_by_game"):
        metrics.clear(name)
    for period, rows in (("7d", week), ("24h", day)):
        kinds = {}
        for _grp, kind, n in rows:
            kinds[kind] = kinds.get(kind, 0) + n
        for kind, n in kinds.items():
            metrics.set("games_notify_recent_events", n, {"kind": kind, "period": period})
    games = {}
    for grp, _kind, n in week:
        games[grp] = games.get(grp, 0) + n
    for grp, n in games.items():
        metrics.set("games_notify_recent_events_by_game", n, {"game": namer(grp)})


def poll(role, cfg, st, metrics, log, name, fn):
    t0 = time.monotonic()
    log.info("%s: polling", name)
    try:
        n = fn(cfg, st)
    except Interrupted as e:
        # EN: the container is stopping in the middle of a poll - not a source error
        # RU: контейнер останавливается посреди опроса - это не ошибка источника
        log.info("%s: poll interrupted: %s", name, e)
        return
    except Exception as e:  # noqa: BLE001 - a failing source must not break the main loop
        metrics.inc("games_notify_poll_total", {"source": name, "result": "error"})
        if not role.handle_error(cfg, st, name, e, metrics, log):
            log.warning("%s: poll failed: %s: %s", name, type(e).__name__, e)
        return
    metrics.set("games_notify_poll_duration_seconds", round(time.monotonic() - t0, 3), {"source": name})
    metrics.inc("games_notify_poll_total", {"source": name, "result": "ok"})
    metrics.set("games_notify_last_poll_ok_timestamp", time.time(), {"source": name})
    if n:
        metrics.inc("games_notify_events_total", {"source": name}, n)
        log.info("%s: %d new events", name, n)


def run(role, cfg, once=False):
    log = logging.getLogger(cfg.SERVICE)
    os.makedirs(cfg.data_dir, exist_ok=True)
    st = Store(os.path.join(cfg.data_dir, "state.sqlite3"))
    metrics = m.Metrics()
    metrics.set("games_notify_info", 1, {"version": __version__, "role": cfg.ROLE})
    # EN: SteamConfig.name(appid); for twitch grp is already the game name
    # RU: SteamConfig.name(appid); у twitch grp - уже название игры
    namer = getattr(cfg, "name", str)
    for what, n in role.tracked(cfg).items():
        metrics.set("games_notify_tracked", n, {"what": what})
    refresh_stats(st, metrics, namer=namer)
    if not once:
        m.serve(metrics, cfg.port, stale_after=cfg.stale_after())
    log.info("v%s, role %s: %s%s", __version__, cfg.ROLE, role.describe(cfg), ", DRY_RUN" if cfg.dry_run else "")

    stop = {"flag": False}
    on_stop = getattr(role, "on_stop", None)  # steam: interrupt a running steamcmd · steam: прервать идущий steamcmd

    def _stop(*_):
        stop["flag"] = True
        if on_stop:
            on_stop()
        stopping.request()

    signal.signal(signal.SIGTERM, _stop)
    signal.signal(signal.SIGINT, _stop)

    plan = role.pollers(cfg)
    due = {name: 0.0 for name, _, _ in plan}
    digest_due = 0.0 if once else next_digest_at(time.time(), cfg.digest_interval)
    metrics.set("games_notify_next_digest_timestamp", digest_due)
    while not stop["flag"]:
        metrics.heartbeat = time.time()
        polled = False
        for name, fn, interval in plan:
            if time.time() >= due[name] and not stop["flag"]:
                poll(role, cfg, st, metrics, log, name, fn)
                due[name] = time.time() + interval
                metrics.heartbeat = time.time()
                polled = True
        if polled:
            refresh_stats(st, metrics, namer=namer)
        metrics.set("games_notify_pending_events", st.pending_count())
        if time.time() >= digest_due and not stop["flag"]:
            visord.send_digest(cfg, st, metrics, log, role.header(cfg, time.time()), role.build_blocks)
            st.cleanup()
            metrics.set("games_notify_pending_events", st.pending_count())
            digest_due = next_digest_at(time.time(), cfg.digest_interval)
            metrics.set("games_notify_next_digest_timestamp", digest_due)
            refresh_stats(st, metrics, namer=namer)
        if once:
            return 0
        # EN: sleep in short steps - quick exit on SIGTERM
        # RU: спим короткими шагами - быстрый выход по SIGTERM
        for _ in range(5):
            if stop["flag"]:
                break
            time.sleep(1)
    log.info("stopped by signal")
    return 0


def send_test(role, cfg):
    """EN: Test digest: every notification kind of the role, marked as a test, sent through the alert gateway
      (with DRY_RUN=1 - only to the log). The Telegram text itself is Russian, like the regular digest.
    RU: Тестовая сводка: все виды уведомлений роли, с пометкой «тест», отправка через шлюз алертов
      (с DRY_RUN=1 - только в лог). Сам текст в Telegram на русском, как у обычной сводки.
    """
    log = logging.getLogger(cfg.SERVICE)
    header = "🧪 <b>ТЕСТ</b> · " + role.header(cfg, time.time())
    parts = visord.split(header, role.build_blocks(cfg, role.sample_events(cfg)))
    rc = 0
    for text, _ in parts:
        code = visord.post(cfg, text, level="info", silent=False)
        log.info("send-test: alert gateway HTTP %s%s", code, " (DRY_RUN)" if cfg.dry_run else "")
        if cfg.dry_run:
            log.info("%s", text)
        rc = rc or (0 if code in (200, 202) else 1)
    return rc


def usage():
    lang = os.environ.get("LC_ALL") or os.environ.get("LC_MESSAGES") or os.environ.get("LANG") or ""
    return __doc__[4:].split("\nRU: ")[lang.startswith("ru")]


def main(argv):
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    args = argv[1:]
    if args[:1] == ["healthcheck"]:
        port = os.environ.get("METRICS_PORT", "")
        try:
            with urllib.request.urlopen("http://127.0.0.1:%s/healthz" % port, timeout=4) as r:
                return 0 if r.status == 200 else 1
        except Exception:  # noqa: BLE001
            return 1
    if not args or args[0] not in ROLES:
        print(usage())
        return 2
    role = importlib.import_module("games_notify.%s.role" % args[0])
    cmd = args[1] if len(args) > 1 else "run"
    if cmd == "send-test":
        # EN: rendering the test digest needs no Twitch token
        # RU: для вида тестовой сводки токен Twitch не нужен
        os.environ.setdefault("TWITCH_TOKEN", "send-test")
    try:
        cfg = role.Config()
    except ConfigError as e:
        logging.getLogger("games-notify").error("configuration error (%s): %s", args[0], e)
        return 2
    if cmd == "check-config":
        print("ok: %s - %s" % (cfg.SERVICE, role.describe(cfg)))
        return 0
    if cmd in ("run", "once"):
        return run(role, cfg, once=(cmd == "once"))
    if cmd == "send-test":
        return send_test(role, cfg)
    print(usage())
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
