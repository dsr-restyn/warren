# Warren: Session Deletion, CRT Theme, Entire CLI

Date: 2026-02-18

## Problem Statement

Three issues with Warren:

1. No way to remove sessions from the R1 UI — they accumulate forever
2. Current dark theme is generic — needs a hacker/terminal aesthetic
3. Entire CLI (entire.io) not installed in Docker container — Claude Code hooks fail

## 1. Swipe-to-Delete Sessions

### Current State
- `DELETE /sessions/{id}` API endpoint exists and works
- R1 Creation UI has no way to trigger it
- Sessions pile up in the list until lifecycle sweep terminates them (7 days)

### Design
Add swipe-left-to-reveal-delete on session list items.

**Touch interaction:**
- Track `touchstart`, `touchmove`, `touchend` on `.session-item` elements
- Horizontal swipe left > 60px reveals a red "DEL" button behind the item
- Swipe < 60px springs back with CSS transition
- Tapping "DEL" calls `DELETE /sessions/{id}`, then removes item from DOM with slide-out animation
- Tapping anywhere else (or swiping right) closes the revealed button

**Files changed:**
- `creation/css/styles.css` — swipe container, delete button, animations
- `creation/js/app.js` — touch event handlers, delete API call

**No backend changes needed.**

## 2. CRT Terminal Aesthetic

### Current State
- Generic dark mode: `#1a1a1a` bg, system fonts, `#7aa2f7` blue accents
- Colored status dots (green/yellow/red)
- Standard button styling

### Design
Transform to green-phosphor CRT terminal look.

**Color palette:**
| Role | Color | Usage |
|------|-------|-------|
| Background | `#0a0a0a` | Main bg |
| Phosphor bright | `#33ff33` | Primary text, active elements |
| Phosphor dim | `#0a6e0a` | Secondary text, borders |
| Phosphor glow | `rgba(51,255,51,0.3)` | text-shadow glow effect |
| Error | `#ff3333` | Error messages, delete button |
| Warning | `#ffaa33` | Idle status |

**Typography:**
- Font: `"Courier New", "Lucida Console", monospace`
- All text uppercase or mixed (status labels uppercase)
- `>` cursor prefix on selected/active items
- Blinking `_` cursor in input fields via CSS animation

**CRT effects (pure CSS):**
- Scanlines: `repeating-linear-gradient` overlay (2px transparent, 2px rgba black)
- Phosphor glow: `text-shadow: 0 0 5px rgba(51,255,51,0.5)` on text
- Screen vignette: radial gradient darkening edges
- All effects lightweight — no JS animation loops

**UI language changes:**
- Header: `WARREN://` with blinking connection indicator
- Buttons: `[ + NEW ]` bracket style
- Status: `ACTIVE`, `IDLE`, `SUSPENDED` uppercase labels
- Session items: `> session_name [ACTIVE]` format
- Empty state: `NO SESSIONS. CREATE ONE TO BEGIN.`

**Chat view updates:**
- Messages styled as terminal output
- Tool invocations prefixed with `[TOOL]`
- Results prefixed with `[OK]`
- Errors prefixed with `[ERR]`

**Files changed:**
- `creation/css/styles.css` — complete retheme
- `creation/index.html` — minor text/structure changes for CRT framing

## 3. Entire CLI in Docker

### Current State
- `.claude/settings.json` defines hooks calling `entire hooks claude-code ...`
- Entire CLI is installed on VPS host but not in Docker container
- When Claude subprocess runs inside container, hooks fail silently

### Design
Add Entire CLI installation to the Dockerfile.

**Dockerfile additions:**
```dockerfile
# Install Entire CLI
RUN curl -fsSL https://entire.io/install.sh | bash \
    && cp /root/.local/bin/entire /usr/local/bin/entire
```

Place this alongside the existing Claude CLI install. Copy to `/usr/local/bin` so appuser can execute it (same pattern as Claude binary).

**Files changed:**
- `server/Dockerfile` — add Entire install step

## Constraints

- All UI must work within 240x282px R1 screen
- CRT effects must be pure CSS (no JS animation loops, battery concern)
- Touch interactions must not conflict with existing R1 hardware bindings (scrollUp/scrollDown, sideClick, longPress)
- Swipe-to-delete only on sessions list view, not chat view
