# Changelog

## Unreleased

- `SECURITY.md`: how to report a vulnerability. README: one table of contents for both languages, like in the other repositories; documentation only.
- README images: banner, how it works, example Steam and Twitch digests, an illustration of the Grafana dashboard (`docs/*.svg`, rendered by `tools/render-images.sh`). More visuals: a detailed architecture diagram, chat examples (a typical hour, `send-test`, an urgent Twitch alert), an animated terminal demo, container logs, a close-up of the "Sources" table and a row of badges (`docs/badges/`).
- README: the English and Russian parts now say the same, explanations moved out of the code blocks; documentation only.

## 0.2.4 — 2026-12-28

- Stopping the container now interrupts any poll (NEWS, PRICES, DLC, Twitch), not only steamcmd: waiting for a response and pauses end at once. In 0.2.3 such a poll ran to the end and the container could be SIGKILLed after the stop timeout. An interrupted poll is not a source error and is repeated after the next start.
- A new DLC is not lost if the stop arrives while its name is being requested.
- After a stop signal no new digest or further digest part is sent; they are sent after the next start.
- The start of every poll is logged.
- Image: `RES_OPTIONS="timeout:3 attempts:1"`, so waiting for DNS without a network does not delay the stop for 20 s.

## 0.2.3 — 2026-12-28

- steam: stopping the container no longer kills steamcmd with SIGKILL. steamcmd runs in its own process group; on SIGTERM/SIGINT the group gets SIGTERM, then SIGKILL after 5 s. An interrupted poll is not counted as a source error. Before, the container runtime waited for the stop timeout and killed the container in the middle of a steamcmd run.
- steam: an incomplete steamcmd install in `/data/steamcmd` (missing or empty `steamcmd.sh` / `linux32/steamcmd`) is copied again from the image.

## 0.2.2 — 2026-12-28

- New metrics for the Grafana dashboard: poll duration, events for 24 h and 7 days by kind and by game (computed from the database, so they survive restarts), time of the last and next digest, coverage (`games_notify_tracked`).
- Dashboard generator `deploy/games-dashboard.py`.
- `Metrics.clear()`: recomputed metrics no longer keep vanished labels.

## 0.2.1 — 2026-12-28

- `send-test` command: a test digest with every notification kind of the role, marked as a test.
- Tests close their SQLite databases (no `ResourceWarning`).

## 0.2.0 — 2026-12-28

- First release of `games-notify`: one image with two roles, `steam` and `twitch`, each running in its own container.
- Shared core:
  - SQLite state and event queue;
  - hourly digest, split into parts at game boundaries;
  - delivery through an HTTP alert gateway (`POST /v1/send`);
  - Prometheus metrics and `/healthz`;
  - configurable display time zone (`DISPLAY_UTC_OFFSET`).
- **steam role** (from the `steamdb-updates-notify` 0.1.1 prototype):
  - default store region `am` (CIS, prices in USD);
  - `news_seen` replaced by a shared `seen` table, cleaned up by the time the record was seen.
- **twitch role** (new):
  - Twitch Android app GQL client: `ViewerDropsDashboard` and `DropCampaignDetails`;
  - events "new campaign", "started", "ending soon";
  - filter by configured games;
  - urgent alerts: expired token, changed query hash, browser verification required.
- Unit tests without network access.

## steamdb-updates-notify 0.1.0–0.1.1 — 2026-12-28 (prototype)

- 0.1.0: initial steam role.
- 0.1.1:
  - fixed: news posts older than 30 days came back as "new" after cleanup;
  - HTML entities such as `&#x27;` are decoded in titles;
  - games not sold in the configured store region are logged.
