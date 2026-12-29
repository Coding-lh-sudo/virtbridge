# 端口分配（本机）

| 端口 | 归属 | 绑定 | 说明 |
|---|---|---|---|
| 8090 | Caddy（同源入口） | 127.0.0.1 | `/api/*`、`/console/*` 反代到控制面；其余静态前端 |
| 8020 | FastAPI 控制面 | 127.0.0.1 | REST / SSE / WS 入口 `/console/{ticket}` |
| 6082 | websockify 数据面 | 127.0.0.1 | `--token-plugin=JSONTokenApi` 回调 `/internal/ticket/%s` |
| 5173 | Vite dev server | 127.0.0.1 | 仅开发；代理 `/api`、`/console` 到 8020 |
| 5900+ | QEMU SPICE/VNC | 127.0.0.1 | autoport，由 libvirt 分配，禁止对外 |

注意：本机 8080/6080 已被 `~/virt-platform` 实验台占用，VirtBridge 因此改用 8020/6082/8090。

## 依赖

- Python 环境：`~/.local/bin/uv` + `/usr/bin/python3`（3.14，`--system-site-packages` 以继承系统 `python3-libvirt` 12.0.0）
- 无 Redis 时用 `VB_STORE=memory`（单进程开发）；完整模式需 `redis-server`
