"""EN: Sending to the HTTP alert gateway (POST /v1/send with a Bearer client key) and the hourly digest.

  Digest: the events of the hour go out as one message, grouped by game, with links.
  If it does not fit into PART_LIMIT it is split into parts at group boundaries (Telegram's limit is 4096 characters;
  splitting here keeps the HTML markup intact).

  Any endpoint compatible with the request body below works as the gateway.
RU: Отправка в HTTP-шлюз алертов (POST /v1/send с ключом клиента Bearer) и ежечасная сводка.

  Сводка: события за час уходят одним сообщением, сгруппированные по играм, со ссылками.
  Не влезает в PART_LIMIT - делится на части по границам групп (лимит Telegram - 4096 символов;
  деление здесь сохраняет HTML-разметку целой).

  Шлюзом может быть любой адрес, который принимает тело запроса ниже.
"""

import time

from . import http, stopping

PART_LIMIT = 3800


def post(cfg, text, level="info", silent=None, dedup=None, dedup_ttl=7200):
    """EN: -> gateway HTTP status (0 = network error). In DRY_RUN nothing is sent and 202 is returned.
    RU: -> HTTP-код шлюза (0 = ошибка сети). При DRY_RUN ничего не отправляется и возвращается 202.
    """
    if cfg.dry_run:
        return 202
    body = {"service": cfg.SERVICE, "text": text, "level": level,
            "silent": cfg.tv_silent if silent is None else silent, "ts": time.time()}
    if dedup:
        body["dedup"] = dedup
        body["dedup_ttl"] = dedup_ttl
    code, _ = http.post_json(cfg.tv_url + "/v1/send", body, {"Authorization": "Bearer " + cfg.tv_token})
    return code


def split(header, blocks):
    """EN: blocks: [(html, [id])], already ordered -> [(text, [id])].
    RU: blocks: [(html, [id])], уже по порядку -> [(текст, [id])].
    """
    parts, cur, cur_ids, size = [], [], [], 0
    for block, ids in blocks:
        # EN: a single group does not fit - truncate it by lines
        # RU: одна группа не влезает - обрезаем её по строкам
        if len(block) > PART_LIMIT:
            keep, total = [], 0
            for ln in block.split("\n"):
                if total + len(ln) + 1 > PART_LIMIT - 40:
                    # EN: text for Telegram: "... and more, see links above"
                    # RU: текст для Telegram: «… и ещё, см. ссылки выше»
                    keep.append("… и ещё, см. ссылки выше")
                    break
                keep.append(ln)
                total += len(ln) + 1
            block = "\n".join(keep)
        if cur and size + len(block) + 2 > PART_LIMIT - 120:
            parts.append((cur, cur_ids))
            cur, cur_ids, size = [], [], 0
        cur.append(block)
        cur_ids.extend(ids)
        size += len(block) + 2
    if cur:
        parts.append((cur, cur_ids))
    total = len(parts)
    out = []
    for i, (blks, ids) in enumerate(parts, 1):
        suffix = " (%d/%d)" % (i, total) if total > 1 else ""
        out.append((header + suffix + "\n\n" + "\n\n".join(blks), ids))
    return out


def send_digest(cfg, st, metrics, log, header, build_blocks):
    """EN: Send what has accumulated. Parts accepted by the gateway are marked as sent, the rest waits for the next hour.
    RU: Отправить накопленное. Части, принятые шлюзом, помечаются отправленными, остальное ждёт следующего часа.
    """
    events = st.pending()
    if not events:
        return 0
    sent = 0
    for text, ids in split(header, build_blocks(cfg, events)):
        if stopping.requested():
            # EN: stopping: the remaining parts are sent after the next start
            # RU: остановка: остальные части уйдут после следующего запуска
            break
        if cfg.dry_run:
            log.info("DRY_RUN digest:\n%s", text)
            st.mark_sent(ids)
            sent += 1
            continue
        # EN: A resend of the same part (network glitch after acceptance) is merged by the gateway as a duplicate.
        # RU: Повтор той же части (сбой сети после приёма) шлюз склеит как дубль.
        code = post(cfg, text, dedup="%s-digest-%d-%d" % (cfg.ROLE, min(ids), max(ids)))
        if code in (200, 202):
            st.mark_sent(ids)
            sent += 1
            metrics.inc("games_notify_digest_parts_total", {"result": "ok"})
            metrics.set("games_notify_last_digest_timestamp", time.time())
        elif code in (400, 413):
            # EN: Retrying is pointless: mark as sent so the queue does not get stuck forever, report to the log and metric.
            # RU: Повторять бесполезно: помечаем отправленным, чтобы очередь не застряла навсегда, и сообщаем в лог и метрику.
            log.error("alert gateway rejected a digest part (HTTP %s)", code)
            st.mark_sent(ids)
            metrics.inc("games_notify_digest_parts_total", {"result": "rejected"})
        else:
            log.warning("alert gateway unavailable or key not accepted (HTTP %s), will retry in an hour", code)
            metrics.inc("games_notify_digest_parts_total", {"result": "retry"})
            break
    return sent
