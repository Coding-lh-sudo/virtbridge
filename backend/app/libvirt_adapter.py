"""libvirt 适配层：只读查询与 XML 解析，不在此处执行特权写操作。"""
from __future__ import annotations

import xml.etree.ElementTree as ET

try:  # 允许在未安装 libvirt-python 的环境里做纯 XML 解析与测试
    import libvirt
except ImportError:  # pragma: no cover
    libvirt = None

from . import config

DOM_RE_STR = r"^[A-Za-z0-9][A-Za-z0-9._-]{0,39}$"

STATE_MAP = {
    (libvirt.VIR_DOMAIN_NOSTATE if libvirt else 0): "unknown",
    (libvirt.VIR_DOMAIN_RUNNING if libvirt else 1): "running",
    (libvirt.VIR_DOMAIN_BLOCKED if libvirt else 2): "blocked",
    (libvirt.VIR_DOMAIN_PAUSED if libvirt else 3): "paused",
    (libvirt.VIR_DOMAIN_SHUTDOWN if libvirt else 4): "shutting-down",
    (libvirt.VIR_DOMAIN_SHUTOFF if libvirt else 5): "stopped",
    (libvirt.VIR_DOMAIN_CRASHED if libvirt else 6): "crashed",
    (libvirt.VIR_DOMAIN_PMSUSPENDED if libvirt else 7): "suspended",
}


def valid_vm_name(name: str) -> bool:
    import re
    return bool(re.match(DOM_RE_STR, name or ""))


def parse_domain_xml(xml: str) -> dict:
    """从 Domain XML 解析展示协议、redirdev 与 agent 通道信息。"""
    root = ET.fromstring(xml)
    out: dict = {"name": root.findtext("name"), "graphics": {}, "redirdev": 0,
                 "usb_controllers": [], "channels": [], "redirfilter": []}
    for g in root.findall("./devices/graphics"):
        gtype = g.get("type")
        port = g.get("port", "-1")
        tls_port = g.get("tlsPort", "-1")
        out["graphics"][gtype] = {
            "port": int(port) if port.lstrip("-").isdigit() else -1,
            "tls_port": int(tls_port) if tls_port.lstrip("-").isdigit() else -1,
            "listen": g.get("listen", "127.0.0.1"),
            "autoport": g.get("autoport") == "yes",
            "channels": [c.get("name") for c in g.findall("channel")],
            "mode": g.get("defaultMode", "any"),
            "passwd": g.get("passwd", ""),
        }
    out["redirdev"] = len(root.findall("./devices/redirdev"))
    out["usb_controllers"] = [
        c.get("model") for c in root.findall("./devices/controller[@type='usb']")
    ]
    rf = root.find("./devices/redirfilter")
    if rf is not None:
        for d in rf.findall("usbdev"):
            out["redirfilter"].append({
                "class": d.get("class", "-1"),
                "vendor": d.get("vendor", "-1"),
                "product": d.get("product", "-1"),
                "version": d.get("version", "-1"),
                "allow": d.get("allow", "no"),
            })
    for ch in root.findall("./devices/channel"):
        target = ch.find("target")
        if target is not None and target.get("type") == "virtio":
            out["channels"].append(target.get("name"))
    return out


def _connect(readonly: bool = True):
    if libvirt is None:
        raise RuntimeError("缺少 libvirt-python，请安装 libvirt-dev 后重装")
    uri = config.LIBVIRT_URI
    return libvirt.openReadOnly(uri) if readonly else libvirt.open(uri)


def domain_xml(name: str) -> str:
    if not valid_vm_name(name):
        raise ValueError(f"非法虚拟机名: {name}")
    conn = _connect(True)
    try:
        dom = conn.lookupByName(name)
        return dom.XMLDesc()
    finally:
        conn.close()


def list_vms() -> list[dict]:
    """列出全部域及基础状态（只读）。"""
    conn = _connect(True)
    try:
        out = []
        for dom in conn.listAllDomains():
            info = dom.info()
            xml = parse_domain_xml(dom.XMLDesc())
            out.append({
                "name": dom.name(),
                "uuid": dom.UUIDString(),
                "state": STATE_MAP.get(info[0], "unknown"),
                "vcpus": info[3],
                "mem_mib": round(info[2] / 1024),
                "graphics": xml["graphics"],
                "redirdev": xml["redirdev"],
                "channels": xml["channels"],
            })
        out.sort(key=lambda x: x["name"])
        return out
    finally:
        conn.close()
