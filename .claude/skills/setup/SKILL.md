---
name: setup
description: Deploy Warren on a VPS with AI-guided setup. Checks environment, installs dependencies, configures services, and verifies end-to-end.
---

# Warren Setup

Deploy Warren to a Linux VPS. This skill guides you through the full process,
fixing problems as they arise.

**Principle:** Fix it. Don't tell the user to go fix it themselves — unless it
genuinely requires their manual action (API keys, domain config).

## Prerequisites

Before starting, ask the user for:
- Target VPS hostname or confirm we're running on the target machine
- Whether they use Dokploy, systemd, or docker-compose for deployment
- Their Anthropic API key (if not already set)

## Step 1: Check Environment

Run `bash .claude/skills/setup/scripts/01-check-env.sh` and parse the JSON
output. For each component:

- **ok**: Move on
- **missing**: Install it (see Step 2)
- **outdated**: Upgrade it

Required components: Python 3.11+, uv, Node.js 22+, Docker, git

## Step 2: Install Dependencies

Run `bash .claude/skills/setup/scripts/02-install-deps.sh` for any missing
components. If a package manager isn't available, install the appropriate one
first.

Then install Warren's Python dependencies:
```
cd server && uv sync
```

## Step 3: Configure

Run `bash .claude/skills/setup/scripts/03-configure.sh` to check for existing
configuration. Then:

1. **config.yaml** — Create or update with repo paths. Ask the user which
   repos they want Warren to manage.
2. **.env** — Set `WARREN_ADMIN_TOKEN` and `WARREN_INTERNAL_SECRET` (generate
   if not set), and `WARREN_BACKEND` (`websocket` or `orca`).
3. **Deployment** — Based on their deployment method:
   - Dokploy: guide service creation, volume mounts, env vars
   - systemd: create service unit file
   - docker-compose: create compose.yaml

## Step 4: Verify

Run `bash .claude/skills/setup/scripts/04-verify.sh` and parse the JSON
output. For each component:

- **ok**: Report success
- **error**: Diagnose and fix, then re-run verification

Required checks: Warren starts, health endpoint responds, config loads, at
least one repo is accessible.

## Troubleshooting

If any step fails:
1. Read the error output carefully
2. Check common causes (permissions, ports in use, missing env vars)
3. Fix the issue
4. Re-run the failing step
5. If stuck after 2 attempts, ask the user for help
