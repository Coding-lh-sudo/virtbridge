# VirtBridge

基于原生 KVM/QEMU + SPICE 的桌面连接中间件：业务层负责授权、桌面分配、USB/通道策略、快照编排与审计；数据面通过一次性 ticket 保护的 WebSocket 代理承载桌面协议。

## 核心能力

- **原生虚拟化**：KVM/QEMU + libvirt，Domain XML 直接配置 SPICE/VNC、usbredir、qemu-guest-agent、spice-vdagent
- **双协议**：SPICE（主）+ VNC（对照）；浏览器经 `spice-html5` / `noVNC` 零安装接入
- **真实 USB 重定向**：`<redirdev type='spicevmc'/>` + `<redirfilter>` 默认拒绝白名单；原生 `remote-viewer` 走 usbredir
- **业务层中间件**：FastAPI + SQLAlchemy 做桌面 Broker（授权、分配、会话状态机、策略、审计、强制断开）
- **快照**：running 状态 external disk-only `--quiesce`，回滚后前端重连
- **可编辑 USB 策略**：页面编辑规则，默认只放行 mass-storage（`0x08`），下次连接生效

## 端口

见 `docs/PORTS.md`：控制面 8020、websockify 6082、Caddy 同源 8091（本机 8080/6080 已被 `~/virt-platform` 占用）。

## 状态

控制面、数据面代理、一页前端、USB 策略引擎、external 快照、Redis ticket/会话/控断、root helper 已实现并通过 23 个单元测试与端到端冒烟（`scripts/verify-e2e.sh`）。

一键启动本机演示：`bash var/start-local.sh` → http://127.0.0.1:8091

当前限制：
- 证书/无头环境下 `remote-viewer` 的 USB 自动重定向未成功触发（SPICE `usbredir` 通道已建连，设备列举可见，受 POSIX ACL 权限限制）；有桌面会话/USB 授权时按 `.vv` 的 `usb-filter` 重定向。
- 前端 viewer 在浏览器侧需可访问的同源 WSS；`spice-html5` 与 `noVNC` 已构建进 bundle。

完整规格见 `docs/SPEC.md`，决策账本见 `docs/DECISIONS.md`，端口与依赖见 `docs/PORTS.md`。

## 首次部署（本机）

```bash
# 1) 宿主机依赖（需 sudo 密码）
sudo apt install -y virt-viewer redis-server

# 2) Python 环境（继承系统 python3-libvirt）
uv venv --python /usr/bin/python3 --system-site-packages .venv
uv pip install --python .venv/bin/python fastapi "uvicorn[standard]" "sqlalchemy>=2.0" \
  pydantic argon2-cffi redis httpx pytest websockify

# 3) 初始化账号（密码不落仓库）
VB_ADMIN_PASSWORD=... VB_VIEWER_PASSWORD=... .venv/bin/python backend/seed_users.py

# 4) 建虚拟机（需 sudo 密码）
VB_GUEST_PASSWORD=... bash vm/build-desktop.sh

# 5) 安装服务
bash scripts/install-helper.sh            # 需 sudo，提供 /run/virtbridge.sock
bash scripts/install-user-services.sh     # 用户级 systemd

# 6) 前端构建 + 同源入口
(cd frontend && npm install && npm run build)
caddy run --config deploy/Caddyfile       # 127.0.0.1:8091
```

## 开发

```bash
# 后端（独立 venv）
python3 -m venv .venv && .venv/bin/pip install -e "backend[dev]"

# 前端
cd frontend && npm install && npm run dev
```

## 目录

```
vm/         Domain XML 与建 VM 脚本
backend/    FastAPI + SQLAlchemy 控制面、root helper
frontend/   shadcn/ui 一页前端
proxy/      S2 Go SPICE 多路复用代理
deploy/     Caddyfile / systemd 单元
docs/       规格、决策账本、架构
```
