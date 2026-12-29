"""会话 cookie 存储与审计辅助。"""
from __future__ import annotations

import json
import secrets
import time

from . import config


class MemorySessionStore:
    def __init__(self):
        self._data: dict[str, str] = {}

    def put(self, sid: str, payload: dict, ttl: int) -> None:
        self._data[sid] = json.dumps({"payload": payload, "exp": time.time() + ttl})

    def get(self, sid: str) -> dict | None:
        raw = self._data.get(sid)
        if not raw:
            return None
        d = json.loads(raw)
        if d["exp"] < time.time():
            self._data.pop(sid, None)
            return None
        return d["payload"]

    def delete(self, sid: str) -> None:
        self._data.pop(sid, None)


class RedisSessionStore:
    def __init__(self, client=None):
        if client is None:
            import redis
            client = redis.Redis.from_url(config.REDIS_URL)
        self.client = client

    def _key(self, sid: str) -> str:
        return "virtbridge:sess:" + sid

    def put(self, sid: str, payload: dict, ttl: int) -> None:
        self.client.set(self._key(sid), json.dumps(payload), ex=ttl)

    def get(self, sid: str) -> dict | None:
        raw = self.client.get(self._key(sid))
        return json.loads(raw) if raw else None

    def delete(self, sid: str) -> None:
        self.client.delete(self._key(sid))


def new_session_id() -> str:
    return secrets.token_urlsafe(32)
