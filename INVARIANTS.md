# INVARIANTS — 硬约束（改代码前必读）

I-1 浏览器永不接触长期 QEMU/SPICE/VNC 密码、私钥、libvirt socket；演示模式每次会话经 helper 轮换一次性图形口令，随 ticket 响应下发，仅用于该次会话。

I-2 QEMU 的 VNC/SPICE 只监听 `127.0.0.1`；对外唯一入口是 Caddy 同源 HTTPS/WSS。

I-3 libvirt 写操作走 root helper 的白名单动作（unix socket），不透传 `virsh` 参数、不拼 shell。

I-4 USB 重定向默认拒绝：`<redirfilter>` 必须包含末尾 `<usbdev allow='no'/>`；策略规则在 Broker 签发时与代理通道打开时双重校验。

I-5 VNC 协议下禁用 USB 策略；USB/剪贴板/文件传输通道默认关闭，按策略显式开放。

I-6 一次性 ticket：短时（默认 60s）、绑定 `(user, vm, session, ip, allowed_channels)`；首次消费后仅在 TTL 内按通道复用（SPICE 多通道必需），过期即失效，不可超出 TTL 重放。

I-7 凭据/密钥不入库不入 Git；演示账号由命令行/环境变量初始化。

I-8 快照仅使用 external disk-only `--quiesce`；回滚必须通知会话进入重连态并写审计。

I-9 不修改 `~/virt-platform` 原仓；VirtBridge 代码独立。

I-10 每次修改都提交并推送到 GitHub；禁止 `fix`/`wip`/`update` 这类无信息 commit。
