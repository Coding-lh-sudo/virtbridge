#!/usr/bin/env bash
# 安装 VirtBridge root helper（需要 sudo）
# 作用：把 /run/virtbridge.sock 提供给控制面做白名单 libvirt 写操作。
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
SUDO="${SUDO:-sudo}"

$SUDO install -m 0644 "$ROOT/deploy/virtbridge-helper.service" \
  /etc/systemd/system/virtbridge-helper.service
$SUDO systemctl daemon-reload
$SUDO systemctl enable --now virtbridge-helper.service
$SUDO systemctl --no-pager status virtbridge-helper.service | head -12
echo
echo "验证: ls -l /run/virtbridge.sock"
