#!/usr/bin/env bash

set -Eeuo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
source "$SCRIPT_DIR/lib/common.sh"

COMFY_DIR="${COMFY_DIR:-/workspace/ComfyUI}"
PORT="${COMFY_PORT:-8888}"

case "${1:-}" in
    ""|--full) ;;
    *) log_error "Usage: $0 [--full]"; exit 1 ;;
esac
if [[ $# -gt 1 ]]; then log_error "Usage: $0 [--full]"; exit 1; fi
if ! findmnt -rn -M /workspace >/dev/null; then
    log_error "No filesystem mounted at /workspace; verify the network volume."
    exit 1
fi
export XDG_CACHE_HOME=/workspace/wan-cache
export TORCH_HOME=/workspace/wan-cache/torch
export HF_HOME=/workspace/wan-cache/huggingface
export TRITON_CACHE_DIR=/workspace/wan-cache/triton
export CUPY_CACHE_DIR=/workspace/wan-cache/cupy
export CUDA_CACHE_PATH=/workspace/wan-cache/cuda

banner

########################################
# Basic checks
########################################

if [[ ! -d "$COMFY_DIR" ]]; then
    log_error "ComfyUI not found at $COMFY_DIR"
    log_error "Run ./bootstrap.sh first."
    exit 1
fi

PYTHON="$COMFY_DIR/venv/bin/python"

if [[ ! -x "$PYTHON" ]]; then
    log_error "ComfyUI Python environment not found."
    log_error "Run ./bootstrap.sh first."
    exit 1
fi

########################################
# Installation verification
########################################

for command in cc c++ make ffmpeg ldd; do
    if ! command -v "$command" >/dev/null 2>&1; then
        log_error "Required template tool missing: $command"
        exit 1
    fi
done
NATIVE_LIBS=$(ldd "$(readlink -f "$PYTHON")")
if [[ "$NATIVE_LIBS" == *"not found"* ]]; then
    log_error "Python native library missing: $NATIVE_LIBS"
    exit 1
fi
"$PYTHON" "$SCRIPT_DIR/tools/check_persistent_python.py" /workspace/wan-python --venv
"$PYTHON" -c 'import ssl, sqlite3, ctypes, bz2, lzma, zlib; import torch; assert torch.cuda.is_available(), "PyTorch cannot access an NVIDIA GPU"; print("GPU:", torch.cuda.get_device_name(0))'
"$PYTHON" "$SCRIPT_DIR/tools/start_comfyui.py" --directory "$COMFY_DIR" --port "$PORT" --preflight

########################################
# Start ComfyUI
########################################

echo
log_info "Starting ComfyUI..."
log_info "ComfyUI directory: $COMFY_DIR"
log_info "Listening on:      0.0.0.0:${PORT}"
log_info "RunPod proxy port: ${PORT}"
echo

exec "$PYTHON" "$SCRIPT_DIR/tools/start_comfyui.py" \
    --directory "$COMFY_DIR" --port "$PORT" \
    --timeout "${COMFY_START_TIMEOUT:-300}" \
    --log-dir "${COMFY_LOG_DIR:-/workspace/wan-cloud-logs}"
