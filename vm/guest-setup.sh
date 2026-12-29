#!/usr/bin/env bash
# 在 Guest 内执行：确保桌面、vdagent、qemu-guest-agent 就绪。
set -euo pipefail
sudo apt-get update
sudo apt-get install -y xfce4 lightdm spice-vdagent qemu-guest-agent
sudo systemctl set-default graphical.target
sudo systemctl enable --now lightdm qemu-guest-agent spice-vdagentd
echo "guest ready: $(hostname)"
