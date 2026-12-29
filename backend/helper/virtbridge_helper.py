"""VirtBridge root helper：unix socket + 白名单动作，不透传 virsh 参数、不拼 shell。

安装为 systemd 单元 virtbridge-helper.service，socket /run/virtbridge.sock。
"""
from __future__ import annotations

import asyncio
import json
import os
import pathlib
import re

import libvirt

try:
    import libvirt_qemu
except ImportError:  # pragma: no cover
    libvirt_qemu = None

SOCK = pathlib.Path(os.environ.get("VB_HELPER_SOCK", "/run/virtbridge.sock"))
URI = os.environ.get("VB_LIBVIRT_URI", "qemu:///system")
NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,39}$")
SNAP_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,39}$")
POOL_DIR = pathlib.Path(os.environ.get("VB_POOL_DIR", "/var/lib/libvirt/images"))

ACTIONS = {
    "ping", "list", "start", "shutdown", "force-off", "reboot", "pause",
    "resume", "snapshot-create", "snapshot-list", "snapshot-revert",
    "snapshot-delete", "set-graphics-password",
}

_conn: libvirt.virConnect | None = None


def conn() -> libvirt.virConnect:
    global _conn
    if _conn is None or not _conn.isAlive():
        _conn = libvirt.open(URI)
        if _conn is None:
            raise RuntimeError(f"无法连接 {URI}")
    return _conn


def _domain(req: dict):
    vm = req.get("vm") or ""
    if not NAME_RE.match(vm):
        raise ValueError("非法虚拟机名")
    return conn().lookupByName(vm)


def _snapshot_create(dom, req: dict) -> dict:
    name = req.get("snap") or ""
    if not SNAP_RE.match(name):
        raise ValueError("非法快照名")
    vm = dom.name()
    disk = req.get("disk") or "vda"
    if not NAME_RE.match(disk):
        raise ValueError("非法磁盘目标名")
    overlay = POOL_DIR / f"{vm}.{name}.qcow2"
    flags = (libvirt.VIR_DOMAIN_SNAPSHOT_CREATE_DISK_ONLY
             | libvirt.VIR_DOMAIN_SNAPSHOT_CREATE_ATOMIC
             | libvirt.VIR_DOMAIN_SNAPSHOT_CREATE_QUIESCE)
    desc = (req.get("description") or "")[:200]
    xml = (
        "<domainsnapshot>"
        f"<name>{name}</name>"
        f"<description>{desc}</description>"
        "<disks>"
        f"<disk name='{disk}' snapshot='external'>"
        "<driver type='qcow2'/>"
        f"<source file='{overlay}'/>"
        "</disk>"
        "</disks>"
        "</domainsnapshot>"
    )
    snap = dom.snapshotCreateXML(xml, flags)
    return {"snapshot": snap.getName(), "path": str(overlay)}


def _snapshot_list(dom) -> list[dict]:
    out = []
    for s in dom.listAllSnapshots():
        xml = s.getXMLDesc()
        created = ""
        if "<creationTime>" in xml:
            created = xml.split("<creationTime>")[1].split("<")[0]
        parent = ""
        if "<parent>" in xml and "<name>" in xml.split("<parent>")[1]:
            parent = xml.split("<parent>")[1].split("<name>")[1].split("<")[0]
        out.append({"name": s.getName(), "created": created, "parent": parent})
    return out


def handle(req: dict) -> dict:
    action = req.get("action")
    if action not in ACTIONS:
        raise ValueError("动作不在白名单")
    if action == "ping":
        return {"pong": True}
    c = conn()
    if action == "list":
        return {"domains": [{"name": d.name(), "state": d.info()[0]}
                            for d in c.listAllDomains()]}
    dom = _domain(req)
    if action == "start":
        dom.create()
    elif action == "shutdown":
        dom.shutdown()
    elif action == "force-off":
        dom.destroy()
    elif action == "reboot":
        dom.reboot(0)
    elif action == "pause":
        dom.suspend()
    elif action == "resume":
        dom.resume()
    elif action == "snapshot-create":
        return _snapshot_create(dom, req)
    elif action == "snapshot-list":
        return {"snapshots": _snapshot_list(dom)}
    elif action == "snapshot-revert":
        snap = req.get("snap") or ""
        if not SNAP_RE.match(snap):
            raise ValueError("非法快照名")
        dom.revertToSnapshot(dom.snapshotLookupByName(snap, 0),
                             libvirt.VIR_DOMAIN_SNAPSHOT_REVERT_RUNNING)
        return {"snapshot": snap}
    elif action == "snapshot-delete":
        snap = req.get("snap") or ""
        if not SNAP_RE.match(snap):
            raise ValueError("非法快照名")
        dom.snapshotLookupByName(snap, 0).delete(0)
        return {"snapshot": snap}
    elif action == "set-graphics-password":
        proto = req.get("protocol", "vnc")
        pwd = req.get("pwd") or ""
        if not re.fullmatch(r"[A-Za-z0-9]{8,16}", pwd):
            raise ValueError("非法口令")
        if proto not in ("vnc", "spice"):
            raise ValueError("协议仅支持 vnc/spice")
        if libvirt_qemu is None:
            raise RuntimeError("缺少 libvirt_qemu 模块")
        libvirt_qemu.qemuMonitorCommand(
            dom, f"set_password {proto} {pwd}",
            libvirt_qemu.VIR_DOMAIN_QEMU_MONITOR_COMMAND_HMP)
        return {"ok": True}
    return {"ok": True}


async def _client(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
    try:
        line = await asyncio.wait_for(reader.readline(), timeout=30)
        if not line:
            return
        try:
            req = json.loads(line)
            data = await asyncio.to_thread(handle, req)
            resp = {"ok": True, "data": data}
        except Exception as e:  # noqa: BLE001
            resp = {"ok": False, "error": f"{type(e).__name__}: {e}"}
        writer.write((json.dumps(resp) + "\n").encode())
        await writer.drain()
    finally:
        writer.close()
        try:
            await writer.wait_closed()
        except Exception:  # noqa: BLE001
            pass


async def main() -> None:
    if SOCK.exists():
        SOCK.unlink()
    server = await asyncio.start_unix_server(_client, path=str(SOCK))
    os.chmod(SOCK, 0o660)
    print(f"[virtbridge-helper] listening on {SOCK}", flush=True)
    async with server:
        await server.serve_forever()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
