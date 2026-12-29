#!/usr/bin/env bash
# VirtBridge 端到端冒烟：登录 -> USB 策略 -> 会话/ticket -> .vv -> 快照 -> 强制断开 -> 审计
# 依赖：控制面 :8020、helper socket、VM 运行中（qemu:///session 或 system）
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
BASE="${VB_API:-http://127.0.0.1:8020}"
VM="${VB_VM:-vb-desktop-01}"
ADMIN_PW="${VB_ADMIN_PASSWORD:-admin-pass-123}"
JAR="$(mktemp)"
trap 'rm -f "$JAR"' EXIT

jq_py() { .venv/bin/python -c "import json,sys; d=json.load(sys.stdin); print(d.get('$1',''))"; }

echo "[1/7] 健康检查"
curl -fsS "$BASE/api/health"; echo

echo "[2/7] 登录 admin"
curl -fsS -c "$JAR" -X POST "$BASE/api/auth/login" \
  -H 'Content-Type: application/json' \
  -d "{\"username\":\"admin\",\"password\":\"$ADMIN_PW\"}"; echo

echo "[3/7] 资产与 USB 策略"
curl -fsS -b "$JAR" "$BASE/api/vms" | head -c 220; echo
curl -fsS -b "$JAR" "$BASE/api/policies/usb" | head -c 220; echo

echo "[4/7] 创建 SPICE 会话并消费 ticket"
R=$(curl -fsS -b "$JAR" -X POST "$BASE/api/sessions" \
  -H 'Content-Type: application/json' -d "{\"vm\":\"$VM\",\"protocol\":\"spice\"}")
SID=$(echo "$R" | jq_py id)
TICKET=$(echo "$R" | jq_py ws_url | awk -F/ '{print $NF}')
echo "session=$SID"
curl -fsS "$BASE/internal/ticket/$TICKET"; echo
# SPICE 多通道：同一 ticket 在 TTL 内可被多个通道连接复用（缓存）
CODE=$(curl -s -o /dev/null -w '%{http_code}' "$BASE/internal/ticket/$TICKET")
[ "$CODE" = "200" ] || { echo "ticket 通道复用失败: $CODE" >&2; exit 1; }
BAD=$(curl -s -o /dev/null -w '%{http_code}' "$BASE/internal/ticket/not-a-real-ticket")
[ "$BAD" = "404" ] || { echo "未知 ticket 应 404: $BAD" >&2; exit 1; }
echo "ticket multi-channel reuse=200, unknown=404 OK"

echo "[5/7] 下载 .vv"
curl -fsS -b "$JAR" "$BASE/api/sessions/$SID/viewer-vv"

echo "[6/7] 快照创建"
SNAP="snap-e2e-$(date +%s)"
curl -fsS -b "$JAR" -X POST "$BASE/api/vms/$VM/snapshots" \
  -H 'Content-Type: application/json' -d "{\"name\":\"$SNAP\",\"description\":\"e2e\"}"; echo

echo "[7/7] 强制断开 + 审计"
curl -fsS -b "$JAR" -X POST "$BASE/api/sessions/$SID/kill"; echo
curl -fsS -b "$JAR" "$BASE/api/audit?limit=8"; echo
echo "E2E PASSED"
