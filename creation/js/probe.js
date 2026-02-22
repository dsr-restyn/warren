/**
 * R1 API Probe — diagnostic mode.
 * Triple-click the connection dot to activate.
 * Tests every API surface and displays results on screen.
 */
const Probe = (() => {
  let clickCount = 0;
  let clickTimer = null;

  function attach(triggerEl, containerEl) {
    function onTap() {
      clickCount++;
      if (clickTimer) clearTimeout(clickTimer);
      if (clickCount >= 3) {
        clickCount = 0;
        run(containerEl);
      } else {
        clickTimer = setTimeout(() => { clickCount = 0; }, 800);
      }
    }
    triggerEl.addEventListener("click", onTap);
    triggerEl.addEventListener("touchend", (e) => {
      e.preventDefault();
      onTap();
    });
  }

  async function run(container) {
    container.innerHTML = "";
    const el = document.createElement("div");
    el.style.cssText =
      "padding:6px;font-size:9px;line-height:1.4;color:#33ff33;font-family:monospace;overflow-y:auto;height:100%;";
    container.appendChild(el);

    log(el, "=== R1 API PROBE ===");
    log(el, "");

    // 1. PluginMessageHandler
    log(el, "-- PluginMessageHandler --");
    if (typeof PluginMessageHandler !== "undefined") {
      log(el, "✓ PRESENT");
      try {
        const methods = Object.getOwnPropertyNames(
          Object.getPrototypeOf(PluginMessageHandler)
        );
        log(el, "  methods: " + methods.join(", "));
      } catch (_) {
        log(el, "  (cannot enumerate methods)");
      }
      // probe keys
      for (const k of ["postMessage", "sendMessage", "startSTT", "stopSTT",
        "requestPermission", "getDeviceInfo", "startRecording", "stopRecording"]) {
        if (typeof PluginMessageHandler[k] === "function") {
          log(el, "  ." + k + "() ✓");
        }
      }
    } else {
      log(el, "✗ NOT AVAILABLE");
    }
    log(el, "");

    // 2. onPluginMessage callback
    log(el, "-- onPluginMessage --");
    log(el, typeof window.onPluginMessage !== "undefined"
      ? "✓ callback exists" : "✗ not set");
    log(el, "");

    // 3. creationSensors
    log(el, "-- creationSensors --");
    if (typeof window.creationSensors !== "undefined") {
      log(el, "✓ PRESENT");
      for (const k of Object.keys(window.creationSensors)) {
        log(el, "  ." + k);
      }
    } else {
      log(el, "✗ NOT AVAILABLE");
    }
    log(el, "");

    // 4. creationStorage
    log(el, "-- creationStorage --");
    if (typeof window.creationStorage !== "undefined") {
      log(el, "✓ PRESENT");
      for (const k of Object.keys(window.creationStorage)) {
        log(el, "  ." + k);
      }
    } else {
      log(el, "✗ NOT AVAILABLE");
    }
    log(el, "");

    // 5. navigator.mediaDevices
    log(el, "-- MediaDevices --");
    if (navigator.mediaDevices) {
      log(el, "✓ navigator.mediaDevices exists");
      if (navigator.mediaDevices.getUserMedia) {
        log(el, "✓ getUserMedia available");
        // Actually try to get mic
        try {
          const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
          log(el, "✓✓ MIC ACCESS GRANTED");
          stream.getTracks().forEach((t) => t.stop());
        } catch (err) {
          log(el, "✗ MIC DENIED: " + err.message);
        }
      } else {
        log(el, "✗ getUserMedia missing");
      }
      if (navigator.mediaDevices.enumerateDevices) {
        try {
          const devices = await navigator.mediaDevices.enumerateDevices();
          const audio = devices.filter((d) => d.kind === "audioinput");
          log(el, "  audio inputs: " + audio.length);
          audio.forEach((d, i) => log(el, "    [" + i + "] " + (d.label || "(no label)")));
        } catch (_) {
          log(el, "  (enumerate failed)");
        }
      }
    } else {
      log(el, "✗ NOT AVAILABLE");
    }
    log(el, "");

    // 6. AudioContext / WebAudio
    log(el, "-- WebAudio --");
    const AC = window.AudioContext || window.webkitAudioContext;
    log(el, AC ? "✓ AudioContext available" : "✗ NOT AVAILABLE");
    log(el, "");

    // 7. MediaRecorder
    log(el, "-- MediaRecorder --");
    log(el, typeof MediaRecorder !== "undefined"
      ? "✓ AVAILABLE" : "✗ NOT AVAILABLE");
    log(el, "");

    // 8. SpeechRecognition (Web Speech API)
    log(el, "-- SpeechRecognition --");
    const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
    log(el, SR ? "✓ AVAILABLE" : "✗ NOT AVAILABLE");
    log(el, "");

    // 9. SpeechSynthesis (TTS)
    log(el, "-- SpeechSynthesis --");
    log(el, window.speechSynthesis
      ? "✓ AVAILABLE (" + window.speechSynthesis.getVoices().length + " voices)"
      : "✗ NOT AVAILABLE");
    log(el, "");

    // 10. Permissions API
    log(el, "-- Permissions API --");
    if (navigator.permissions) {
      log(el, "✓ PRESENT");
      for (const perm of ["microphone", "camera", "notifications"]) {
        try {
          const status = await navigator.permissions.query({ name: perm });
          log(el, "  " + perm + ": " + status.state);
        } catch (_) {
          log(el, "  " + perm + ": (query failed)");
        }
      }
    } else {
      log(el, "✗ NOT AVAILABLE");
    }
    log(el, "");

    // 11. Scan window for rabbit/creation/plugin globals
    log(el, "-- Global scan --");
    const interesting = [];
    for (const k of Object.getOwnPropertyNames(window)) {
      const kl = k.toLowerCase();
      if (kl.includes("rabbit") || kl.includes("creation") ||
          kl.includes("plugin") || kl.includes("r1") ||
          kl.includes("stt") || kl.includes("tts") ||
          kl.includes("speech") || kl.includes("voice") ||
          kl.includes("mic") || kl.includes("audio")) {
        if (!["AudioContext", "webkitAudioContext", "AudioNode",
              "AudioParam", "AudioBuffer", "AudioListener",
              "AudioDestinationNode", "AudioWorklet",
              "AudioWorkletNode", "AudioScheduledSourceNode",
              "AudioProcessingEvent", "AudioBufferSourceNode",
              "SpeechSynthesis", "SpeechSynthesisEvent",
              "SpeechSynthesisUtterance", "SpeechSynthesisVoice",
              "speechSynthesis"].includes(k)) {
          interesting.push(k);
        }
      }
    }
    if (interesting.length) {
      interesting.forEach((k) => log(el, "  " + k + ": " + typeof window[k]));
    } else {
      log(el, "  (none found)");
    }
    log(el, "");

    // 12. User agent
    log(el, "-- User Agent --");
    log(el, navigator.userAgent.substring(0, 80));
    if (navigator.userAgent.length > 80) log(el, navigator.userAgent.substring(80));
    log(el, "");

    log(el, "=== PROBE COMPLETE ===");
    log(el, "Triple-click dot to re-run");
  }

  function log(el, text) {
    const line = document.createElement("div");
    line.textContent = text || "\u00a0";
    el.appendChild(line);
    el.scrollTop = el.scrollHeight;
  }

  return { attach };
})();
