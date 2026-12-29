"""FastAPI 侧调用 root helper unix socket（白名单动作）。"""
from __future__ import annotations

import asyncio
import json
from pathlib import Path

from . import config


async def call_helper(req: dict, timeout: float = 30.0) -> dict:
    """向 helper 发送一条 JSON 请求，返回 data；失败抛 RuntimeError。"""
    sock = Path(config.HELPER_SOCK)
    if not sock.exists():
        raise RuntimeError(f"helper socket 不存在: {sock}")
    reader, writer = await asyncio.wait_for(
        asyncio.open_unix_connection(str(sock)), timeout=5)
    try:
        writer.write((json.dumps(req) + "\n").encode())
        await writer.drain()
        line = await asyncio.wait_for(reader.readline(), timeout=timeout)
        if not line:
            raise RuntimeError("helper 无响应")
        resp = json.loads(line)
        if not resp.get("ok"):
            raise RuntimeError(resp.get("error", "helper 调用失败"))
        return resp.get("data", {})
    finally:
        writer.close()
        try:
            await writer.wait_closed()
        except Exception:  # noqa: BLE001
            pass


def helper_available() -> bool:
    return Path(config.HELPER_SOCK).exists()
