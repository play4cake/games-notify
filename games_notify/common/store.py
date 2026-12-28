"""SQLite in /data: the last known state and the event queue until the hourly digest.

The first time an object shows up in a source it becomes the "baseline": the state is stored, no events are created
(otherwise the first run would flood the chat with old news for every tracked game).
"""

import json
import sqlite3
import time

SCHEMA = """
CREATE TABLE IF NOT EXISTS state (key TEXT PRIMARY KEY, value TEXT NOT NULL, updated REAL NOT NULL);
CREATE TABLE IF NOT EXISTS seen (key TEXT PRIMARY KEY, grp TEXT NOT NULL, date REAL NOT NULL, seen REAL NOT NULL);
CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts REAL NOT NULL,
    grp TEXT NOT NULL,
    kind TEXT NOT NULL,
    title TEXT NOT NULL,
    url TEXT NOT NULL DEFAULT '',
    dedup TEXT NOT NULL UNIQUE,
    sent REAL
);
CREATE INDEX IF NOT EXISTS events_pending ON events(sent) WHERE sent IS NULL;
"""

KEEP = 30 * 86400  # sent events and "already seen" records are kept for 30 days


class Store:
    def __init__(self, path):
        self.db = sqlite3.connect(path, timeout=30)
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.executescript(SCHEMA)
        self.db.commit()

    # --- state ---
    def get(self, key):
        row = self.db.execute("SELECT value FROM state WHERE key=?", (key,)).fetchone()
        return json.loads(row[0]) if row else None

    def put(self, key, value):
        self.db.execute(
            "INSERT INTO state(key, value, updated) VALUES(?,?,?) "
            "ON CONFLICT(key) DO UPDATE SET value=excluded.value, updated=excluded.updated",
            (key, json.dumps(value, ensure_ascii=False, sort_keys=True), time.time()),
        )
        self.db.commit()

    # --- "already seen" (news posts etc.) ---
    def was_seen(self, key):
        return self.db.execute("SELECT 1 FROM seen WHERE key=?", (key,)).fetchone() is not None

    def mark_seen(self, key, grp, date):
        self.db.execute("INSERT OR IGNORE INTO seen(key, grp, date, seen) VALUES(?,?,?,?)",
                        (key, str(grp), date, time.time()))
        self.db.commit()

    # --- events ---
    def add_event(self, grp, kind, title, url, dedup):
        """-> True if the event is new (a repeat with the same dedup key is silently skipped)."""
        cur = self.db.execute(
            "INSERT OR IGNORE INTO events(ts, grp, kind, title, url, dedup) VALUES(?,?,?,?,?,?)",
            (time.time(), str(grp), kind, title, url, dedup),
        )
        self.db.commit()
        return cur.rowcount == 1

    def pending(self):
        rows = self.db.execute(
            "SELECT id, ts, grp, kind, title, url FROM events WHERE sent IS NULL ORDER BY id"
        ).fetchall()
        return [dict(zip(("id", "ts", "grp", "kind", "title", "url"), r)) for r in rows]

    def pending_count(self):
        return self.db.execute("SELECT count(*) FROM events WHERE sent IS NULL").fetchone()[0]

    def mark_sent(self, ids):
        now = time.time()
        self.db.executemany("UPDATE events SET sent=? WHERE id=?", [(now, i) for i in ids])
        self.db.commit()

    def stats(self, since):
        """-> [(game, kind, count)] of events created after since (for the dashboard metrics)."""
        return self.db.execute(
            "SELECT grp, kind, count(*) FROM events WHERE ts >= ? GROUP BY grp, kind", (since,)
        ).fetchall()

    def close(self):
        self.db.close()

    def cleanup(self):
        old = time.time() - KEEP
        self.db.execute("DELETE FROM events WHERE sent IS NOT NULL AND sent < ?", (old,))
        # Clean up by the time WE saw the record, not by its own date - otherwise posts older than 30 days
        # would be deleted and come back as "new" on the next poll.
        self.db.execute("DELETE FROM seen WHERE seen < ?", (old,))
        self.db.commit()
