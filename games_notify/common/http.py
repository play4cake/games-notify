"""EN: HTTP without third-party libraries: GET JSON with retries on 429/5xx, POST JSON (shared by the steam and twitch roles).
RU: HTTP без сторонних библиотек: GET JSON с повторами при 429/5xx, POST JSON (общий для ролей steam и twitch).
"""

import json
import urllib.error
import urllib.request

from . import stopping

UA = "games-notify/0.2 (+self-hosted)"  # no personal data in the User-Agent · в User-Agent нет личных данных


class HttpError(Exception):
    def __init__(self, code, msg=""):
        super().__init__("HTTP %s %s" % (code, msg))
        self.code = code


def get_json(url, timeout=30, tries=3):
    delay = 5
    for attempt in range(1, tries + 1):
        req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
        try:
            with stopping.interruptible(), urllib.request.urlopen(req, timeout=timeout) as r:
                return json.loads(r.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            # EN: 429 from the Steam store is common (limit ~200 requests per 5 min): wait and retry.
            # RU: 429 от магазина Steam - частый случай (лимит ~200 запросов за 5 мин): ждём и повторяем.
            if e.code in (429, 500, 502, 503, 504) and attempt < tries:
                stopping.sleep(delay)
                delay *= 4
                continue
            raise HttpError(e.code, url.split("?")[0])
        except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
            if attempt < tries:
                stopping.sleep(delay)
                delay *= 4
                continue
            raise HttpError("net", str(e))


def post_json(url, body, headers=None, timeout=15):
    """EN: -> (status code, parsed JSON or {}). Network error -> (0, {}).
    RU: -> (код ответа, разобранный JSON или {}). Ошибка сети -> (0, {}).
    """
    data = json.dumps(body, ensure_ascii=False).encode("utf-8")
    h = {"User-Agent": UA, "Content-Type": "application/json"}
    h.update(headers or {})
    req = urllib.request.Request(url, data=data, headers=h, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, _parse(r.read())
    except urllib.error.HTTPError as e:
        return e.code, _parse(e.read())
    except (urllib.error.URLError, TimeoutError, ConnectionError):
        return 0, {}


def _parse(raw):
    try:
        return json.loads(raw.decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        return {}
