#!/usr/bin/env bash
set -euo pipefail

# Check if Warren is running by hitting health endpoint
WARREN_PORT="${WARREN_PORT:-4030}"

if curl -sf "http://localhost:$WARREN_PORT/health" >/dev/null 2>&1; then
    echo "{\"component\":\"warren\",\"status\":\"ok\"}"
else
    echo "{\"component\":\"warren\",\"status\":\"error\",\"detail\":\"Health endpoint not responding on port $WARREN_PORT\"}"
fi
