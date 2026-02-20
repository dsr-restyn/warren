#!/usr/bin/env bash
set -euo pipefail

# Detect OS
if [ -f /etc/os-release ]; then
    . /etc/os-release
    echo "{\"component\":\"os\",\"status\":\"ok\",\"distro\":\"$ID\",\"version\":\"$VERSION_ID\"}"
else
    echo "{\"component\":\"os\",\"status\":\"error\",\"detail\":\"Cannot detect OS\"}"
    exit 1
fi

# Install uv if missing
if ! command -v uv &>/dev/null; then
    curl -LsSf https://astral.sh/uv/install.sh | sh
    echo "{\"component\":\"uv\",\"status\":\"installed\"}"
fi

# Install project deps
cd "$(dirname "$0")/../../.." || exit 1
if [ -d server ]; then
    cd server && uv sync
    echo "{\"component\":\"warren_deps\",\"status\":\"ok\"}"
fi
