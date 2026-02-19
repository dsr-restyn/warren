#!/usr/bin/env bash
set -euo pipefail

BASE_URL="${1:?Usage: $0 <base_url> <admin_token>}"
ADMIN_TOKEN="${2:?Usage: $0 <base_url> <admin_token>}"

curl -s -X PUT "${BASE_URL}/config/commands" \
  -H "X-Admin-Token: ${ADMIN_TOKEN}" \
  -H 'Content-Type: application/json' \
  -d '{
    "actions": [
      {"label": "RUN TESTS", "prompt": "run the test suite"},
      {"label": "LINT", "prompt": "run the linter and fix any issues"},
      {"label": "DEPLOY", "prompt": "deploy to production"}
    ],
    "templates": [
      {"label": "FIX BUG", "prompt": "fix the bug in {description}"},
      {"label": "ADD FEATURE", "prompt": "implement {description}"},
      {"label": "REFACTOR", "prompt": "refactor {description}"}
    ]
  }' | python3 -m json.tool
