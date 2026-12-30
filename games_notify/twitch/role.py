"""EN: twitch role for the shared main loop (__main__.py): digest by game + urgent alerts that bypass the digest.

  Digest and alert texts are in Russian (as delivered to Telegram).
RU: Роль twitch для общего главного цикла (__main__.py): сводка по играм + срочные алерты мимо сводки.

  Тексты сводки и алертов на русском (в таком виде приходят в Telegram).
"""

import html
import time

from ..common import visord
from .config import TwitchConfig as Config  # noqa: F401
from .gql import TwitchError
from .sources import POLLERS

ICON = {"new": "🎁", "start": "▶️", "ending": "⏳"}
ORDER = ["new", "start", "ending"]

# EN: Urgent alert texts (Russian). auth: "the Twitch token is no longer accepted, get a new one and restart";
#   hash: "Twitch changed the Drops query hash, update TWITCH_HASH_*"; integrity: "Twitch requires browser verification".
# RU: Тексты срочных алертов (на русском). auth: «Twitch больше не принимает токен, получите новый и перезапустите»;
#   hash: «Twitch сменил хэш запроса Drops, обновите TWITCH_HASH_*»; integrity: «Twitch требует проверку браузера».
ALERT_TEXT = {
    "auth": "токен Twitch больше не принимается. Нужен новый токен Android-клиента "
            "(README games-notify, раздел «Токен Twitch»): обновить TWITCH_TOKEN в twitch.env и перезапустить контейнер.",
    "hash": "Twitch сменил хэш запроса Drops. Обновить TWITCH_HASH_* "
            "(свежие - в constants.py проекта TwitchDropsMiner).",
    "integrity": "Twitch стал требовать проверку браузера (integrity) для этого клиента - "
                 "список Drops не читается. Нужен другой способ (README, «Запасной вариант»).",
}


def pollers(cfg):
    return [(k, fn, cfg.interval) for k, fn in POLLERS.items()]


def header(cfg, now):
    return "🎁 <b>Twitch Drops: изменения за час</b> · %s %s" % (cfg.fmt_time(now, with_day=False), cfg.tz_label())


def build_blocks(cfg, events):
    by_game = {}
    for ev in events:
        by_game.setdefault(ev["grp"], []).append(ev)
    out = []
    for game, evs in by_game.items():
        evs.sort(key=lambda e: (ORDER.index(e["kind"]) if e["kind"] in ORDER else 99, e["id"]))
        # EN: No category link: guessing the slug from the name is unreliable ("Hunt: Showdown 1896"); the campaign link is enough.
        # RU: Ссылки на категорию нет: угадывать slug по названию ненадёжно ("Hunt: Showdown 1896"); хватает ссылки на кампанию.
        lines = ["<b>%s</b>" % html.escape(game, quote=False)]
        for e in evs:
            lines.append('%s %s · <a href="%s">кампания</a>' % (ICON.get(e["kind"], "•"), e["title"],
                                                                html.escape(e["url"], quote=True)))
        out.append((game.lower(), "\n".join(lines), [e["id"] for e in evs]))
    out.sort()
    return [(b, ids) for _, b, ids in out]


def handle_error(cfg, st, source, exc, metrics, log):
    """EN: Urgent problem (token, API change) - sent to the gateway right away, bypassing the digest, at most once per TWITCH_ALERT_REPEAT.
    RU: Срочная проблема (токен, смена API) - уходит в шлюз сразу, мимо сводки, не чаще раза за TWITCH_ALERT_REPEAT.
    """
    if not isinstance(exc, TwitchError) or exc.code not in ALERT_TEXT:
        return False
    key = "twitch:alert:" + exc.code
    last = (st.get(key) or {}).get("at", 0)
    if time.time() - last < cfg.alert_repeat:
        return True
    text = "⚠️ <b>twitch-drops-notify</b>: " + html.escape(ALERT_TEXT[exc.code], quote=False) + \
           "\n<code>%s</code>" % html.escape(str(exc)[:300], quote=False)
    code = visord.post(cfg, text, level="warn", silent=False, dedup="twitch-alert-" + exc.code, dedup_ttl=cfg.alert_repeat)
    ok = code in (200, 202)
    metrics.inc("games_notify_alerts_total", {"code": exc.code, "result": "ok" if ok else "fail"})
    if ok:
        st.put(key, {"at": time.time()})
    log.error("urgent alert %s: %s (alert gateway HTTP %s)", exc.code, exc, code)
    return True


def describe(cfg):
    return "games in filter: %s, poll every %d s" % (len(cfg.games) or "all", cfg.interval)


def tracked(cfg):
    """EN: Coverage for the games_notify_tracked metric (0 = no filter, all games).
    RU: Охват для метрики games_notify_tracked (0 = фильтра нет, все игры).
    """
    return {"games": len(cfg.games)}


def sample_events(cfg):
    """EN: send-test: new campaign, start, "ending soon" (using Rust as an example; Russian text like real events).
    RU: send-test: новая кампания, старт, «скоро закончится» (на примере Rust; текст на русском, как у настоящих событий).
    """
    link = "https://www.twitch.tv/drops/campaigns"
    new = ("<b>Rust Drops #99 (пример)</b> — идёт, пн 05.01 21:00 – пн 12.01 21:00\n"
           "   награды: Hoodie (2 ч); Garage Door (4 ч)\n"
           '   нужна привязка аккаунта: <a href="https://www.twitch.tv/drops/campaigns">привязать</a>')
    rows = [("new", new), ("start", "стартовала: <b>Rust Drops #99 (пример)</b> (до пн 12.01 21:00)"),
            ("ending", "заканчивается вс 11.01 21:00: <b>Rust Drops #98 (пример)</b>")]
    return [{"id": i, "grp": "Rust", "kind": k, "title": t, "url": link} for i, (k, t) in enumerate(rows, 1)]
