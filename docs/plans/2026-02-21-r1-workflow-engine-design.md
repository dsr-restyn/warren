# R1 Workflow Engine Design

## Problem

Using the Rabbit R1 for development work is freeform — every interaction is an
unstructured chat session. There's no way to trigger predefined multi-step
workflows, no visibility into step-by-step progress on the 240x282 screen, and
no structured failure handling. The R1 should be a control surface for
steering autonomous dev work, not a code editor.

## Goals

- One-tap multi-step workflows from the R1 command palette (deploy, PR review,
  run tests)
- Real-time step progress visible on the small screen
- Agent-planned workflows get the same structured UI as templates
- Auto-continue by default; pause only on failure
- No new backend infrastructure — leverage existing session/message/SSE flow

## Design

### Workflow Templates

Templates live in Warren's `config.yaml` under a new `workflows` key:

```yaml
workflows:
  deploy:
    label: "Deploy"
    steps:
      - "Pull latest from main"
      - "Run the test suite"
      - "If tests pass, push to production"
      - "Report deploy status"

  pr-review:
    label: "Review PR"
    input: "pr_url"
    steps:
      - "Fetch the PR diff and description"
      - "Review for bugs, security issues, and style"
      - "Post a summary of findings"

  run-tests:
    label: "Run Tests"
    steps:
      - "Run the full test suite"
      - "Report pass/fail counts and any failures"
```

Each step is a natural language instruction the agent interprets and executes.
The `input` field means the R1 prompts for a value before starting.

When triggered, Warren composes a single prompt from the steps and sends it to
the agent with a preamble instructing it to report progress after each step and
stop on failure.

Templates are deliberately simple — no DAGs, no conditionals. The agent handles
sequencing and error decisions. A template is a structured prompt.

### Step Progress Protocol

The agent reports progress using a text convention in `send_message`:

```
[STEP:1/4:done] Created auth module
[STEP:2/4:running] Writing tests
[STEP:3/4:pending] Create PR
[STEP:4/4:pending] Run CI
```

Statuses: `pending`, `running`, `done`, `failed`.

This is a convention, not a new IPC type. The R1 UI parses these from regular
chat messages. Messages without the prefix render as normal chat. The agent
learns this convention from its system prompt / CLAUDE.md.

Agent-planned workflows use the same protocol. When the agent generates a plan
(via brainstorming/writing-plans skills), it reports steps in the same format,
giving the R1 identical rendering for both template and freeform workflows.

### R1 UI Changes

**Command palette** gains a Workflows category alongside existing Quick Actions
and Templates. Tapping a workflow starts a session with the composed prompt.

**Active workflow view** — chat view gets a compact step progress header:

```
+--------------------------+
| <- DEPLOY         [STOP] |
| +----------------------+ |
| | * Pull latest        | |
| | > Running tests...   | |
| | o Push to prod       | |
| | o Report status      | |
| +----------------------+ |
|                          |
| Running test suite...    |
| 142 passed, 0 failed    |
|                          |
| > _               [CMD] |
+--------------------------+
```

Step list is compact, fitting the 240x282 screen. Agent messages appear below.
The user can type to intervene at any point.

No polling needed — the existing SSE stream pushes events in real-time.

### Failure Handling

When a step fails, the agent sends `[STEP:2/4:failed] Tests failed: 3 errors`
and stops. The R1 shows the failure in red. The user can:

- **Type a response** — "skip tests and deploy anyway" or "fix the failing tests"
- **Tap [STOP]** — abort the workflow

The agent resumes based on the user's response. No retry machinery — it's a
conversation with structure.

## Changes by Component

| Component | Change |
|---|---|
| `config.yaml` / `config.py` | New `workflows` section with named templates |
| `app.py` | Workflows exposed via existing internal config endpoints |
| `creation/js/app.js` | Parse `[STEP:...]` messages, render step list |
| `creation/index.html` | Workflow progress header in chat view |
| `creation/css/styles.css` | Step list styling (done/running/pending/failed) |
| Agent CLAUDE.md | Step reporting convention instructions |
| NanoClaw container skills | Optional: workflow execution skill |
| Command palette | New "Workflows" category from config |

## What Doesn't Change

- No new backend endpoints — workflows are structured prompts via existing
  session/message flow
- No new IPC types — step progress goes through existing `send_message`
- No new MCP tools — agent already has everything it needs
- SSE streaming already works — no polling
- NanoClaw container-runner, IPC watcher unchanged

## Key Insight

A workflow is a well-structured prompt plus a UI convention for rendering
progress. The agent is already capable of multi-step execution. This design
adds structure and visibility, not new capabilities.
