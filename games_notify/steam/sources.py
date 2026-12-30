"""EN: steam role. Sources are official Steam data only. SteamDB is linked to but never queried: it has no API
  and its FAQ forbids scraping; the same data is taken directly from Steam.

    BUILDS - PICS through the official steamcmd (anonymous login): buildid and update time of branches.
    NEWS   - Steam Web API ISteamNews/GetNewsForApp (no key needed): patch notes, announcements, events.
    PRICES - store.steampowered.com/api/appdetails, price_overview filter, in batches.
    DLC    - the same appdetails, full, per game: the dlc list; a new DLC gets a separate request for its name and price.

  Each poll_*(cfg, st) function creates events in st and returns their count.
  The event title is stored as safe HTML for Telegram (the text is Russian).
RU: Роль steam. Источники - только официальные данные Steam. На SteamDB даются ссылки, но запросов к нему нет: у него
  нет API, а FAQ запрещает скрапинг; те же данные берутся напрямую у Steam.

    BUILDS - PICS через официальный steamcmd (анонимный вход): buildid и время обновления веток.
    NEWS   - Steam Web API ISteamNews/GetNewsForApp (ключ не нужен): патчноуты, анонсы, события.
    PRICES - store.steampowered.com/api/appdetails, фильтр price_overview, пачками.
    DLC    - тот же appdetails, целиком, по одной игре: список dlc; для нового DLC - отдельный запрос имени и цены.

  Каждая функция poll_*(cfg, st) создаёт события в st и возвращает их число.
  Заголовок события хранится как безопасный HTML для Telegram (текст на русском).
"""

import html
import logging
import os
import re
import shutil
import signal
import subprocess
import threading
import time
import urllib.parse

from ..common import http, stopping
from ..common.base import Interrupted
from . import vdf

log = logging.getLogger("steam")

NEWS_URL = "https://api.steampowered.com/ISteamNews/GetNewsForApp/v2/?appid=%d&count=10&maxlength=300&format=json"
STORE_URL = "https://store.steampowered.com/api/appdetails?"
# EN: Patch-note keywords in news titles (English and Russian, since STEAM_LANG may be russian).
# RU: Слова-признаки патчноутов в заголовках новостей (английские и русские, ведь STEAM_LANG может быть russian).
PATCH_RE = re.compile(r"\b(patch|hotfix|update|changelog|обновлен|патч|исправлен)", re.I)


def steamdb_link(appid, page="patchnotes/"):
    # EN: Only a link for humans; SteamDB itself is never requested.
    # RU: Только ссылка для человека; сам SteamDB никогда не запрашивается.
    return "https://steamdb.info/app/%d/%s" % (appid, page)


def store_link(appid):
    return "https://store.steampowered.com/app/%d/" % appid


# ---------- BUILDS · билды ----------

SEED_DIR = "/opt/steamcmd"
# EN: seconds between SIGTERM and SIGKILL for steamcmd when the container stops
# RU: секунд между SIGTERM и SIGKILL для steamcmd при остановке контейнера
STOP_GRACE = 5

# EN: `podman stop` / `docker stop` send SIGTERM to PID 1 (python) only. A running steamcmd (1-3 min every 15 min)
#   never got the signal, python kept waiting for it, and the container was SIGKILLed after the stop timeout -
#   in the middle of steamcmd's work, sometimes in the middle of its self-update in /data/steamcmd.
#   Now steamcmd runs in its own process group (steamcmd.sh is a bash wrapper, the real binary is its child) and
#   stop_steamcmd() sends SIGTERM to the whole group, then SIGKILL after STOP_GRACE seconds. The poll then ends
#   with Interrupted instead of a source error.
# RU: `podman stop` / `docker stop` шлют SIGTERM только PID 1 (python). Работающий steamcmd (1-3 мин каждые 15 мин)
#   сигнала не получал, python продолжал его ждать, и после времени на остановку контейнер получал SIGKILL -
#   посреди работы steamcmd, иногда посреди его самообновления в /data/steamcmd.
#   Теперь steamcmd работает в своей группе процессов (steamcmd.sh - обёртка на bash, сам бинарник - её потомок), а
#   stop_steamcmd() шлёт SIGTERM всей группе, затем SIGKILL через STOP_GRACE секунд. Опрос тогда кончается
#   Interrupted, а не ошибкой источника.
_proc = {"p": None, "stopping": False}


