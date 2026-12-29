#!/usr/bin/env bash
# 通过 QEMU Guest Agent 在 Guest 内执行命令并打印输出
# 用法: scripts/guest-exec.sh <vm> <shell 命令> [libvirt URI]
set -euo pipefail
VM="${1:?vm}"; CMD="${2:?command}"; URI="${3:-qemu:///session}"
PY="$(cd "$(dirname "$0")/.." && pwd)/.venv/bin/python"

"$PY" - "$VM" "$CMD" "$URI" <<'PY'
import json, subprocess, sys, time

vm, cmd, uri = sys.argv[1], sys.argv[2], sys.argv[3]

def call(payload):
    r = subprocess.run(["virsh", "-c", uri, "qemu-agent-command", vm,
                        json.dumps(payload)], capture_output=True, text=True)
    if r.returncode != 0:
        raise SystemExit(r.stderr.strip() or r.stdout.strip())
    return json.loads(r.stdout)

res = call({"execute": "guest-exec", "arguments": {
    "path": "/bin/sh", "arg": ["-c", cmd], "capture-output": True}})
pid = res["return"]["pid"]
for _ in range(600):
    st = call({"execute": "guest-exec-status", "arguments": {"pid": pid}})["return"]
    if st.get("exited"):
        out = ""
        if "out-data" in st:
            import base64
            out += base64.b64decode(st["out-data"]).decode(errors="replace")
        if "err-data" in st:
            import base64
            out += base64.b64decode(st["err-data"]).decode(errors="replace")
        sys.stdout.write(out)
        sys.exit(st.get("exitcode", 0))
    time.sleep(0.5)
print("timeout waiting for guest command", file=sys.stderr)
sys.exit(124)
PY
