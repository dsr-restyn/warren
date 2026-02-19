# Session Deletion, CRT Theme, Entire CLI — Implementation Plan

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Add swipe-to-delete sessions on R1 UI, retheme to CRT terminal aesthetic, install Entire CLI in Docker.

**Architecture:** Three independent changes — frontend swipe interaction + API call for delete, full CSS retheme with CRT effects plus HTML text updates, and one Dockerfile line for Entire CLI.

**Tech Stack:** Vanilla JS (touch events), CSS (animations, gradients, text-shadow), Docker (curl install)

---

### Task 1: Swipe-to-Delete — CSS Foundation

**Files:**
- Modify: `creation/css/styles.css` (after line 116, in session list items section)

**Step 1: Add swipe container and delete button styles**

Add after the `.empty-state` block (line 116) in `creation/css/styles.css`:

```css
/* Swipe-to-delete */
.session-item-wrapper {
  position: relative;
  overflow: hidden;
}

.session-item-delete {
  position: absolute;
  right: 0;
  top: 0;
  bottom: 0;
  width: 60px;
  background: #ff3333;
  color: #0a0a0a;
  display: flex;
  align-items: center;
  justify-content: center;
  font-size: 11px;
  font-weight: 700;
  font-family: "Courier New", "Lucida Console", monospace;
  text-transform: uppercase;
  letter-spacing: 1px;
}

.session-item {
  position: relative;
  z-index: 1;
  transition: transform 0.2s ease-out;
}

.session-item.swiped {
  transform: translateX(-60px);
}
```

**Step 2: Verify visually**

