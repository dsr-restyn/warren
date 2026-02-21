/**
 * Warren API client.
 * Communicates with the Warren server via fetch() and SSE.
 *
 * Auth: device token is embedded in the creation URL (?token=...).
 * The R1 WebView clears localStorage between launches, so we
 * read the token from the URL every time — no pairing exchange.
 */
const Warren = (() => {
  let _serverUrl = "";
  let _token = "";

  function init(serverUrl, token) {
    _serverUrl = serverUrl.replace(/\/$/, "");
    _token = token;
  }

  function _headers() {
    return {
      "Authorization": `Bearer ${_token}`,
      "Content-Type": "application/json",
    };
  }

  async function _fetch(path, opts = {}) {
    const resp = await fetch(`${_serverUrl}${path}`, {
      headers: _headers(),
      ...opts,
    });
    if (!resp.ok) {
      const body = await resp.text();
      throw new Error(`${resp.status}: ${body}`);
    }
    return resp.json();
  }

  /**
   * Initialize from URL token (?token=DEVICE_TOKEN).
   * Returns { ok, reason } for debugging on screen.
   */
  function initFromUrl() {
    const token = new URLSearchParams(window.location.search).get("token");
    if (!token) return { ok: false, reason: "no ?token= in URL" };
    const server = window.location.origin;
    init(server, token);
    return { ok: true };
  }

  async function fetchBackend() {
    return _fetch("/backend");
  }

  async function fetchRepos() {
    return _fetch("/repos");
  }

  async function listSessions() {
    return _fetch("/sessions");
  }

  async function createSession(repo, message, name) {
    const payload = { message, name: name || undefined };
    if (repo) payload.repo = repo;
    return _fetch("/sessions", {
      method: "POST",
      body: JSON.stringify(payload),
    });
  }

  async function sendMessage(sessionId, message) {
    return _fetch(`/sessions/${sessionId}/msg`, {
      method: "POST",
      body: JSON.stringify({ message }),
    });
  }

  async function stopSession(sessionId) {
    return _fetch(`/sessions/${sessionId}/stop`, { method: "POST" });
  }

  async function deleteSession(sessionId) {
    return _fetch(`/sessions/${sessionId}`, { method: "DELETE" });
  }

  async function fetchCommands() {
    return _fetch("/commands");
  }

  async function fetchHistory() {
    return _fetch("/history?limit=10");
  }

  async function fetchSessionMessages(sessionId) {
    return _fetch(`/sessions/${sessionId}/messages`);
  }

  /** Connect to SSE stream for a session. Returns EventSource. */
  function streamSession(sessionId, onEvent, { fresh = false } = {}) {
    const params = `token=${_token}${fresh ? "&fresh=true" : ""}`;
    const url = `${_serverUrl}/sessions/${sessionId}/stream?${params}`;
    const es = new EventSource(url);
    let expectClose = false;

    es.addEventListener("text", (e) => onEvent(JSON.parse(e.data)));
    es.addEventListener("tool", (e) => onEvent(JSON.parse(e.data)));
    es.addEventListener("status", (e) => {
      const data = JSON.parse(e.data);
      if (data.state === "waiting") expectClose = true;
      onEvent(data);
    });
    es.addEventListener("result", (e) => onEvent(JSON.parse(e.data)));
    es.addEventListener("error", (e) => {
      if (e.data) {
        try { onEvent(JSON.parse(e.data)); } catch (_) {}
      }
    });
    es.addEventListener("ping", () => {}); // keepalive

    es.onopen = () => { expectClose = false; };
    es.onerror = () => {
      if (!expectClose) {
        onEvent({ type: "error", message: "Connection lost" });
      }
      expectClose = false;
    };

    return es;
  }

  async function fetchMonitorHealth() {
    return _fetch("/monitor/health");
  }

  async function fetchMonitorAgents() {
    return _fetch("/monitor/agents");
  }

  async function fetchMonitorTasks() {
    return _fetch("/monitor/tasks");
  }

  async function pauseTask(taskId) {
    return _fetch(`/monitor/tasks/${taskId}/pause`, { method: "POST" });
  }

  async function resumeTask(taskId) {
    return _fetch(`/monitor/tasks/${taskId}/resume`, { method: "POST" });
  }

  return {
    init,
    initFromUrl,
    fetchBackend,
    fetchRepos,
    listSessions,
    createSession,
    sendMessage,
    stopSession,
    deleteSession,
    streamSession,
    fetchCommands,
    fetchHistory,
    fetchSessionMessages,
    fetchMonitorHealth,
    fetchMonitorAgents,
    fetchMonitorTasks,
    pauseTask,
    resumeTask,
    get serverUrl() { return _serverUrl; },
    get connected() { return !!_token; },
  };
})();
