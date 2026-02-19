/**
 * Warren API client.
 * Communicates with the Warren server via fetch() and SSE.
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

  /** Exchange pairing token for device token. */
  async function pair(serverUrl, pairingToken) {
    const resp = await fetch(`${serverUrl}/pair/confirm`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        pairing_token: pairingToken,
        device_name: "Rabbit R1",
      }),
    });
    if (!resp.ok) throw new Error("Pairing failed");
    const data = await resp.json();
    init(serverUrl, data.device_token);

    // Persist credentials
    if (typeof creationStorage !== "undefined" && creationStorage.secure) {
      creationStorage.secure.setItem("warren_server", serverUrl);
      creationStorage.secure.setItem("warren_token", data.device_token);
    } else {
      localStorage.setItem("warren_server", serverUrl);
      localStorage.setItem("warren_token", data.device_token);
    }

    return data;
  }

  /** Load saved credentials. Returns true if found. */
  function loadCredentials() {
    let server, token;
    if (typeof creationStorage !== "undefined" && creationStorage.secure) {
      server = creationStorage.secure.getItem("warren_server");
      token = creationStorage.secure.getItem("warren_token");
    } else {
      server = localStorage.getItem("warren_server");
      token = localStorage.getItem("warren_token");
    }
    if (server && token) {
      init(server, token);
      return true;
    }
    return false;
  }

  /** Auto-pair from URL hash fragment (set during install QR). */
  async function autoPairFromHash() {
    const hash = window.location.hash.substring(1);
    if (!hash) return false;
    const params = new URLSearchParams(hash);
    const pairToken = params.get("pair");
    if (!pairToken) return false;
    // Use own origin as server URL (always correct behind proxy)
    const server = window.location.origin;
    try {
      await pair(server, pairToken);
      window.location.hash = "";
      return true;
    } catch (err) {
      console.error("Auto-pair failed:", err);
      return false;
    }
  }

  async function fetchRepos() {
    return _fetch("/repos");
  }

  async function listSessions() {
    return _fetch("/sessions");
  }

  async function createSession(repo, message, name) {
    return _fetch("/sessions", {
      method: "POST",
      body: JSON.stringify({ repo, message, name: name || undefined }),
    });
  }

  async function sendMessage(sessionId, message) {
    return _fetch(`/sessions/${sessionId}/msg`, {
      method: "POST",
      body: JSON.stringify({ message }),
    });
  }

  async function deleteSession(sessionId) {
    return _fetch(`/sessions/${sessionId}`, { method: "DELETE" });
  }

  /** Connect to SSE stream for a session. Returns EventSource. */
  function streamSession(sessionId, onEvent) {
    const url = `${_serverUrl}/sessions/${sessionId}/stream`;
    const es = new EventSource(url);

    // Custom headers not supported by EventSource natively.
    // For auth, the server should also accept token as query param.
    // Fallback: use fetch-based SSE if needed.

    es.addEventListener("text", (e) => onEvent(JSON.parse(e.data)));
    es.addEventListener("tool", (e) => onEvent(JSON.parse(e.data)));
    es.addEventListener("status", (e) => onEvent(JSON.parse(e.data)));
    es.addEventListener("result", (e) => onEvent(JSON.parse(e.data)));
    es.addEventListener("error", (e) => onEvent(JSON.parse(e.data)));
    es.addEventListener("ping", () => {}); // keepalive

    es.onerror = () => {
      onEvent({ type: "error", message: "Connection lost" });
    };

    return es;
  }

  return {
    init,
    pair,
    loadCredentials,
    fetchRepos,
    listSessions,
    createSession,
    sendMessage,
    deleteSession,
    streamSession,
    get serverUrl() { return _serverUrl; },
    autoPairFromHash,
    get connected() { return !!_token; },
  };
})();