Open `creation/index.html` in a browser at 240x282. The session list should still render normally (no visual change yet since wrapper isn't in DOM).

**Step 3: Commit**

```bash
git add creation/css/styles.css
git commit -m "feat: add swipe-to-delete CSS for session items"
```

---

### Task 2: Swipe-to-Delete — Touch Interaction + API Call

**Files:**
- Modify: `creation/js/app.js` (lines 68-113, `renderSessionList` function)

**Step 1: Replace `renderSessionList` with swipe-enabled version**

Replace the `renderSessionList` function (lines 68-113) in `creation/js/app.js` with:

```js
  function renderSessionList() {
    sessionList.textContent = "";

    if (sessions.length === 0) {
      const empty = document.createElement("div");
      empty.className = "empty-state";
      empty.textContent = "NO SESSIONS. CREATE ONE TO BEGIN.";
      sessionList.appendChild(empty);
      return;
    }

    sessions.forEach((s, i) => {
      const dotClass = s.status === "active" ? "dot-green"
        : s.status === "idle" ? "dot-yellow" : "dot-gray";
      const selected = i === selectedIndex ? " selected" : "";

      // Wrapper for swipe
      const wrapper = document.createElement("div");
      wrapper.className = "session-item-wrapper";

      // Delete button (hidden behind item)
      const delBtn = document.createElement("div");
      delBtn.className = "session-item-delete";
      delBtn.textContent = "DEL";

      const item = document.createElement("div");
      item.className = "session-item" + selected;
      item.dataset.index = i;

      const dot = document.createElement("span");
      dot.className = "dot " + dotClass;

      const info = document.createElement("div");
      info.className = "session-info";

      const nameEl = document.createElement("div");
      nameEl.className = "session-name";
      nameEl.textContent = s.name;

      const repoEl = document.createElement("div");
      repoEl.className = "session-repo";
      repoEl.textContent = s.repo;

      info.appendChild(nameEl);
      info.appendChild(repoEl);
      item.appendChild(dot);
      item.appendChild(info);
      wrapper.appendChild(delBtn);
      wrapper.appendChild(item);

      // Swipe tracking
      let startX = 0;
      let swiped = false;

      item.addEventListener("touchstart", (e) => {
        startX = e.touches[0].clientX;
      }, { passive: true });

      item.addEventListener("touchmove", (e) => {
        const dx = e.touches[0].clientX - startX;
        if (dx < -10) {
          const offset = Math.max(-60, dx);
          item.style.transform = `translateX(${offset}px)`;
          item.style.transition = "none";
        }
      }, { passive: true });

      item.addEventListener("touchend", (e) => {
        const dx = (e.changedTouches[0]?.clientX || startX) - startX;
        item.style.transition = "transform 0.2s ease-out";
        if (dx < -40) {
          item.classList.add("swiped");
          item.style.transform = "";
          swiped = true;
        } else {
          item.classList.remove("swiped");
          item.style.transform = "";
          swiped = false;
        }
      });

      // Tap to open (only if not swiped)
      item.addEventListener("click", () => {
        if (swiped) {
          item.classList.remove("swiped");
          swiped = false;
          return;
        }
        selectedIndex = i;
        openSession(s);
      });

      // Delete button tap
      delBtn.addEventListener("click", async () => {
        try {
          await Warren.deleteSession(s.id);
          wrapper.style.transition = "opacity 0.2s, max-height 0.2s";
          wrapper.style.opacity = "0";
          wrapper.style.maxHeight = "0";
          wrapper.style.overflow = "hidden";
          setTimeout(() => {
            wrapper.remove();
            sessions.splice(i, 1);
            if (sessions.length === 0) renderSessionList();
          }, 200);
        } catch (err) {
          item.classList.remove("swiped");
          swiped = false;
        }
      });

      sessionList.appendChild(wrapper);
    });
  }
```

**Step 2: Test in browser**

Open creation at 240x282 with mock sessions. Verify:
- Swipe left on a session reveals red "DEL" button
- Swipe back or tap elsewhere closes it
- Tapping DEL removes the session (calls DELETE API)
- Tapping session when not swiped opens it normally

**Step 3: Commit**

```bash
git add creation/js/app.js
git commit -m "feat: swipe-to-delete sessions on R1 UI"
```

---

### Task 3: CRT Theme — CSS Overhaul

**Files:**
- Modify: `creation/css/styles.css` (complete retheme)

**Step 1: Replace the entire `styles.css` content**

Write the full CRT-themed stylesheet to `creation/css/styles.css`:

```css
* {
  margin: 0;
  padding: 0;
  box-sizing: border-box;
}

html, body {
  width: 240px;
  height: 282px;
  overflow: hidden;
  background: #0a0a0a;
  color: #33ff33;
  font-family: "Courier New", "Lucida Console", monospace;
  font-size: 12px;
  -webkit-font-smoothing: none;
}

/* CRT scanline overlay */
body::after {
  content: "";
  position: fixed;
  top: 0;
  left: 0;
  width: 100%;
  height: 100%;
  background: repeating-linear-gradient(
    transparent,
    transparent 2px,
    rgba(0, 0, 0, 0.15) 2px,
    rgba(0, 0, 0, 0.15) 4px
  );
  pointer-events: none;
  z-index: 9999;
}

/* Screen vignette */
body::before {
  content: "";
  position: fixed;
  top: 0;
  left: 0;
  width: 100%;
  height: 100%;
  background: radial-gradient(
    ellipse at center,
    transparent 60%,
    rgba(0, 0, 0, 0.4) 100%
  );
  pointer-events: none;
  z-index: 9998;
}

.view {
  display: none;
  flex-direction: column;
  height: 282px;
  width: 240px;
}

.view.active {
  display: flex;
}

/* Header */
.header {
  display: flex;
  align-items: center;
  padding: 4px 8px;
  background: #0a0a0a;
  border-bottom: 1px solid #0a6e0a;
  min-height: 24px;
  gap: 6px;
}

.title {
  flex: 1;
  font-size: 12px;
  font-weight: 700;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
  text-transform: uppercase;
  letter-spacing: 1px;
  text-shadow: 0 0 8px rgba(51, 255, 51, 0.6);
}

.btn-back {
  background: none;
  border: none;
  color: #33ff33;
  font-family: "Courier New", "Lucida Console", monospace;
  font-size: 14px;
  padding: 0 4px;
  cursor: pointer;
  text-shadow: 0 0 8px rgba(51, 255, 51, 0.6);
}

/* Status dots — CRT style */
.dot {
  width: 8px;
  height: 8px;
  border-radius: 50%;
  flex-shrink: 0;
}

.dot-green {
  background: #33ff33;
  box-shadow: 0 0 6px rgba(51, 255, 51, 0.8);
}
.dot-yellow {
  background: #ffaa33;
  box-shadow: 0 0 6px rgba(255, 170, 51, 0.6);
}
.dot-gray {
  background: #0a6e0a;
}
.dot-red {
  background: #ff3333;
  box-shadow: 0 0 6px rgba(255, 51, 51, 0.6);
}

/* Scroll areas */
.scroll-area {
  flex: 1;
  overflow-y: auto;
  -webkit-overflow-scrolling: touch;
  padding: 2px 0;
}

/* Hide scrollbar for CRT feel */
.scroll-area::-webkit-scrollbar {
  display: none;
}

/* Session list items */
.session-item-wrapper {
  position: relative;
  overflow: hidden;
}

.session-item-delete {
  position: absolute;
  right: 0;
  top: 0;
  bottom: 0;
  width: 60px;
  background: #ff3333;
  color: #0a0a0a;
  display: flex;
  align-items: center;
  justify-content: center;
  font-size: 11px;
  font-weight: 700;
  font-family: "Courier New", "Lucida Console", monospace;
  text-transform: uppercase;
  letter-spacing: 1px;
}

.session-item {
  display: flex;
  align-items: center;
  padding: 6px 8px;
  gap: 6px;
  border-bottom: 1px solid #0a3a0a;
  cursor: pointer;
  position: relative;
  z-index: 1;
  background: #0a0a0a;
  transition: transform 0.2s ease-out;
}

.session-item:hover,
.session-item.selected {
  background: #0a1a0a;
}

.session-item.selected::before {
  content: ">";
  color: #33ff33;
  text-shadow: 0 0 8px rgba(51, 255, 51, 0.6);
  font-weight: 700;
  margin-right: 2px;
}

.session-item.swiped {
  transform: translateX(-60px);
}

.session-info {
  flex: 1;
  min-width: 0;
}

.session-name {
  font-size: 12px;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
  text-shadow: 0 0 5px rgba(51, 255, 51, 0.4);
}

.session-repo {
  font-size: 10px;
  color: #0a6e0a;
}

.empty-state {
  text-align: center;
  color: #0a6e0a;
  padding: 40px 16px;
  font-size: 11px;
  text-transform: uppercase;
  letter-spacing: 1px;
}

/* Footer */
.footer {
  padding: 4px 8px;
  background: #0a0a0a;
  border-top: 1px solid #0a6e0a;
}

.btn-primary {
  width: 100%;
  padding: 6px;
  background: transparent;
  color: #33ff33;
  border: 1px solid #33ff33;
  font-family: "Courier New", "Lucida Console", monospace;
  font-size: 12px;
  font-weight: 700;
  cursor: pointer;
  text-transform: uppercase;
  letter-spacing: 1px;
  text-shadow: 0 0 8px rgba(51, 255, 51, 0.6);
  box-shadow: 0 0 4px rgba(51, 255, 51, 0.2);
}

.btn-primary:active {
  background: #0a3a0a;
}

/* Chat messages */
.msg {
  padding: 3px 8px;
  font-size: 11px;
  line-height: 1.3;
}

.msg-text {
  white-space: pre-wrap;
  word-break: break-word;
  text-shadow: 0 0 4px rgba(51, 255, 51, 0.3);
}

.msg-tool {
  color: #0a6e0a;
  font-size: 10px;
  padding: 2px 8px;
}

.msg-tool::before {
  content: "[TOOL] ";
  color: #33ff33;
}

.msg-error {
  color: #ff3333;
  font-size: 10px;
  padding: 2px 8px;
  text-shadow: 0 0 4px rgba(255, 51, 51, 0.3);
}

.msg-error::before {
  content: "[ERR] ";
}

.msg-result {
  color: #33ff33;
  font-size: 10px;
  padding: 2px 8px;
  font-weight: 700;
  text-shadow: 0 0 6px rgba(51, 255, 51, 0.5);
}

.msg-result::before {
  content: "[OK] ";
}

.msg-status {
  color: #0a6e0a;
  font-size: 10px;
  text-align: center;
  padding: 3px;
  text-transform: uppercase;
  letter-spacing: 1px;
}

/* Input — CRT terminal style */
.msg-input {
  width: 100%;
  padding: 4px 8px;
  background: #0a0a0a;
  border: 1px solid #0a6e0a;
  color: #33ff33;
  font-family: "Courier New", "Lucida Console", monospace;
  font-size: 11px;
  outline: none;
  text-shadow: 0 0 4px rgba(51, 255, 51, 0.3);
  caret-color: #33ff33;
}

.msg-input::placeholder {
  color: #0a6e0a;
}

.msg-input:focus {
  border-color: #33ff33;
  box-shadow: 0 0 4px rgba(51, 255, 51, 0.2);
}

/* PTT indicator */
.ptt {
  text-align: center;
  color: #ff3333;
  font-size: 10px;
  padding: 3px;
  animation: pulse 1s infinite;
  text-transform: uppercase;
  text-shadow: 0 0 6px rgba(255, 51, 51, 0.5);
}

.hidden {
  display: none;
}

@keyframes pulse {
  0%, 100% { opacity: 1; }
  50% { opacity: 0.4; }
}

/* Blinking cursor for inputs */
@keyframes blink {
  0%, 100% { opacity: 1; }
  50% { opacity: 0; }
}

/* Form — CRT style */
.form-area {
  flex: 1;
  padding: 8px;
  overflow-y: auto;
}

.form-area label {
  display: block;
  font-size: 10px;
  color: #0a6e0a;
  margin-top: 8px;
  margin-bottom: 2px;
  text-transform: uppercase;
  letter-spacing: 1px;
}

.form-area label:first-child {
  margin-top: 0;
}

.input {
  width: 100%;
  padding: 4px 8px;
  background: #0a0a0a;
  border: 1px solid #0a6e0a;
  color: #33ff33;
  font-family: "Courier New", "Lucida Console", monospace;
  font-size: 11px;
  outline: none;
  text-shadow: 0 0 4px rgba(51, 255, 51, 0.3);
  caret-color: #33ff33;
}

.input::placeholder {
  color: #0a6e0a;
}

.input:focus {
  border-color: #33ff33;
  box-shadow: 0 0 4px rgba(51, 255, 51, 0.2);
}

select.input {
  appearance: none;
  -webkit-appearance: none;
}

/* Spinner — CRT style */
.spinner {
  display: inline-block;
  width: 8px;
  height: 8px;
  border: 2px solid #0a6e0a;
  border-top-color: #33ff33;
  border-radius: 50%;
  animation: spin 0.6s linear infinite;
}

@keyframes spin {
  to { transform: rotate(360deg); }
}
```

**Step 2: Verify at 240x282**

Check in browser — all views should have green phosphor on black, scanlines, vignette, monospace text.

**Step 3: Commit**

```bash
git add creation/css/styles.css
git commit -m "feat: CRT terminal theme for R1 creation UI"
```

---

### Task 4: CRT Theme — HTML Text Updates

**Files:**
- Modify: `creation/index.html`

**Step 1: Update text content to terminal style**

In `creation/index.html`:

1. Change line 13 title from `Warren` to `WARREN://`
2. Change line 18 button text from `+ New Session` to `[ + NEW ]`
3. Change line 25 back button from `&lt;` to `&lt;-`
4. Change line 32 placeholder from `Message...` to `> _`
5. Change line 39 back button from `&lt;` to `&lt;-`
6. Change line 40 title from `New Session` to `NEW SESSION`
7. Change line 43 label from `Repository` to `REPO`
8. Change line 45 label from `Name (optional)` to `NAME (OPT)`
9. Change line 46 placeholder from `Session name` to `session_name`
10. Change line 47 label from `First message` to `PROMPT`
11. Change line 48 placeholder from `What should Claude do?` to `enter command...`
12. Change line 49 button from `Start` to `[ EXEC ]`

**Step 2: Update empty state text in app.js**

In `creation/js/app.js`, the empty state text was already updated to `"NO SESSIONS. CREATE ONE TO BEGIN."` in Task 2. Also update the connection error text (line 63 area):

Change `"Cannot connect to server"` to `"CONNECTION FAILED"`.

Change the not-connected text (line 292 area) from `"Not connected: "` to `"ERR: "`.

**Step 3: Update chat message prefixes in app.js**

In the `appendMsg` for user messages in `sendMsg()` (around line 181), the `"> "` prefix already fits CRT style.

In the `handleEvent` function, update tool labels:
- Change `"Running: "` to `"$ "` (line 139 area)

**Step 4: Verify all three views**

Open each view in browser at 240x282. Check:
- Sessions: `WARREN://` header, `[ + NEW ]` button, `>` cursor on selected
- Chat: `<-` back button, `> _` placeholder, `[TOOL]`/`[OK]`/`[ERR]` prefixes
- New Session: `NEW SESSION` title, `REPO`/`NAME (OPT)`/`PROMPT` labels, `[ EXEC ]` button

**Step 5: Commit**

```bash
git add creation/index.html creation/js/app.js
git commit -m "feat: CRT terminal text and UI language"
```

---

### Task 5: Install Entire CLI in Docker

**Files:**
- Modify: `server/Dockerfile` (after line 12, the Claude install)

**Step 1: Add Entire CLI installation**

Add after the Claude CLI install block (after line 12) in `server/Dockerfile`:

```dockerfile
# Install Entire CLI (installs to /root/.local/bin)
# then copy to /usr/local/bin so non-root appuser can run it
RUN curl -fsSL https://entire.io/install.sh | bash \
    && cp /root/.local/bin/entire /usr/local/bin/entire
```

**Step 2: Verify Dockerfile syntax**

```bash
cd server && docker build --no-cache -t warren-test . 2>&1 | tail -5
```

Expected: successful build (or at least past the Entire install step).

If `entire` installs to a different path, check with:
```bash
docker run --rm warren-test which entire
```

**Step 3: Commit**

```bash
git add server/Dockerfile
git commit -m "feat: install Entire CLI in Docker for claude-code hooks"
```

---

### Task 6: Bump Cache Version

**Files:**
- Modify: `creation/index.html` (lines 8, 53-55)

**Step 1: Bump version params on asset URLs**

Change `?v=5` to `?v=6` on all four asset references in `creation/index.html`:
- Line 8: `css/styles.css?v=6`
- Line 53: `js/api.js?v=6`
- Line 54: `js/hardware.js?v=6`
- Line 55: `js/app.js?v=6`

**Step 2: Commit**

```bash
git add creation/index.html
git commit -m "chore: bump asset version to bust Cloudflare cache"
```

---

### Task 7: Run Tests + Final Verification

**Step 1: Lint**

```bash
cd server && uv run ruff check src/ tests/
```

Expected: no errors.

**Step 2: Run tests**

```bash
cd server && uv run pytest tests/ -v
```

Expected: all tests pass.

**Step 3: Verify creation renders**

```bash
cd server && uv run python -m warren &
# Open http://localhost:4030/creation/index.html?token=test in browser
# Check all three views at 240x282
```

**Step 4: Final commit if any fixups needed**

```bash
git add -A && git commit -m "fix: test/lint fixups for CRT theme"
```
