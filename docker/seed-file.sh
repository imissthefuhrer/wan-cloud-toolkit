#!/usr/bin/env bash
set -Eeuo pipefail
root=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
source "$root/lib/common.sh"
# Wget normally logs signed CDN redirects. Keep progress and use the
# installer's error/status messages without logging redirected URLs.
wget() { command wget --quiet "$@"; }
download_model "$1" "$2"
