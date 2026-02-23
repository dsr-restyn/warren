# Weekly Security Audit Report

**Date:** 2026-02-23
**Auditor:** Warren Automated Security Scanner
**Scope:** Warren server (Python/FastAPI) + NanoClaw orchestrator & agent runner (TypeScript/Node.js)
**Repositories:** `dsr-restyn/warren`, `dsr-restyn/nanoclaw` (submodule)

---

## Executive Summary

This audit reviewed the full Warren + NanoClaw stack for security vulnerabilities across authentication, input validation, secrets management, container security, network security, and data privacy. The overall security posture is **good** with several well-designed security patterns (mount allowlist, per-group IPC namespacing, secret sanitization in Bash hooks, timing-safe token comparison). However, there are areas requiring attention, particularly around Docker socket access, the entrypoint secret-on-disk window, and missing rate limiting.

**Finding Counts:** 3 HIGH, 6 MEDIUM, 5 LOW, 5 INFO

---

## Findings

### HIGH Severity

#### HIGH-1: Docker Socket Mounted into Orchestrator Container

**File:** `docker-compose.yml:44`
```yaml
volumes:
  - /var/run/docker.sock:/var/run/docker.sock
```

**Risk:** The NanoClaw orchestrator container has full access to the Docker socket, which is equivalent to root access on the host. Any code execution vulnerability in the orchestrator could lead to full host compromise. This is a known and accepted architectural requirement for spawning agent containers, but it concentrates trust in the orchestrator process.

**Mitigation Status:** Partially mitigated - agent containers do NOT receive the Docker socket, and the orchestrator runs a minimal set of operations. However, any RCE in the orchestrator (e.g., via a malformed IPC message) would be critical.

**Recommendation:**
- Consider using Docker's `--userns-remap` to limit the blast radius
- Explore rootless Docker or Podman as alternatives
- Add AppArmor/seccomp profiles to the orchestrator container
- Monitor Docker socket API calls with audit logging

---

#### HIGH-2: Entrypoint Writes Secrets to Disk Temporarily

**File:** `nanoclaw/container/entrypoint.sh:15-16`
```bash
cat > /tmp/input.json
node "$DIST/index.js" < /tmp/input.json
```

**File:** `nanoclaw/container/agent-runner/src/index.ts:554-555`
```typescript
// Delete the temp file the entrypoint wrote — it contains secrets
try { fs.unlinkSync('/tmp/input.json'); } catch { /* may not exist */ }
```

**Risk:** The container entrypoint writes the full stdin (including API keys and tokens) to `/tmp/input.json` before the agent runner reads it. While the agent runner deletes the file immediately, there is a race condition window where:
1. Another process in the container could read the file
2. If the agent runner crashes before deletion, secrets persist on disk
3. Container filesystem layers could capture the file in certain Docker storage drivers

**Recommendation:**
- Pipe stdin directly to node without intermediate file: `exec node "$DIST/index.js"` (this already receives stdin)
- If the temp file is needed for the tsc compilation step, use a file descriptor or named pipe instead
- Set restrictive permissions (`chmod 600`) on the temp file immediately after creation

---

#### HIGH-3: Agent Containers Run with `bypassPermissions` and `allowDangerouslySkipPermissions`

**File:** `nanoclaw/container/agent-runner/src/index.ts:485-486`
```typescript
permissionMode: 'bypassPermissions',
allowDangerouslySkipPermissions: true,
```

**Risk:** Agent containers run the Claude SDK with all permission checks disabled. This is by design (agents need autonomy), but means any prompt injection or jailbreak in user messages could lead to arbitrary file writes, network access, and command execution within the container. The container boundary is the only security layer.

**Mitigation Status:** Partially mitigated by:
- Container isolation (non-root user, ephemeral containers with `--rm`)
- Mount security allowlist prevents mounting sensitive host paths
- Bash hook strips secret env vars from subprocess environments
- Per-group IPC namespacing prevents cross-group escalation

**Recommendation:**
- Consider adding network restrictions to agent containers (`--network none` or custom network with egress filtering)
- Add resource limits (`--memory`, `--cpus`, `--pids-limit`) to prevent DoS
- Consider `--read-only` filesystem with specific writable tmpfs mounts
- Monitor and log all container operations for anomaly detection

---

### MEDIUM Severity

#### MED-1: No Rate Limiting on API Endpoints

**File:** `server/src/warren/app.py` (entire file)

**Risk:** The Warren FastAPI server has no rate limiting on any endpoint, including:
- `/pair/confirm` - pairing token brute-force
- `/sessions` - session creation (resource exhaustion)
- `/sessions/{id}/msg` - message sending (cost amplification via API calls)
- `/admin/login` - admin token brute-force

