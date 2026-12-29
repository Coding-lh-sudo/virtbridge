# VirtBridge AGENTS.md

面向 AI 编程代理的项目入口：项目地图、命令与约定。细节见 `docs/`。

## 项目地图

| 目录 | 职责 |
|---|---|
| `vm/` | `vb-desktop-01` 的 libvirt Domain XML、建 VM 脚本、USB 规则源文件 |
| `backend/` | FastAPI 控制面（Broker、策略、快照、审计、ticket）、root helper 白名单 |
| `frontend/` | shadcn/ui + React + TS 一页控制台，内嵌 spice-html5 / noVNC |
| `proxy/` | 数据面 WS 代理；MVP 用 websockify，S2 换 Go 多路复用代理 |
| `deploy/` | Caddyfile、systemd 单元 |
| `docs/` | `SPEC.md`、`DECISIONS.md`、`ARCHITECTURE.md` |

## 常用命令

```bash
# 后端
.venv/bin/pip install -e "backend[dev]"
.venv/bin/uvicorn app.main:app --reload --port 8080
.venv/bin/pytest backend/tests

# 前端
cd frontend && npm install && npm run dev
cd frontend && npm run build && npm run lint

# 虚拟化
virsh -c qemu:///system list --all
virsh -c qemu:///system dumpxml vb-desktop-01
virsh -c qemu:///system domdisplay vb-desktop-01
```

## 约定

- 模式纪律：研究只读不改；架构/不可逆决策先跑 `/grill-me` 或 `ask_decision`。
- 硬约束见 `INVARIANTS.md`，改代码前必读。
- 前后端契约同源：后端 Pydantic 模型 ↔ 前端 TS 类型保持一致。
- 每个修改完成一个可验证小步就提交，结构化 commit（`feat(scope): ...`），直接提交 `main` 并推送。
- 凭据不落仓库：密码/密钥由环境变量或首次交互输入。
- 中文文档/注释直述，禁止 AI 套话；标识符英文。
