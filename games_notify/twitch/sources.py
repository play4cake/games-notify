"""EN: twitch role: polling Drops campaigns and creating events for the hourly digest.

  Events (group = game):
    new    - a new campaign for a configured game (announced or already running): dates, rewards, account linking;
    start  - an announced campaign has started;
    ending - less than TWITCH_ENDING_SOON (one day) left until the campaign ends.
  Campaign state is kept in SQLite (twitch:camp:<id>); the first run is the baseline
  (with TWITCH_ANNOUNCE_EXISTING=1 running campaigns are sent in one digest).
  Event titles are Russian HTML for Telegram.
RU: Роль twitch: опрос кампаний Drops и создание событий для ежечасной сводки.

  События (группа = игра):
    new    - новая кампания по заданной игре (анонс или уже идёт): даты, награды, привязка аккаунта;
    start  - анонсированная кампания началась;
    ending - до конца кампании осталось меньше TWITCH_ENDING_SOON (сутки).
  Состояние кампаний хранится в SQLite (twitch:camp:<id>); первый запуск - базовая линия
  (с TWITCH_ANNOUNCE_EXISTING=1 уже идущие кампании приходят одной сводкой).
  Заголовки событий - HTML на русском для Telegram.
"""

import html
import logging
import secrets
import time
from datetime import datetime

from .gql import Client, TwitchError

log = logging.getLogger("twitch")
LIVE = ("ACTIVE", "UPCOMING")


def iso_ts(s):
    if not s:
        return 0.0
    try:
        return datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp()
    except ValueError:
        return 0.0


def campaign_link(cid):
    return "https://www.twitch.tv/drops/campaigns?dropID=%s" % cid


def _client(cfg, st):
    dev = st.get("twitch:device_id")
    if not dev:
        dev = secrets.token_hex(16)
        st.put("twitch:device_id", dev)
    return Client(cfg, dev)


def _user_id(cfg, st, client):
    """EN: user_id from validate; also checks once a day that the token is still valid (otherwise TwitchError auth).
    RU: user_id из validate; заодно раз в сутки проверяет, что токен ещё действует (иначе TwitchError auth).
    """
    info = st.get("twitch:user") or {}
    if not info.get("user_id") or time.time() - info.get("checked", 0) > cfg.validate_interval:
        v = client.validate()
        info = {"user_id": v.get("user_id"), "login": v.get("login"), "checked": time.time()}
        st.put("twitch:user", info)
    return info["user_id"]


def _rewards(detail):
    out = []
    for drop in detail.get("timeBasedDrops") or []:
        names = [((b.get("benefit") or {}).get("name") or "").strip() for b in drop.get("benefitEdges") or []]
        names = [n for n in names if n] or [drop.get("name") or "награда"]
        mins = drop.get("requiredMinutesWatched") or 0
        label = ", ".join(names)
        if mins:
            label += " (%s)" % (("%d ч" % (mins // 60)) if mins % 60 == 0 else ("%d мин" % mins))
        if label not in out:
            out.append(label)
    return out


def _period(cfg, start, end):
    return "%s – %s" % (cfg.fmt_time(start), cfg.fmt_time(end)) if start and end else ""


def new_event_title(cfg, c, detail):
    start, end = iso_ts(c.get("startAt") or detail.get("startAt")), iso_ts(c.get("endAt") or detail.get("endAt"))
    status = "анонс" if c.get("status") == "UPCOMING" else "идёт"
    lines = ['<b>%s</b> — %s, %s' % (html.escape(c.get("name") or detail.get("name") or "кампания", quote=False),
                                     status, _period(cfg, start, end))]
    rewards = _rewards(detail)
    if rewards:
        shown = rewards[:6]
        more = len(rewards) - len(shown)
        lines.append("   награды: " + html.escape("; ".join(shown), quote=False) + (" и ещё %d" % more if more else ""))
    link = detail.get("accountLinkURL") or c.get("accountLinkURL")
    linked = ((c.get("self") or {}).get("isAccountConnected")) or ((detail.get("self") or {}).get("isAccountConnected"))
    if link and not linked:
        lines.append('   нужна привязка аккаунта: <a href="%s">привязать</a>' % html.escape(link, quote=True))
    return "\n".join(lines)


def poll_campaigns(cfg, st):
    client = _client(cfg, st)
    user_id = _user_id(cfg, st, client)
    camps = [c for c in client.campaigns() if c.get("id") and c.get("status") in LIVE]

    # EN: Which games have Drops at all: logged when it changes - handy for checking TWITCH_GAMES names.
    # RU: Для каких игр вообще есть Drops: в лог при изменении - удобно сверять названия в TWITCH_GAMES.
    games = sorted({(c.get("game") or {}).get("displayName") or "?" for c in camps})
    if games != (st.get("twitch:games_seen") or []):
        st.put("twitch:games_seen", games)
        log.info("Drops currently available for games (%d): %s", len(games), ", ".join(games))

    baseline = st.get("twitch:baseline") is None
    now = time.time()
    n = 0
    for c in camps:
        game = c.get("game") or {}
        if not cfg.wanted(game):
            continue
        cid = c["id"]
        gname = game.get("displayName") or "?"
        key = "twitch:camp:" + cid
        old = st.get(key)
        end = iso_ts(c.get("endAt"))
        if old is None:
            try:
                detail = client.details(cid, user_id)
            except TwitchError as e:
                if e.code in ("auth", "hash", "integrity"):
                    raise
                log.warning("campaign details %s: %s", cid, e)
                detail = {}
            state = {"status": c.get("status"), "end": end, "ending": False, "game": gname}
            if not baseline or cfg.announce_existing:
                if st.add_event(gname, "new", new_event_title(cfg, c, detail), campaign_link(cid), "tw:new:" + cid):
                    n += 1
            st.put(key, state)
            old = state
        state = dict(old)
        if old.get("status") == "UPCOMING" and c.get("status") == "ACTIVE":
            title = "стартовала: <b>%s</b> (до %s)" % (html.escape(c.get("name") or "кампания", quote=False), cfg.fmt_time(end))
            n += int(st.add_event(gname, "start", title, campaign_link(cid), "tw:start:" + cid))
        if c.get("status") == "ACTIVE" and end and 0 < end - now <= cfg.ending_soon and not old.get("ending"):
            title = "заканчивается %s: <b>%s</b>" % (cfg.fmt_time(end), html.escape(c.get("name") or "кампания", quote=False))
            n += int(st.add_event(gname, "ending", title, campaign_link(cid), "tw:end:%s:%d" % (cid, int(end))))
            state["ending"] = True
        state["status"], state["end"] = c.get("status"), end
        if state != old:
            st.put(key, state)
    if baseline:
        st.put("twitch:baseline", {"at": now})
    return n


POLLERS = {"CAMPAIGNS": poll_campaigns}