def stop_steamcmd(grace=STOP_GRACE):
    """EN: Called from the SIGTERM/SIGINT handler. Does not block: SIGKILL after `grace` s runs in a thread.
    RU: Вызывается из обработчика SIGTERM/SIGINT. Не блокирует: SIGKILL через `grace` с идёт в отдельном потоке.
    """
    _proc["stopping"] = True
    p = _proc["p"]
    if p is None or p.poll() is not None:
        return
    log.info("BUILDS: stopping - SIGTERM to steamcmd (pid %d)", p.pid)
    _signal_group(p, signal.SIGTERM)

    def _killer():
        try:
            p.wait(grace)
        except subprocess.TimeoutExpired:
            log.warning("BUILDS: steamcmd did not exit in %d s - SIGKILL", grace)
            _signal_group(p, signal.SIGKILL)

    threading.Thread(target=_killer, daemon=True).start()


def _signal_group(p, sig):
    try:
        os.killpg(p.pid, sig)
    except (ProcessLookupError, PermissionError):
        pass


def _steamcmd_ok(path):
    # EN: A complete install: the script and the 32-bit binary exist and are not empty. A SIGKILL in the middle of
    #   a self-update could leave it broken - then the seed from the image is copied again and steamcmd
    #   updates itself from there.
    # RU: Целая установка: скрипт и 32-битный бинарник есть и не пустые. SIGKILL посреди самообновления
    #   мог её испортить - тогда «семя» из образа копируется заново, и steamcmd
    #   обновляет себя уже оттуда.
    d = os.path.dirname(path)
    return all(os.path.isfile(f) and os.path.getsize(f) > 0 for f in (path, os.path.join(d, "linux32", "steamcmd")))


def _ensure_steamcmd(cfg):
    if _steamcmd_ok(cfg.steamcmd):
        return
    if os.path.exists(cfg.steamcmd):
        log.warning("BUILDS: steamcmd install in %s is incomplete - copying it again from the image",
                    os.path.dirname(cfg.steamcmd))
    os.makedirs(os.path.dirname(cfg.steamcmd), exist_ok=True)
    shutil.copytree(SEED_DIR, os.path.dirname(cfg.steamcmd), dirs_exist_ok=True, symlinks=True)


def _run_steamcmd(cfg, appids):
    # EN: steamcmd updates itself next to its script, so it lives in /data (copied from the image on first run).
    # RU: steamcmd обновляет себя рядом со своим скриптом, поэтому живёт в /data (копируется из образа при первом запуске).
    _ensure_steamcmd(cfg)
    # EN: Known steamcmd issue: app_info_print returns a stale cache. Remove appinfo.vdf before every run.
    # RU: Известная проблема steamcmd: app_info_print отдаёт устаревший кэш. Перед каждым запуском удаляем appinfo.vdf.
    home = os.environ.get("HOME", cfg.data_dir)
    for cache in (os.path.join(home, "Steam/appcache/appinfo.vdf"),
                  os.path.join(os.path.dirname(cfg.steamcmd), "appcache/appinfo.vdf")):
        if os.path.exists(cache):
            os.remove(cache)
    cmd = [cfg.steamcmd, "+@ShutdownOnFailedCommand", "1", "+@NoPromptForPassword", "1",
           "+login", "anonymous", "+app_info_update", "1"]
    for a in appids:
        cmd += ["+app_info_print", str(a)]
    cmd.append("+quit")
    if _proc["stopping"]:
        raise Interrupted("stopping before steamcmd started")
    p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, errors="replace",
                         start_new_session=True)
    _proc["p"] = p
    # EN: the signal arrived between Popen and the line above
    # RU: сигнал пришёл между Popen и строкой выше
    if _proc["stopping"]:
        stop_steamcmd()
    try:
        out, _ = p.communicate(timeout=cfg.steamcmd_timeout)
    except subprocess.TimeoutExpired:
        _signal_group(p, signal.SIGKILL)
        p.communicate()
        raise
    finally:
        _proc["p"] = None
    if _proc["stopping"]:
        raise Interrupted("steamcmd interrupted by stop (exit code %s)" % p.returncode)
    return out


