"""VirtBridge 控制面 API（MVP）。

认证、资产（实时 libvirt 只读）、USB 策略、快照记录、会话与一次性 ticket、审计 SSE。
数据面由 websockify/代理承载，本服务只做控制面。
"""
from __future__ import annotations

import asyncio
import json
import time
import uuid
from contextlib import asynccontextmanager

from fastapi import (Cookie, Depends, FastAPI, HTTPException, Request, Response,
                     WebSocket, WebSocketDisconnect)
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from . import auth, config, db, helper_client, libvirt_adapter as la, proxy_ws, sessions as sess, tickets, usb_policy
from .db import AuditEvent, SessionRecord, UsbPolicy, User, VmSnapshot

# ---------------- 存储（测试可切内存实现） ----------------
TICKET_STORE = tickets.RedisTicketStore()
SESSION_STORE = sess.RedisSessionStore()


def _maybe_memory_stores() -> None:
    """VB_STORE=memory 时切到内存实现，便于测试/单进程开发。"""
    global TICKET_STORE, SESSION_STORE
    if config._env("VB_STORE", "redis") == "memory":
        TICKET_STORE = tickets.MemoryTicketStore()
        SESSION_STORE = sess.MemorySessionStore()


def _seed_default_policy(s: Session) -> None:
    if s.scalar(select(UsbPolicy).where(UsbPolicy.name == "default")) is None:
        s.add(UsbPolicy(name="default",
                        rules=usb_policy.validate_rules(usb_policy.DEFAULT_RULES),
                        autoshare=False))
        s.commit()


@asynccontextmanager
async def lifespan(app: FastAPI):
    _maybe_memory_stores()
    db.init_db()
    with db.SessionLocal() as s:
        _seed_default_policy(s)
    yield


app = FastAPI(title="VirtBridge", docs_url=None, redoc_url=None, openapi_url=None,
              lifespan=lifespan)


# ---------------- 依赖 ----------------
def get_db():
    s = db.SessionLocal()
    try:
        yield s
    finally:
        s.close()


def _demo_user(s: Session) -> User:
    """演示模式：免登录，自动使用/创建 admin 演示账号。"""
    user = s.scalar(select(User).where(User.username == "demo"))
    if user is None:
        user = User(username="demo", pw_hash="!", role="admin")
        s.add(user)
        s.commit()
        s.refresh(user)
    return user


def current_user(request: Request, s: Session = Depends(get_db)) -> User:
    sid = request.cookies.get(config.SESSION_COOKIE)
    if not sid:
        if config.ALLOW_ANON:
            return _demo_user(s)
        raise HTTPException(401, "未登录")
    payload = SESSION_STORE.get(sid)
    if not payload:
        if config.ALLOW_ANON:
            return _demo_user(s)
        raise HTTPException(401, "会话已失效")
    user = s.get(User, payload["uid"])
    if user is None or user.disabled:
        if config.ALLOW_ANON:
            return _demo_user(s)
        raise HTTPException(401, "用户不可用")
    return user


def require_role(minimum: str):
    def dep(user: User = Depends(current_user)) -> User:
        if not auth.has_role(user, minimum):
            raise HTTPException(403, f"需要 {minimum} 及以上角色")
        return user
    return dep


# ---------------- 模型 ----------------
class LoginIn(BaseModel):
    username: str
    password: str


class UserOut(BaseModel):
    id: int
    username: str
    role: str


class UsbPolicyIn(BaseModel):
    rules: list[dict] = Field(default_factory=list)
    autoshare: bool = False


class UsbPolicyOut(BaseModel):
    name: str
    rules: list[dict]
    autoshare: bool
    redirfilter_xml: str
    vv_usb_filter: str


class SnapshotIn(BaseModel):
    name: str
    description: str = ""


class VmActionIn(BaseModel):
    action: str


class SessionIn(BaseModel):
    vm: str
    protocol: str = "spice"


class SessionOut(BaseModel):
    id: str
    vm: str
    protocol: str
    state: str
    ws_alive: bool
    agent_alive: bool
    channel_ready: bool
    usb_ready: bool
    ws_url: str | None = None
    password: str | None = None


