"""TekCast's library: one SQLite file (library.db) in the data folder.

Shows, episodes, where you stopped in each episode, the play queue, downloads, and a cache of chapters and
transcripts for your own episodes. Nothing in it ever leaves this computer. Safe to use from worker threads."""
from __future__ import annotations

import json
import sqlite3
import threading
import time
from dataclasses import dataclass
from pathlib import Path

from .feeds import Episode, Feed, Funding, Person, TranscriptLink

SCHEMA_VERSION = 1
SCHEMA = """
CREATE TABLE IF NOT EXISTS feeds (
    id INTEGER PRIMARY KEY,
    url TEXT NOT NULL UNIQUE,
    title TEXT NOT NULL DEFAULT '',
    author TEXT NOT NULL DEFAULT '',
    description TEXT NOT NULL DEFAULT '',
    link TEXT NOT NULL DEFAULT '',
    image TEXT NOT NULL DEFAULT '',
    podcast_guid TEXT NOT NULL DEFAULT '',
    medium TEXT NOT NULL DEFAULT 'podcast',
    persons TEXT NOT NULL DEFAULT '[]',
    funding TEXT NOT NULL DEFAULT '[]',
    etag TEXT NOT NULL DEFAULT '',
    last_modified TEXT NOT NULL DEFAULT '',
    last_checked REAL NOT NULL DEFAULT 0,
    last_error TEXT NOT NULL DEFAULT '',
    added REAL NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS episodes (
    id INTEGER PRIMARY KEY,
    feed_id INTEGER NOT NULL REFERENCES feeds(id) ON DELETE CASCADE,
    guid TEXT NOT NULL,
    title TEXT NOT NULL DEFAULT '',
    published REAL NOT NULL DEFAULT 0,
    duration REAL NOT NULL DEFAULT 0,
    enclosure_url TEXT NOT NULL DEFAULT '',
    enclosure_type TEXT NOT NULL DEFAULT '',
    enclosure_length INTEGER NOT NULL DEFAULT 0,
    description TEXT NOT NULL DEFAULT '',
    link TEXT NOT NULL DEFAULT '',
    image TEXT NOT NULL DEFAULT '',
    chapters_url TEXT NOT NULL DEFAULT '',
    chapters_type TEXT NOT NULL DEFAULT '',
    transcripts TEXT NOT NULL DEFAULT '[]',
    persons TEXT NOT NULL DEFAULT '[]',
    funding TEXT NOT NULL DEFAULT '[]',
    season INTEGER NOT NULL DEFAULT 0,
    number INTEGER NOT NULL DEFAULT 0,
    position REAL NOT NULL DEFAULT 0,
    played INTEGER NOT NULL DEFAULT 0,
    local_path TEXT NOT NULL DEFAULT '',
    first_seen REAL NOT NULL DEFAULT 0,
    UNIQUE(feed_id, guid)
);
CREATE INDEX IF NOT EXISTS episodes_feed ON episodes(feed_id, published DESC);
CREATE TABLE IF NOT EXISTS queue (
    episode_id INTEGER PRIMARY KEY REFERENCES episodes(id) ON DELETE CASCADE,
    sort REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS cache (
    url TEXT PRIMARY KEY,
    kind TEXT NOT NULL,
    body BLOB NOT NULL,
    fetched REAL NOT NULL
);
"""


@dataclass
class FeedRow:
    id: int
    url: str
    title: str
    author: str
    description: str
    link: str
    image: str
    podcast_guid: str
    medium: str
    persons: list
    funding: list
    etag: str
    last_modified: str
    last_checked: float
    last_error: str
    unplayed: int = 0