While device tokens are 256-bit (infeasible to brute-force), pairing tokens with a 5-minute window and the admin login form could be targeted.

**Recommendation:**
- Add rate limiting middleware (e.g., `slowapi` for FastAPI)
- Implement exponential backoff on failed auth attempts
- Add account lockout after N failed admin login attempts

---

#### MED-2: WebSocket Voice Handler Accepts Without Origin Check

**File:** `server/src/warren/voice.py:50-51`
```python
await ws.accept()
```

**Risk:** The WebSocket endpoint at `/` and `/ws/voice` accepts connections without checking the Origin header. This could allow cross-site WebSocket hijacking (CSWSH) if an attacker lures a victim to a malicious page while they have an active session.

**Mitigation Status:** Partially mitigated by device token validation during handshake (line 88). However, the connection is accepted before auth, consuming server resources.

**Recommendation:**
- Validate Origin header before `ws.accept()`
- Add configurable allowed origins list
- Add connection rate limiting per IP
- Consider rejecting connections before accept if initial auth fails

---

#### MED-3: Container Name Injection via Group Folder Name

**File:** `nanoclaw/src/container-runner.ts:304-305`
```typescript
const safeName = group.folder.replace(/[^a-zA-Z0-9-]/g, '-');
const containerName = `nanoclaw-${safeName}-${Date.now()}`;
```

**File:** `nanoclaw/src/container-runtime.ts:18-19`
```typescript
export function stopContainer(name: string): string {
  return `${CONTAINER_RUNTIME_BIN} stop ${name}`;
}
```

**Risk:** While the `safeName` sanitization in `container-runner.ts` strips most special characters, the `stopContainer` function passes the container name directly into a shell command string used with `exec()`. If a container name could be crafted to contain shell metacharacters (unlikely with current sanitization but fragile), it could lead to command injection.

**Recommendation:**
- Use `execFile` instead of `exec` for `stopContainer` to avoid shell interpretation:
  ```typescript
  export function stopContainer(name: string): string[] {
    return [CONTAINER_RUNTIME_BIN, 'stop', name];
  }
  ```
- Apply the same pattern to `cleanupOrphans()` which also uses `execSync` with string interpolation

---

#### MED-4: IPC File-Based Communication Lacks Integrity Verification

**Files:**
- `nanoclaw/src/ipc.ts` (entire file)
- `nanoclaw/container/agent-runner/src/ipc-mcp-stdio.ts:23-35`
- `server/src/warren/ipc.py` (entire file)

