"""EN: steam role, no network: VDF, settings and groups, price events, digest, cleanup regression.
RU: Роль steam, без сети: VDF, настройки и группы, события цен, сводка, проверка старой ошибки cleanup.
"""

import os
import tempfile
import threading
import time
import types
import unittest
from unittest import mock

from games_notify.__main__ import next_digest_at
from games_notify.common import visord
from games_notify.common.base import ConfigError, Interrupted
from games_notify.common.store import Store
from games_notify.steam import config, render, sources, vdf

STEAMCMD_OUT = '''Redirecting stderr to '/data/Steam/logs/stderr.txt'
AppID : 892970, change number : 31000000/0, last change : Sun Dec 27 10:00:00 2026
"892970"
{
\t"common"
\t{
\t\t"name"\t\t"Valheim"
\t}
\t"depots"
\t{
\t\t"branches"
\t\t{
\t\t\t"public"
\t\t\t{
\t\t\t\t"buildid"\t\t"20871234"
\t\t\t\t"timeupdated"\t\t"1766800000"
\t\t\t}
\t\t\t"secret"
\t\t\t{
\t\t\t\t"buildid"\t\t"1"
\t\t\t\t"pwdrequired"\t\t"1"
\t\t\t}
\t\t}
\t}
}
"730"
{
\t"common"
\t{
\t\t"name"\t\t"Counter-Strike \\"2\\""
\t}
}
'''

BASE_ENV = {
    "STEAM_APPS": "892970=Valheim, 730=Counter-Strike 2, 252490",
    "BUILDS_APPS": "all", "NEWS_APPS": "all", "PRICES_APPS": "252490", "DLC_APPS": "none",
    "DRY_RUN": "1", "TV_TOKEN": "", "DISPLAY_UTC_OFFSET": "4",
}


class EnvCase(unittest.TestCase):
    def setUp(self):
        self._saved = dict(os.environ)

    def tearDown(self):
        os.environ.clear()
        os.environ.update(self._saved)


class VdfTest(unittest.TestCase):
    def test_blocks_and_branches(self):
        blocks = vdf.app_blocks(STEAMCMD_OUT, [892970, 730, 570])
        self.assertEqual(set(blocks), {892970, 730})
        self.assertEqual(blocks[730]["common"]["name"], 'Counter-Strike "2"')
        br = vdf.branches(blocks[892970], ["public", "secret"])
        self.assertEqual(br, {"public": {"buildid": "20871234", "timeupdated": 1766800000}})


class ConfigTest(EnvCase):
    def test_kinds(self):
        cfg = config.SteamConfig(BASE_ENV)
        self.assertEqual(cfg.kind_apps["BUILDS"], [892970, 730, 252490])
        self.assertEqual(cfg.enabled(), ["BUILDS", "NEWS", "PRICES"])
        self.assertEqual(cfg.steam_cc, "am")

    def test_groups(self):
        env = dict(BASE_ENV, STEAM_APPS="", STEAM_APPS_VALVE="730=CS2,570=Dota 2", STEAM_APPS_SERVERS="892970=Valheim",
                   PRICES_APPS="@servers,240", NEWS_APPS="@VALVE")
        cfg = config.SteamConfig(env)
        self.assertEqual(cfg.kind_apps["PRICES"], [892970, 240])
        self.assertEqual(cfg.kind_apps["NEWS"], [730, 570])
        with self.assertRaises(ConfigError):
            config.SteamConfig(dict(env, DLC_APPS="@nope"))

    def test_bad(self):
        with self.assertRaises(ConfigError):
            config.parse_apps("valheim")
        with self.assertRaises(ConfigError):
            config.SteamConfig(dict(BASE_ENV, DRY_RUN="0", TV_TOKEN=""))


