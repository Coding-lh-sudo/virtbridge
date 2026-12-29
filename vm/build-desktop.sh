#!/usr/bin/env bash
# 创建并启动 VirtBridge 桌面虚拟机 vb-desktop-01。
#
# 用法：
#   VB_GUEST_PASSWORD=... bash vm/build-desktop.sh              # 系统级 qemu:///system（需 sudo）
#   VB_GUEST_PASSWORD=... bash vm/build-desktop.sh --session     # 用户级 qemu:///session（无需 sudo）
set -euo pipefail

MODE="system"
for arg in "$@"; do
  [ "$arg" = "--session" ] && MODE="session"
done

NAME="vb-desktop-01"
DIR="$(cd "$(dirname "$0")" && pwd)"
ROOT="$(cd "$DIR/.." && pwd)"

BASE_IMG="${BASE_IMG:-/var/lib/libvirt/images/_base/base-ubuntu-26.04.qcow2}"
if [ "$MODE" = "session" ]; then
  URI="qemu:///session"
  POOL_DIR="${POOL_DIR:-$ROOT/var/images}"
  SUDO=""
else
  URI="qemu:///system"
  POOL_DIR="${POOL_DIR:-/var/lib/libvirt/images}"
  SUDO="${SUDO:-sudo}"
fi
DISK="$POOL_DIR/$NAME.qcow2"
SEED="$POOL_DIR/$NAME-seed.iso"
WORK="$ROOT/build/$NAME"
UUID_SEED="$(cat /proc/sys/kernel/random/uuid)"

: "${VB_GUEST_PASSWORD:?请先设置 VB_GUEST_PASSWORD（Guest 用户 vbuser 的密码）}"
SSH_PUB="${SSH_PUB:-$HOME/.ssh/id_ed25519.pub}"

[ -f "$BASE_IMG" ] || { echo "基础镜像不存在: $BASE_IMG" >&2; exit 1; }
[ -f "$SSH_PUB" ] || { echo "SSH 公钥不存在: $SSH_PUB" >&2; exit 1; }

echo ">>> [1/6] 准备存储池 $POOL_DIR"
$SUDO mkdir -p "$POOL_DIR"
if [ -e "$DISK" ]; then
  echo "差分盘已存在，跳过创建"
else
  # 优先 reflink，失败回退普通拷贝
  $SUDO qemu-img create -f qcow2 -b "$BASE_IMG" -F qcow2 "$DISK" 30G >/dev/null
  $SUDO chmod 644 "$DISK" 2>/dev/null || true
fi

echo ">>> [2/6] 生成 cloud-init seed"
rm -rf "$WORK"; mkdir -p "$WORK"
cat > "$WORK/user-data" <<EOF
#cloud-config
hostname: $NAME
users:
  - name: vbuser
    sudo: ALL=(ALL) NOPASSWD:ALL
    groups: [sudo, video, audio]
    shell: /bin/bash
    lock_passwd: false
    plain_text_passwd: $VB_GUEST_PASSWORD
    ssh_authorized_keys:
      - $(cat "$SSH_PUB")
ssh_pwauth: true
package_update: false
packages:
  - spice-vdagent
  - qemu-guest-agent
  - xserver-xorg
  - xserver-xorg-video-qxl
  - xserver-xorg-legacy
  - xinit
  - openbox
  - xterm
  - x11-xserver-utils
