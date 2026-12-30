"""EN: steam role: hourly digest blocks - one per game, games in alphabetical order; inside: build, patches, DLC, prices, news.

  The digest text is in Russian (as delivered to Telegram).
RU: Роль steam: блоки ежечасной сводки - по одному на игру, игры по алфавиту; внутри: билд, патчи, DLC, цены, новости.

  Текст сводки на русском (в таком виде приходит в Telegram).
"""

import html

from .sources import steamdb_link, store_link

ICON = {"build": "🔧", "patch": "📝", "news": "📰", "dlc": "🧩", "discount": "💸", "discount_end": "⌛", "price": "💲"}
ORDER = ["build", "patch", "dlc", "discount", "discount_end", "price", "news"]


def header(cfg, now):
    return "🎮 <b>Steam: изменения за час</b> · %s %s" % (cfg.fmt_time(now, with_day=False), cfg.tz_label())


def _line(ev):
    title = ev["title"]
    if ev["kind"] in ("patch", "news") and ev["url"]:
        title = '<a href="%s">%s</a>' % (html.escape(ev["url"], quote=True), title)
    return "%s %s" % (ICON.get(ev["kind"], "•"), title)


def build_blocks(cfg, events):
    """EN: -> [(html block, [event ids])], games in alphabetical order.
    RU: -> [(html-блок, [id событий])], игры по алфавиту.
    """
    by_app = {}
    for ev in events:
        by_app.setdefault(int(ev["grp"]), []).append(ev)
    out = []
    for appid, evs in by_app.items():
        evs.sort(key=lambda e: (ORDER.index(e["kind"]) if e["kind"] in ORDER else 99, e["id"]))
        name = cfg.name(appid)
        head = '<b>%s</b> · <a href="%s">магазин</a> · <a href="%s">SteamDB</a>' % (
            html.escape(name), store_link(appid), steamdb_link(appid, ""))
        out.append((name.lower(), "\n".join([head] + [_line(e) for e in evs]), [e["id"] for e in evs]))
    out.sort()
    return [(b, ids) for _, b, ids in out]
