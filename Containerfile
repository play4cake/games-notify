# EN: games-notify: one image, two roles - steam (steamdb-updates-notify) and twitch (twitch-drops-notify);
#   notifications go to Telegram through an HTTP alert gateway (POST /v1/send).
#   Build:
#     podman build --format docker -t games-notify:0.2.4 .
#     docker build -t games-notify:0.2.4 .
#   With podman, --format docker is required: the OCI format drops HEALTHCHECK.
#   Unit tests run during the build: if they fail, the image is not built. No PyPI dependencies.
#
#   Debian rather than Alpine: steamcmd is Valve's 32-bit glibc binary and needs lib32gcc-s1.
# RU: games-notify: один образ, две роли - steam (steamdb-updates-notify) и twitch (twitch-drops-notify);
#   уведомления уходят в Telegram через HTTP-шлюз алертов (POST /v1/send).
#   Сборка:
#     podman build --format docker -t games-notify:0.2.4 .
#     docker build -t games-notify:0.2.4 .
#   Для podman нужен --format docker: формат OCI выбрасывает HEALTHCHECK.
#   Юнит-тесты идут во время сборки: упали - образ не собирается. Зависимостей из PyPI нет.
#
#   Debian, а не Alpine: steamcmd - 32-битный бинарник Valve под glibc, ему нужен lib32gcc-s1.
FROM docker.io/library/python:3.13-slim-trixie

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    TZ=UTC \
    HOME=/data/home

# EN: steamcmd from Valve's official CDN. The image only holds a "seed": on first run it is copied to /data/steamcmd,
#   because steamcmd updates itself next to its own script.
# RU: steamcmd с официального CDN Valve. В образе лежит только «семя»: при первом запуске оно копируется в /data/steamcmd,
#   потому что steamcmd обновляет себя рядом со своим скриптом.
RUN export DEBIAN_FRONTEND=noninteractive \
 && dpkg --add-architecture i386 \
 && apt-get update \
 && apt-get install -y --no-install-recommends ca-certificates curl lib32gcc-s1 \
 && mkdir -p /opt/steamcmd \
 && curl -fsSL https://steamcdn-a.akamaihd.net/client/installer/steamcmd_linux.tar.gz | tar -xz -C /opt/steamcmd \
 && apt-get purge -y curl && apt-get autoremove -y && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY games_notify ./games_notify
COPY tests ./tests
RUN python -m unittest -q && rm -rf tests

# EN: 65534 = nobody: writes only to /data (SQLite; for steam also steamcmd and its cache). The root fs can be read-only.
# RU: 65534 = nobody: пишет только в /data (SQLite; у steam ещё steamcmd и его кэш). Корневая ФС может быть только для чтения.
RUN mkdir -p /data/home && chown -R 65534:65534 /data
USER 65534:65534
VOLUME /data
# EN: steam - 9893, twitch - 9894 (METRICS_PORT; set METRICS_PORT=9894 for the twitch container)
# RU: steam - 9893, twitch - 9894 (METRICS_PORT; для контейнера twitch задайте METRICS_PORT=9894)
ENV METRICS_PORT=9893
# EN: While glibc waits for a DNS answer, Python cannot run the SIGTERM handler. The default is up to 2 servers x 2 attempts
#   x 5 s = 20 s, longer than the usual stop timeout; with this it is up to 6 s.
# RU: Пока glibc ждёт ответа DNS, Python не может выполнить обработчик SIGTERM. По умолчанию это до 2 серверов x 2 попытки
#   x 5 с = 20 с, дольше обычного времени на остановку; с этой настройкой - до 6 с.
ENV RES_OPTIONS="timeout:3 attempts:1"
EXPOSE 9893/tcp 9894/tcp
HEALTHCHECK --interval=60s --timeout=10s --start-period=60s --retries=3 \
    CMD ["python", "-m", "games_notify", "healthcheck"]
ENTRYPOINT ["python", "-m", "games_notify"]
CMD ["steam", "run"]
