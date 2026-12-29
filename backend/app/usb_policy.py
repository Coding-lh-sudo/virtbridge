"""USB 重定向策略引擎：校验规则，生成 libvirt redirfilter 与 remote-viewer usb-filter。"""
from __future__ import annotations

import re
import xml.sax.saxutils as sx

HEX = re.compile(r"^(?:0x[0-9a-fA-F]{1,4}|-1)$")
FIELDS = ("class", "vendor", "product", "version")

# 默认策略：只放行 mass-storage（class 0x08），其余拒绝（末尾兜底）
DEFAULT_RULES: list[dict] = [
    {"class": "0x08", "vendor": "-1", "product": "-1", "version": "-1", "allow": "yes"},
    {"class": "-1", "vendor": "-1", "product": "-1", "version": "-1", "allow": "no"},
]


def validate_rules(rules: list[dict]) -> list[dict]:
    """校验并规范化规则；自动补末尾默认拒绝。"""
    if not isinstance(rules, list):
        raise ValueError("规则必须为列表")
    out: list[dict] = []
    for r in rules:
        if not isinstance(r, dict):
            raise ValueError("每条规则必须为对象")
        item = {}
        for f in FIELDS:
            val = str(r.get(f, "-1"))
            if not HEX.match(val):
                raise ValueError(f"非法 USB 规则字段 {f}: {val!r}")
            item[f] = val.lower() if val.startswith("0x") else val
        allow = r.get("allow")
        if allow not in ("yes", "no"):
            raise ValueError("allow 必须为 yes 或 no")
        item["allow"] = allow
        out.append(item)
    if not out or out[-1]["allow"] != "no" or any(
        out[-1][f] != "-1" for f in FIELDS
    ):
        out.append({"class": "-1", "vendor": "-1", "product": "-1",
                    "version": "-1", "allow": "no"})
    return out


def _attr(name: str, value: str) -> str:
    return "" if value == "-1" else f" {name}='{sx.escape(value)}'"


def to_redirfilter_xml(rules: list[dict]) -> str:
    """生成 libvirt `<redirfilter>`；`-1` 表示通配，省略属性。"""
    rows = []
    for r in rules:
        attrs = "".join(_attr(f, r[f]) for f in FIELDS)
        rows.append(f"      <usbdev{attrs} allow='{r['allow']}'/>")
    return "<redirfilter>\n" + "\n".join(rows) + "\n    </redirfilter>"


def to_vv_usb_filter(rules: list[dict]) -> str:
    """生成 remote-viewer/.vv 的 usb-filter：class,vendor,product,version,1|0。"""
    return "|".join(
        f"{r['class']},{r['vendor']},{r['product']},{r['version']},"
        f"{1 if r['allow'] == 'yes' else 0}"
        for r in rules
    )


def is_allowed(rules: list[dict], usb_class: str, vendor: str,
               product: str, version: str) -> bool:
    """按顺序匹配第一条命中的规则；无命中即拒绝。"""
    def match(rule_val: str, actual: str) -> bool:
        return rule_val == "-1" or rule_val.lower() == actual.lower()

    for r in rules:
        if (match(r["class"], usb_class) and match(r["vendor"], vendor)
                and match(r["product"], product) and match(r["version"], version)):
            return r["allow"] == "yes"
    return False
