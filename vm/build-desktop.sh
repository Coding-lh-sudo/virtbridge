#!/usr/bin/env bash
# 创建并启动 VirtBridge 演示桌面虚拟机 vb-desktop-01。
# 需要 sudo（写入 /var/lib/libvirt/images 并调用 virsh）。
set -euo pipefail

NAME="vb-desktop-01"
DIR="$(cd "$(dirname "$0")" && pwd)"
ROOT="$(cd "$DIR/.." && pwd)"

BASE_IMG="${BASE_IMG:-/var/lib/libvirt/images/_base/base-ubuntu-26.04.qcow2}"
POOL_DIR="${POOL_DIR:-/var/lib/libvirt/images}"
DISK="$POOL_DIR/$NAME.qcow2"
SEED="$POOL_DIR/$NAME-seed.iso"
WORK="$ROOT/build/$NAME"
UUID_SEED="$(cat /proc/sys/kernel/random/uuid)"

: "${VB_GUEST_PASSWORD:?请先设置 VB_GUEST_PASSWORD（Guest 用户 vbuser 的密码）}"
SSH_PUB="${SSH_PUB:-$HOME/.ssh/id_ed25519.pub}"
SUDO="${SUDO:-sudo}"

[ -f "$BASE_IMG" ] || { echo "基础镜像不存在: $BASE_IMG" >&2; exit 1; }
[ -f "$SSH_PUB" ] || { echo "SSH 公钥不存在: $SSH_PUB" >&2; exit 1; }

echo ">>> [1/5] 创建差分盘 $DISK"
$SUDO mkdir -p "$POOL_DIR"
if $SUDO test -e "$DISK"; then
  echo "差分盘已存在，跳过创建"
else
  $SUDO qemu-img create -f qcow2 -b "$BASE_IMG" -F qcow2 "$DISK" 30G
  $SUDO chmod 644 "$DISK"
fi

echo ">>> [2/5] 生成 cloud-init seed"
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
package_update: true
packages:
  - xfce4
  - lightdm
  - spice-vdagent
  - qemu-guest-agent
runcmd:
  - [systemctl, set-default, graphical.target]
  - [systemctl, enable, --now, lightdm]
  - [systemctl, enable, --now, qemu-guest-agent]
  - [systemctl, enable, --now, spice-vdagentd]
EOF
cat > "$WORK/meta-data" <<EOF
instance-id: $UUID_SEED
local-hostname: $NAME
EOF
cloud-localds "$WORK/seed.iso" "$WORK/user-data" "$WORK/meta-data"
$SUDO install -m644 "$WORK/seed.iso" "$SEED"

echo ">>> [3/5] 定义并启动虚拟机"
$SUDO virsh define "$DIR/$NAME.xml" >/dev/null
$SUDO virsh start "$NAME" || echo "虚拟机可能已在运行"

echo ">>> [4/5] 等待 IP"
IP=""
for _ in $(seq 1 90); do
  IP="$($SUDO virsh domifaddr "$NAME" 2>/dev/null | awk '/ipv4/{print $4}' | cut -d/ -f1 | head -1 || true)"
  [ -n "$IP" ] && break
  sleep 2
done

echo ">>> [5/5] 完成"
if [ -n "$IP" ]; then
  echo "VM $NAME 已就绪: ssh vbuser@$IP"
else
  echo "VM $NAME 已创建但暂未拿到 IP；稍后用 virsh domifaddr $NAME 查看"
fi
echo "SPICE/VNC 端口: $($SUDO virsh domdisplay "$NAME" 2>/dev/null || true)"