class EventsTest(EnvCase):
    def setUp(self):
        super().setUp()
        self.cfg = config.SteamConfig(BASE_ENV)
        self.tmp = tempfile.TemporaryDirectory()
        self.st = Store(os.path.join(self.tmp.name, "s.db"))

    def tearDown(self):
        self.st.close()
        self.tmp.cleanup()
        super().tearDown()

    def p(self, initial, final, disc, cur="USD"):
        return {"currency": cur, "initial": initial, "final": final, "discount_percent": disc,
                "initial_formatted": "$%.2f" % (initial / 100), "final_formatted": "$%.2f" % (final / 100)}

    def test_discount_lifecycle(self):
        self.assertEqual(sources._price_events(self.cfg, self.st, 252490, self.p(1000, 1000, 0), self.p(1000, 500, 50)), 1)
        self.assertEqual(sources._price_events(self.cfg, self.st, 252490, self.p(1000, 1000, 0), self.p(1000, 500, 50)), 0)
        self.assertEqual(sources._price_events(self.cfg, self.st, 252490, self.p(1000, 500, 50), self.p(1000, 1000, 0)), 1)
        self.assertEqual([e["kind"] for e in self.st.pending()], ["discount", "discount_end"])
        # EN: currency change (region switched) - no event
        # RU: смена валюты (сменили регион) - события нет
        self.assertEqual(sources._price_events(self.cfg, self.st, 252490, self.p(1000, 1000, 0, "RUB"),
                                               self.p(900, 450, 50)), 0)

    def test_digest(self):
        self.st.add_event(892970, "build", "ветка public: билд 1 → 2", "u", "a")
        self.st.add_event(892970, "patch", "Patch &lt;0.220&gt;", "https://x/?a=1&b=2", "b")
        self.st.add_event(730, "news", "Новость", "https://y", "c")
        parts = visord.split(render.header(self.cfg, 0), render.build_blocks(self.cfg, self.st.pending()))
        text, ids = parts[0]
        self.assertEqual(len(parts), 1)
        self.assertEqual(sorted(ids), [1, 2, 3])
        self.assertIn("04:00 GMT+4", text)
        self.assertLess(text.index("Counter-Strike 2"), text.index("Valheim"))
        self.assertIn('href="https://x/?a=1&amp;b=2"', text)
        for i in range(200):
            self.st.add_event(252490, "news", "Очень длинная новость %d " % i + "x" * 60, "https://z", "n%d" % i)
        parts = visord.split(render.header(self.cfg, 0), render.build_blocks(self.cfg, self.st.pending()))
        self.assertGreater(len(parts), 1)
        for text, _ in parts:
            self.assertLessEqual(len(text), visord.PART_LIMIT)

    def test_cleanup_keeps_old_seen(self):
        # EN: regression: a half-year-old post must not become "new" after cleanup
        # RU: проверка старой ошибки: пост полугодовой давности не должен стать «новым» после cleanup
        self.st.mark_seen("news:g1", 892970, 1.0)
        self.st.cleanup()
        self.assertTrue(self.st.was_seen("news:g1"))

    def test_dashboard_metrics(self):
        # EN: events per window by kind and by game (name from the config); vanished labels do not keep stale values
        # RU: события за период по видам и по играм (название из настроек); исчезнувшие метки не держат старые значения
        from games_notify.__main__ import refresh_stats
        from games_notify.common.metrics import Metrics
        from games_notify.steam import role
        m = Metrics()
        self.st.add_event(892970, "build", "b", "", "a")
        self.st.add_event(892970, "patch", "p", "", "b")
        self.st.add_event(730, "patch", "p", "", "c")
        refresh_stats(self.st, m, namer=self.cfg.name)
        out = m.render()
        self.assertIn('games_notify_recent_events{kind="patch",period="24h"} 2', out)
        self.assertIn('games_notify_recent_events_by_game{game="Valheim"} 2', out)
        refresh_stats(self.st, m, now=10 ** 10, namer=self.cfg.name)
        self.assertNotIn("games_notify_recent_events{", m.render())
        self.assertEqual(role.tracked(self.cfg)["apps"], len(self.cfg.apps))

    def test_next_digest_aligned(self):
        self.assertEqual(next_digest_at(7200 + 5, 3600), 10800)