# ---------------- 认证 ----------------
@app.post("/api/auth/login")
def login(body: LoginIn, response: Response, s: Session = Depends(get_db)):
    user = auth.authenticate(s, body.username, body.password)
    if user is None:
        db.audit(s, action="auth.login", target=body.username, result="denied")
        raise HTTPException(401, "用户名或密码错误")
    sid = sess.new_session_id()
    SESSION_STORE.put(sid, {"uid": user.id, "role": user.role}, config.SESSION_TTL)
    response.set_cookie(config.SESSION_COOKIE, sid, httponly=True, samesite="lax",
                        max_age=config.SESSION_TTL)
    db.audit(s, action="auth.login", target=user.username, result="ok",
             user_id=user.id)
    return {"id": user.id, "username": user.username, "role": user.role}


@app.post("/api/auth/logout")
def logout(request: Request, response: Response, s: Session = Depends(get_db),
           user: User = Depends(current_user)):
    sid = request.cookies.get(config.SESSION_COOKIE)
    if sid:
        SESSION_STORE.delete(sid)
    response.delete_cookie(config.SESSION_COOKIE)
    db.audit(s, action="auth.logout", target=user.username, user_id=user.id)
    return {"ok": True}


@app.get("/api/auth/me", response_model=UserOut)
def me(user: User = Depends(current_user)):
    return user


# ---------------- 资产（只读 libvirt） ----------------
@app.get("/api/vms")
def list_vms(user: User = Depends(current_user)):
    try:
        return la.list_vms()
    except Exception as e:  # noqa: BLE001
        raise HTTPException(503, f"libvirt 不可用: {e}")


@app.get("/api/vms/{name}/xml")
def vm_xml(name: str, user: User = Depends(current_user)):
    try:
        return {"name": name, "parsed": la.parse_domain_xml(la.domain_xml(name))}
    except ValueError as e:
        raise HTTPException(400, str(e))
    except Exception as e:  # noqa: BLE001
        raise HTTPException(503, f"libvirt 不可用: {e}")


@app.post("/api/vms/{name}/action")
async def vm_action(name: str, body: VmActionIn,
                    user: User = Depends(require_role("operator")),
                    s: Session = Depends(get_db)):
    allowed = {"start", "shutdown", "force-off", "reboot", "pause", "resume"}
    if body.action not in allowed:
        raise HTTPException(400, f"未知动作: {body.action}")
    if not la.valid_vm_name(name):
        raise HTTPException(400, "非法虚拟机名")
    try:
        data = await helper_client.call_helper({"action": body.action, "vm": name})
    except RuntimeError as e:
        db.audit(s, action=f"vm.{body.action}", target=name, result="error",
                 user_id=user.id, detail={"error": str(e)})
        raise HTTPException(503, str(e))
    db.audit(s, action=f"vm.{body.action}", target=name, result="ok", user_id=user.id)
    return {"ok": True, "data": data}


# ---------------- USB 策略 ----------------
def _policy_out(p: UsbPolicy) -> UsbPolicyOut:
    rules = usb_policy.validate_rules(p.rules)
    return UsbPolicyOut(name=p.name, rules=rules, autoshare=p.autoshare,
                        redirfilter_xml=usb_policy.to_redirfilter_xml(rules),
                        vv_usb_filter=usb_policy.to_vv_usb_filter(rules))


@app.get("/api/policies/usb", response_model=UsbPolicyOut)
def get_usb_policy(user: User = Depends(current_user), s: Session = Depends(get_db)):
    p = s.scalar(select(UsbPolicy).where(UsbPolicy.name == "default"))
    if p is None:
        raise HTTPException(404, "默认策略不存在")
    return _policy_out(p)


@app.put("/api/policies/usb", response_model=UsbPolicyOut)
def put_usb_policy(body: UsbPolicyIn, user: User = Depends(require_role("admin")),
                   s: Session = Depends(get_db)):
    try:
        rules = usb_policy.validate_rules(body.rules)
    except ValueError as e:
        raise HTTPException(400, str(e))
    p = s.scalar(select(UsbPolicy).where(UsbPolicy.name == "default"))
    if p is None:
        p = UsbPolicy(name="default")
        s.add(p)
    p.rules = rules
    p.autoshare = body.autoshare
    s.commit()
    s.refresh(p)
    db.audit(s, action="usb.policy.update", target="default", result="ok",
             user_id=user.id, detail={"rules": rules, "autoshare": body.autoshare})
    return _policy_out(p)


