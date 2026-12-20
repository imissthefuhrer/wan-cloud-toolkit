#!/usr/bin/env bash
set -Eeuo pipefail
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
source "$SCRIPT_DIR/../lib/common.sh"
export UV_PYTHON_INSTALL_DIR=/workspace/wan-python
install_root=/workspace
if [[ ${1:-} == --image-build && $# == 1 ]]; then
    install_root=/opt/wan
    export UV_PYTHON_INSTALL_DIR="$install_root/wan-python"
elif (( $# )); then
    exit 2
fi
export UV_INSTALL_DIR="$install_root/wan-tools"
export UV_CACHE_DIR="$install_root/wan-cache/uv"
mkdir -p "$UV_INSTALL_DIR" "$UV_CACHE_DIR"
if [[ ! -x "$UV_INSTALL_DIR/uv" ]]; then
    log_info "Installing uv on the persistent volume"
    curl --fail --silent --show-error --location https://astral.sh/uv/install.sh | sh
fi
"$UV_INSTALL_DIR/uv" python install --no-bin 3.11
PYTHON=$("$UV_INSTALL_DIR/uv" python find --managed-python 3.11)
"$PYTHON" "$SCRIPT_DIR/../tools/check_persistent_python.py" "$UV_PYTHON_INSTALL_DIR" --headers
"$PYTHON" "$SCRIPT_DIR/../tools/check_python_headers.py"
"$PYTHON" -c 'import sys; assert sys.version_info[:2] == (3, 11); print("Managed Python:", sys.executable)'
# Report unresolved interpreter libraries on the installation template.
if ! command -v ldd >/dev/null 2>&1; then
    log_error "ldd is required to inspect interpreter native libraries."
    exit 1
fi
NATIVE_LIBS=$(ldd "$(readlink -f "$PYTHON")")
printf '%s\n' "$NATIVE_LIBS"
if [[ "$NATIVE_LIBS" == *"not found"* ]]; then
    log_error "Persistent Python has unresolved native libraries."
    exit 1
fi
"$PYTHON" -c 'import ssl, sqlite3, ctypes, bz2, lzma, zlib; print("Standard native modules load successfully")'
