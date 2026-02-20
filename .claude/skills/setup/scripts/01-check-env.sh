#!/usr/bin/env bash
set -euo pipefail

check() {
    local name="$1" cmd="$2" min_version="${3:-}"
    if command -v "$cmd" &>/dev/null; then
        version=$("$cmd" --version 2>&1 | head -1 || echo "unknown")
        echo "{\"component\":\"$name\",\"status\":\"ok\",\"version\":\"$version\"}"
    else
        echo "{\"component\":\"$name\",\"status\":\"missing\"}"
    fi
}

check "python" "python3" "3.11"
check "uv" "uv"
check "node" "node" "22"
check "docker" "docker"
check "git" "git"