# ---------------- 快照 ----------------
@app.get("/api/vms/{name}/snapshots")
def list_snapshots(name: str, user: User = Depends(current_user),
                   s: Session = Depends(get_db)):
    rows = s.scalars(select(VmSnapshot).where(VmSnapshot.vm == name)
                     .order_by(VmSnapshot.id.desc())).all()
    return [{"name": r.name, "parent": r.parent, "path": r.path,
             "size_bytes": r.size_bytes, "quiesced": r.quiesced,
             "created_at": r.created_at.isoformat()} for r in rows]


@app.post("/api/vms/{name}/snapshots")
async def create_snapshot(name: str, body: SnapshotIn,
                          user: User = Depends(require_role("operator")),
                          s: Session = Depends(get_db)):
    if not la.valid_vm_name(name):
        raise HTTPException(400, "非法虚拟机名")
    try:
        data = await helper_client.call_helper({
            "action": "snapshot-create", "vm": name, "snap": body.name,
            "description": body.description})
    except RuntimeError as e:
        db.audit(s, action="snapshot.create", target=f"{name}/{body.name}",
                 result="error", user_id=user.id, detail={"error": str(e)})
        raise HTTPException(503, str(e))
    prev = s.scalar(select(VmSnapshot).where(VmSnapshot.vm == name)
                    .order_by(VmSnapshot.id.desc()))
    rec = VmSnapshot(vm=name, name=body.name, parent=prev.name if prev else None,
                     path=data.get("path", ""), quiesced=True)
    s.add(rec)
    s.commit()
    db.audit(s, action="snapshot.create", target=f"{name}/{body.name}", result="ok",
             user_id=user.id, detail={"path": rec.path, "description": body.description})
    return {"name": rec.name, "parent": rec.parent, "path": rec.path}


@app.post("/api/vms/{name}/snapshots/{snap}/revert")
async def revert_snapshot(name: str, snap: str,
                          user: User = Depends(require_role("operator")),
                          s: Session = Depends(get_db)):
    if not (la.valid_vm_name(name) and la.valid_vm_name(snap)):
        raise HTTPException(400, "非法名称")
    # 先把该 VM 的活跃会话标记为 RECONNECTING，前端通过 SSE 感知重连
    rows = s.scalars(select(SessionRecord).where(
        SessionRecord.vm == name, SessionRecord.state != "DISCONNECTED")).all()
    for rec in rows:
        rec.state = "RECONNECTING"
    s.commit()
    try:
        await helper_client.call_helper({"action": "snapshot-revert",
                                         "vm": name, "snap": snap})
    except RuntimeError as e:
        db.audit(s, action="snapshot.revert", target=f"{name}/{snap}",
                 result="error", user_id=user.id, detail={"error": str(e)})
        raise HTTPException(503, str(e))
    db.audit(s, action="snapshot.revert", target=f"{name}/{snap}", result="ok",
             user_id=user.id, detail={"sessions_marked": len(rows)})
    return {"ok": True, "reconnecting": [r.id for r in rows]}


# ---------------- 会话与 ticket ----------------
def _random_graphics_password() -> str:
    import secrets, string
    alphabet = string.ascii_letters + string.digits
    return "".join(secrets.choice(alphabet) for _ in range(12))


async def _rotate_graphics_password(vm: str, protocol: str) -> str | None:
    """经 root helper 为本次会话设置一次性图形口令；helper 不可用时返回 None。"""
    pwd = _random_graphics_password()
    try:
        await helper_client.call_helper({
            "action": "set-graphics-password", "vm": vm,
            "protocol": protocol, "pwd": pwd})
    except RuntimeError:
        return None
    return pwd


