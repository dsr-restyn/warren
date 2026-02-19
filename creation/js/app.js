/**
 * Warren R1 Creation — main app logic.
 * View router, session list, chat rendering.
 */
(() => {
  // State
  let currentView = "sessions";
  let currentSessionId = null;
  let selectedIndex = 0;
  let sessions = [];
  let eventSource = null;

  // DOM refs
  const views = {
    sessions: document.getElementById("view-sessions"),
    chat: document.getElementById("view-chat"),
    new: document.getElementById("view-new"),
  };
  const sessionList = document.getElementById("session-list");
  const chatMessages = document.getElementById("chat-messages");
  const chatTitle = document.getElementById("chat-title");
  const chatStatus = document.getElementById("chat-status");
  const msgInput = document.getElementById("msg-input");
  const pttIndicator = document.getElementById("ptt-indicator");
  const connDot = document.getElementById("connection-dot");
  const repoSelect = document.getElementById("repo-select");
  const sessionName = document.getElementById("session-name");
  const initialMsg = document.getElementById("initial-msg");

  // -- Helpers --

  /** Safely escape a string for use in text content. */
  function esc(str) {
    const d = document.createElement("div");
    d.textContent = str;
    return d.innerHTML;
  }

  // -- View Router --

  function showView(name) {
    Object.values(views).forEach((v) => v.classList.remove("active"));
    views[name].classList.add("active");
    currentView = name;
    selectedIndex = 0;

    if (name === "sessions") refreshSessions();
    if (name === "new") loadRepos();
  }

  // -- Sessions View --

  async function refreshSessions() {
    try {
      sessions = await Warren.listSessions();
      renderSessionList();
      connDot.className = "dot dot-green";
    } catch (err) {
      connDot.className = "dot dot-red";
      sessionList.textContent = "";
      const empty = document.createElement("div");
      empty.className = "empty-state";
      empty.textContent = "CONNECTION FAILED";
      sessionList.appendChild(empty);
    }
  }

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

  function openSession(session) {
    currentSessionId = session.id;
    chatTitle.textContent = session.name;
    chatMessages.textContent = "";
    showView("chat");
    updateChatStatus("active");

    // Connect SSE
    if (eventSource) eventSource.close();
    eventSource = Warren.streamSession(session.id, handleEvent);
  }

  // -- Chat View --

  function handleEvent(event) {
    switch (event.type) {
      case "text":
        appendMsg("msg-text", event.content);
        break;
      case "tool": {
        const label = event.file
          ? event.action + " " + event.file
          : event.cmd
          ? "$ " + event.cmd
          : event.action;
        appendMsg("msg-tool", label);
        break;
      }
      case "result":
        if (event.summary) appendMsg("msg-result", event.summary);
        updateChatStatus("waiting");
        break;
      case "status":
        updateChatStatus(event.state);
        break;
      case "error":
        appendMsg("msg-error", event.message || "Unknown error");
        updateChatStatus("error");
        break;
    }
  }

  function appendMsg(cls, text) {
    const div = document.createElement("div");
    div.className = "msg " + cls;
    div.textContent = text;
    chatMessages.appendChild(div);
    chatMessages.scrollTop = chatMessages.scrollHeight;
  }

  function updateChatStatus(state) {
    const map = {
      working: "dot-yellow",
      active: "dot-green",
      waiting: "dot-green",
      done: "dot-gray",
      error: "dot-red",
    };
    chatStatus.className = "dot " + (map[state] || "dot-gray");
  }

  async function sendMsg() {
    const text = msgInput.value.trim();
    if (!text || !currentSessionId) return;
    msgInput.value = "";
    appendMsg("msg-text", "> " + text);
    try {
      await Warren.sendMessage(currentSessionId, text);
    } catch (err) {
      appendMsg("msg-error", "Failed to send");
    }
  }

  // -- New Session View --

  async function loadRepos() {
    try {
      const repos = await Warren.fetchRepos();
      repoSelect.textContent = "";
      Object.keys(repos).forEach((name) => {
        const opt = document.createElement("option");
        opt.value = name;
        opt.textContent = name;
        repoSelect.appendChild(opt);
      });
    } catch (err) {
      repoSelect.textContent = "";
      const opt = document.createElement("option");
      opt.textContent = "Error loading repos";
      repoSelect.appendChild(opt);
    }
  }

  async function startSession() {
    const repo = repoSelect.value;
    const msg = initialMsg.value.trim();
    if (!repo || !msg) return;

    try {
      const data = await Warren.createSession(repo, msg, sessionName.value.trim());
      sessionName.value = "";
      initialMsg.value = "";
      openSession({ id: data.session_id, name: data.name, repo: data.repo });
    } catch (err) {
      appendMsg("msg-error", "Failed to create session");
    }
  }

  // -- Hardware Bindings --

  Hardware.bind("scrollUp", () => {
    if (currentView === "sessions") {
      selectedIndex = Math.max(0, selectedIndex - 1);
      renderSessionList();
    } else if (currentView === "chat") {
      chatMessages.scrollTop -= 40;
    }
  });

  Hardware.bind("scrollDown", () => {
    if (currentView === "sessions") {
      selectedIndex = Math.min(sessions.length - 1, selectedIndex + 1);
      renderSessionList();
    } else if (currentView === "chat") {
      chatMessages.scrollTop += 40;
    }
  });

  Hardware.bind("sideClick", () => {
    if (currentView === "sessions" && sessions[selectedIndex]) {
      openSession(sessions[selectedIndex]);
    } else if (currentView === "chat") {
      sendMsg();
    }
  });

  Hardware.bind("longPressStart", async () => {
    pttIndicator.classList.remove("hidden");
    pttIndicator.textContent = "Testing mic...";
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      pttIndicator.textContent = "Mic: YES";
      stream.getTracks().forEach((t) => t.stop());
    } catch (err) {
      pttIndicator.textContent = "Mic: NO (" + err.name + ")";
    }
  });

  Hardware.bind("longPressEnd", () => {
    setTimeout(() => pttIndicator.classList.add("hidden"), 2000);
  });

  // -- Button Handlers --

  document.getElementById("btn-new-session").addEventListener("click", () => showView("new"));
  document.getElementById("btn-back").addEventListener("click", () => {
    if (eventSource) eventSource.close();
    showView("sessions");
  });
  document.getElementById("btn-back-new").addEventListener("click", () => showView("sessions"));
  document.getElementById("btn-start").addEventListener("click", startSession);
  msgInput.addEventListener("keydown", (e) => {
    if (e.key === "Enter") sendMsg();
  });

  // -- Init --

  function initialize() {
    const result = Warren.initFromUrl();
    if (result.ok) {
      showView("sessions");
      return;
    }
    sessionList.textContent = "";
    const empty = document.createElement("div");
    empty.className = "empty-state";
    empty.textContent = "ERR: " + result.reason;
    sessionList.appendChild(empty);

    const debug = document.createElement("div");
    debug.className = "empty-state";
    debug.style.fontSize = "10px";
    debug.style.wordBreak = "break-all";
    debug.textContent = window.location.href;
    sessionList.appendChild(debug);
  }

  initialize();
})();
