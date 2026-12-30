<p align="center"><img src="docs/banner.png" alt="games-notify" width="100%"></p>

<p align="center"><a href="#english">🇬🇧 English</a> · <a href="#russian">🇷🇺 Русский</a></p>

<p align="center">
  <a href="https://github.com/play4cake/games-notify/releases"><img src="https://img.shields.io/github/v/release/play4cake/games-notify?style=flat-square&amp;label=release&amp;color=7c5cff&amp;labelColor=231b4a" alt="Latest release"></a>
  <a href="https://github.com/play4cake/games-notify/actions/workflows/ci.yml"><img src="https://img.shields.io/github/actions/workflow/status/play4cake/games-notify/ci.yml?branch=main&amp;style=flat-square&amp;label=CI&amp;labelColor=231b4a" alt="CI status"></a>
  <a href="LICENSE"><img src="https://img.shields.io/github/license/play4cake/games-notify?style=flat-square&amp;color=ffb84d&amp;labelColor=231b4a" alt="License: MIT"></a>
  <img src="docs/badges/python.svg" alt="Python 3.13, no dependencies">
  <img src="docs/badges/container.svg" alt="Container: podman or docker">
  <img src="docs/badges/ghcr.svg" alt="Prebuilt image on ghcr.io with build provenance attestation">
  <img src="docs/badges/telegram.svg" alt="Telegram: hourly digest">
  <img src="docs/badges/prometheus.svg" alt="Prometheus metrics and a Grafana dashboard">
</p>

<a id="contents"></a>

## 📖 Contents · Содержание

