#!/usr/bin/env bash
set -euo pipefail

PROJECT_ROOT="$(cd "$(dirname "$0")/../../.." && pwd)"

# Check existing config
if [ -f "$PROJECT_ROOT/server/config.yaml" ]; then
    echo "{\"component\":\"config\",\"status\":\"ok\",\"path\":\"$PROJECT_ROOT/server/config.yaml\"}"
else
    echo "{\"component\":\"config\",\"status\":\"missing\",\"path\":\"$PROJECT_ROOT/server/config.yaml\"}"
fi

# Check .env
if [ -f "$PROJECT_ROOT/server/.env" ]; then
    echo "{\"component\":\"env\",\"status\":\"ok\"}"
else
    echo "{\"component\":\"env\",\"status\":\"missing\"}"
fi