**Risk:** The IPC mechanism between Warren, NanoClaw, and agent containers relies on JSON files written to shared directories. While per-group namespacing provides isolation, there is no integrity verification (HMAC/signatures) on IPC messages. If an agent container gains write access to another group's IPC directory (e.g., via symlink attack or mount misconfiguration), it could:
- Send messages as another group
- Schedule tasks for another group
- Register new groups (if it writes to the main group's directory)

**Mitigation Status:** Well-mitigated by:
- Per-group IPC directories with authorization checks in `ipc.ts`
- Identity derived from directory path (not message content)
- Mount security preventing cross-group path access

**Recommendation:**
- Add HMAC signatures to IPC messages using a per-group shared secret
- Validate file ownership (uid/gid) before processing IPC files
- Consider switching to Unix domain sockets or a proper message queue for IPC

---

#### MED-5: Device Token in URL Query Parameter

**File:** `server/src/warren/app.py:182`
```python
token = request.query_params.get("token")
```

**File:** `server/src/warren/auth.py:73`
```python
creation_url = f"{server_url}/creation/?token={device_token}"
```

**Risk:** Device tokens are accepted via URL query parameters for EventSource (SSE) and Creation QR code URLs. Tokens in URLs can be:
- Logged by web servers, proxies, and CDNs
- Leaked via Referer headers
- Stored in browser history
- Visible in server access logs

**Mitigation Status:** This is a known limitation of the SSE protocol which doesn't support custom headers from EventSource API.

**Recommendation:**
- For SSE, consider using a short-lived session token exchanged via POST (with device token in header) before opening the EventSource connection
- Ensure reverse proxy (Cloudflare/nginx) is configured to strip tokens from access logs
- Set `Referrer-Policy: no-referrer` header on creation pages
- Consider token rotation: issue time-limited JWT from the permanent device token

---

#### MED-6: Unvalidated `config` Object in `update_config` IPC Handler

**File:** `nanoclaw/src/ipc.ts:431-448`
```typescript
case 'update_config': {
    const warrenChannel = deps.channels.find(c => c.updateConfig);
    // ...
    await warrenChannel.updateConfig(data.config);
```

**Risk:** The `update_config` IPC message passes the `config` object directly to the Warren channel's `updateConfig` method without schema validation. A malicious agent could craft a config update that modifies unexpected fields (e.g., `backend_config` settings, or inject YAML that alters server behavior).

**Recommendation:**
- Add a Zod/JSON schema validation for the config object before forwarding
- Whitelist specific allowed config fields (commands, workflows, timeouts)
- Reject config updates that modify security-sensitive fields (backend_config, repos)

---

### LOW Severity

#### LOW-1: Expired Pairing Tokens Not Cleaned Up

**File:** `server/src/warren/db.py:186-204`

**Risk:** Expired and consumed pairing tokens remain in the database indefinitely. While this has no direct security impact, it increases database size and makes forensic analysis harder.

**Recommendation:**
- Add a periodic cleanup job to delete expired pairing tokens
- Add a TTL-based cleanup in the lifecycle loop

---

#### LOW-2: Container Log Files May Contain Sensitive Input

**File:** `nanoclaw/src/container-runner.ts:526-528`
```typescript
if (isVerbose || isError) {
    logLines.push(
      `=== Input ===`,
      JSON.stringify(input, null, 2),
```

**Risk:** When logging is verbose or on error, the full container input (including prompt text) is written to log files. While secrets are deleted from the input object before logging (line 350-351), user messages may contain sensitive information (PII, credentials shared in chat).

**Recommendation:**
- Truncate prompt text in logs to a maximum length
- Add log rotation and automatic cleanup for container logs
- Consider encrypting log files at rest

---

#### LOW-3: SSH Key Mounted Read-Only but Still Accessible

**File:** `docker-compose.yml:10-11`
```yaml
- /home/deploy/.ssh:/home/appuser/.ssh:ro
- /home/deploy/.gitconfig:/home/appuser/.gitconfig:ro
```

**Risk:** The deploy user's SSH keys are mounted into the Warren container (read-only). While this is needed for git operations, any code execution vulnerability in the Warren server could allow reading the private SSH key.

**Recommendation:**
- Use SSH agent forwarding instead of mounting keys directly
- Use deploy tokens (HTTPS) instead of SSH keys where possible
- Consider a separate git-fetch sidecar container with minimal access

---

#### LOW-4: Admin Cookie Does Not Use `__Host-` Prefix

**File:** `server/src/warren/app.py:239-246`
```python
response.set_cookie(
    key="warren_admin",
    value=token,
    httponly=True,
    secure=True,
    samesite="strict",
    max_age=86400,
)
```

**Risk:** The admin cookie uses good settings (httponly, secure, samesite=strict) but doesn't use the `__Host-` prefix which provides additional protections against subdomain attacks and ensures the cookie is only set on the exact host with Secure flag.

**Recommendation:**
- Rename cookie to `__Host-warren_admin` and add `path="/"`:
  ```python
  key="__Host-warren_admin",
  path="/",
  ```

---

#### LOW-5: `stopContainer` Uses Shell Command String

**File:** `nanoclaw/src/container-runtime.ts:18-19`
```typescript
export function stopContainer(name: string): string {
  return `${CONTAINER_RUNTIME_BIN} stop ${name}`;
}
```

**Risk:** `stopContainer` returns a shell command string that is later passed to `exec()`. While container names are sanitized at creation time, this pattern is fragile. Any changes to the sanitization logic could introduce command injection.

**Recommendation:**
- Refactor to use `execFile` with an array of arguments instead of shell string interpolation
- Apply the same pattern to `cleanupOrphans()`

---

### INFO

#### INFO-1: Well-Designed Secrets Management

**Files:**
- `nanoclaw/src/env.ts` - Secrets read from file, NOT loaded into `process.env`
- `nanoclaw/src/container-runner.ts:346-351` - Secrets passed via stdin, deleted from input before logging
- `nanoclaw/container/agent-runner/src/index.ts:197-218` - Bash hook strips secret env vars from subprocesses
- `nanoclaw/container/agent-runner/src/index.ts:567-572` - Secrets only injected into SDK env, not `process.env`

**Assessment:** The secrets management architecture is well-designed with defense-in-depth. Secrets are:
1. Read from `.env` file without polluting `process.env`
2. Passed to containers via stdin (not env vars or mounted files)
3. Stripped from Bash subprocess environments via SDK hook
4. Deleted from the input object before logging

---

#### INFO-2: Mount Security Allowlist System

**File:** `nanoclaw/src/mount-security.ts` (entire file)

**Assessment:** The mount allowlist system is well-designed:
- Config stored outside project root (can't be modified by agents)
- Default blocked patterns for sensitive paths (.ssh, .aws, .env, etc.)
- Symlink resolution via `realpathSync` prevents symlink bypass
- Path traversal prevention on container paths
- Non-main groups forced to read-only mounts
- Allowlist loaded and cached at process startup

---

#### INFO-3: Per-Group IPC Namespacing

**Files:**
- `nanoclaw/src/container-runner.ts:206-216` - Separate IPC directories per group
- `nanoclaw/src/ipc.ts:77-78` - Identity derived from directory path

**Assessment:** The IPC system correctly isolates groups by using the filesystem directory as the identity source. Authorization checks verify that non-main groups can only write to their own directories.

---

#### INFO-4: Timing-Safe Token Comparison

**File:** `server/src/warren/app.py:208, 236, 707`
```python
secrets.compare_digest(provided, admin_token)
secrets.compare_digest(provided, internal_secret)
```

**Assessment:** Admin token and internal secret comparisons use `secrets.compare_digest()`, which is constant-time and prevents timing attacks. Device token validation uses database lookup which is inherently variable-time but the token space (256-bit) makes brute-force infeasible.

---

#### INFO-5: Container Security Practices

**File:** `nanoclaw/container/Dockerfile:59-62`
```dockerfile
RUN chown -R node:node /workspace && chmod 777 /home/node
USER node
```

**Assessment:** Agent containers run as non-root (`USER node`), use ephemeral containers (`--rm` flag), and have proper workspace directory ownership. The orchestrator runs host UID mapping when appropriate.

---

## Dependency Analysis

### NanoClaw (Node.js)

| Package | Version | Notes |
|---------|---------|-------|
| `better-sqlite3` | ^11.8.1 | No known CVEs. Well-maintained. |
| `@anthropic-ai/claude-agent-sdk` | latest | Review pinning strategy |
| `pino` / `pino-pretty` | ^9.6.0 / ^13.0.0 | No known CVEs |
| `cron-parser` (via `cron-expression-parser`) | ^5.0.4 | No known CVEs |
| `@modelcontextprotocol/sdk` | ^1.11.0 | Relatively new ecosystem - monitor for advisories |
| `zod` | ^3.24.2 | No known CVEs |

**Recommendation:** Run `npm audit` regularly and pin exact versions in production. Consider using `npm audit --audit-level=moderate` in CI.

### Warren (Python)

| Package | Version | Notes |
|---------|---------|-------|
| `fastapi` | Latest | Actively maintained, generally secure |
| `aiosqlite` | Latest | No known CVEs |
| `pydantic` / `pydantic-settings` | v2 | No known CVEs |
| `qrcode` | Latest | Low-risk utility |
| `pyyaml` | Latest | Uses `yaml.safe_load()` - good |
| `sse-starlette` | Latest | No known CVEs |

**Recommendation:** Lock dependency versions in `uv.lock`. Run `uv pip audit` or `safety check` regularly.

---

## Architecture Security Overview

```
                    +------------------+
                    |   Cloudflare     |  TLS termination
                    +--------+---------+
                             |
                    +--------+---------+
                    | Warren (FastAPI) |  Auth: device tokens, admin tokens
                    | Port 4030        |  Internal: shared secret
                    +--------+---------+
                             |
                    IPC (files) + HTTP callback
                             |
                    +--------+---------+
                    | NanoClaw         |  Docker socket access
                    | Orchestrator     |  Mount allowlist validation
                    +--------+---------+
                             |
                    Docker spawn (stdin for secrets)
                             |
                    +--------+---------+
                    | Agent Container  |  Non-root, ephemeral
                    | (nanoclaw-agent) |  bypassPermissions
                    +------------------+  Bash env sanitized
```

**Key Security Boundaries:**
1. **Cloudflare -> Warren:** TLS, device token auth
2. **Warren -> NanoClaw:** Shared secret (`WARREN_INTERNAL_SECRET`)
3. **NanoClaw -> Agent:** Container isolation, mount allowlist, stdin-based secrets
4. **Agent -> Host:** Container boundary (Docker socket NOT shared with agents)

---

## Recommendations Summary

| Priority | Action |
|----------|--------|
| HIGH | Eliminate temp file in agent entrypoint (pipe stdin directly) |
| HIGH | Add network restrictions to agent containers |
| HIGH | Add resource limits (memory, CPU, PIDs) to agent containers |
| MEDIUM | Add rate limiting to Warren API endpoints |
| MEDIUM | Validate WebSocket Origin header before accepting |
| MEDIUM | Refactor `stopContainer` to use `execFile` instead of shell string |
| MEDIUM | Add schema validation for `update_config` IPC messages |
| MEDIUM | Consider short-lived session tokens for SSE instead of device tokens in URLs |
| LOW | Implement expired pairing token cleanup |
| LOW | Truncate prompt text in container error logs |
| LOW | Use `__Host-` cookie prefix for admin cookie |
| LOW | Replace SSH key mount with deploy tokens or agent forwarding |

---

*Report generated automatically by Warren's weekly security auditor.*