write_files:
  - path: /etc/X11/Xwrapper.config
    content: |
      allowed_users=anybody
      needs_root_rights=yes
  - path: /usr/local/bin/vb-session
    permissions: '0755'
    content: |
      #!/bin/sh
      xsetroot -solid "#16233f"
      openbox &
      sleep 1
      xterm -bg "#0b1220" -fg "#dbeafe" -geometry 100x28+60+60 -T "VirtBridge - vb-desktop-01" -e sh -c "echo; echo '  VirtBridge native KVM/SPICE desktop'; echo \"  host: \$(hostname)   user: \$(whoami)\"; echo; uname -a; echo; echo '  SPICE channels: main display inputs cursor playback usbredir'; echo; exec bash" &
      wait
  - path: /etc/systemd/system/vb-desktop.service
    content: |
      [Unit]
      Description=VirtBridge desktop session (openbox on SPICE display)
      After=systemd-user-sessions.service
      [Service]
      User=vbuser
      PAMName=login
      Type=simple
      ExecStart=/usr/bin/startx /usr/local/bin/vb-session -- :0 -ac
      Restart=always
      [Install]
      WantedBy=graphical.target
runcmd:
  - [systemctl, enable, --now, qemu-guest-agent]
  - [systemctl, enable, --now, spice-vdagentd]
  - [systemctl, daemon-reload]
  - [systemctl, enable, vb-desktop.service]
  - [systemctl, start, vb-desktop.service]
EOF
cat > "$WORK/meta-data" <<EOF
instance-id: $UUID_SEED
local-hostname: $NAME
EOF
cloud-localds "$WORK/seed.iso" "$WORK/user-data" "$WORK/meta-data"
$SUDO install -m 644 "$WORK/seed.iso" "$SEED" 2>/dev/null || cp "$WORK/seed.iso" "$SEED"

echo ">>> [3/6] 渲染 Domain XML（URI=$URI）"
XML="$WORK/$NAME.xml"
MODE="$MODE" POOL_DIR="$POOL_DIR" DISK="$DISK" SEED="$SEED" NAME="$NAME" \
  BASE_XML="$DIR/$NAME.xml" OUT_XML="$XML" python3 - <<'PY'
import os, re
src = open(os.environ["BASE_XML"]).read()
root = os.path.dirname(os.environ["POOL_DIR"])
src = src.replace("/var/lib/libvirt/images/vb-desktop-01.qcow2", os.environ["DISK"])
src = src.replace("/var/lib/libvirt/images/vb-desktop-01-seed.iso", os.environ["SEED"])
qga = "/var/lib/libvirt/qemu/channel/target/vb-desktop-01.org.qemu.guest_agent.0"
src = src.replace(qga, os.path.join(os.environ["POOL_DIR"], os.environ["NAME"] + ".qga.sock"))
if os.environ["MODE"] == "session":
    nvram = os.path.join(os.environ["HOME"], ".config/libvirt/qemu/nvram")
    src = src.replace("/var/lib/libvirt/qemu/nvram", nvram)
    src = re.sub(
        r"<interface type='network'>.*?</interface>",
        "<interface type='user'>\n      <model type='virtio'/>\n    </interface>",
        src, flags=re.S)
open(os.environ["OUT_XML"], "w").write(src)
PY
virt-xml-validate "$XML" domain >/dev/null

echo ">>> [4/6] 定义虚拟机"
$SUDO virsh -c "$URI" undefine "$NAME" --keep-nvram >/dev/null 2>&1 || true
$SUDO virsh -c "$URI" define "$XML" >/dev/null

echo ">>> [5/6] 启动虚拟机"
$SUDO virsh -c "$URI" start "$NAME" || echo "虚拟机可能已在运行"

echo ">>> [6/6] 等待启动完成"
IP=""
for _ in $(seq 1 90); do
  IP="$($SUDO virsh -c "$URI" domifaddr "$NAME" 2>/dev/null | awk '/ipv4/{print $4}' | cut -d/ -f1 | head -1 || true)"
  [ -n "$IP" ] && break
  sleep 2
done
if [ -n "$IP" ]; then
  echo "VM $NAME 已就绪: ssh vbuser@$IP"
else
  echo "VM $NAME 已创建但暂未拿到 IP；稍后用 virsh -c $URI domifaddr $NAME 查看"
fi
echo "SPICE/VNC: $($SUDO virsh -c "$URI" domdisplay "$NAME" 2>/dev/null || true)"
