from fastapi.testclient import TestClient

from app import auth, db, libvirt_adapter as la
from app.main import app

SAMPLE_XML = """<domain type='kvm'>
  <name>vb-desktop-01</name>
  <devices>
    <graphics type='spice' port='5900' tlsPort='5901' listen='127.0.0.1' defaultMode='any'>
      <channel name='main' mode='secure'/>
      <channel name='usbredir' mode='secure'/>
    </graphics>
    <graphics type='vnc' port='5902' listen='127.0.0.1'/>
    <redirdev bus='usb' type='spicevmc'/>
    <redirfilter><usbdev class='0x08' allow='yes'/><usbdev allow='no'/></redirfilter>
  </devices>
</domain>"""


def _client():
    c = TestClient(app)
    c.__enter__()
    return c


def _seed():
    db.init_db()
    with db.SessionLocal() as s:
        if not s.query(db.User).filter_by(username="admin").first():
            auth.create_user(s, "admin", "admin-password", "admin")
        if not s.query(db.User).filter_by(username="viewer").first():
            auth.create_user(s, "viewer", "viewer-password", "viewer")


def _login(c, username, password):
    r = c.post("/api/auth/login", json={"username": username, "password": password})
    assert r.status_code == 200, r.text
    return r


def test_health_and_unauthorized():
    with TestClient(app) as c:
        assert c.get("/api/health").json()["ok"] is True
        assert c.get("/api/vms").status_code == 401
        assert c.get("/api/auth/me").status_code == 401


def test_login_me_logout():
    _seed()
    with TestClient(app) as c:
        assert c.post("/api/auth/login", json={
            "username": "admin", "password": "wrong"}).status_code == 401
        _login(c, "admin", "admin-password")
        assert c.get("/api/auth/me").json()["role"] == "admin"
        assert c.post("/api/auth/logout").status_code == 200
        assert c.get("/api/auth/me").status_code == 401


def test_usb_policy_get_and_role_check():
    _seed()
    with TestClient(app) as c:
        _login(c, "viewer", "viewer-password")
        r = c.get("/api/policies/usb")
        assert r.status_code == 200
        body = r.json()
        assert body["rules"][0]["class"] == "0x08"
        assert body["redirfilter_xml"].rstrip().endswith("</redirfilter>")
        assert "0x08,-1,-1,-1,1" in body["vv_usb_filter"]
        # viewer 不能修改
        assert c.put("/api/policies/usb", json={
            "rules": body["rules"], "autoshare": True}).status_code == 403


def test_admin_updates_usb_policy():
    _seed()
    with TestClient(app) as c:
        _login(c, "admin", "admin-password")
        r = c.put("/api/policies/usb", json={
            "rules": [{"class": "0x0e", "vendor": "-1", "product": "-1",
                       "version": "-1", "allow": "yes"}],
            "autoshare": True})
        assert r.status_code == 200, r.text
        body = r.json()
        assert body["rules"][0]["class"] == "0x0e"
        assert body["rules"][-1]["allow"] == "no"
        assert body["autoshare"] is True
        # 非法字段
        r = c.put("/api/policies/usb", json={
            "rules": [{"class": "bad", "allow": "yes"}]})
        assert r.status_code == 400


def test_session_ticket_flow(monkeypatch):
    _seed()
    monkeypatch.setattr(la, "domain_xml", lambda name: SAMPLE_XML)
    with TestClient(app) as c:
        _login(c, "admin", "admin-password")
        c.put("/api/policies/usb", json={
            "rules": [{"class": "0x08", "allow": "yes"}], "autoshare": False})
        r = c.post("/api/sessions", json={"vm": "vb-desktop-01", "protocol": "spice"})
        assert r.status_code == 200, r.text
        sess = r.json()
        assert sess["state"] == "TICKETED"
        assert sess["ws_url"].startswith("/console/")
        token = sess["ws_url"].rsplit("/", 1)[1]
        # websockify 内部回调消费 ticket（仅 127.0.0.1；TestClient 来源为 testclient）
        r = c.get(f"/internal/ticket/{token}")
        assert r.status_code == 403  # 非本机来源被拒
        # 详情
        assert c.get(f"/api/sessions/{sess['id']}").json()["vm"] == "vb-desktop-01"
        # .vv 文件
        r = c.get(f"/api/sessions/{sess['id']}/viewer-vv")
        assert r.status_code == 200
        assert "usb-filter=0x08,-1,-1,-1,1|-1,-1,-1,-1,0" in r.text
        # 强制断开
        assert c.post(f"/api/sessions/{sess['id']}/kill").status_code == 200
        assert c.get(f"/api/sessions/{sess['id']}").json()["state"] == "DISCONNECTED"
        # 审计有记录
        acts = [e["action"] for e in c.get("/api/audit").json()]
        assert "session.create" in acts and "session.kill" in acts


def test_vnc_session_disables_usb_channels(monkeypatch):
    _seed()
    monkeypatch.setattr(la, "domain_xml", lambda name: SAMPLE_XML)
    with TestClient(app) as c:
        _login(c, "admin", "admin-password")
        r = c.post("/api/sessions", json={"vm": "vb-desktop-01", "protocol": "vnc"})
        assert r.status_code == 200
        sid = r.json()["id"]
        # VNC 不支持 .vv
        assert c.get(f"/api/sessions/{sid}/viewer-vv").status_code == 400