@dataclass
class EpisodeRow:
    id: int
    feed_id: int
    guid: str
    title: str
    published: float
    duration: float
    enclosure_url: str
    enclosure_type: str
    enclosure_length: int
    description: str
    link: str
    image: str
    chapters_url: str
    chapters_type: str
    transcripts: list
    persons: list
    funding: list
    season: int
    number: int
    position: float
    played: bool
    local_path: str
    feed_title: str = ""
    feed_image: str = ""

    @property
    def downloaded(self) -> bool:
        return bool(self.local_path) and Path(self.local_path).is_file()

    def source(self) -> str:
        """What the player opens: the downloaded file when there is one, else the web address (streaming)."""
        return self.local_path if self.downloaded else self.enclosure_url

    def transcript_links(self) -> list[TranscriptLink]:
        return [TranscriptLink(t.get("url", ""), t.get("type", ""), t.get("language", ""), t.get("rel", ""))
                for t in self.transcripts if isinstance(t, dict)]

    def person_list(self) -> list[Person]:
        return [Person(p.get("name", ""), p.get("role", "host"), p.get("group", "cast"), p.get("href", ""),
                       p.get("img", "")) for p in self.persons if isinstance(p, dict) and p.get("name")]

    def funding_list(self) -> list[Funding]:
        return [Funding(f.get("url", ""), f.get("label", "")) for f in self.funding if isinstance(f, dict)]


def _j(v) -> str:
    return json.dumps([x.to_dict() for x in v], ensure_ascii=False)


def _load(s: str) -> list:
    try:
        v = json.loads(s or "[]")
        return v if isinstance(v, list) else []
    except ValueError:
        return []


