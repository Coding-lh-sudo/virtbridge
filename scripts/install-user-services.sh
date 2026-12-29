#!/usr/bin/env bash
# 安装用户级 systemd 单元（不需要 sudo）：virtbridge-api / virtbridge-proxy
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
UNIT_DIR="$HOME/.config/systemd/user"
mkdir -p "$UNIT_DIR" "$ROOT/var/noweb"

install -m 0644 "$ROOT/deploy/virtbridge-api.service" "$UNIT_DIR/"
install -m 0644 "$ROOT/deploy/virtbridge-proxy.service" "$UNIT_DIR/"
systemctl --user daemon-reload
systemctl --user enable --now virtbridge-api.service virtbridge-proxy.service
systemctl --user --no-pager status virtbridge-api.service virtbridge-proxy.service | head -20
