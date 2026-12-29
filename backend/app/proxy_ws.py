"""浏览器 WSS 代理：校验会话 cookie + ticket 归属，再透明转发到 websockify。

链路：
  POST /api/sessions -> {ws_url: "/console/{ticket}"}
  浏览器 -> /console/{ticket} -> FastAPI 校验 -> ws://127.0.0.1:6080/?token={ticket}
  websockify -> GET /internal/ticket/{ticket} (仅 127.0.0.1) -> 真正消耗 ticket -> QEMU
"""
from __future__ import annotations

import asyncio

from fastapi import HTTPException, WebSocket, WebSocketDisconnect
from starlette.websockets import WebSocketState

from . import config


def _verify_cookie(ws: WebSocket):
    sid = ws.cookies.get(config.SESSION_COOKIE)
    if not sid:
        return None
    from . import main as app_main  # 延迟导入避免循环
    payload = app_main.SESSION_STORE.get(sid)
    if not payload:
        return None
    return payload


async def proxy_console(ws: WebSocket) -> None:
    ticket = ws.path_params["ticket"]
    payload = _verify_cookie(ws)
    if not payload and not config.ALLOW_ANON:
        await ws.close(code=4401)
        return
    import time
    from . import main as app_main
    # 先查多通道缓存（SPICE 子通道连接时 ticket 已在首次连接被消费）
    cached = app_main._TICKET_CHANNEL_CACHE.get(ticket)
    if cached and cached[0] > time.time():
        ticket_user_id = cached[1].get("user_id")
    else:
        t = app_main.TICKET_STORE.peek(ticket)
        if t is None:
            await ws.close(code=4404, reason="ticket 不存在或已过期")
            return
        ticket_user_id = t.user_id
    if payload and ticket_user_id != payload["uid"] and not config.ALLOW_ANON:
        await ws.close(code=4403, reason="ticket 不属于当前用户")
        return

    requested = ws.scope.get("subprotocols") or []
    subproto = "binary" if "binary" in requested else None
    await ws.accept(subprotocol=subproto)
    url = f"ws://{config.PROXY_WS_HOST}:{config.PROXY_WS_PORT}/?token={ticket}"
    try:
        import websockets
        upstream = await websockets.connect(
            url, subprotocols=[subproto] if subproto else None,
            max_size=None, ping_interval=None, open_timeout=10)
    except Exception:  # noqa: BLE001
        await _safe_close(ws, 4502, "websockify 不可用")
        return

    async def c2s():
        while True:
            msg = await ws.receive()
            if msg["type"] == "websocket.disconnect":
                return
            data = msg.get("bytes") or (msg.get("text") or "").encode()
            if data:
                await upstream.send(data)

    async def s2c():
        try:
            async for msg in upstream:
                await ws.send_bytes(msg if isinstance(msg, (bytes, bytearray))
                                    else msg.encode())
        except Exception:  # noqa: BLE001
            return

    try:
        await asyncio.gather(c2s(), s2c())
    except (WebSocketDisconnect, asyncio.CancelledError):
        pass
    finally:
        try:
            await upstream.close()
        except Exception:  # noqa: BLE001
            pass
        await _safe_close(ws, 1000, "closed")


async def _safe_close(ws: WebSocket, code: int, reason: str) -> None:
    if ws.client_state == WebSocketState.CONNECTED:
        try:
            await ws.close(code=code, reason=reason[:120])
        except Exception:  # noqa: BLE001
            pass
