"""EN: steam role (steamdb-updates-notify): settings from steam.env.

  The game list and each event kind are configured with separate variables:
    STEAM_APPS / STEAM_APPS_<GROUP> = 892970=Valheim,730=Counter-Strike 2,... - all are merged into one list;
    <KIND>_APPS = all | none | a list of appids and/or @GROUP.
  Kinds: BUILDS (branch builds), NEWS (patch notes, announcements, events), PRICES (prices and discounts), DLC (new DLC).
RU: Роль steam (steamdb-updates-notify): настройки из steam.env.

  Список игр и каждый вид событий настраиваются отдельными переменными:
    STEAM_APPS / STEAM_APPS_<ГРУППА> = 892970=Valheim,730=Counter-Strike 2,... - все складываются в один список;
    <ВИД>_APPS = all | none | список appid и/или @ГРУППА.
  Виды: BUILDS (билды веток), NEWS (патчноуты, анонсы, события), PRICES (цены и скидки), DLC (новые DLC).
"""

import os

from ..common.base import BaseConfig, ConfigError, env_bool, env_int, items

KINDS = ("BUILDS", "NEWS", "PRICES", "DLC")


def parse_apps(raw):
    """EN: '892970=Valheim, 252490=Rust, 730' -> {892970: 'Valheim', 252490: 'Rust', 730: ''} (order is preserved).
    RU: '892970=Valheim, 252490=Rust, 730' -> {892970: 'Valheim', 252490: 'Rust', 730: ''} (порядок сохраняется).
    """
    apps = {}
    for item in items(raw):
        key, _, name = item.partition("=")
        key = key.strip()
        if not key.isdigit():
            raise ConfigError("appid must be a number: %r" % item)
        apps[int(key)] = name.strip()
    return apps


class SteamConfig(BaseConfig):
    ROLE = "steam"
    SERVICE = "steamdb-updates-notify"
    DEFAULT_PORT = 9893

    def __init__(self, env=None):
        super().__init__(env)
        self.groups = {}
        for key in sorted(k for k in os.environ if k.startswith("STEAM_APPS_")):
            self.groups[key[len("STEAM_APPS_"):].upper()] = parse_apps(os.environ[key])
        self.apps = parse_apps(os.environ.get("STEAM_APPS", ""))
        for grp in self.groups.values():
            self._add(grp)
        self.kind_apps = {}
        for kind in KINDS:
            raw = os.environ.get(kind + "_APPS", "all").strip()
            if raw.lower() in ("", "none", "off", "0"):
                self.kind_apps[kind] = []
            elif raw.lower() == "all":
                self.kind_apps[kind] = list(self.apps)
            else:
                ids = []
                for item in items(raw):
                    if item.startswith("@"):
                        part = self.groups.get(item[1:].upper())
                        if part is None:
                            raise ConfigError("%s_APPS: no group STEAM_APPS_%s" % (kind, item[1:].upper()))
                    else:
                        part = parse_apps(item)
                    self._add(part)
                    ids += [a for a in part if a not in ids]
                self.kind_apps[kind] = ids
        if not any(self.kind_apps.values()):
            raise ConfigError("nothing to track: STEAM_APPS is empty or all *_APPS=none")

        self.builds_branches = items(os.environ.get("BUILDS_BRANCHES", "public")) or ["public"]
        # EN: steam_community_announcements = official developer posts. Empty = press feeds too (noisy).
        # RU: steam_community_announcements = официальные посты разработчика. Пусто = ещё и ленты прессы (шумно).
        self.news_feeds = set(items(os.environ.get("NEWS_FEEDS", "steam_community_announcements")))
        self.news_max_age = env_int("NEWS_MAX_AGE", 172800, 3600)
        # EN: Store region code (country): it defines the price currency and which games are sold.
        #   am = Armenia, one of the "CIS - U.S. Dollar" store regions (prices in USD); use e.g. us, de, gb for others.
        # RU: Код региона магазина (страна): от него зависят валюта цен и то, какие игры продаются.
        #   am = Армения, один из регионов магазина «CIS - U.S. Dollar» (цены в USD); для других - например us, de, gb.
        self.steam_cc = os.environ.get("STEAM_CC", "am").strip() or "am"
        self.steam_lang = os.environ.get("STEAM_LANG", "russian").strip() or "russian"
        self.min_discount = env_int("PRICE_MIN_DISCOUNT", 1, 1)
        self.price_notify_end = env_bool("PRICE_NOTIFY_END", True)
        self.price_notify_change = env_bool("PRICE_NOTIFY_CHANGE", True)
        self.interval = {
            "BUILDS": env_int("BUILDS_INTERVAL", 900, 300),
            "NEWS": env_int("NEWS_INTERVAL", 900, 300),
            "PRICES": env_int("PRICES_INTERVAL", 3600, 900),
            "DLC": env_int("DLC_INTERVAL", 3600, 900),
        }
        self.request_pause = float(os.environ.get("STEAM_REQUEST_PAUSE", "1.5"))
        self.steamcmd = os.environ.get("STEAMCMD", os.path.join(self.data_dir, "steamcmd/steamcmd.sh"))
        self.steamcmd_timeout = env_int("STEAMCMD_TIMEOUT", 600, 60)

    def _add(self, part):
        for a, n in part.items():
            if not self.apps.get(a):
                self.apps[a] = n

    def enabled(self):
        return [k for k in KINDS if self.kind_apps[k]]

    def name(self, appid):
        return self.apps.get(int(appid)) or str(appid)

    def stale_after(self):
        return self.steamcmd_timeout + 180  # the longest step is steamcmd · самый долгий шаг - steamcmd
