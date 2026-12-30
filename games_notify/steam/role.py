"""EN: steam role for the shared main loop (__main__.py).
RU: Роль steam для общего главного цикла (__main__.py).
"""

from .config import SteamConfig as Config  # noqa: F401
from .render import build_blocks, header  # noqa: F401
from .sources import POLLERS
from .sources import stop_steamcmd as on_stop  # noqa: F401 - SIGTERM also reaches a running steamcmd


def pollers(cfg):
    return [(k, POLLERS[k], cfg.interval[k]) for k in cfg.enabled()]


def handle_error(cfg, st, source, exc, metrics, log):
    """EN: steam has no urgent alerts: a source failure is only logged and counted (the next poll retries).
    RU: Срочных алертов у steam нет: сбой источника только пишется в лог и считается (следующий опрос повторит).
    """
    return False


def describe(cfg):
    return "games %d, sources: %s, region %s" % (
        len(cfg.apps), ", ".join("%s(%d)" % (k, len(cfg.kind_apps[k])) for k in cfg.enabled()), cfg.steam_cc)


def tracked(cfg):
    """EN: Coverage for the games_notify_tracked metric (games in total and per enabled kind).
    RU: Охват для метрики games_notify_tracked (игр всего и по каждому включённому виду).
    """
    out = {"apps": len(cfg.apps)}
    for k in cfg.enabled():
        out[k.lower()] = len(cfg.kind_apps[k])
    return out


def sample_events(cfg):
    """EN: send-test: one notification of each kind (using Valheim as an example) to preview the formatting in the chat.
      The titles are Russian, like real events.
    RU: send-test: по одному уведомлению каждого вида (на примере Valheim), чтобы увидеть оформление в чате.
      Заголовки на русском, как у настоящих событий.
    """
    u = "https://store.steampowered.com/news/app/892970"
    rows = [
        ("build", "ветка public: билд 20871234 → 20900000", ""),
        ("patch", "Patch 0.220.3 (пример патчноута)", u),
        ("dlc", "новое DLC: Valheim Soundtrack (пример) ($4.99)", ""),
        ("discount", "скидка −50%: $19.99 → <b>$9.99</b>", ""),
        ("discount_end", "скидка закончилась, цена $19.99", ""),
        ("price", "цена изменилась: $19.99 → $24.99", ""),
        ("news", "Vote For Valheim in the Steam Awards! (пример новости)", u),
    ]
    return [{"id": i, "grp": "892970", "kind": k, "title": t, "url": url} for i, (k, t, url) in enumerate(rows, 1)]
