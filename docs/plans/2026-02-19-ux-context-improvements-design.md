# Warren UX + Context Improvements Design

## Goal

Reduce friction in daily Warren usage on the R1 by improving session creation flow, output readability, command palette reach, and Claude session context.

## Architecture

Four independent improvements that touch server config, Claude CLI invocation, and creation-side UI. No new dependencies. Changes are additive and backwards-compatible.

## 1. Per-Repo Configuration (model, system prompt)

Add optional fields to each repo entry in `config.yaml`:

```yaml
repos:
  warren:
    path: /home/user/warren
    git_url: git@github.com:user/warren.git
    model: opus
    append_system_prompt: |
      This is Warren, a FastAPI server for Rabbit R1.
      The creation/ dir is a 240x282 WebView with CRT styling.
```

**Server changes:**
- `config.py`: Add `model: str = ""` and `append_system_prompt: str = ""` to `RepoConfig`
- `claude_runner.py`: `_build_command` accepts optional `model` and `append_system_prompt` params. Passes `--model` and `--append-system-prompt` to the CLI when set.
- `app.py`: Pass repo config fields through to `ClaudeRunner.run()`

Uses `--append-system-prompt` (adds to Claude Code's built-in prompt) rather than `--system-prompt` (which would replace it entirely).

## 2. Simplified Session Creation

**Current flow:** tap NEW -> pick repo -> type name -> type message -> tap EXEC (4 steps, 2 typing)

**New flow:** tap NEW -> pick repo -> type message -> tap EXEC (3 steps, 1 typing). Single-repo configs skip the picker (2 steps).

**Changes:**
- Remove "NAME (OPT)" field from new session form in `index.html`
- Server auto-generates name from first ~30 chars of message (already supports `name: None`)
- If only one repo, auto-select and hide dropdown — go straight to prompt input
- Replace `<select>` dropdown with a tap list (matches session list UX, easier on R1 touchscreen)

## 3. Output Visual Hierarchy + Density

**Problem:** All message types look nearly identical — same padding, same font size, no visual separation. Walls of green text on 240x282.

**Visual separation:**
- User messages: dim background bar (`#0a1a0a`) + `> ` prefix to distinguish input from output
- Tool events: left border accent (`2px solid #0a6e0a`) to visually group as a "work block"
- Text blocks: small top margin (4px) between messages for breathing room
- Result lines: brighter background bar (`#0a2a0a`), bump to 12px — these are the headlines
- Error lines: red left border accent matching the tool pattern

**Density reduction:**
- Collapse consecutive tool events into single line: `[3 tools] Read, Edit, Bash` — tap to expand
- Cap text blocks at 4 lines with `...` — tap to expand
- Auto-scroll so `[OK]` result lands near top of viewport

**Goal:** Glance at screen and immediately see "what I asked" (user msg), "work happened" (tool block), "here's the answer" (result bar).

All CSS/JS changes in creation — no server changes needed.

## 4. Command Palette as Primary Input

**Problem:** Palette only accessible inside chat sessions. Typing on R1 is painful for anything beyond short messages.

**Changes:**
- Add `[CMD]` button to sessions list view footer (alongside `[+ NEW]`)
- Actions from session list auto-create a new session (pick default/only repo, auto-name from action label)
- Quick-action flow: open Warren -> tap CMD -> tap "RUN TESTS" -> session created and running. Zero typing, two taps.

## Files Affected

**Server:**
- `server/src/warren/config.py` — RepoConfig fields
- `server/src/warren/claude_runner.py` — _build_command params
- `server/src/warren/app.py` — pass config through to runner

**Creation:**
- `creation/index.html` — form changes, CMD button in sessions footer
- `creation/css/styles.css` — visual hierarchy styles
- `creation/js/app.js` — tool collapsing, text truncation, auto-scroll, palette from sessions, simplified creation flow

**Config:**
- `server/config.yaml.example` — document new repo fields
