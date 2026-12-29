# 决策账本（grill-me 记录）

> 规则：只有「用户已确认」进入硬需求；「助手建议」未确认不得升级为需求。
> 日期：2026-12-29

## 第一轮（Q1–Q7）— 用户已确认

| # | 决策 | 结论 |
|---|---|---|
| Q1 | 演示部署范围 | 先本地单机；SPICE/VNC 绑 `127.0.0.1`，Caddy 同源反代；公网留 S2 走 WireGuard/Tailscale |
| Q2 | 认证模型 | 预设账号 + argon2id + HttpOnly Cookie；角色 `viewer / operator / admin`；**不做自助注册，不对外提供** |
| Q3 | 业务层深度 | 完整但轻量：授权 + 专用/池分配 + 会话状态机 + USB/通道策略 + 审计 + 强制断开；录制/调度放 P1 |
| Q4 | USB 演示与策略 | 摄像头 + U 盘都放白名单；规则表存库、页面可编辑、提供默认值 |
| Q5 | Guest 系统 | Ubuntu 桌面（基于本机 `base-ubuntu-26.04.qcow2`），装 `spice-vdagent` + `qemu-guest-agent` |
| Q6 | 代码来源 | 全新项目 `~/virtbridge`，从零写；不复制/不修改 `~/virt-platform` |
| Q7 | 快照范围 | running 状态 external disk-only `--quiesce`；回滚 `--running`，前端提示重连 |

## 第二轮（Q8–Q14）— 用户已确认（按推荐）

| # | 决策 | 结论 |
|---|---|---|
| Q8 | 仓库 | `Coding-lh-sudo/virtbridge`，public，已创建 |
| Q9 | 提交流程 | 直接 `main`，每个可验证小步即结构化提交并推送 |
| Q10 | 共享状态 | 引入 Redis：一次性 ticket 原子消费、并发配额、在线会话表、pub/sub 强制断开；SQLAlchemy 存业务表 |
| Q11 | 数据面代理 | MVP 用 websockify + `JSONTokenApi` 回调；S2 演进为 Go 单 WSS SPICE 多路复用代理，并在 README 写明安全边界 |
| Q12 | USB 默认策略 | 默认只放行 mass-storage（`class=0x08`），其余拒绝；页面编辑写入 `usb_policies`，**下次连接生效**，UI 标明「待下次连接生效」 |
| Q13 | 强制断开 | FastAPI `PUBLISH virtbridge:kill` → 代理订阅并关闭该 session 全部后端 socket + 更新审计 |
| Q14 | 账号初始化 | `python -m app.admin-cli user add` + `seed_users.py` 生成 `admin`/`viewer`；密码环境变量/交互输入，不写死进 Git |

## 待确认 / 后续轮次

- 前端一页的信息密度与布局细节
- 审计事件粒度与保留策略
- Go 代理排期与验收标准
