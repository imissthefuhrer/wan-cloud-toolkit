#!/usr/bin/env bash

set -Eeuo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
source "$SCRIPT_DIR/../lib/common.sh"

COMFY_DIR="${COMFY_DIR:-/workspace/ComfyUI}"

install_root=/workspace
if [[ ${1:-} == --image-build && $# == 1 ]]; then
    install_root=/opt/wan
elif (( $# )); then
    exit 2
fi
if [[ $install_root == /opt/wan ]]; then COMFY_DIR="$install_root/ComfyUI"; fi

COMFY_REPO="https://github.com/Comfy-Org/ComfyUI.git"
COMFY_COMMIT="5d4cc3ba1b412b9acacd37fd23d59e0e1654f83c"

PYTORCH_VERSION="2.4.1"
TORCHVISION_VERSION="0.19.1"
TORCHAUDIO_VERSION="2.4.1"

PYTORCH_INDEX="https://download.pytorch.org/whl/cu124"

banner

########################################
# Verify Python 3.11
########################################

export UV_PYTHON_INSTALL_DIR="$install_root/wan-python"
UV="$install_root/wan-tools/uv"
if [[ ! -x "$UV" ]]; then
    log_error "Persistent uv not found; run install/python.sh first."
    exit 1
fi
BASE_PYTHON=$("$UV" python find --managed-python 3.11)
log_info "Using persistent Python: $BASE_PYTHON"

########################################
# Clone ComfyUI
########################################

if [[ -d "$COMFY_DIR/.git" ]]; then

    log_info "ComfyUI repository already exists."

else

    log_info "Cloning ComfyUI..."

    if [[ $install_root == /opt/wan ]]; then
        git init -q "$COMFY_DIR"
        git -C "$COMFY_DIR" remote add origin "$COMFY_REPO"
    else
        git clone "$COMFY_REPO" "$COMFY_DIR"
    fi

fi

########################################
# Fetch exact revision
########################################

log_info "Fetching ComfyUI tags..."

require_clean_checkout "$COMFY_DIR"
if [[ $install_root == /opt/wan ]]; then
    git -C "$COMFY_DIR" fetch --depth=1 origin "$COMFY_COMMIT"
else
    git -C "$COMFY_DIR" fetch --tags
fi

log_info "Checking out ComfyUI 0.3.46..."

git -C "$COMFY_DIR" checkout --detach "$COMFY_COMMIT"

ACTUAL_COMMIT="$(git -C "$COMFY_DIR" rev-parse HEAD)"

if [[ "$ACTUAL_COMMIT" != "$COMFY_COMMIT" ]]; then

    log_error "ComfyUI commit verification failed."
    log_error "Expected: $COMFY_COMMIT"
    log_error "Actual:   $ACTUAL_COMMIT"

    exit 1

fi

log_success "ComfyUI pinned to 0.3.46."
log_success "Commit: $ACTUAL_COMMIT"

########################################
# Python virtual environment
########################################

if [[ ! -x "$COMFY_DIR/venv/bin/python" ]]; then

    log_info "Creating ComfyUI Python 3.11 virtual environment..."

    "$BASE_PYTHON" -m venv "$COMFY_DIR/venv"

else

    log_success "ComfyUI virtual environment already exists."

fi

PYTHON="$COMFY_DIR/venv/bin/python"

########################################
# Verify venv Python
########################################

VENV_VERSION="$(
    "$PYTHON" -c \
    'import sys; print(".".join(map(str, sys.version_info[:3])))'
)"

VENV_MAJOR_MINOR="$(
    "$PYTHON" -c \
    'import sys; print(".".join(map(str, sys.version_info[:2])))'
)"

if [[ "$VENV_MAJOR_MINOR" != "3.11" ]]; then

    log_error "ComfyUI venv is using Python $VENV_VERSION."
    log_error "Python 3.11 is required."

    exit 1

fi

"$PYTHON" "$SCRIPT_DIR/../tools/check_persistent_python.py" "$UV_PYTHON_INSTALL_DIR" --venv --headers
log_success "ComfyUI venv uses Python $VENV_VERSION."
"$PYTHON" "$SCRIPT_DIR/../tools/check_python_headers.py"

########################################
# Upgrade packaging tools
########################################

log_info "Updating pip/setuptools/wheel..."

"$PYTHON" -m pip install \
    --upgrade \
    pip \
    setuptools \
    wheel

########################################
# Install exact PyTorch CUDA 12.4 stack
########################################

log_info "Installing pinned PyTorch CUDA 12.4 stack..."

"$PYTHON" -m pip install \
    --index-url "$PYTORCH_INDEX" \
    "torch==${PYTORCH_VERSION}+cu124" \
    "torchvision==${TORCHVISION_VERSION}+cu124" \
    "torchaudio==${TORCHAUDIO_VERSION}+cu124"

########################################
# Create dependency constraints
########################################

CONSTRAINTS_FILE="$COMFY_DIR/wan-cloud-constraints.txt"

"$PYTHON" "$SCRIPT_DIR/../tools/protect_stack.py" capture "$CONSTRAINTS_FILE"
use_wan_constraints "$CONSTRAINTS_FILE"

log_success "PyTorch constraints created."

########################################
# Install ComfyUI requirements
########################################

if [[ ! -f "$COMFY_DIR/requirements.txt" ]]; then

    log_error "ComfyUI requirements.txt not found."

    exit 1

fi

log_info "Installing ComfyUI 0.3.46 requirements..."

"$PYTHON" -m pip install \
    -r "$COMFY_DIR/requirements.txt" \
    -c "$PIP_CONSTRAINT"

"$PYTHON" "$SCRIPT_DIR/../tools/protect_stack.py" check "$CONSTRAINTS_FILE"

########################################
# Verify PyTorch
########################################

log_info "Verifying PyTorch/CUDA..."

"$PYTHON" - "$install_root" <<'PY'
import sys
import torch
import torchvision
import torchaudio

EXPECTED_TORCH = "2.4.1+cu124"
EXPECTED_TORCHVISION = "0.19.1+cu124"
EXPECTED_TORCHAUDIO = "2.4.1+cu124"

print(f"Python:       {sys.version.split()[0]}")
print(f"PyTorch:      {torch.__version__}")
print(f"Torchvision:  {torchvision.__version__}")
print(f"Torchaudio:   {torchaudio.__version__}")
print(f"CUDA runtime: {torch.version.cuda}")
print(f"CUDA available: {torch.cuda.is_available()}")

if torch.__version__ != EXPECTED_TORCH:
    raise SystemExit(
        f"Wrong PyTorch version. Expected {EXPECTED_TORCH}, "
        f"got {torch.__version__}"
    )

if torchvision.__version__ != EXPECTED_TORCHVISION:
    raise SystemExit(
        f"Wrong torchvision version. Expected {EXPECTED_TORCHVISION}, "
        f"got {torchvision.__version__}"
    )

if torchaudio.__version__ != EXPECTED_TORCHAUDIO:
    raise SystemExit(
        f"Wrong torchaudio version. Expected {EXPECTED_TORCHAUDIO}, "
        f"got {torchaudio.__version__}"
    )

if sys.argv[1] == "/opt/wan":
    print("Image build: GPU execution checks deferred")
    raise SystemExit(0)

if not torch.cuda.is_available():
    raise SystemExit("CUDA is not available to PyTorch.")

gpu = torch.cuda.get_device_name(0)

vram = (
    torch.cuda.get_device_properties(0).total_memory
    / (1024 ** 3)
)

print(f"GPU:          {gpu}")
print(f"VRAM:         {vram:.1f} GB")
PY

########################################
# Verify ComfyUI
########################################

if [[ ! -f "$COMFY_DIR/main.py" ]]; then

    log_error "ComfyUI installation appears incomplete."

    exit 1

fi

log_success "ComfyUI installation complete."

echo
echo "ComfyUI:"
echo "  Version: 0.3.46"
echo "  Commit:  $ACTUAL_COMMIT"
echo "  Path:    $COMFY_DIR"
echo "  Python:  $VENV_VERSION"
echo
echo "PyTorch:"
echo "  Version:    $PYTORCH_VERSION"
echo "  CUDA wheel: cu124"
echo "  Torchvision: $TORCHVISION_VERSION"
echo "  Torchaudio:  $TORCHAUDIO_VERSION"
echo
