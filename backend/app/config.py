"""运行期配置：全部可用环境变量覆盖，默认值只指向本机回环。"""
from __future__ import annotations

import os
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]


def _env(name: str, default: str) -> str:
    return os.environ.get(name, default)


DATA_DIR = Path(_env("VB_DATA_DIR", str(REPO / "var")))
DATA_DIR.mkdir(parents=True, exist_ok=True)

DATABASE_URL = _env("VB_DATABASE_URL", f"sqlite:///{DATA_DIR / 'virtbridge.db'}")
REDIS_URL = _env("VB_REDIS_URL", "redis://127.0.0.1:6379/0")

LIBVIRT_URI = _env("VB_LIBVIRT_URI", "qemu:///system")
HELPER_SOCK = Path(_env("VB_HELPER_SOCK", "/run/virtbridge.sock"))

TICKET_TTL = int(_env("VB_TICKET_TTL", "60"))
ALLOW_ANON = _env("VB_ALLOW_ANON", "1") == "1"
DEMO_VM = _env("VB_DEMO_VM", "vb-desktop-01")
KILL_CHANNEL = "virtbridge:kill"
TICKET_PREFIX = "virtbridge:ticket:"

# 浏览器侧连接的内部代理端口（websockify）
PROXY_WS_HOST = _env("VB_PROXY_WS_HOST", "127.0.0.1")
PROXY_WS_PORT = int(_env("VB_PROXY_WS_PORT", "6082"))

# 会话 cookie
SESSION_COOKIE = "vb_session"
SESSION_TTL = int(_env("VB_SESSION_TTL", "86400"))
