# NanoClaw Integration Design

## Summary

Integrate NanoClaw as Warren's autonomous backend. Warren remains the unified
control plane (R1 + API), while NanoClaw handles containerized agent execution,
scheduled tasks, multi-agent swarms, and monitoring. WhatsApp serves as a
secondary notification/control channel.

## Architecture

Sidecar architecture on the same VPS:

```
┌─────────────────────────────────────────────────────┐
│  VPS                                                │
│                                                     │
│  ┌──────────────────────┐  ┌──────────────────────┐ │
│  │  Warren (FastAPI)    │  │  NanoClaw            │ │
│  │                      │  │                      │ │
│  │  Control plane:      │  │  Execution layer:    │ │
│  │  - R1 sessions       │──│  - Container runtime │ │
│  │  - SSE streaming     │  │  - Agent SDK agents  │ │
│  │  - QR pairing        │  │  - Task scheduler    │ │
│  │  - Command palette   │  │  - WhatsApp bridge   │ │
│  │                      │  │                      │ │
│  │  /api/tasks/*        │  │  REST API            │ │
│  │  /api/swarms/*       │  │  SQLite              │ │
│  │  /api/monitor/*      │  │                      │ │
│  └──────────────────────┘  └──────────────────────┘ │
│            │                         │              │
│            └─────────┬───────────────┘              │
│                      │                              │
│              Cloudflare Tunnel                      │
└─────────────────────────────────────────────────────┘
```

Warren calls NanoClaw's REST API internally. The R1 UI and WhatsApp both
surface results from autonomous operations.

## Container Isolation

All Claude execution runs in Linux containers -- both interactive and
autonomous. The difference is the container profile.

### Container Profiles

```yaml
container_profiles:
  interactive:          # For R1-driven sessions
    repo_access: readwrite
    network: true
    max_runtime: 3600   # 1 hour
    memory: 1g

  readonly:             # Default for analysis tasks
    repo_access: readonly
    network: false
    max_runtime: 300    # 5 min
    memory: 512m

  writable:             # For tasks that modify repos
    repo_access: readwrite
    network: false
    max_runtime: 600
    memory: 1g

  networked:            # For tasks needing web access
    repo_access: readonly
    network: true
    max_runtime: 300
    memory: 512m
```

Warren's ClaudeRunner spawns Claude CLI inside containers (via NanoClaw's
container runtime) instead of bare subprocesses.

## Scheduled Tasks

YAML-defined recurring jobs with cron scheduling. Warren's scheduler triggers
at the cron time, calls NanoClaw to spawn a containerized agent, stores results,
and pushes notifications.

```yaml
scheduled_tasks:
  security-scan:
    schedule: "0 3 * * *"          # 3am daily
    repo: warren
    prompt: "Run ruff check and bandit. Report any new findings."
    container_profile: readonly
    notify: [whatsapp, r1]

  dependency-check:
    schedule: "0 9 * * 1"          # Monday 9am
    repo: warren
    prompt: "Check for outdated dependencies and security advisories."
    container_profile: networked
    notify: [whatsapp]

  health-report:
    schedule: "*/30 * * * *"       # Every 30 min
    prompt: "Check Warren service health, recent errors, request patterns."
    container_profile: readonly
    notify: [r1]

  log-analysis:
    schedule: "0 8 * * *"          # 8am daily
    prompt: "Analyze yesterday's access logs. Flag anomalies."
    container_profile: readonly
    notify: [whatsapp, r1]
```

## Agent Swarms

Two swarm patterns, defined in YAML:

### Parallel Swarm

Multiple specialist agents analyze the same target simultaneously, then a
synthesizer combines findings into one report.

```yaml
swarms:
  security-review:
    type: parallel
    agents:
      - name: auth-reviewer
        prompt: "Review authentication and authorization code..."
        container_profile: readonly
      - name: owasp-scanner
        prompt: "Check for OWASP top 10 vulnerabilities..."
        container_profile: readonly
      - name: infra-reviewer
        prompt: "Review deployment, networking, secrets management..."
        container_profile: readonly
    synthesizer:
      prompt: "Combine these agent reports into one executive summary..."
    notify: [r1, whatsapp]
```

### Pipeline Swarm

Output of one agent feeds the next in sequence.

```
Scan deps → Identify issues → Generate PRs → Run tests → Report
```

## Monitoring & Self-Improving Ops

### Monitoring

- Health check task runs every 30 min (service health, error rates, disk/memory,
  access log anomalies)
- Results stored in SQLite, surfaced through `/api/monitor/*`
- R1 gets a health dashboard view
- WhatsApp gets alerts only on problems

### Self-Improving Ops

Human-in-the-loop agent improvement cycle:

1. Scheduled tasks run over time, building a history
2. A meta-agent periodically reviews task history
3. It proposes improvements (new tasks, config changes, adjusted schedules)
4. User approves or rejects from R1 or WhatsApp
5. No autonomous self-modification -- agents propose, humans approve

## R1 UI (240x282)

New views accessible from the command palette:

- **Task Dashboard** -- list of scheduled tasks with status (last run, next run,
  pass/fail). Tap to see latest result.
- **Swarm View** -- agent progress indicators during execution, final synthesized
  result as a chat message.
- **Monitor View** -- health dashboard with green/yellow/red indicators, recent
  alerts, resource gauges.
- **Notifications** -- autonomous results in the session list as "system"
  messages, distinct from interactive sessions.

WhatsApp mirrors these notifications for when away from R1.

## Warren API Additions

### Tasks
- `GET /api/tasks` -- list scheduled tasks and their status
- `POST /api/tasks/{id}/trigger` -- manually trigger a task
- `GET /api/tasks/{id}/history` -- view past runs and results

### Swarms
- `GET /api/swarms` -- list available swarm definitions
- `POST /api/swarms/{id}/run` -- launch a swarm
- `GET /api/swarms/runs/{run_id}` -- check swarm progress and results

### Monitor
- `GET /api/monitor/health` -- current system health
- `GET /api/monitor/alerts` -- recent alerts
- `GET /api/monitor/metrics` -- resource usage over time
