"""EN: Twitch GQL client (unofficial API of the website/apps) - read-only access to the Drops campaign list.

  Headers mimic TwitchDropsMiner for ANDROID_APP: Client-Id, OAuth token, app User-Agent, Client-Session-Id,
  X-Device-Id (persistent, stored in SQLite). Nothing is watched or farmed - read only.
RU: Клиент Twitch GQL (неофициальное API сайта и приложений) - доступ к списку кампаний Drops только на чтение.

  Заголовки как у TwitchDropsMiner для ANDROID_APP: Client-Id, токен OAuth, User-Agent приложения, Client-Session-Id,
  X-Device-Id (постоянный, хранится в SQLite). Ничего не просматривается и не фармится - только чтение.
"""

import json
import secrets
import urllib.error
import urllib.request

from ..common import stopping

GQL_URL = "https://gql.twitch.tv/gql"
VALIDATE_URL = "https://id.twitch.tv/oauth2/validate"


class TwitchError(Exception):
    """EN: code: auth (token expired / issued to another client_id) | hash (query hash changed)
      | integrity (browser verification required) | gql (other GQL error) | http (network / 5xx).
    RU: code: auth (токен истёк / выдан другому client_id) | hash (сменился хэш запроса)
          | integrity (нужна проверка браузера) | gql (другая ошибка GQL) | http (сеть / 5xx).
    """

    def __init__(self, code, msg):
        super().__init__("%s: %s" % (code, msg))
        self.code = code


class Client:
    def __init__(self, cfg, device_id):
        self.cfg = cfg
        self.headers = {
            "Client-Id": cfg.client_id,
            "Authorization": "OAuth " + cfg.token,
            "User-Agent": cfg.user_agent,
            "Client-Session-Id": secrets.token_hex(8),
            "X-Device-Id": device_id,
            "Origin": "https://www.twitch.tv",
            "Referer": "https://www.twitch.tv/",
            "Accept": "*/*",
            "Accept-Language": "en-US",
            "Content-Type": "application/json",
        }

    def _request(self, url, body=None, headers=None):
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(url, data=data, headers=headers or self.headers, method="POST" if data else "GET")
        try:
            with stopping.interruptible(), urllib.request.urlopen(req, timeout=30) as r:
                return json.loads(r.read() or b"{}")
        except urllib.error.HTTPError as e:
            if e.code == 401:
                raise TwitchError("auth", "HTTP 401 (token is invalid or issued to another client_id)")
            raise TwitchError("http", "HTTP %d" % e.code)
        except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
            raise TwitchError("http", str(e))

    def validate(self):
        """EN: -> {"login", "user_id", "client_id", "expires_in"}. A token of another client_id is also an auth error.
        RU: -> {"login", "user_id", "client_id", "expires_in"}. Токен другого client_id - тоже ошибка auth.
        """
        d = self._request(VALIDATE_URL, headers={"Authorization": "OAuth " + self.cfg.token, "User-Agent": self.cfg.user_agent})
        if d.get("client_id") and d["client_id"] != self.cfg.client_id:
            raise TwitchError("auth", "token was issued to client_id %s, but TWITCH_CLIENT_ID differs" % d["client_id"])
        return d

    def op(self, name, sha, variables):
        d = self._request(GQL_URL, {"operationName": name, "variables": variables,
                                    "extensions": {"persistedQuery": {"version": 1, "sha256Hash": sha}}})
        for err in d.get("errors") or []:
            msg = str(err.get("message", ""))
            code = str((err.get("extensions") or {}).get("code", ""))
            if "PersistedQueryNotFound" in msg or code == "PersistedQueryNotFound":
                raise TwitchError("hash", "%s: query hash is outdated" % name)
            if "integrity" in msg.lower() or code == "IntegrityCheckFailed":
                raise TwitchError("integrity", "%s: failed integrity check" % name)
            if "unauthorized" in msg.lower():
                raise TwitchError("auth", "%s: %s" % (name, msg))
            raise TwitchError("gql", "%s: %s" % (name, msg[:200]))
        return d.get("data") or {}

    def campaigns(self):
        data = self.op("ViewerDropsDashboard", self.cfg.hash_campaigns, {"fetchRewardCampaigns": False})
        cu = data.get("currentUser")
        if cu is None:
            raise TwitchError("auth", "currentUser = null (token not accepted)")
        camps = cu.get("dropCampaigns")
        if camps is None:
            # EN: This is what the TV client gets: the Drops list is closed to it. Not expected for the Android client.
            # RU: Это получает ТВ-клиент: список Drops для него закрыт. Для клиента Android такого не ждём.
            raise TwitchError("gql", "dropCampaigns = null (Twitch does not serve Drops to this client_id)")
        return camps

    def details(self, campaign_id, user_id):
        data = self.op("DropCampaignDetails", self.cfg.hash_details,
                       {"channelLogin": str(user_id), "dropID": campaign_id})
        return ((data.get("user") or {}).get("dropCampaign")) or {}
