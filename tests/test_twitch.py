"""EN: twitch role, no network: game filter, campaign events (new/start/ending), baseline, urgent alerts.
RU: Роль twitch, без сети: фильтр игр, события кампаний (new/start/ending), базовая линия, срочные алерты.
"""

import os
import tempfile
import time
import unittest
from datetime import datetime, timezone
from unittest import mock

from games_notify.common import visord
from games_notify.common.base import ConfigError
from games_notify.common.metrics import Metrics
from games_notify.common.store import Store
from games_notify.twitch import config, role, sources
from games_notify.twitch.gql import TwitchError

ENV = {"TWITCH_TOKEN": "x" * 30, "TWITCH_GAMES": "Rust, ARC Raiders, Hunt: Showdown 1896", "DRY_RUN": "1", "TV_TOKEN": ""}


def iso(ts):
    return datetime.fromtimestamp(ts, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def camp(cid, game, status, start, end, name=None):
    return {"id": cid, "name": name or "Camp " + cid, "status": status, "startAt": iso(start), "endAt": iso(end),
            "game": {"displayName": game, "slug": game.lower().replace(" ", "-")}, "self": {"isAccountConnected": False}}


DETAIL = {"accountLinkURL": "https://example.com/link", "timeBasedDrops": [
    {"name": "Drop1", "requiredMinutesWatched": 120, "benefitEdges": [{"benefit": {"name": "Hoodie"}}]},
    {"name": "Drop2", "requiredMinutesWatched": 45, "benefitEdges": [{"benefit": {"name": "Gun <skin>"}}]},
]}


class FakeClient:
    camps = []
    fail = None

    def __init__(self, cfg, device_id):
        pass

    def validate(self):
        if FakeClient.fail:
            raise FakeClient.fail
        return {"user_id": "42", "login": "x", "client_id": config.ANDROID_CLIENT}

    def campaigns(self):
        if FakeClient.fail:
            raise FakeClient.fail
        return FakeClient.camps

    def details(self, cid, uid):
        return DETAIL


class TwitchTest(unittest.TestCase):
    def setUp(self):
        self._saved = dict(os.environ)
        self.cfg = config.TwitchConfig(ENV)
        self.tmp = tempfile.TemporaryDirectory()
        self.st = Store(os.path.join(self.tmp.name, "t.db"))
        self.patch = mock.patch.object(sources, "Client", FakeClient)
        self.patch.start()
        FakeClient.fail = None
        self.now = time.time()

    def tearDown(self):
        self.patch.stop()
        self.st.close()
        self.tmp.cleanup()
        os.environ.clear()
        os.environ.update(self._saved)

    def test_config(self):
        self.assertTrue(self.cfg.wanted({"displayName": "RUST"}))
        self.assertTrue(self.cfg.wanted({"displayName": "Hunt: Showdown 1896"}))
        self.assertFalse(self.cfg.wanted({"displayName": "World of Tanks"}))
        with self.assertRaises(ConfigError):
            config.TwitchConfig(dict(ENV, TWITCH_TOKEN=""))
        # EN: empty -> 5 DEFAULT_GAMES
        # RU: пусто -> 5 игр из DEFAULT_GAMES
        self.assertEqual(len(config.TwitchConfig(dict(ENV, TWITCH_GAMES="")).games), 5)
        self.assertEqual(config.TwitchConfig(dict(ENV, TWITCH_GAMES="all")).games, {})

    def test_lifecycle(self):
        n = self.now
        FakeClient.camps = [camp("a", "Rust", "ACTIVE", n - 3600, n + 7 * 86400),
                            camp("b", "ARC Raiders", "UPCOMING", n + 3600, n + 5 * 86400),
                            camp("c", "World of Tanks", "ACTIVE", n - 3600, n + 86400 * 3),
                            camp("d", "Rust", "EXPIRED", n - 9 * 86400, n - 86400)]
        # EN: first run, announce_existing=1: two "new" for configured games; other games and expired ones are skipped
        # RU: первый запуск, announce_existing=1: две «new» по заданным играм; другие игры и завершённые кампании пропускаются
        self.assertEqual(sources.poll_campaigns(self.cfg, self.st), 2)
        ev = self.st.pending()
        self.assertEqual(sorted(e["grp"] for e in ev), ["ARC Raiders", "Rust"])
        rust = [e for e in ev if e["grp"] == "Rust"][0]
        self.assertIn("Hoodie (2 ч)", rust["title"])
        self.assertIn("Gun &lt;skin&gt; (45 мин)", rust["title"])
        self.assertIn("привязать", rust["title"])
        self.assertIn("dropID=a", rust["url"])
        # EN: repeat - no events
        # RU: повтор - событий нет
        self.assertEqual(sources.poll_campaigns(self.cfg, self.st), 0)
        # EN: b has started, a is ending soon
        # RU: b началась, a скоро закончится
        FakeClient.camps[0] = camp("a", "Rust", "ACTIVE", n - 3600, n + 3600 * 5)
        FakeClient.camps[1] = camp("b", "ARC Raiders", "ACTIVE", n - 60, n + 5 * 86400)
        self.assertEqual(sources.poll_campaigns(self.cfg, self.st), 2)
        kinds = sorted(e["kind"] for e in self.st.pending())
        self.assertEqual(kinds, ["ending", "new", "new", "start"])
        # EN: "ending soon" - only once
        # RU: «скоро закончится» - только один раз
        self.assertEqual(sources.poll_campaigns(self.cfg, self.st), 0)
        parts = visord.split(role.header(self.cfg, n), role.build_blocks(self.cfg, self.st.pending()))
        self.assertEqual(len(parts), 1)
        self.assertLess(parts[0][0].index("ARC Raiders"), parts[0][0].index("Rust"))

    def test_baseline_silent(self):
        cfg = config.TwitchConfig(dict(ENV, TWITCH_ANNOUNCE_EXISTING="0"))
        FakeClient.camps = [camp("a", "Rust", "ACTIVE", self.now - 60, self.now + 86400 * 7)]
        self.assertEqual(sources.poll_campaigns(cfg, self.st), 0)
        FakeClient.camps.append(camp("e", "Rust", "UPCOMING", self.now + 600, self.now + 86400 * 7))
        self.assertEqual(sources.poll_campaigns(cfg, self.st), 1)

    def test_alert_rate_limited(self):
        metrics = Metrics()
        log = mock.Mock()
        exc = TwitchError("auth", "HTTP 401")
        with mock.patch.object(visord, "post", return_value=202) as post:
            self.assertTrue(role.handle_error(self.cfg, self.st, "CAMPAIGNS", exc, metrics, log))
            self.assertTrue(role.handle_error(self.cfg, self.st, "CAMPAIGNS", exc, metrics, log))
            # EN: second time - within TWITCH_ALERT_REPEAT
            # RU: второй раз - в пределах TWITCH_ALERT_REPEAT
            self.assertEqual(post.call_count, 1)
            self.assertEqual(post.call_args.kwargs["level"], "warn")
        self.assertFalse(role.handle_error(self.cfg, self.st, "CAMPAIGNS", TwitchError("http", "x"), metrics, log))


class SendTestTest(unittest.TestCase):
    def test_send_test_dry_run(self):
        import importlib
        from games_notify.__main__ import send_test
        saved = dict(os.environ)
        try:
            for r, env in (("steam", {"STEAM_APPS": "892970=Valheim"}), ("twitch", {"TWITCH_TOKEN": "x"})):
                role_mod = importlib.import_module("games_notify.%s.role" % r)
                cfg = role_mod.Config(dict(env, DRY_RUN="1", TV_TOKEN=""))
                self.assertEqual(send_test(role_mod, cfg), 0)
                self.assertGreaterEqual(len(role_mod.sample_events(cfg)), 3)
        finally:
            os.environ.clear()
            os.environ.update(saved)


if __name__ == "__main__":
    unittest.main()
