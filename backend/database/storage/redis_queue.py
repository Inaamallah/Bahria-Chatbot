"""Crawl queue, "already queued in this run" set, run progress and the shared speed limiter (Redis).

Redis saves to disk (append-only file), so a restart keeps the queue. If Redis is lost anyway,
the crawl rebuilds its queue from PostgreSQL (`fetch_log` and `link`); see crawl_resuming.py.

Keys, for run <id>:
    bu:crawl:<id>:queue        list of queue items (JSON), first in first out
    bu:crawl:<id>:in-progress  items taken but not finished (put back on --resume)
    bu:crawl:<id>:seen         normalised URLs queued in this run
    bu:crawl:<id>:progress     counters
    bu:crawl:<id>:stop         set by `crawl-stop`: finish the pages in hand, then pause
    bu:limiter:next-slot       the time the next request may start (shared by every process)
    bu:state:<name>            small state (e.g. the time of the last request)
"""
from __future__ import annotations

import json
import time
from typing import Any, Optional

import redis

from database.storage.connection_settings import StoreSettings, store_settings

# Reserve the next request slot atomically: start = max(now, next); next = start + interval.
RESERVE_SLOT = """
local now = tonumber(ARGV[1])
local interval = tonumber(ARGV[2])
local nxt = tonumber(redis.call('GET', KEYS[1]) or '0')
local start = math.max(now, nxt)
redis.call('SET', KEYS[1], tostring(start + interval), 'EX', 3600)
return tostring(start)
"""


def connect(settings: Optional[StoreSettings] = None) -> redis.Redis:
    s = settings or store_settings()
    return redis.Redis(host=s.redis_host, port=s.redis_port, password=s.redis_password, decode_responses=True)


class RedisCrawlQueue:
    """The queue for one crawl run. `MemoryCrawlQueue` (tests) has the same methods."""

    def __init__(self, client: redis.Redis, run_id: int):
        self.r = client
        self.run_id = run_id
        p = f"bu:crawl:{run_id}:"
        self.k_queue, self.k_progress, self.k_seen = p + "queue", p + "progress", p + "seen"
        self.k_doing, self.k_stop = p + "in-progress", p + "stop"

    def exists(self) -> bool:
        """False when Redis has nothing for this run (e.g. Redis was lost): rebuild from PostgreSQL."""
        return bool(self.r.exists(self.k_seen))

    def is_seen(self, url: str) -> bool:
        return bool(self.r.sismember(self.k_seen, url))

    def mark_seen(self, urls: list[str]) -> None:
        if urls:
            self.r.sadd(self.k_seen, *urls)

    def push(self, item: dict) -> bool:
        """Queue the item unless its normalised URL was already queued in this run."""
        if not self.r.sadd(self.k_seen, item["norm"]):
            return False
        self.r.rpush(self.k_queue, json.dumps(item))
        return True

    def push_front(self, item: dict) -> None:
        self.r.sadd(self.k_seen, item["norm"])
        self.r.lpush(self.k_queue, json.dumps(item))

    def pop(self) -> Optional[dict]:
        raw = self.r.lmove(self.k_queue, self.k_doing, "LEFT", "RIGHT")
        return json.loads(raw) if raw else None

    def finish(self, item: dict) -> None:
        self.r.lrem(self.k_doing, 1, json.dumps(item))

    def requeue_in_progress(self) -> int:
        n = 0
        while self.r.lmove(self.k_doing, self.k_queue, "RIGHT", "LEFT"):
            n += 1
        return n

    def size(self) -> int:
        return int(self.r.llen(self.k_queue))

    def in_progress(self) -> int:
        return int(self.r.llen(self.k_doing))

    def seen_count(self) -> int:
        return int(self.r.scard(self.k_seen))

    def seen_urls(self) -> list[str]:
        return list(self.r.sscan_iter(self.k_seen, count=2000))

    def set_progress(self, counters: dict[str, Any]) -> None:
        if counters:
            self.r.hset(self.k_progress, mapping={k: json.dumps(v) for k, v in counters.items()})

    def get_progress(self) -> dict[str, Any]:
        return {k: json.loads(v) for k, v in self.r.hgetall(self.k_progress).items()}

    def request_stop(self) -> None:
        self.r.set(self.k_stop, "1")

    def stop_requested(self) -> bool:
        return bool(self.r.exists(self.k_stop))

    def clear_stop(self) -> None:
        self.r.delete(self.k_stop)

    def delete(self) -> None:
        self.r.delete(self.k_queue, self.k_doing, self.k_seen, self.k_progress, self.k_stop)


class MemoryCrawlQueue:
    """In-memory twin of RedisCrawlQueue, for tests."""

    def __init__(self, run_id: int = 1):
        self.run_id = run_id
        self.queue: list[str] = []
        self.doing: list[str] = []
        self.seen: set[str] = set()
        self.progress: dict[str, Any] = {}
        self.stop = False

    def exists(self) -> bool:
        return bool(self.seen)

    def is_seen(self, url: str) -> bool:
        return url in self.seen

    def mark_seen(self, urls: list[str]) -> None:
        self.seen.update(urls)

    def push(self, item: dict) -> bool:
        if item["norm"] in self.seen:
            return False
        self.seen.add(item["norm"])
        self.queue.append(json.dumps(item))
        return True

    def push_front(self, item: dict) -> None:
        self.seen.add(item["norm"])
        self.queue.insert(0, json.dumps(item))

    def pop(self) -> Optional[dict]:
        if not self.queue:
            return None
        raw = self.queue.pop(0)
        self.doing.append(raw)
        return json.loads(raw)

    def finish(self, item: dict) -> None:
        raw = json.dumps(item)
        if raw in self.doing:
            self.doing.remove(raw)

    def requeue_in_progress(self) -> int:
        n = len(self.doing)
        self.queue = self.doing + self.queue
        self.doing = []
        return n

    def size(self) -> int:
        return len(self.queue)

    def in_progress(self) -> int:
        return len(self.doing)

    def seen_count(self) -> int:
        return len(self.seen)

    def seen_urls(self) -> list[str]:
        return list(self.seen)

    def set_progress(self, counters: dict[str, Any]) -> None:
        self.progress.update(counters)

    def get_progress(self) -> dict[str, Any]:
        return dict(self.progress)

    def request_stop(self) -> None:
        self.stop = True

    def stop_requested(self) -> bool:
        return self.stop

    def clear_stop(self) -> None:
        self.stop = False

    def delete(self) -> None:
        self.__init__(self.run_id)


class RedisState:
    """Small shared state and the shared speed limiter."""

    def __init__(self, client: redis.Redis):
        self.r = client
        self._reserve = client.register_script(RESERVE_SLOT)

    def reserve_request_slot(self, interval: float) -> float:
        return float(self._reserve(keys=["bu:limiter:next-slot"], args=[time.time(), interval]))

    def get(self, name: str, default: Any = None) -> Any:
        v = self.r.get(f"bu:state:{name}")
        return json.loads(v) if v is not None else default

    def set(self, name: str, value: Any) -> None:
        self.r.set(f"bu:state:{name}", json.dumps(value))
