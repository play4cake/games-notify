"""EN: Shared role settings and environment variable parsing.

  The alert gateway key (TV_TOKEN) and address (TV_URL) usually come from a separate env file
  (e.g. /opt/games-notify/env/visord.env passed with --env-file), so the key is not mixed with the role settings.
RU: Общие настройки ролей и разбор переменных окружения.

  Ключ шлюза алертов (TV_TOKEN) и адрес (TV_URL) обычно берутся из отдельного env-файла
  (например /opt/games-notify/env/visord.env через --env-file), чтобы ключ не смешивался с настройками роли.
"""

import os
import time


class ConfigError(ValueError):
    pass


class Interrupted(Exception):
    """EN: A poll was cut short by a stop signal (SIGTERM/SIGINT): not a source failure, not counted as an error.
    RU: Опрос прерван сигналом остановки (SIGTERM/SIGINT): не сбой источника, ошибкой не считается.
    """


def items(raw, sep=","):
    return [x.strip() for x in (raw or "").replace("\n", sep).split(sep) if x.strip()]


def env_bool(name, default):
    v = os.environ.get(name)
    if v is None or v.strip() == "":
        return default
    return v.strip().lower() in ("1", "yes", "true", "on", "да")


def env_int(name, default, minimum=None):
    v = os.environ.get(name, "").strip()
    try:
        n = int(v) if v else default
    except ValueError:
        raise ConfigError("%s: an integer is required, got %r" % (name, v))
    if minimum is not None and n < minimum:
        raise ConfigError("%s: must be at least %d" % (name, minimum))
    return n


class BaseConfig:
    ROLE = ""
    SERVICE = ""
    DEFAULT_PORT = 0

    def __init__(self, env=None):
        if env is not None:
            os.environ.update(env)
        self.tv_url = os.environ.get("TV_URL", "http://alert-gateway:9890").rstrip("/")
        self.tv_token = os.environ.get("TV_TOKEN", "").strip()
        # EN: the hourly digest is sent without sound
        # RU: ежечасная сводка без звука
        self.tv_silent = env_bool("TV_SILENT", True)
        # EN: digest only to the log, nothing is sent to the gateway
        # RU: сводка только в лог, в шлюз ничего не уходит
        self.dry_run = env_bool("DRY_RUN", False)
        self.digest_interval = env_int("DIGEST_INTERVAL", 3600, 300)
        # EN: Time zone for timestamps in messages, hours from UTC (default GMT+4).
        # RU: Часовой пояс времени в сообщениях, часов от UTC (по умолчанию GMT+4).
        self.utc_offset = env_int("DISPLAY_UTC_OFFSET", 4, -12)
        self.data_dir = os.environ.get("DATA_DIR", "/data")
        self.port = env_int("METRICS_PORT", self.DEFAULT_PORT, 1)
        if not self.dry_run and not self.tv_token:
            raise ConfigError("TV_TOKEN is empty (alert gateway client key) - or set DRY_RUN=1")

    def fmt_time(self, ts, with_day=True):
        # EN: Telegram messages are in Russian, hence Russian weekday abbreviations.
        # RU: Сообщения в Telegram на русском, поэтому и сокращения дней недели русские.
        t = time.gmtime(ts + self.utc_offset * 3600)
        days = ("пн", "вт", "ср", "чт", "пт", "сб", "вс")
        s = time.strftime("%d.%m %H:%M", t)
        return ("%s %s" % (days[t.tm_wday], s)) if with_day else s

    def tz_label(self):
        return "GMT%+d" % self.utc_offset