| 🇬🇧 English | 🇷🇺 Русский |
| --- | --- |
| [Roles](#en-roles) | [Роли](#ru-roles) |
| [steam role](#en-steam) | [Роль steam](#ru-steam) |
| [twitch role](#en-twitch) | [Роль twitch](#ru-twitch) |
| [Twitch token](#en-twitch-token) | [Токен Twitch](#ru-twitch-token) |
| [Behaviour](#en-behaviour) | [Поведение](#ru-behaviour) |
| [Configuration](#en-config) | [Настройки](#ru-config) |
| [Build](#en-build) | [Сборка](#ru-build) |
| [Run](#en-run) | [Запуск](#ru-run) |
| [Alert gateway contract](#en-gateway) | [Контракт шлюза алертов](#ru-gateway) |
| [Metrics](#en-metrics) | [Метрики](#ru-metrics) |
| [Grafana dashboard](#en-dashboard) | [Дашборд Grafana](#ru-dashboard) |
| [Commands](#en-commands) | [Команды](#ru-commands) |
| [Tests](#en-tests) | [Тесты](#ru-tests) |
| [License](#en-license) | [Лицензия](#ru-license) |

<a id="english"></a>

# 🕹️ games-notify

Game notifications for Telegram: Steam game changes (builds, patch notes, announcements, new DLC, prices and discounts) and Twitch Drops campaigns. Once an hour you get one digest grouped by game, with links. Messages are delivered through an HTTP alert gateway, so the service itself holds no Telegram bot token.

<p align="center"><img src="docs/how-it-works.png" alt="How games-notify works: Steam and Twitch sources, SQLite queue, hourly digest through the alert gateway to Telegram, metrics to Prometheus and Grafana" width="90%"></p>

> The Telegram messages (digests and alerts) are in Russian. Code and logs are in English.

<a id="en-roles"></a>

## Roles

One image, two roles; run each role in its own container.

| Role | Service name (sent to the gateway) | Metrics port | What it reports |
|---|---|---|---|
| `steam` | `steamdb-updates-notify` | 9893 | builds, patch notes, announcements, new DLC, discounts and prices |
| `twitch` | `twitch-drops-notify` | 9894 | new Twitch Drops campaigns, campaign start, "ending soon" |

<p align="center"><img src="docs/chat-hour.png" alt="A typical hour in the Telegram chat: the Steam digest and the Twitch Drops digest arrive at the top of the hour, one message per role" width="600"><br><sub>A typical hour in the chat: one digest per role (messages are in Russian)</sub></p>

<a id="en-steam"></a>

## steam role

Links point to SteamDB, but SteamDB itself is never queried: it has no API and its FAQ forbids scraping. All data comes directly from Steam, no API key is needed.

| Kind | Source |
|---|---|
| `BUILDS` | PICS through the official `steamcmd +login anonymous +app_info_print` |
| `NEWS` | Steam Web API `ISteamNews/GetNewsForApp/v2`, by default only the `steam_community_announcements` feed |
| `PRICES` | `store.steampowered.com/api/appdetails?filters=price_overview`, batches of 25 |
| `DLC` | `appdetails` per game, then per new DLC |

**Store region.** `STEAM_CC` is a two-letter store country code; it defines the currency and which games are sold. The default `am` (Armenia) is one of the "CIS - U.S. Dollar" regions, so prices are in USD. Use `us`, `de`, `gb` etc. for other regions. Games the store does not sell in the region are logged.

The first pass takes 2–7 minutes (steamcmd downloads and updates itself), later passes are faster.

<p align="center"><img src="docs/digest-steam.png" alt="Example Steam digest in Telegram" width="600"><br><sub>Example hourly digest (messages are in Russian)</sub></p>

<a id="en-twitch"></a>

## twitch role

There is no official API listing Drops campaigns. The role uses the unofficial GQL API of the Twitch Android app, the same way [TwitchDropsMiner](https://github.com/DevilXD/TwitchDropsMiner) does. The container only **reads** the campaign list: it does not watch streams and does not farm anything.

Why the Android app client:

| Token | Result |
|---|---|
| web, `auth-token` cookie | `failed integrity check`: Twitch requires browser verification |
| Android TV, device-code login at twitch.tv/activate | `dropCampaigns: null`: TV clients get no Drops |
| Android app, device-code login | `invalid client`: Twitch disabled this login |
| **Android app, browser login with a special link** | works (TwitchDropsMiner's approach) |

**Events:**
- 🎁 new campaign for a configured game: dates, rewards with watch time, account linking link if needed;
- ▶️ an announced campaign has started;
- ⏳ less than a day left.

<p align="center"><img src="docs/digest-twitch.png" alt="Example Twitch Drops digest in Telegram" width="600"><br><sub>Example hourly digest (messages are in Russian)</sub></p>

**Urgent alerts** bypass the digest, are sent with sound and at most once per `TWITCH_ALERT_REPEAT`:
- the token is no longer accepted;
- Twitch changed the query hash (update `TWITCH_HASH_*` from TwitchDropsMiner's `constants.py`);
- Twitch started requiring browser verification.

<p align="center"><img src="docs/chat-twitch-alert.png" alt="An urgent Twitch alert in Telegram: the token is no longer accepted; the three alert codes auth, hash and integrity" width="600"><br><sub>An urgent alert: sent at once, with sound (message in Russian)</sub></p>

**Fallback** if Twitch closes this client too: a headless browser (Chromium) in the container. It would make the image ~500 MB larger; not implemented.

<a id="en-twitch-token"></a>

## Twitch token

The token must be issued to the same client ID as `TWITCH_CLIENT_ID` (by default the public client ID of the official Twitch Android app, `kd1unb4b3q4t58fwlpcbzcbnm76a8fp`), otherwise Twitch answers 401.

1. Open a private browser window and log in to twitch.tv with the account you want to use.
2. In the same window open:
   `https://www.twitch.tv/login?client_id=kd1unb4b3q4t58fwlpcbzcbnm76a8fp&redirect_params=client_id%3Dkd1unb4b3q4t58fwlpcbzcbnm76a8fp%26redirect_uri%3Dhttps%253A%252F%252Fwww.twitch.tv%252F%26response_type%3Dtoken`
3. After the redirect, copy the value after `#access_token=` from the address bar.
4. Put it into `twitch.env` as `TWITCH_TOKEN=...` (mode 600, never commit it).
5. Do not click "Log out" in that window: logging out revokes the token. Just close the window.

<a id="en-behaviour"></a>

## Behaviour

<p align="center"><img src="docs/architecture.png" alt="Life of an event: poll a source, compare with the SQLite snapshot, queue the event, hourly digest, alert gateway, Telegram; urgent Twitch alerts bypass the digest; metrics, healthcheck, Prometheus and Grafana below" width="100%"><br><sub>Life of an event, from a poll to a Telegram message, and what is monitored</sub></p>

- The first run records the current state (baseline) and sends no news or price events. The twitch role with `TWITCH_ANNOUNCE_EXISTING=1` sends already running campaigns once.
- The digest is sent at the top of the hour. A digest longer than 3800 characters is split into parts `(1/2)`, `(2/2)` at game boundaries.
- If the gateway is unavailable, the digest waits for the next hour. If the gateway rejects a part (HTTP 400/413), it is dropped and the error goes to the log and the metrics.
- Timestamps in messages use `DISPLAY_UTC_OFFSET` (default GMT+4).
- State lives in SQLite at `/data/state.sqlite3`; sent events and seen news are kept for 30 days.

<p align="center"><img src="docs/terminal-logs.png" alt="Container logs of both roles: start line, new events, a failed poll retried later, an unavailable gateway, an urgent Twitch alert" width="100%"><br><sub>What the container logs look like (example)</sub></p>

<a id="en-config"></a>

## Configuration

All settings are environment variables. See [`steam.env.example`](steam.env.example) and [`twitch.env.example`](twitch.env.example) for commented examples.

**Common**

| Variable | Default | Meaning |
|---|---|---|
| `TV_URL` | `http://alert-gateway:9890` | alert gateway base URL |
| `TV_TOKEN` | – | gateway client key (required unless `DRY_RUN=1`) |
| `TV_SILENT` | `1` | send the digest without sound |
| `DRY_RUN` | `0` | `1` = print the digest to the log only |
| `DIGEST_INTERVAL` | `3600` | digest interval, seconds (min 300), aligned to the interval |
| `DISPLAY_UTC_OFFSET` | `4` | time zone of timestamps in messages, hours from UTC |
| `DATA_DIR` | `/data` | state directory |
| `METRICS_PORT` | `9893` (steam) / `9894` (twitch) | port of `/metrics` and `/healthz`; the image sets `9893`, so set `9894` for twitch |

**steam**

| Variable | Default | Meaning |
|---|---|---|
| `STEAM_APPS`, `STEAM_APPS_<GROUP>` | – | `appid=Name` list, comma separated; all lists are merged |
| `BUILDS_APPS`, `NEWS_APPS`, `PRICES_APPS`, `DLC_APPS` | `all` | `all` / `none` / list of appids and `@GROUP` |
| `BUILDS_BRANCHES` | `public` | branches to watch (password-protected ones are skipped) |
| `NEWS_FEEDS` | `steam_community_announcements` | news feeds; empty = all feeds including press |
| `NEWS_MAX_AGE` | `172800` | ignore older news, seconds |
| `STEAM_CC` | `am` | store region code (currency, availability) |
| `STEAM_LANG` | `russian` | store language (DLC names) |
| `PRICE_MIN_DISCOUNT` | `1` | minimum discount, % |
| `PRICE_NOTIFY_END`, `PRICE_NOTIFY_CHANGE` | `1` | report discount end / base price change |
| `BUILDS_INTERVAL`, `NEWS_INTERVAL` | `900` | poll interval, seconds (min 300) |
| `PRICES_INTERVAL`, `DLC_INTERVAL` | `3600` | poll interval, seconds (min 900) |
| `STEAM_REQUEST_PAUSE` | `1.5` | pause between store requests, seconds |
| `STEAMCMD`, `STEAMCMD_TIMEOUT` | `/data/steamcmd/steamcmd.sh`, `600` | steamcmd path and timeout |

**twitch**

| Variable | Default | Meaning |
|---|---|---|
| `TWITCH_TOKEN` | – | Android client access token (required) |
| `TWITCH_GAMES` | built-in list | Twitch category names; `all` = every campaign |
| `TWITCH_INTERVAL` | `1800` | poll interval, seconds (min 600) |
| `TWITCH_ENDING_SOON` | `86400` | "ending soon" threshold, seconds |
| `TWITCH_ANNOUNCE_EXISTING` | `1` | announce running campaigns on the first run |
| `TWITCH_VALIDATE_INTERVAL`, `TWITCH_ALERT_REPEAT` | `86400` | token check / urgent alert repeat, seconds |
| `TWITCH_CLIENT_ID`, `TWITCH_USER_AGENT` | Android app | client identity |
| `TWITCH_HASH_CAMPAIGNS`, `TWITCH_HASH_DETAILS` | built in | GQL persisted query hashes |

<a id="en-build"></a>

## Build

No PyPI dependencies; unit tests run during the build.

With Podman:

```bash
podman build --format docker -t games-notify:0.2.4 .
```

`--format docker` keeps the `HEALTHCHECK` of the image. The default format of Podman drops it.

With Docker:

```bash
docker build -t games-notify:0.2.4 .
```

Or use the ready image from GitHub Container Registry. The tag `:latest` works too:

```bash
podman pull ghcr.io/play4cake/games-notify:0.2.4
```

The release workflow builds it and adds a signed build provenance attestation. Check it with GitHub CLI:

```bash
gh attestation verify oci://ghcr.io/play4cake/games-notify:0.2.4 -R play4cake/games-notify
```

<a id="en-run"></a>

## Run

Keep the gateway key in its own env file, e.g. `/opt/games-notify/env/visord.env`:

```ini
TV_URL=http://alert-gateway:9890
TV_TOKEN=<client key>
```

The data directory must be writable by UID 65534 (with rootless podman: `podman unshare chown 65534:65534 <dir>`).

```bash
install -d -m 700 -o 65534 -g 65534 /opt/games-notify/data/steam /opt/games-notify/data/twitch
```

The steam role:

```bash
podman run -d --name games-notify-steam \
  --read-only --tmpfs /tmp --cap-drop ALL --security-opt no-new-privileges \
  --user 65534:65534 --memory 512m \
  --env-file /opt/games-notify/env/steam.env --env-file /opt/games-notify/env/visord.env \
  -v /opt/games-notify/data/steam:/data:Z \
  -p 127.0.0.1:9893:9893 \
  games-notify:0.2.4 steam run
```

The twitch role, `METRICS_PORT=9894` is set in `twitch.env`:

```bash
podman run -d --name games-notify-twitch \
  --read-only --tmpfs /tmp --cap-drop ALL --security-opt no-new-privileges \
  --user 65534:65534 --memory 128m \
  --env-file /opt/games-notify/env/twitch.env --env-file /opt/games-notify/env/visord.env \
  -v /opt/games-notify/data/twitch:/data:Z \
  -p 127.0.0.1:9894:9894 \
  games-notify:0.2.4 twitch run
```

`docker run` takes the same options (drop `:Z` if SELinux is not used). `/metrics` and `/healthz` have no authentication, so publish them only on a loopback or internal address. The image healthcheck queries `/healthz`.

Quick test without a gateway: `podman run --rm -e DRY_RUN=1 -e STEAM_APPS=892970=Valheim games-notify:0.2.4 steam send-test`.

<p align="center"><img src="docs/terminal-demo.svg" alt="Terminal: check-config, send-test with DRY_RUN=1 printing the digest to the log, container health and metrics" width="100%"><br><sub>check-config, send-test with <code>DRY_RUN=1</code>, health and metrics (animated; <a href="docs/terminal-demo.png">static image</a>)</sub></p>

<a id="en-gateway"></a>

## Alert gateway contract

The service sends every message as:

```http
POST {TV_URL}/v1/send
Authorization: Bearer {TV_TOKEN}
Content-Type: application/json

{
  "service": "steamdb-updates-notify",
  "text": "<Telegram HTML, up to ~3800 characters>",
  "level": "info",
  "silent": true,
  "ts": 1766900000.0,
  "dedup": "steam-digest-12-34",
  "dedup_ttl": 7200
}
```

- `level` is `info` for digests and `warn` for urgent twitch alerts; `silent` maps to Telegram's `disable_notification`.
- `dedup` / `dedup_ttl` (optional) are idempotency hints: a resend with the same key within the TTL should be ignored.
- Response: `200`/`202` = accepted; `400`/`413` = rejected (the part is dropped); anything else or a network error = retry at the next digest.

Any endpoint that implements this works, for example a small adapter that forwards `text` to the Telegram Bot API `sendMessage` with `parse_mode=HTML`.

<a id="en-metrics"></a>

## Metrics

- `games_notify_poll_total{source,result}`
- `games_notify_events_total{source}`
- `games_notify_digest_parts_total{result}` (`ok` / `rejected` / `retry`)
- `games_notify_last_poll_ok_timestamp{source}`
- `games_notify_pending_events`
- `games_notify_alerts_total{code,result}`
- `games_notify_info{version,role}`
- `games_notify_poll_duration_seconds{source}`
- `games_notify_recent_events{kind,period="24h"|"7d"}`
- `games_notify_recent_events_by_game{game}` (7 days)
- `games_notify_last_digest_timestamp`, `games_notify_next_digest_timestamp`
- `games_notify_tracked{what}`

Example Prometheus scrape config:

```yaml
scrape_configs:
  - job_name: games-notify-steam
    static_configs: [{targets: ["127.0.0.1:9893"]}]
  - job_name: games-notify-twitch
    static_configs: [{targets: ["127.0.0.1:9894"]}]
```

<a id="en-dashboard"></a>

## Grafana dashboard

`deploy/games-dashboard.py` builds the dashboard "games-notify · Steam & Twitch" and uploads it through the Grafana HTTP API (standard library only; re-running overwrites it).

<p align="center"><img src="docs/dashboard.png" alt="Grafana dashboard games-notify · Steam &amp; Twitch" width="100%"><br><sub>Illustration with example data</sub></p>

<p align="center"><img src="docs/dashboard-sources.png" alt="Close-up of the Sources table: time since the last successful poll, poll duration, successful and failed polls per source, thresholds and default poll intervals" width="100%"><br><sub>Close-up of the "Sources" table: is every source still polling?</sub></p>

Upload the dashboard to Grafana:

```bash
GRAFANA_TOKEN=... python3 deploy/games-dashboard.py \
  --grafana-url http://localhost:3000 --datasource-uid prometheus --folder Games
```

Or write only the JSON to a file and import it by hand:

```bash
python3 deploy/games-dashboard.py --print > games-notify.json
```

Run the queries of the panels through Prometheus:

```bash
GRAFANA_TOKEN=... python3 deploy/games-dashboard.py --check
```

Options: `--grafana-url` (`$GRAFANA_URL`), `--token-file` (instead of `$GRAFANA_TOKEN`), `--datasource-uid` (`$GRAFANA_DATASOURCE_UID`, default `prometheus`), `--folder`, `--uid`, `--steam-job`, `--twitch-job`, `--utc-offset`. See `--help`.

<a id="en-commands"></a>

## Commands

- `python -m games_notify <steam|twitch> [run|once|check-config|send-test]`
  - `run` (default): main loop;
  - `once`: one pass and a digest (use with `DRY_RUN=1`);
  - `check-config`: validate settings;
  - `send-test`: a test digest with every notification kind, marked as a test.
- `python -m games_notify healthcheck`: container healthcheck.

<p align="center"><img src="docs/chat-send-test.png" alt="The send-test digest of the steam role in Telegram: every notification kind for one game, marked as a test" width="600"><br><sub><code>steam send-test</code>: every notification kind in one message (in Russian)</sub></p>

<a id="en-tests"></a>

## Tests

```bash
python3 -m unittest
```

Unit tests need no network access; they also run during the image build.

<a id="en-license"></a>

## License

[MIT](LICENSE) © 2026 play4cake

---

<a id="russian"></a>

# 🕹️ games-notify

Игровые уведомления в Telegram: изменения игр Steam (билды, патчноуты, анонсы, новые DLC, цены и скидки) и кампании Twitch Drops. Раз в час приходит одна сводка, сгруппированная по играм, со ссылками. Сообщения уходят через HTTP-шлюз алертов, поэтому токена Telegram-бота у самого сервиса нет.

<p align="center"><img src="docs/how-it-works.png" alt="Как устроен games-notify: источники Steam и Twitch, очередь в SQLite, ежечасная сводка через шлюз алертов в Telegram, метрики в Prometheus и Grafana" width="90%"></p>

> Сообщения в Telegram (сводки и алерты) приходят на русском. Код и логи на английском.

<a id="ru-roles"></a>

## Роли

Один образ, две роли; каждая роль работает в своём контейнере.

| Роль | Имя службы (уходит в шлюз) | Порт метрик | Что присылает |
|---|---|---|---|
| `steam` | `steamdb-updates-notify` | 9893 | билды, патчноуты, анонсы, новые DLC, скидки и цены |
| `twitch` | `twitch-drops-notify` | 9894 | новые кампании Twitch Drops, старт, «заканчивается» |

<p align="center"><img src="docs/chat-hour.png" alt="Обычный час в чате Telegram: в начале часа приходят сводка Steam и сводка Twitch Drops, по одному сообщению на роль" width="600"><br><sub>Обычный час в чате: по одной сводке на роль</sub></p>

<a id="ru-steam"></a>

## Роль steam

На SteamDB ссылаемся, но сам сайт не опрашиваем: API у него нет, а скрапинг запрещён в его FAQ. Данные берутся у Steam напрямую, ключ API не нужен.

| Вид | Источник |
|---|---|
| `BUILDS` | PICS через официальный `steamcmd +login anonymous +app_info_print` |
| `NEWS` | Steam Web API `ISteamNews/GetNewsForApp/v2`, по умолчанию только лента `steam_community_announcements` |
| `PRICES` | `store.steampowered.com/api/appdetails?filters=price_overview`, пачками по 25 |
| `DLC` | `appdetails` по игре, затем по новому DLC |

**Регион магазина.** `STEAM_CC` задаёт двухбуквенный код страны магазина: от него зависят валюта и то, какие игры продаются. По умолчанию стоит `am` (Армения), один из регионов «CIS - U.S. Dollar», поэтому цены в USD. Для других регионов укажите `us`, `de`, `gb` и т. д. Игры, которых нет в регионе, пишутся в лог.

Первый проход занимает 2–7 минут (steamcmd скачивается и обновляется), дальше быстрее.

<p align="center"><img src="docs/digest-steam.png" alt="Пример сводки Steam в Telegram" width="600"><br><sub>Пример ежечасной сводки</sub></p>

<a id="ru-twitch"></a>

## Роль twitch

Официального API со списком кампаний Drops нет. Используется неофициальный GQL приложения Twitch для Android, как в [TwitchDropsMiner](https://github.com/DevilXD/TwitchDropsMiner). Контейнер только **читает** список кампаний: ничего не смотрит и ничего не «фармит».

Почему клиент Android-приложения:

| Токен | Результат |
|---|---|
| веб, кука `auth-token` | `failed integrity check`: Twitch требует браузерную проверку |
| Android TV, вход по коду на twitch.tv/activate | `dropCampaigns: null`: телевизорам Drops не показывают |
| Android-приложение, вход по коду | `invalid client`: Twitch отключил такой вход |
| **Android-приложение, вход в браузере по особой ссылке** | работает (так делает TwitchDropsMiner) |

**События:**
- 🎁 новая кампания по игре из списка: сроки, награды с минутами просмотра, ссылка на привязку аккаунта, если нужна;
- ▶️ анонсированная кампания стартовала;
- ⏳ до конца меньше суток.

<p align="center"><img src="docs/digest-twitch.png" alt="Пример сводки Twitch Drops в Telegram" width="600"><br><sub>Пример ежечасной сводки</sub></p>

**Срочные алерты** уходят мимо сводки, со звуком, не чаще раза в `TWITCH_ALERT_REPEAT`:
- токен больше не принимается;
- Twitch сменил хэш запроса (обновить `TWITCH_HASH_*` из `constants.py` TwitchDropsMiner);
- Twitch стал требовать проверку браузера.

<p align="center"><img src="docs/chat-twitch-alert.png" alt="Срочный алерт Twitch в Telegram: токен больше не принимается; три кода алертов auth, hash и integrity" width="600"><br><sub>Срочный алерт: уходит сразу, со звуком</sub></p>

**Запасной вариант**, если Twitch закроет и этот клиент: браузер без окна (Chromium) в контейнере. Образ станет тяжелее примерно на 500 МБ; не реализовано.

<a id="ru-twitch-token"></a>

## Токен Twitch

Токен должен быть выдан тому же client ID, что в `TWITCH_CLIENT_ID` (по умолчанию это публичный client ID официального Android-приложения Twitch, `kd1unb4b3q4t58fwlpcbzcbnm76a8fp`), иначе Twitch ответит 401.

1. Открыть приватное окно браузера и войти на twitch.tv нужным аккаунтом.
2. В том же окне открыть ссылку:
   `https://www.twitch.tv/login?client_id=kd1unb4b3q4t58fwlpcbzcbnm76a8fp&redirect_params=client_id%3Dkd1unb4b3q4t58fwlpcbzcbnm76a8fp%26redirect_uri%3Dhttps%253A%252F%252Fwww.twitch.tv%252F%26response_type%3Dtoken`
3. После перенаправления скопировать из адресной строки значение после `#access_token=`.
4. Записать в `twitch.env` как `TWITCH_TOKEN=...` (права 600, в git не добавлять).
5. Кнопку «Выйти» в этом окне не нажимать: выход отзывает токен. Просто закрыть окно.

<a id="ru-behaviour"></a>

## Поведение

<p align="center"><img src="docs/architecture.png" alt="Жизнь события: опрос источника, сравнение со снимком в SQLite, очередь, ежечасная сводка, шлюз алертов, Telegram; срочные алерты Twitch идут мимо сводки; ниже — метрики, healthcheck, Prometheus и Grafana" width="100%"><br><sub>Жизнь события от опроса до сообщения в Telegram и что мониторится (подписи на английском)</sub></p>

- Первый запуск запоминает текущее состояние (базовая линия) и не шлёт новостей и цен. Роль twitch при `TWITCH_ANNOUNCE_EXISTING=1` один раз присылает уже идущие кампании.
- Сводка уходит в начале часа. Если она длиннее 3800 символов, она делится на части `(1/2)`, `(2/2)` по границам игр.
- Если шлюз недоступен, сводка ждёт следующего часа. Если шлюз отверг часть (HTTP 400/413), она выбрасывается, ошибка пишется в лог и в метрику.
- Время в сообщениях задаёт `DISPLAY_UTC_OFFSET` (по умолчанию GMT+4).
- Состояние хранится в SQLite, в `/data/state.sqlite3`; отправленные события и просмотренные новости хранятся 30 дней.

<p align="center"><img src="docs/terminal-logs.png" alt="Логи контейнеров обеих ролей: строка запуска, новые события, сбой опроса с повтором, недоступный шлюз, срочный алерт Twitch" width="100%"><br><sub>Как выглядят логи контейнеров (пример; логи на английском)</sub></p>

<a id="ru-config"></a>

## Настройки

Все настройки задаются переменными окружения. Примеры с комментариями: [`steam.env.example`](steam.env.example) и [`twitch.env.example`](twitch.env.example).

**Общие**

| Переменная | По умолчанию | Смысл |
|---|---|---|
| `TV_URL` | `http://alert-gateway:9890` | адрес шлюза алертов |
| `TV_TOKEN` | – | ключ клиента шлюза (обязателен, если не `DRY_RUN=1`) |
| `TV_SILENT` | `1` | сводка без звука |
| `DRY_RUN` | `0` | `1` = сводка только в лог |
| `DIGEST_INTERVAL` | `3600` | период сводки, сек (не меньше 300), выровнен по периоду |
| `DISPLAY_UTC_OFFSET` | `4` | часовой пояс времени в сообщениях, часы от UTC |
| `DATA_DIR` | `/data` | каталог состояния |
| `METRICS_PORT` | `9893` (steam) / `9894` (twitch) | порт `/metrics` и `/healthz`; в образе задан `9893`, для twitch указать `9894` |

**steam**

| Переменная | По умолчанию | Смысл |
|---|---|---|
| `STEAM_APPS`, `STEAM_APPS_<ГРУППА>` | – | список `appid=Название` через запятую; все списки складываются |
| `BUILDS_APPS`, `NEWS_APPS`, `PRICES_APPS`, `DLC_APPS` | `all` | `all` / `none` / список appid и `@ГРУППА` |
| `BUILDS_BRANCHES` | `public` | ветки для билдов (ветки с паролем пропускаются) |
| `NEWS_FEEDS` | `steam_community_announcements` | ленты новостей; пусто = все, включая прессу |
| `NEWS_MAX_AGE` | `172800` | более старые новости пропускать, сек |
| `STEAM_CC` | `am` | код региона магазина (валюта, доступность) |
| `STEAM_LANG` | `russian` | язык магазина (названия DLC) |
| `PRICE_MIN_DISCOUNT` | `1` | минимальная скидка, % |
| `PRICE_NOTIFY_END`, `PRICE_NOTIFY_CHANGE` | `1` | сообщать о конце скидки / смене базовой цены |
| `BUILDS_INTERVAL`, `NEWS_INTERVAL` | `900` | период опроса, сек (не меньше 300) |
| `PRICES_INTERVAL`, `DLC_INTERVAL` | `3600` | период опроса, сек (не меньше 900) |
| `STEAM_REQUEST_PAUSE` | `1.5` | пауза между запросами к магазину, сек |
| `STEAMCMD`, `STEAMCMD_TIMEOUT` | `/data/steamcmd/steamcmd.sh`, `600` | путь к steamcmd и тайм-аут |

**twitch**

| Переменная | По умолчанию | Смысл |
|---|---|---|
| `TWITCH_TOKEN` | – | токен Android-клиента (обязателен) |
| `TWITCH_GAMES` | встроенный список | названия категорий Twitch; `all` = все кампании |
| `TWITCH_INTERVAL` | `1800` | период опроса, сек (не меньше 600) |
| `TWITCH_ENDING_SOON` | `86400` | порог «заканчивается», сек |
| `TWITCH_ANNOUNCE_EXISTING` | `1` | при первом запуске прислать уже идущие кампании |
| `TWITCH_VALIDATE_INTERVAL`, `TWITCH_ALERT_REPEAT` | `86400` | проверка токена / повтор срочного алерта, сек |
| `TWITCH_CLIENT_ID`, `TWITCH_USER_AGENT` | Android-приложение | данные клиента |
| `TWITCH_HASH_CAMPAIGNS`, `TWITCH_HASH_DETAILS` | встроены | хэши persisted queries GQL |

<a id="ru-build"></a>

## Сборка

Зависимостей из PyPI нет; юнит-тесты идут при сборке.

В Podman:

```bash
podman build --format docker -t games-notify:0.2.4 .
```

`--format docker` сохраняет `HEALTHCHECK` образа. Формат Podman по умолчанию его отбрасывает.

В Docker:

```bash
docker build -t games-notify:0.2.4 .
```

Или возьмите готовый образ из GitHub Container Registry. Тег `:latest` тоже есть:

```bash
podman pull ghcr.io/play4cake/games-notify:0.2.4
```

Его собирает процесс релиза и добавляет подписанную аттестацию сборки. Проверка через GitHub CLI:

```bash
gh attestation verify oci://ghcr.io/play4cake/games-notify:0.2.4 -R play4cake/games-notify
```

<a id="ru-run"></a>

## Запуск

Ключ шлюза удобно держать в отдельном env-файле, например `/opt/games-notify/env/visord.env`:

```ini
TV_URL=http://alert-gateway:9890
TV_TOKEN=<ключ клиента>
```

Каталог данных должен быть доступен на запись UID 65534 (в rootless podman: `podman unshare chown 65534:65534 <каталог>`).

```bash
install -d -m 700 -o 65534 -g 65534 /opt/games-notify/data/steam /opt/games-notify/data/twitch
```

Роль steam:

```bash
podman run -d --name games-notify-steam \
  --read-only --tmpfs /tmp --cap-drop ALL --security-opt no-new-privileges \
  --user 65534:65534 --memory 512m \
  --env-file /opt/games-notify/env/steam.env --env-file /opt/games-notify/env/visord.env \
  -v /opt/games-notify/data/steam:/data:Z \
  -p 127.0.0.1:9893:9893 \
  games-notify:0.2.4 steam run
```

Роль twitch, в `twitch.env` задан `METRICS_PORT=9894`:

```bash
podman run -d --name games-notify-twitch \
  --read-only --tmpfs /tmp --cap-drop ALL --security-opt no-new-privileges \
  --user 65534:65534 --memory 128m \
  --env-file /opt/games-notify/env/twitch.env --env-file /opt/games-notify/env/visord.env \
  -v /opt/games-notify/data/twitch:/data:Z \
  -p 127.0.0.1:9894:9894 \
  games-notify:0.2.4 twitch run
```

`docker run` принимает те же параметры (`:Z` убрать, если SELinux нет). У `/metrics` и `/healthz` нет авторизации, поэтому публикуйте их только на loopback или внутреннем адресе. Healthcheck образа опрашивает `/healthz`.

Быстрая проверка без шлюза: `podman run --rm -e DRY_RUN=1 -e STEAM_APPS=892970=Valheim games-notify:0.2.4 steam send-test`.

<p align="center"><img src="docs/terminal-demo.svg" alt="Терминал: check-config, send-test с DRY_RUN=1 (сводка печатается в лог), состояние контейнеров и метрики" width="100%"><br><sub>check-config, send-test с <code>DRY_RUN=1</code>, здоровье и метрики (анимация; <a href="docs/terminal-demo.png">статичная картинка</a>)</sub></p>

<a id="ru-gateway"></a>

## Контракт шлюза алертов

Каждое сообщение уходит так:

```http
POST {TV_URL}/v1/send
Authorization: Bearer {TV_TOKEN}
Content-Type: application/json

{
  "service": "steamdb-updates-notify",
  "text": "<HTML для Telegram, до ~3800 символов>",
  "level": "info",
  "silent": true,
  "ts": 1766900000.0,
  "dedup": "steam-digest-12-34",
  "dedup_ttl": 7200
}
```

- `level`: `info` для сводок, `warn` для срочных алертов twitch; `silent` соответствует `disable_notification` в Telegram.
- `dedup` / `dedup_ttl` (необязательные) защищают от повторов: сообщение с тем же ключом в пределах TTL шлюз должен пропустить.
- Ответ: `200`/`202` = принято; `400`/`413` = отвергнуто (часть выбрасывается); любой другой код или сетевая ошибка = повтор при следующей сводке.

Подойдёт любой совместимый адрес, например небольшой адаптер, который пересылает `text` в Telegram Bot API `sendMessage` с `parse_mode=HTML`.

<a id="ru-metrics"></a>

## Метрики

- `games_notify_poll_total{source,result}`
- `games_notify_events_total{source}`
- `games_notify_digest_parts_total{result}` (`ok` / `rejected` / `retry`)
- `games_notify_last_poll_ok_timestamp{source}`
- `games_notify_pending_events`
- `games_notify_alerts_total{code,result}`
- `games_notify_info{version,role}`
- `games_notify_poll_duration_seconds{source}`
- `games_notify_recent_events{kind,period="24h"|"7d"}`
- `games_notify_recent_events_by_game{game}` (7 дней)
- `games_notify_last_digest_timestamp`, `games_notify_next_digest_timestamp`
- `games_notify_tracked{what}`

Пример настройки Prometheus:

```yaml
scrape_configs:
  - job_name: games-notify-steam
    static_configs: [{targets: ["127.0.0.1:9893"]}]
  - job_name: games-notify-twitch
    static_configs: [{targets: ["127.0.0.1:9894"]}]
```

<a id="ru-dashboard"></a>

## Дашборд Grafana

`deploy/games-dashboard.py` собирает дашборд «games-notify · Steam & Twitch» и загружает его через HTTP API Grafana (только стандартная библиотека; повторный запуск перезаписывает).

<p align="center"><img src="docs/dashboard.png" alt="Дашборд Grafana games-notify · Steam &amp; Twitch" width="100%"><br><sub>Иллюстрация с примерными данными</sub></p>

<p align="center"><img src="docs/dashboard-sources.png" alt="Крупно таблица «Sources»: сколько прошло с последнего удачного опроса, длительность опроса, удачные и неудачные опросы по источникам, пороги и периоды опроса по умолчанию" width="100%"><br><sub>Крупно таблица «Sources»: все ли источники опрашиваются</sub></p>

Загрузить дашборд в Grafana:

```bash
GRAFANA_TOKEN=... python3 deploy/games-dashboard.py \
  --grafana-url http://localhost:3000 --datasource-uid prometheus --folder Games
```

Или записать только JSON в файл и импортировать его вручную:

```bash
python3 deploy/games-dashboard.py --print > games-notify.json
```

Прогнать запросы панелей через Prometheus:

```bash
GRAFANA_TOKEN=... python3 deploy/games-dashboard.py --check
```

Параметры: `--grafana-url` (`$GRAFANA_URL`), `--token-file` (вместо `$GRAFANA_TOKEN`), `--datasource-uid` (`$GRAFANA_DATASOURCE_UID`, по умолчанию `prometheus`), `--folder`, `--uid`, `--steam-job`, `--twitch-job`, `--utc-offset`. Подробнее в `--help`.

<a id="ru-commands"></a>

## Команды

- `python -m games_notify <steam|twitch> [run|once|check-config|send-test]`
  - `run` (по умолчанию): основной цикл;
  - `once`: один проход и сводка (запускайте с `DRY_RUN=1`);
  - `check-config`: проверить настройки;
  - `send-test`: тестовая сводка со всеми видами уведомлений, с пометкой ТЕСТ.
- `python -m games_notify healthcheck`: healthcheck контейнера.

<p align="center"><img src="docs/chat-send-test.png" alt="Тестовая сводка send-test роли steam в Telegram: все виды уведомлений по одной игре, с пометкой ТЕСТ" width="600"><br><sub><code>steam send-test</code>: все виды уведомлений в одном сообщении</sub></p>

<a id="ru-tests"></a>

## Тесты

```bash
python3 -m unittest
```

Юнит-тестам сеть не нужна; они же идут при сборке образа.

<a id="ru-license"></a>

## Лицензия

[MIT](LICENSE) © 2026 play4cake
