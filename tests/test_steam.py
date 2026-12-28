"""steam role, no network: VDF, settings and groups, price events, digest, cleanup regression."""

import os
import tempfile
import unittest

from games_notify.__main__ import next_digest_at
from games_notify.common import visord
from games_notify.common.base import ConfigError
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
        # currency change (region switched) - no event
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
        # regression: a half-year-old post must not become "new" after cleanup
        self.st.mark_seen("news:g1", 892970, 1.0)
        self.st.cleanup()
        self.assertTrue(self.st.was_seen("news:g1"))

    def test_dashboard_metrics(self):
        # events per window by kind and by game (name from the config); vanished labels do not keep stale values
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


if __name__ == "__main__":
    unittest.main()
