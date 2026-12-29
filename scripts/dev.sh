#!/usr/bin/env bash
# 本地开发一键启动（无需 sudo，需先有 .venv 与 Redis 可选）
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

export PYTHONPATH="$ROOT/backend"
export VB_DATA_DIR="${VB_DATA_DIR:-$ROOT/var}"
export VB_STORE="${VB_STORE:-memory}"
mkdir -p "$VB_DATA_DIR"

echo "[1/2] 启动 FastAPI 控制面 :8080 (VB_STORE=$VB_STORE)"
.venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8080 &
API_PID=$!

echo "[2/2] 启动 websockify :6080 (token 回调仅本机)"
if command -v .venv/bin/websockify >/dev/null 2>&1; then
  .venv/bin/websockify 127.0.0.1:6080 \
    --token-plugin=JSONTokenApi \
    --token-source=http://127.0.0.1:8080/internal/ticket/%s &
  WS_PID=$!
else
  echo "未安装 websockify，跳过（.venv/bin/websockify 不存在）"
  WS_PID=""
fi

trap 'kill $API_PID ${WS_PID:-} 2>/dev/null || true' EXIT
wait