@app.post("/api/sessions", response_model=SessionOut)
async def create_session(body: SessionIn, request: Request,
                         user: User = Depends(require_role("operator")),
                         s: Session = Depends(get_db)):
    if body.protocol not in ("spice", "vnc"):
        raise HTTPException(400, "protocol 仅支持 spice 或 vnc")
    if not la.valid_vm_name(body.vm):
        raise HTTPException(400, "非法虚拟机名")

    # 读取当前策略（USB 白名单是否非空）
    p = s.scalar(select(UsbPolicy).where(UsbPolicy.name == "default"))
    rules = usb_policy.validate_rules(p.rules) if p else usb_policy.DEFAULT_RULES
    usb_allowed = any(r["allow"] == "yes" for r in rules)
    channels = tickets.allowed_channels(body.protocol, usb_allowed)

    # 解析 Domain XML 获取目标端口
    try:
        parsed = la.parse_domain_xml(la.domain_xml(body.vm))
    except ValueError as e:
        raise HTTPException(400, str(e))
    except Exception as e:  # noqa: BLE001
        raise HTTPException(503, f"libvirt 不可用: {e}")
    g = parsed["graphics"].get(body.protocol)
    if not g or g["port"] <= 0:
        raise HTTPException(409, f"{body.vm} 当前没有可用的 {body.protocol} 端口")

    sid = uuid.uuid4().hex[:24]
    rotated = await _rotate_graphics_password(body.vm, body.protocol)
    rec = SessionRecord(id=sid, user_id=user.id, vm=body.vm,
                        protocol=body.protocol, state="TICKETED",
                        graphics_password=rotated)
    t = tickets.new_ticket(
        user_id=user.id, vm=body.vm, session_id=sid, protocol=body.protocol,
        src_ip=request.client.host if request.client else "127.0.0.1",
        target_host="127.0.0.1", target_port=g["port"], channels=channels,
        spice_password=rotated,
    )
    rec.ticket_id = t.ticket
    rec.proxy_addr = f"{config.PROXY_WS_HOST}:{config.PROXY_WS_PORT}"
    TICKET_STORE.put(t, config.TICKET_TTL)
    s.add(rec)
    s.commit()
    db.audit(s, action="session.create", target=body.vm, result="ok",
             user_id=user.id, session_id=sid,
             detail={"protocol": body.protocol, "channels": channels})
    password = rotated or g.get("passwd") or None
    return SessionOut(id=sid, vm=body.vm, protocol=body.protocol, state=rec.state,
                      ws_alive=False, agent_alive=False, channel_ready=False,
                      usb_ready=False, ws_url=f"/console/{t.ticket}",
                      password=password)


@app.get("/api/sessions/{sid}", response_model=SessionOut)
def get_session(sid: str, user: User = Depends(current_user),
                s: Session = Depends(get_db)):
    rec = s.get(SessionRecord, sid)
    if rec is None:
        raise HTTPException(404, "会话不存在")
    if rec.user_id != user.id and not auth.has_role(user, "admin"):
        raise HTTPException(403, "无权查看")
    return SessionOut(id=rec.id, vm=rec.vm, protocol=rec.protocol, state=rec.state,
                      ws_alive=rec.ws_alive, agent_alive=rec.agent_alive,
                      channel_ready=rec.channel_ready, usb_ready=rec.usb_ready,
                      password=rec.graphics_password)


@app.post("/api/sessions/{sid}/kill")
def kill_session(sid: str, user: User = Depends(require_role("operator")),
                 s: Session = Depends(get_db)):
    rec = s.get(SessionRecord, sid)
    if rec is None:
        raise HTTPException(404, "会话不存在")
    rec.state = "DISCONNECTED"
    rec.ended_at = db.utcnow()
    rec.ws_alive = False
    s.commit()
    try:
        import redis
        redis.Redis.from_url(config.REDIS_URL).publish(
            config.KILL_CHANNEL, json.dumps({"session_id": sid}))
    except Exception:  # noqa: BLE001
        pass
    db.audit(s, action="session.kill", target=rec.vm, result="ok",
             user_id=user.id, session_id=sid)
    return {"ok": True}