class Store:
    def __init__(self, path: str | Path):
        self.path = str(path)
        Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        self.lock = threading.RLock()
        self.db = sqlite3.connect(self.path, check_same_thread=False, isolation_level=None)
        self.db.row_factory = sqlite3.Row
        with self.lock:
            self.db.execute("PRAGMA foreign_keys = ON")
            self.db.execute("PRAGMA journal_mode = WAL")
            self.db.executescript(SCHEMA)
            self.db.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")

    def close(self) -> None:
        with self.lock:
            self.db.close()

    def _x(self, sql: str, args=()):
        with self.lock:
            return self.db.execute(sql, args)

    # ---- feeds ----------------------------------------------------------------------------------------------
    def add_feed(self, url: str, title: str = "") -> int:
        with self.lock:
            row = self.db.execute("SELECT id FROM feeds WHERE url = ?", (url,)).fetchone()
            if row:
                return row["id"]
            cur = self.db.execute("INSERT INTO feeds(url, title, added) VALUES (?, ?, ?)", (url, title, time.time()))
            return int(cur.lastrowid)

    def has_feed(self, url: str) -> bool:
        return self._x("SELECT 1 FROM feeds WHERE url = ?", (url,)).fetchone() is not None

    def remove_feed(self, feed_id: int) -> None:
        self._x("DELETE FROM feeds WHERE id = ?", (feed_id,))

    def _feed_row(self, r) -> FeedRow:
        return FeedRow(r["id"], r["url"], r["title"], r["author"], r["description"], r["link"], r["image"],
                       r["podcast_guid"], r["medium"], _load(r["persons"]), _load(r["funding"]), r["etag"],
                       r["last_modified"], r["last_checked"], r["last_error"],
                       r["unplayed"] if "unplayed" in r.keys() else 0)

    def feeds(self) -> list[FeedRow]:
        rows = self._x("SELECT f.*, (SELECT COUNT(*) FROM episodes e WHERE e.feed_id = f.id AND e.played = 0) "
                       "AS unplayed FROM feeds f ORDER BY lower(f.title), f.id").fetchall()
        return [self._feed_row(r) for r in rows]

    def feed(self, feed_id: int) -> FeedRow | None:
        r = self._x("SELECT * FROM feeds WHERE id = ?", (feed_id,)).fetchone()
        return self._feed_row(r) if r else None

    def set_feed_error(self, feed_id: int, message: str) -> None:
        self._x("UPDATE feeds SET last_error = ?, last_checked = ? WHERE id = ?", (message, time.time(), feed_id))

    def mark_not_modified(self, feed_id: int) -> None:
        self._x("UPDATE feeds SET last_error = '', last_checked = ? WHERE id = ?", (time.time(), feed_id))

    def apply_feed(self, feed_id: int, feed: Feed, etag: str = "", last_modified: str = "") -> list[int]:
        """Store a freshly parsed feed. Returns the ids of episodes seen for the first time.
        Your listening state (position, played, downloads) is never touched by a refresh."""
        now = time.time()
        new_ids: list[int] = []
        with self.lock:
            self.db.execute("BEGIN")
            try:
                self.db.execute(
                    "UPDATE feeds SET title=?, author=?, description=?, link=?, image=?, podcast_guid=?, medium=?, "
                    "persons=?, funding=?, etag=?, last_modified=?, last_checked=?, last_error='' WHERE id=?",
                    (feed.title, feed.author, feed.description, feed.link, feed.image, feed.podcast_guid, feed.medium,
                     _j(feed.persons), _j(feed.funding), etag, last_modified, now, feed_id))
                for e in feed.episodes:
                    cur = self.db.execute(
                        "INSERT INTO episodes(feed_id, guid, title, published, duration, enclosure_url, enclosure_type,"
                        " enclosure_length, description, link, image, chapters_url, chapters_type, transcripts, persons,"
                        " funding, season, number, first_seen) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?) "
                        "ON CONFLICT(feed_id, guid) DO UPDATE SET title=excluded.title, published=excluded.published,"
                        " duration=CASE WHEN excluded.duration > 0 THEN excluded.duration ELSE episodes.duration END,"
                        " enclosure_url=excluded.enclosure_url, enclosure_type=excluded.enclosure_type,"
                        " enclosure_length=excluded.enclosure_length, description=excluded.description,"
                        " link=excluded.link, image=excluded.image, chapters_url=excluded.chapters_url,"
                        " chapters_type=excluded.chapters_type, transcripts=excluded.transcripts,"
                        " persons=excluded.persons, funding=excluded.funding, season=excluded.season,"
                        " number=excluded.number RETURNING id, first_seen",
                        (feed_id, e.guid, e.title, e.published, e.duration, e.enclosure_url, e.enclosure_type,
                         e.enclosure_length, e.description, e.link, e.image, e.chapters_url, e.chapters_type,
                         _j(e.transcripts), _j(e.persons), _j(e.funding), e.season, e.number, now))
                    row = cur.fetchone()
                    if row and row["first_seen"] == now:
                        new_ids.append(int(row["id"]))
                self.db.execute("COMMIT")
            except Exception:
                self.db.execute("ROLLBACK")
                raise
        return new_ids

    # ---- episodes ------------------------------------------------------------------------------------------
    def _ep(self, r) -> EpisodeRow:
        keys = r.keys()
        return EpisodeRow(r["id"], r["feed_id"], r["guid"], r["title"], r["published"], r["duration"],
                          r["enclosure_url"], r["enclosure_type"], r["enclosure_length"], r["description"], r["link"],
                          r["image"], r["chapters_url"], r["chapters_type"], _load(r["transcripts"]),
                          _load(r["persons"]), _load(r["funding"]), r["season"], r["number"], r["position"],
                          bool(r["played"]), r["local_path"],
                          r["feed_title"] if "feed_title" in keys else "", r["feed_image"] if "feed_image" in keys else "")

    _EP_SELECT = ("SELECT e.*, f.title AS feed_title, f.image AS feed_image FROM episodes e "
                  "JOIN feeds f ON f.id = e.feed_id ")

    def episodes(self, feed_id: int | None = None, limit: int = 500) -> list[EpisodeRow]:
        if feed_id is None:
            rows = self._x(self._EP_SELECT + "ORDER BY e.published DESC LIMIT ?", (limit,)).fetchall()
        else:
            rows = self._x(self._EP_SELECT + "WHERE e.feed_id = ? ORDER BY e.published DESC LIMIT ?",
                           (feed_id, limit)).fetchall()
        return [self._ep(r) for r in rows]

    def episode(self, episode_id: int) -> EpisodeRow | None:
        r = self._x(self._EP_SELECT + "WHERE e.id = ?", (episode_id,)).fetchone()
        return self._ep(r) if r else None

    def downloaded(self) -> list[EpisodeRow]:
        rows = self._x(self._EP_SELECT + "WHERE e.local_path != '' ORDER BY e.published DESC").fetchall()
        return [self._ep(r) for r in rows]

    def set_position(self, episode_id: int, seconds: float) -> None:
        self._x("UPDATE episodes SET position = ? WHERE id = ?", (max(0.0, float(seconds)), episode_id))

    def set_duration(self, episode_id: int, seconds: float) -> None:
        self._x("UPDATE episodes SET duration = ? WHERE id = ? AND duration <= 0", (float(seconds), episode_id))

    def set_played(self, episode_id: int, played: bool = True) -> None:
        self._x("UPDATE episodes SET played = ?, position = CASE WHEN ? THEN 0 ELSE position END WHERE id = ?",
                (1 if played else 0, 1 if played else 0, episode_id))

    def set_local_path(self, episode_id: int, path: str) -> None:
        self._x("UPDATE episodes SET local_path = ? WHERE id = ?", (path, episode_id))

    # ---- queue ---------------------------------------------------------------------------------------------
    def queue(self) -> list[EpisodeRow]:
        rows = self._x(self._EP_SELECT + "JOIN queue q ON q.episode_id = e.id ORDER BY q.sort").fetchall()
        return [self._ep(r) for r in rows]

    def queue_ids(self) -> list[int]:
        return [r[0] for r in self._x("SELECT episode_id FROM queue ORDER BY sort").fetchall()]

    def enqueue(self, episode_id: int, front: bool = False) -> None:
        with self.lock:
            if front:
                lo = self.db.execute("SELECT MIN(sort) FROM queue").fetchone()[0]
                sort = (lo if lo is not None else 1.0) - 1.0
            else:
                hi = self.db.execute("SELECT MAX(sort) FROM queue").fetchone()[0]
                sort = (hi if hi is not None else 0.0) + 1.0
            self.db.execute("INSERT INTO queue(episode_id, sort) VALUES (?, ?) "
                            "ON CONFLICT(episode_id) DO UPDATE SET sort = excluded.sort", (episode_id, sort))

    def dequeue(self, episode_id: int) -> None:
        self._x("DELETE FROM queue WHERE episode_id = ?", (episode_id,))

    def move_in_queue(self, episode_id: int, delta: int) -> None:
        with self.lock:
            ids = self.queue_ids()
            if episode_id not in ids:
                return
            i = ids.index(episode_id)
            j = max(0, min(len(ids) - 1, i + delta))
            ids.insert(j, ids.pop(i))
            for n, eid in enumerate(ids):
                self.db.execute("UPDATE queue SET sort = ? WHERE episode_id = ?", (float(n), eid))

    def clear_queue(self) -> None:
        self._x("DELETE FROM queue")

    def next_in_queue(self, after_episode: int | None) -> int | None:
        ids = self.queue_ids()
        if not ids:
            return None
        if after_episode in ids:
            i = ids.index(after_episode)
            return ids[i + 1] if i + 1 < len(ids) else None
        return ids[0]

    # ---- cache (chapters / transcripts of your episodes) ----------------------------------------------------
    def cache_get(self, url: str) -> bytes | None:
        r = self._x("SELECT body FROM cache WHERE url = ?", (url,)).fetchone()
        return bytes(r[0]) if r else None

    def cache_put(self, url: str, kind: str, body: bytes) -> None:
        self._x("INSERT INTO cache(url, kind, body, fetched) VALUES (?,?,?,?) ON CONFLICT(url) DO UPDATE SET "
                "body = excluded.body, fetched = excluded.fetched", (url, kind, body, time.time()))

    def counts(self) -> dict:
        one = lambda sql: self._x(sql).fetchone()[0]  # noqa: E731
        return {"feeds": one("SELECT COUNT(*) FROM feeds"), "episodes": one("SELECT COUNT(*) FROM episodes"),
                "queue": one("SELECT COUNT(*) FROM queue"),
                "downloads": one("SELECT COUNT(*) FROM episodes WHERE local_path != ''")}
