"""一次性 ticket 存储：Redis 原子消费（GETDEL），带内存实现用于测试。"""
from __future__ import annotations

import json
import secrets
import time
from dataclasses import asdict, dataclass, field

from . import config

CHANNEL_ALL = ("main", "display", "inputs", "cursor", "playback", "usbredir", "port")


@dataclass
class Ticket:
    ticket: str
    user_id: int
    vm: str
    session_id: str
    protocol: str
    src_ip: str
    target_host: str
    target_port: int
    channels: list[str] = field(default_factory=list)
    spice_password: str | None = None
    expires_at: float = 0.0


def allowed_channels(protocol: str, usb_allowed: bool) -> list[str]:
    """按协议与 USB 策略给出允许的通道列表。"""
    if protocol == "vnc":
        return []
    channels = [c for c in CHANNEL_ALL]
    if not usb_allowed:
        channels = [c for c in channels if c != "usbredir"]
    return channels


class MemoryTicketStore:
    """仅用于测试/单进程开发。"""

    def __init__(self):
        self._data: dict[str, str] = {}

    def put(self, t: Ticket, ttl: int) -> None:
        t.expires_at = time.time() + ttl
        self._data[t.ticket] = json.dumps(asdict(t))

    def consume(self, ticket: str) -> Ticket | None:
        raw = self._data.pop(ticket, None)
        if raw is None:
            return None
        d = json.loads(raw)
        if d["expires_at"] < time.time():
            return None
        return Ticket(**d)

    def peek(self, ticket: str) -> Ticket | None:
        raw = self._data.get(ticket)
        return Ticket(**json.loads(raw)) if raw else None


class RedisTicketStore:
    def __init__(self, client=None):
        if client is None:
            import redis
            client = redis.Redis.from_url(config.REDIS_URL)
        self.client = client

    def _key(self, ticket: str) -> str:
        return config.TICKET_PREFIX + ticket

    def put(self, t: Ticket, ttl: int) -> None:
        t.expires_at = time.time() + ttl
        self.client.set(self._key(t.ticket), json.dumps(asdict(t)), ex=ttl)

    def consume(self, ticket: str) -> Ticket | None:
        raw = self.client.getdel(self._key(ticket))
        if raw is None:
            return None
        d = json.loads(raw)
        if d["expires_at"] < time.time():
            return None
        return Ticket(**d)

    def peek(self, ticket: str) -> Ticket | None:
        raw = self.client.get(self._key(ticket))
        return Ticket(**json.loads(raw)) if raw else None


def new_ticket(*, user_id: int, vm: str, session_id: str, protocol: str,
               src_ip: str, target_host: str, target_port: int,
               channels: list[str], spice_password: str | None = None) -> Ticket:
    return Ticket(
        ticket=secrets.token_urlsafe(32), user_id=user_id, vm=vm,
        session_id=session_id, protocol=protocol, src_ip=src_ip,
        target_host=target_host, target_port=target_port,
        channels=channels, spice_password=spice_password,
    )
