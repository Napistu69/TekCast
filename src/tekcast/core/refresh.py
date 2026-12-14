"""Fetch a feed with a conditional GET and store what changed."""
from __future__ import annotations

from dataclasses import dataclass, field

from . import net
from .feeds import FeedError, parse_feed
from .store import Store


@dataclass
class RefreshResult:
    feed_id: int
    status: str                 # "updated" | "not_modified" | "error"
    title: str = ""
    new_episode_ids: list[int] = field(default_factory=list)
    message: str = ""


def refresh_feed(store: Store, feed_id: int, fetch=net.get) -> RefreshResult:
    row = store.feed(feed_id)
    if row is None:
        return RefreshResult(feed_id, "error", message="That show is no longer in your library.")
    try:
        resp = fetch(row.url, etag=row.etag, last_modified=row.last_modified)
    except net.NetError as exc:
        store.set_feed_error(feed_id, str(exc))
        return RefreshResult(feed_id, "error", row.title, message=str(exc))
    if resp.not_modified:
        store.mark_not_modified(feed_id)
        return RefreshResult(feed_id, "not_modified", row.title)
    try:
        feed = parse_feed(resp.body, row.url)
    except FeedError as exc:
        store.set_feed_error(feed_id, str(exc))
        return RefreshResult(feed_id, "error", row.title, message=str(exc))
    first_time = not store.episodes(feed_id, limit=1)
    new_ids = store.apply_feed(feed_id, feed, resp.etag, resp.last_modified)
    return RefreshResult(feed_id, "updated", feed.title, [] if first_time else new_ids,
                         "; ".join(feed.warnings))


def subscribe(store: Store, url: str, fetch=net.get) -> RefreshResult:
    """Add a show by its feed address and load its episodes right away. A bad address adds nothing."""
    url = net.check_url(url)
    if store.has_feed(url):
        fid = store.add_feed(url)
        return refresh_feed(store, fid, fetch)
    try:
        resp = fetch(url)
        feed = parse_feed(resp.body, url)
    except (net.NetError, FeedError) as exc:
        return RefreshResult(0, "error", message=str(exc))
    fid = store.add_feed(url, feed.title)
    store.apply_feed(fid, feed, resp.etag, resp.last_modified)
    return RefreshResult(fid, "updated", feed.title, [], "; ".join(feed.warnings))
