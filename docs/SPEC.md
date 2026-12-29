# VirtBridge 规格（MVP）

## 1. 目标与范围

原生 KVM/QEMU 桌面连接演示平台，展示四件事：
1. 原生虚拟化：libvirt Domain XML、SPICE/VNC、qcow2 backing chain、external 快照；
2. USB 重定向：`redirdev type='spicevmc'` + `redirfilter` 默认拒绝白名单 + `remote-viewer` usbredir；
3. 传输协议设计：SPICE 多通道、压缩档位、剪贴板/文件传输、ticket 鉴权、WS 代理；
4. 业务层连接控制：桌面 Broker（授权、分配、会话状态机）、USB/通道策略、审计、强制断开。

**不做**：多租户计费、集群调度、Windows Guest、自助注册、公网接入（S2 再议）。

## 2. 架构

```
浏览器（shadcn/ui 一页）
  ├─ REST/SSE → Caddy 443 → FastAPI 控制面（auth/broker/policy/snapshot/audit）
  ├─ WSS /console/{ticket} → WS 代理（websockify）→ QEMU SPICE/VNC 127.0.0.1
  └─ 下载 .vv → remote-viewer → QEMU SPICE（usbredir → 观众侧 USB）

FastAPI ── SQLAlchemy（SQLite → PostgreSQL 可迁移）
        ── Redis（ticket/在线会话/配额/kill 频道）
        ── libvirt-python（独立事件线程）
        ── root helper（unix socket 白名单动作）
```

## 3. 会话状态机

`AUTHORIZING → ALLOCATING → WAITING_AGENT → TICKETED → CONNECTED → DISCONNECTED`
任一步失败 → `FAILED(reason)`；快照回滚期间 → `RECONNECTING`。

在线层级分别记录：`ws_alive / agent_alive / channel_ready / usb_ready`。

## 4. 数据模型

- `users(id, username, pw_hash, role, disabled, created_at)`
- `usb_policies(id, name, rules_json, autoshare, updated_at)` — 默认 `[{class:"0x08",vendor:"-1",product:"-1",version:"-1",allow:"yes"},{allow:"no"}]`
- `session(id, user_id, vm, protocol, state, ticket_id, proxy_addr, ws_alive, agent_alive, channel_ready, usb_ready, started_at, ended_at)`
- `vm_snapshot(id, vm, name, parent, path, size_bytes, quiesced, created_at)`
- `audit_event(id, ts, user_id, session_id, action, target, result, detail_json)`

## 5. API（同源 `/api`）

```
POST /api/auth/login | logout        GET /api/auth/me
GET  /api/vms                        POST /api/vms/{id}/action
GET  /api/vms/{id}/snapshots         POST /api/vms/{id}/snapshots
POST /api/vms/{id}/snapshots/{name}/revert
GET  /api/policies/usb               PUT  /api/policies/usb
POST /api/sessions                   GET  /api/sessions/{id}
POST /api/sessions/{id}/kill         GET  /api/sessions/{id}/viewer-vv
WS   /console/{ticket}               GET  /internal/ticket/{id}  (127.0.0.1)
SSE  /api/events
```

## 6. 描述协议与 USB

Domain XML（`vb-desktop-01`）：
- `<graphics type='spice' autoport='yes' listen='127.0.0.1'>`：`image compression='auto_glz'`、`jpeg/zlib auto`、`streaming='filter'`、`clipboard=yes`、`filetransfer=yes`、`mouse=client`，通道 `main/display/inputs/cursor/playback/usbredir`；
- `<graphics type='vnc' autoport='yes' listen='127.0.0.1'>` 对照；
- QXL 显卡、USB tablet、ich9 声卡 + spice audio；
- `virtio-serial` + `com.redhat.spice.0` + `org.qemu.guest_agent.0`；
- `nec-xhci` + 2×`<redirdev bus='usb' type='spicevmc'/>` + `<redirfilter>` 由策略生成。

USB 规则字段：`class/vendor/product/version(bcdDevice)/allow`，`-1` 通配；不匹配即拒绝，末尾必须兜底拒绝。
`remote-viewer` 的 `.vv` 含 `usb-filter`（`class,vendor,product,version,1|...|-1,-1,-1,-1,0`）。

## 7. 快照

- 创建：`dom.snapshotCreateXML(xml, DISK_ONLY|ATOMIC|QUIESCE)`，external overlay 文件 `vb-desktop-01.<name>.qcow2`；
- 回滚：`revertToSnapshot(..., REVERT_RUNNING)`，先置会话 `RECONNECTING` 并 SSE 通知；
- 运行中创建不断 SPICE；回滚会重启 QEMU。

## 8. 安全

- 一次性 ticket 60s，Redis 原子消费，绑定 user/vm/session/ip/channels；SPICE 同一会话的多个通道连接在 TTL 内复用同一 ticket（进程内缓存），过期失效；
- USB 策略 Broker + 代理双重校验；VNC 下禁用 USB；
- 强制断开：`PUBLISH virtbridge:kill` → 代理关 socket；
- 仅本机 127.0.0.1 监听内部端口；Caddy 唯一对外；CSRF 双提交 Cookie；`no-store`。

## 9. 里程碑

- **S0**：Domain XML + `vb-desktop-01` 创建脚本 + 手测 `remote-viewer` USB 与快照。
- **S1**：FastAPI 控制面 + SQLAlchemy + Redis ticket/配额/控断 + websockify 代理 + shadcn/ui 一页 + 策略编辑 + 审计 SSE。
- **S2**：Go 单 WSS SPICE 多路复用代理（session_id 子通道校验）+ TLS/更严格配额。

## 10. 验收（S1 闭环）

登录 → 连接 SPICE 看到桌面 → 切 VNC → 编辑 USB 策略（拒绝/放行）→ 下载 `.vv` 启动 `remote-viewer` 插 U 盘，Guest `lsusb` 可见 → running 建快照 → 改文件 → 回滚且前端重连 → 强制断开 → 审计流完整。
