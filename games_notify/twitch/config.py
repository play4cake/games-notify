"""EN: twitch role (twitch-drops-notify): settings from twitch.env (keep it mode 600 - it contains the token).

  Only campaigns for the configured games (TWITCH_GAMES); hourly digest through the alert gateway, like steam.

  Why the Android app client:
    - web token (auth-token cookie, client_id kimne78...)  -> GQL "failed integrity check" (browser verification needed);
    - Android TV (SmartBox, device-code login at twitch.tv/activate) -> dropCampaigns = null (no Drops for TV clients);
    - Android app (kd1unb..., the client TwitchDropsMiner uses) - token via a browser login with a special link;
      Twitch disabled device-code login for it ("invalid client").
  The token must be issued to the SAME client_id as TWITCH_CLIENT_ID, otherwise Twitch answers 401.
RU: Роль twitch (twitch-drops-notify): настройки из twitch.env (права 600 - в нём токен).

  Только кампании по заданным играм (TWITCH_GAMES); ежечасная сводка через шлюз алертов, как у steam.

  Почему клиент Android-приложения:
    - веб-токен (cookie auth-token, client_id kimne78...)  -> GQL "failed integrity check" (нужна проверка браузера);
    - Android TV (SmartBox, вход по коду на twitch.tv/activate) -> dropCampaigns = null (ТВ-клиентам Drops не отдают);
    - Android-приложение (kd1unb..., этим клиентом пользуется TwitchDropsMiner) - токен через вход в браузере по особой
      ссылке; вход по коду Twitch для него отключил ("invalid client").
  Токен должен быть выдан ТОМУ ЖЕ client_id, что в TWITCH_CLIENT_ID, иначе Twitch отвечает 401.
"""

import os

from ..common.base import BaseConfig, ConfigError, env_bool, env_int, items

# EN: Public client ID of the official Twitch Android app (not a secret; same as ClientType.ANDROID_APP in TwitchDropsMiner).
# RU: Публичный client ID официального Android-приложения Twitch (не секрет; как ClientType.ANDROID_APP в TwitchDropsMiner).
ANDROID_CLIENT = "kd1unb4b3q4t58fwlpcbzcbnm76a8fp"
ANDROID_UA = "Dalvik/2.1.0 (Linux; U; Android 16; SM-S911B Build/TP1A.220624.014) tv.twitch.android.app/31.8.0/3108006"
# EN: Persisted query hashes (from TwitchDropsMiner constants.py, as of 2026-12). If they change, an urgent "hash" alert is sent.
# RU: Хэши persisted queries (constants.py из TwitchDropsMiner, на 2026-12). Если сменятся, придёт срочный алерт "hash".
# EN: query ViewerDropsDashboard
# RU: запрос ViewerDropsDashboard
HASH_CAMPAIGNS = "c16bb890cc8ce7647a96ee69cd313d423a378a3dedadf630a1017cde18975feb"
# EN: query DropCampaignDetails
# RU: запрос DropCampaignDetails
HASH_DETAILS = "039277bf98f3130929262cc7c6efd9c141ca3749cb6dca442fc8ead9a53f77c1"

# EN: Default game filter (used when TWITCH_GAMES is empty) - Twitch category names. Matching ignores case and punctuation.
# RU: Фильтр игр по умолчанию (когда TWITCH_GAMES пуст) - названия категорий Twitch. Регистр и знаки препинания не важны.
DEFAULT_GAMES = "Counter-Strike,Dota 2,Team Fortress 2,Valheim,Baldur's Gate 3"


def norm(name):
    return "".join(ch for ch in (name or "").casefold() if ch.isalnum())


class TwitchConfig(BaseConfig):
    ROLE = "twitch"
    SERVICE = "twitch-drops-notify"
    DEFAULT_PORT = 9894

    def __init__(self, env=None):
        super().__init__(env)
        self.token = os.environ.get("TWITCH_TOKEN", "").strip()
        if not self.token:
            raise ConfigError("TWITCH_TOKEN is empty (Twitch Android client access token, see README)")
        self.client_id = os.environ.get("TWITCH_CLIENT_ID", ANDROID_CLIENT).strip() or ANDROID_CLIENT
        self.user_agent = os.environ.get("TWITCH_USER_AGENT", ANDROID_UA).strip() or ANDROID_UA
        # EN: empty = DEFAULT_GAMES; all = every campaign
        # RU: пусто = DEFAULT_GAMES; all = все кампании
        raw = os.environ.get("TWITCH_GAMES", "").strip() or DEFAULT_GAMES
        self.games = {} if raw.strip().lower() == "all" else {norm(g): g for g in items(raw)}
        self.interval = env_int("TWITCH_INTERVAL", 1800, 600)
        self.ending_soon = env_int("TWITCH_ENDING_SOON", 86400, 3600)
        # EN: First run: send campaigns that are already running/announced for the configured games in one digest.
        # RU: Первый запуск: прислать одной сводкой кампании по заданным играм, которые уже идут или анонсированы.
        self.announce_existing = env_bool("TWITCH_ANNOUNCE_EXISTING", True)
        self.validate_interval = env_int("TWITCH_VALIDATE_INTERVAL", 86400, 3600)
        # EN: the same urgent alert - not more often than this
        # RU: один и тот же срочный алерт - не чаще этого
        self.alert_repeat = env_int("TWITCH_ALERT_REPEAT", 86400, 3600)
        self.hash_campaigns = os.environ.get("TWITCH_HASH_CAMPAIGNS", HASH_CAMPAIGNS).strip() or HASH_CAMPAIGNS
        self.hash_details = os.environ.get("TWITCH_HASH_DETAILS", HASH_DETAILS).strip() or HASH_DETAILS

    def wanted(self, game):
        if not self.games:
            return True
        g = game or {}
        return norm(g.get("displayName")) in self.games or norm(g.get("slug")) in self.games

    def stale_after(self):
        return 300