class SteamcmdStopTest(unittest.TestCase):
    """EN: Stopping reaches steamcmd (sh wrapper + child, like steamcmd.sh); a broken install is repaired.
    RU: Остановка доходит до steamcmd (обёртка sh + потомок, как steamcmd.sh); сломанная установка чинится.
    """

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = os.path.join(self.tmp.name, "steamcmd")
        os.makedirs(os.path.join(self.dir, "linux32"))
        self.pidfile = os.path.join(self.tmp.name, "child.pid")
        sources._proc.update(p=None, stopping=False)
        # EN: HOME is replaced: _run_steamcmd removes $HOME/Steam/appcache/appinfo.vdf - keep the real one intact
        # RU: HOME подменён: _run_steamcmd удаляет $HOME/Steam/appcache/appinfo.vdf - настоящий остаётся цел
        self.env = mock.patch.dict(os.environ, {"HOME": self.tmp.name, "PIDFILE": self.pidfile})
        self.env.start()

    def tearDown(self):
        self.env.stop()
        sources._proc.update(p=None, stopping=False)
        self.tmp.cleanup()

    def fake(self, ignore_term=False):
        script = os.path.join(self.dir, "steamcmd.sh")
        with open(script, "w") as f:
            f.write("#!/bin/sh\n%ssleep 60 &\necho $! > \"$PIDFILE\"\nwait\n" % ("trap '' TERM\n" if ignore_term else ""))
        os.chmod(script, 0o755)
        with open(os.path.join(self.dir, "linux32", "steamcmd"), "w") as f:
            f.write("bin")
        return types.SimpleNamespace(steamcmd=script, steamcmd_timeout=120, data_dir=self.tmp.name)

    def child_alive(self):
        with open(self.pidfile) as f:
            pid = int(f.read())
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return False
        # EN: a zombie that has not been reaped yet counts as dead
        # RU: зомби, которого ещё не подобрали, считается мёртвым
        try:
            with open("/proc/%d/stat" % pid) as f:
                return f.read().split()[2] != "Z"
        except OSError:
            return False

    def stop_later(self, delay=0.7, grace=1):
        threading.Timer(delay, sources.stop_steamcmd, kwargs={"grace": grace}).start()

    def wait_dead(self):
        for _ in range(40):
            if not self.child_alive():
                return True
            time.sleep(0.1)
        return False

    def test_sigterm_reaches_child(self):
        cfg = self.fake()
        self.stop_later()
        t0 = time.monotonic()
        with self.assertRaises(Interrupted):
            sources._run_steamcmd(cfg, [730])
        self.assertLess(time.monotonic() - t0, 5)
        self.assertTrue(self.wait_dead(), "the steamcmd.sh child survived SIGTERM to the group")

    def test_sigkill_after_grace(self):
        cfg = self.fake(ignore_term=True)
        self.stop_later(grace=1)
        t0 = time.monotonic()
        with self.assertRaises(Interrupted):
            sources._run_steamcmd(cfg, [730])
        # EN: 0.7 s before the signal + 1 s grace
        # RU: 0.7 с до сигнала + 1 с ожидания
        self.assertGreaterEqual(time.monotonic() - t0, 1.5)
        self.assertLess(time.monotonic() - t0, 6)
        self.assertTrue(self.wait_dead(), "a child ignoring SIGTERM was not SIGKILLed")

    def test_stop_before_start(self):
        cfg = self.fake()
        sources.stop_steamcmd()
        with self.assertRaises(Interrupted):
            sources._run_steamcmd(cfg, [730])
        self.assertFalse(os.path.exists(self.pidfile))

    def test_poll_interrupted_is_not_error(self):
        from games_notify.__main__ import poll
        from games_notify.common.metrics import Metrics
        from games_notify.steam import role

        def boom(cfg, st):
            raise Interrupted("stop")
        m = Metrics()
        poll(role, None, None, m, mock.Mock(), "BUILDS", boom)
        self.assertNotIn('result="error"', m.render())

    def test_broken_install_reseeded(self):
        seed = os.path.join(self.tmp.name, "seed")
        os.makedirs(os.path.join(seed, "linux32"))
        for rel, body in (("steamcmd.sh", "#!/bin/sh\n"), ("linux32/steamcmd", "bin")):
            with open(os.path.join(seed, rel), "w") as f:
                f.write(body)
        cfg = self.fake()
        # EN: empty binary, as after a SIGKILL
        # RU: пустой бинарник, как после SIGKILL
        open(os.path.join(self.dir, "linux32", "steamcmd"), "w").close()
        with mock.patch.object(sources, "SEED_DIR", seed):
            sources._ensure_steamcmd(cfg)
        self.assertGreater(os.path.getsize(os.path.join(self.dir, "linux32", "steamcmd")), 0)
        self.assertTrue(sources._steamcmd_ok(cfg.steamcmd))


if __name__ == "__main__":
    unittest.main()