def poll_builds(cfg, st):
    appids = cfg.kind_apps["BUILDS"]
    blocks = vdf.app_blocks(_run_steamcmd(cfg, appids), appids)
    if not blocks:
        raise RuntimeError("steamcmd returned no app_info at all (Steam network or output format)")
    n = 0
    for appid in appids:
        block = blocks.get(appid)
        if block is None:
            log.warning("BUILDS %d: missing from steamcmd output", appid)
            continue
        name = (block.get("common") or {}).get("name")
        if name and not cfg.apps.get(appid):
            cfg.apps[appid] = name
        now = vdf.branches(block, cfg.builds_branches)
        key = "builds:%d" % appid
        old = st.get(key)
        st.put(key, now)
        if old is None:
            continue  # baseline · базовая линия
        for branch, info in now.items():
            prev = (old.get(branch) or {}).get("buildid")
            if prev and prev != info["buildid"]:
                title = "ветка %s: билд %s → %s" % (html.escape(branch), html.escape(prev), html.escape(info["buildid"]))
                if st.add_event(appid, "build", title, steamdb_link(appid),
                                "build:%d:%s:%s" % (appid, branch, info["buildid"])):
                    n += 1
    return n


# ---------- NEWS · новости ----------

def _news_kind(item):
    tags = item.get("tags") or []
    if "patchnotes" in tags or PATCH_RE.search(item.get("title") or ""):
        return "patch"
    return "news"


def poll_news(cfg, st):
    n = 0
    for appid in cfg.kind_apps["NEWS"]:
        data = http.get_json(NEWS_URL % appid)
        items = (data.get("appnews") or {}).get("newsitems") or []
        key = "news:%d" % appid
        baseline = st.get(key) is None
        for it in items:
            if cfg.news_feeds and it.get("feedname") not in cfg.news_feeds:
                continue
            gid = str(it.get("gid"))
            if st.was_seen("news:" + gid):
                continue
            date = float(it.get("date") or 0)
            st.mark_seen("news:" + gid, appid, date)
            if baseline or time.time() - date > cfg.news_max_age:
                continue
            title = html.escape(html.unescape(it.get("title") or "без заголовка").strip(), quote=False)
            if st.add_event(appid, _news_kind(it), title, it.get("url") or store_link(appid), "news:" + gid):
                n += 1
        st.put(key, {"checked": time.time()})
        stopping.sleep(0.3)
    return n


# ---------- PRICES · цены ----------

def _store(cfg, appids, filters=None):
    q = {"appids": ",".join(map(str, appids)), "cc": cfg.steam_cc, "l": cfg.steam_lang}
    if filters:
        q["filters"] = filters
    data = http.get_json(STORE_URL + urllib.parse.urlencode(q))
    stopping.sleep(cfg.request_pause)
    return data or {}


def _price_events(cfg, st, appid, old, new):
    """EN: Compare price_overview and create events. old/new: dict or None (free / not for sale).
    RU: Сравнить price_overview и создать события. old/new: dict или None (бесплатная / не продаётся).
    """
    if old is None or new is None or old.get("currency") != new.get("currency"):
        return 0
    od, nd = old.get("discount_percent", 0), new.get("discount_percent", 0)
    nf = new.get("final_formatted") or str(new.get("final"))
    ni = new.get("initial_formatted") or str(new.get("initial"))
    stamp = "%s:%s:%s" % (new.get("final"), new.get("initial"), nd)
    if nd >= cfg.min_discount and nd != od:
        title = "скидка −%d%%: %s → <b>%s</b>" % (nd, html.escape(ni), html.escape(nf))
        return int(st.add_event(appid, "discount", title, store_link(appid), "price:%d:%s" % (appid, stamp)))
    if od and not nd and cfg.price_notify_end:
        title = "скидка закончилась, цена %s" % html.escape(nf)
        return int(st.add_event(appid, "discount_end", title, store_link(appid), "price:%d:%s" % (appid, stamp)))
    if not nd and not od and old.get("initial") != new.get("initial") and cfg.price_notify_change:
        of = old.get("initial_formatted") or str(old.get("initial"))
        title = "цена изменилась: %s → %s" % (html.escape(of), html.escape(ni))
        return int(st.add_event(appid, "price", title, store_link(appid), "price:%d:%s" % (appid, stamp)))
    return 0


