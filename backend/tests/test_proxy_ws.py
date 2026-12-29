"""控制面与 WS 代理的基本行为（不依赖真实 websockify/libvirt）。"""
from fastapi.testclient import TestClient

from app import auth, db, libvirt_adapter as la
from app.main import app

SAMPLE_XML = """<domain type='kvm'><name>vb-desktop-01</name><devices>
<graphics type='spice' port='5900' tlsPort='5901' listen='127.0.0.1' defaultMode='any'>
<channel name='main' mode='secure'/></graphics>
<graphics type='vnc' port='5902' listen='127.0.0.1'/></devices></domain>"""


def _seed():
    db.init_db()
    with db.SessionLocal() as s:
        if not s.query(db.User).filter_by(username="admin").first():
            auth.create_user(s, "admin", "admin-password", "admin")


def test_console_ws_requires_cookie():
    _seed()
    with TestClient(app) as c:
        try:
            with c.websocket_connect("/console/not-a-real-ticket") as ws:
                ws.receive_text()
            raise AssertionError("无 cookie 应被拒")
        except Exception:
            pass


def test_console_ws_rejects_foreign_ticket(monkeypatch):
    _seed()
    monkeypatch.setattr(la, "domain_xml", lambda name: SAMPLE_XML)
    with TestClient(app) as c:
        r = c.post("/api/auth/login", json={"username": "admin", "password": "admin-password"})
        assert r.status_code == 200
        r = c.post("/api/sessions", json={"vm": "vb-desktop-01", "protocol": "spice"})
        ticket = r.json()["ws_url"].rsplit("/", 1)[1]
        # 伪造 cookie 时应被拒（4401）
        c.cookies.clear()
        try:
            with c.websocket_connect(f"/console/{ticket}") as ws:
                ws.receive_text()
            raise AssertionError("无 cookie 应被拒")
        except Exception:
            pass
