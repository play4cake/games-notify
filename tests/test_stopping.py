"""EN: The stop signal interrupts polls: on a request without a response, on a pause, on a pause before a retry.
RU: Сигнал остановки прерывает опросы: на запросе без ответа, на паузе, на паузе перед повтором.
"""

import os
import signal
import socket
import tempfile
import time
import types
import unittest
from unittest import mock

from games_notify.__main__ import poll
from games_notify.common import http, stopping, visord
from games_notify.common.base import Interrupted
from games_notify.common.metrics import Metrics
from games_notify.common.store import Store
from games_notify.steam import role, sources
from games_notify.twitch import gql


class StoppingTest(unittest.TestCase):
    def setUp(self):
        stopping.reset()
        self.tmp = tempfile.TemporaryDirectory()
        self.st = Store(os.path.join(self.tmp.name, "s.sqlite3"))
        # EN: accepts and never answers
        # RU: принимает соединение и не отвечает
        self.srv = socket.create_server(("127.0.0.1", 0))
        self.url = "http://127.0.0.1:%d/" % self.srv.getsockname()[1]
        self.cfg = types.SimpleNamespace(
            kind_apps={k: [1, 2, 3] for k in ("NEWS", "PRICES", "DLC")}, apps={}, steam_cc="us", steam_lang="english",
            request_pause=60, news_feeds=[], news_max_age=86400, name=str)
        self.old = signal.signal(signal.SIGALRM, lambda *_: stopping.request())

    def tearDown(self):
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, self.old)
        stopping.reset()
        self.srv.close()
        self.st.close()
        self.tmp.cleanup()

    def interrupted(self, fn):
        signal.setitimer(signal.ITIMER_REAL, 0.4)
        t0 = time.monotonic()
        with self.assertRaises(Interrupted):
            fn()
        took = time.monotonic() - t0
        self.assertGreaterEqual(took, 0.3)
        self.assertLess(took, 3)

    def test_each_poller_no_response(self):
        with mock.patch.object(sources, "NEWS_URL", self.url + "?a=%d"), \
                mock.patch.object(sources, "STORE_URL", self.url + "?"):
            for name in ("NEWS", "PRICES", "DLC"):
                with self.subTest(name):
                    stopping.reset()
                    self.interrupted(lambda: sources.POLLERS[name](self.cfg, self.st))

    def test_store_pause(self):
        with mock.patch.object(http, "get_json", return_value={}):
            for name in ("PRICES", "DLC"):
                with self.subTest(name):
                    stopping.reset()
                    self.interrupted(lambda: sources.POLLERS[name](self.cfg, self.st))

    def test_retry_pause(self):
        with mock.patch("urllib.request.urlopen", side_effect=ConnectionError("x")):
            self.interrupted(lambda: http.get_json(self.url))

    def test_twitch_request(self):
        client = gql.Client(types.SimpleNamespace(client_id="c", token="t", user_agent="u"), "d")
        self.interrupted(lambda: client._request(self.url))

    def test_poll_not_error_and_stops_before_next_request(self):
        stopping.request()  # does not raise outside interruptible() · вне interruptible() не бросает исключение
        metrics, log = Metrics(), mock.Mock()
        with mock.patch("urllib.request.urlopen") as u:
            poll(role, self.cfg, self.st, metrics, log, "NEWS", sources.poll_news)
        u.assert_not_called()
        self.assertNotIn("games_notify_poll_total{", metrics.render())

    def test_new_dlc_survives_stop(self):
        self.st.put("dlc:1", {"dlc": [10]})
        self.cfg.kind_apps["DLC"] = [1]
        game = {"1": {"success": True, "data": {"name": "G", "dlc": [10, 11]}}}
        with mock.patch.object(sources, "_store", side_effect=[game, Interrupted("x")]):
            with self.assertRaises(Interrupted):
                sources.poll_dlc(self.cfg, self.st)
        self.assertEqual(self.st.get("dlc:1"), {"dlc": [10]})
        dlc = {"11": {"success": True, "data": {"name": "New"}}}
        with mock.patch.object(sources, "_store", side_effect=[game, dlc]):
            self.assertEqual(sources.poll_dlc(self.cfg, self.st), 1)

    def test_digest_not_sent_after_stop(self):
        self.st.add_event(1, "news", "t", "u", "k")
        stopping.request()
        with mock.patch.object(visord, "post") as p:
            visord.send_digest(types.SimpleNamespace(dry_run=False, ROLE="steam"), self.st, Metrics(), mock.Mock(), "h",
                               lambda cfg, ev: [("b", [e["id"] if isinstance(e, dict) else e[0] for e in ev])])
        p.assert_not_called()
        self.assertEqual(self.st.pending_count(), 1)


if __name__ == "__main__":
    unittest.main()