@app.get("/api/sessions/{sid}/viewer-vv")
def viewer_vv(sid: str, user: User = Depends(current_user),
              s: Session = Depends(get_db)):
    """下发 remote-viewer 连接描述文件（含业务层 usb-filter）。"""
    rec = s.get(SessionRecord, sid)
    if rec is None:
        raise HTTPException(404, "会话不存在")
    if rec.protocol != "spice":
        raise HTTPException(400, "仅 SPICE 会话支持原生客户端")
    try:
        parsed = la.parse_domain_xml(la.domain_xml(rec.vm))
    except Exception as e:  # noqa: BLE001
        raise HTTPException(503, f"libvirt 不可用: {e}")
    g = parsed["graphics"].get("spice") or {}
    port = g.get("port", -1)
    tls_port = g.get("tls_port", -1)
    if port <= 0 and tls_port <= 0:
        raise HTTPException(409, "无可用 SPICE 端口")
    password = rec.graphics_password or g.get("passwd", "")
    p = s.scalar(select(UsbPolicy).where(UsbPolicy.name == "default"))
    rules = usb_policy.validate_rules(p.rules) if p else usb_policy.DEFAULT_RULES
    lines = ["[virt-viewer]", "type=spice", "host=127.0.0.1"]
    if port > 0:
        lines.append(f"port={port}")
    if tls_port > 0:
        lines.append(f"tls-port={tls_port}")
    if password:
        lines.append(f"password={password}")
    lines.append(f"usb-filter={usb_policy.to_vv_usb_filter(rules)}")
    lines.append("enable-usb-autoshare=0")
    lines.append(f"title={rec.vm}")
    vv = "\n".join(lines) + "\n"
    db.audit(s, action="session.viewer_vv", target=rec.vm, result="ok",
             user_id=user.id, session_id=sid)
    return Response(vv, media_type="text/plain",
                    headers={"Content-Disposition": f'attachment; filename="{rec.vm}.vv"'})


# ---------------- 内部 ticket 回调（供 websockify 使用） ----------------
# SPICE 每个通道（main/display/inputs/cursor...）都会新建一条 WebSocket，
# websockify 对每条连接都会回调本接口。因此 ticket 首次消费后在本进程缓存
# 到其过期时间，允许同一 ticket 的多个通道连接；进程重启或过期即失效。
_TICKET_CHANNEL_CACHE: dict[str, tuple[float, dict]] = {}


@app.get("/internal/ticket/{token}")
def internal_ticket(token: str, request: Request):
    client_ip = request.client.host if request.client else ""
    if client_ip not in ("127.0.0.1", "::1"):
        raise HTTPException(403, "仅允许本机")
    now = time.time()
    cached = _TICKET_CHANNEL_CACHE.get(token)
    if cached and cached[0] > now:
        return cached[1]
    t = TICKET_STORE.consume(token)
    if t is None:
        raise HTTPException(404, "ticket 不存在或已过期")
    data = {"host": t.target_host, "port": t.target_port,
            "channels": t.channels, "protocol": t.protocol,
            "user_id": t.user_id}
    _TICKET_CHANNEL_CACHE[token] = (t.expires_at, data)
    # 清理过期缓存
    for k, (exp, _) in list(_TICKET_CHANNEL_CACHE.items()):
        if exp <= now:
            _TICKET_CHANNEL_CACHE.pop(k, None)
    return data


# ---------------- 审计 SSE ----------------
@app.get("/api/audit")
def list_audit(user: User = Depends(current_user), s: Session = Depends(get_db),
               limit: int = 100):
    rows = s.scalars(select(AuditEvent).order_by(AuditEvent.id.desc())
                     .limit(min(limit, 500))).all()
    return [{"id": r.id, "ts": r.ts.isoformat(), "action": r.action,
             "target": r.target, "result": r.result, "session_id": r.session_id,
             "detail": r.detail} for r in rows]


@app.get("/api/events")
async def events(request: Request, user: User = Depends(current_user),
                 last_id: int = 0):
    async def gen():
        nonlocal last_id
        while True:
            if await request.is_disconnected():
                break
            with db.SessionLocal() as s:
                rows = s.scalars(select(AuditEvent)
                                 .where(AuditEvent.id > last_id)
                                 .order_by(AuditEvent.id)).all()
                for r in rows:
                    last_id = r.id
                    data = {"id": r.id, "ts": r.ts.isoformat(),
                            "action": r.action, "target": r.target,
                            "result": r.result, "session_id": r.session_id,
                            "detail": r.detail}
                    yield f"data: {json.dumps(data, ensure_ascii=False)}\n\n"
            await asyncio.sleep(1)

    return StreamingResponse(gen(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache"})


@app.get("/api/health")
def health():
    return {"ok": True, "time": time.time()}


@app.websocket("/console/{ticket}")
async def console_ws(ws: WebSocket):
    await proxy_ws.proxy_console(ws)