def poll_prices(cfg, st):
    n = 0
    missing = []
    appids = cfg.kind_apps["PRICES"]
    # EN: With filters=price_overview the store accepts several appids at once; batches of 25.
    # RU: С filters=price_overview магазин принимает сразу несколько appid; пачки по 25.
    for i in range(0, len(appids), 25):
        chunk = appids[i:i + 25]
        data = _store(cfg, chunk, "price_overview")
        for appid in chunk:
            entry = data.get(str(appid)) or {}
            if not entry.get("success"):
                missing.append(appid)
                continue
            d = entry.get("data")
            # EN: free games: data = []
            # RU: бесплатные игры: data = []
            new = d.get("price_overview") if isinstance(d, dict) else None
            key = "price:%d" % appid
            known = st.get(key)
            st.put(key, {"p": new})
            if known is not None:
                n += _price_events(cfg, st, appid, known.get("p"), new)
    # EN: The store does not sell the game in this region (STEAM_CC): logged only when the list changes.
    # RU: Магазин не продаёт игру в этом регионе (STEAM_CC): в лог только при изменении списка.
    if sorted(missing) != (st.get("prices:missing") or []):
        st.put("prices:missing", sorted(missing))
        if missing:
            log.info("PRICES: no store data in region %s for: %s", cfg.steam_cc,
                     ", ".join("%s (%d)" % (cfg.name(a), a) for a in missing))
    return n


# ---------- DLC · дополнения ----------

def poll_dlc(cfg, st):
    n = 0
    for appid in cfg.kind_apps["DLC"]:
        entry = _store(cfg, [appid]).get(str(appid)) or {}
        if not entry.get("success") or not isinstance(entry.get("data"), dict):
            continue
        d = entry["data"]
        if d.get("name") and not cfg.apps.get(appid):
            cfg.apps[appid] = d["name"]
        dlc = sorted(int(x) for x in d.get("dlc") or [])
        key = "dlc:%d" % appid
        known = st.get(key)
        st.put(key, {"dlc": dlc})
        if known is None:
            continue  # baseline · базовая линия
        for dlc_id in sorted(set(dlc) - set(known.get("dlc") or [])):
            try:
                info = (_store(cfg, [dlc_id]).get(str(dlc_id)) or {}).get("data")
            except Interrupted:
                # EN: stopped before the event: restore the old list or the new DLC is lost
                # RU: остановка до события: вернуть старый список, иначе новое DLC потеряется
                st.put(key, known)
                raise
            info = info if isinstance(info, dict) else {}
            name = info.get("name") or "DLC %d" % dlc_id
            extra = []
            rd = info.get("release_date") or {}
            if rd.get("coming_soon"):
                extra.append("выйдет %s" % (rd.get("date") or "скоро"))
            po = info.get("price_overview") or {}
            if po.get("final_formatted"):
                extra.append(po["final_formatted"])
            elif info.get("is_free"):
                extra.append("бесплатно")
            title = "новое DLC: %s" % html.escape(name)
            if extra:
                title += " (%s)" % html.escape(", ".join(extra))
            if st.add_event(appid, "dlc", title, store_link(dlc_id), "dlc:%d:%d" % (appid, dlc_id)):
                n += 1
    return n


POLLERS = {"BUILDS": poll_builds, "NEWS": poll_news, "PRICES": poll_prices, "DLC": poll_dlc}
