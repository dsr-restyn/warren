/**
 * R1 API Probe — diagnostic mode.
 * Triple-tap the WARREN:// title to activate.
 * Tests every API surface, displays results on screen,
 * and sends results to Warren as a new session.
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

    const lines = [];

    function out(text) {
      const line = document.createElement("div");
      line.textContent = text || "\u00a0";
      el.appendChild(line);
      el.scrollTop = el.scrollHeight;
      lines.push(text || "");
    }

    out("=== R1 API PROBE ===");
    out("");

    // 1. PluginMessageHandler
    out("-- PluginMessageHandler --");
    if (typeof PluginMessageHandler !== "undefined") {
      out("+ PRESENT");
      try {
        const methods = Object.getOwnPropertyNames(
          Object.getPrototypeOf(PluginMessageHandler)
        );
        out("  methods: " + methods.join(", "));
      } catch (_) {
        out("  (cannot enumerate methods)");
      }
      for (const k of ["postMessage", "sendMessage", "startSTT", "stopSTT",
        "requestPermission", "getDeviceInfo", "startRecording", "stopRecording"]) {
        if (typeof PluginMessageHandler[k] === "function") {
          out("  ." + k + "() YES");
        }
      }
    } else {
      out("- NOT AVAILABLE");
    }
    out("");

    // 2. onPluginMessage callback
    out("-- onPluginMessage --");
    out(typeof window.onPluginMessage !== "undefined"
      ? "+ callback exists" : "- not set");
    out("");

    // 3. creationSensors
    out("-- creationSensors --");
    if (typeof window.creationSensors !== "undefined") {
      out("+ PRESENT");
      for (const k of Object.keys(window.creationSensors)) {
        out("  ." + k);
      }
    } else {
      out("- NOT AVAILABLE");
    }
    out("");

    // 4. creationStorage
    out("-- creationStorage --");
    if (typeof window.creationStorage !== "undefined") {
      out("+ PRESENT");
      for (const k of Object.keys(window.creationStorage)) {
        out("  ." + k);
      }
    } else {
      out("- NOT AVAILABLE");
    }
    out("");

    // 5. navigator.mediaDevices
    out("-- MediaDevices --");
    if (navigator.mediaDevices) {
      out("+ navigator.mediaDevices exists");
      if (navigator.mediaDevices.getUserMedia) {
        out("+ getUserMedia available");
        try {
          const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
          out("++ MIC ACCESS GRANTED");
          stream.getTracks().forEach((t) => t.stop());
        } catch (err) {
          out("- MIC DENIED: " + err.message);
        }
      } else {
        out("- getUserMedia missing");
      }
      if (navigator.mediaDevices.enumerateDevices) {
        try {
          const devices = await navigator.mediaDevices.enumerateDevices();
          const audio = devices.filter((d) => d.kind === "audioinput");
          out("  audio inputs: " + audio.length);
          audio.forEach((d, i) => out("    [" + i + "] " + (d.label || "(no label)")));
        } catch (_) {
          out("  (enumerate failed)");
        }
      }
    } else {
      out("- NOT AVAILABLE");
    }
    out("");

    // 6. AudioContext / WebAudio
    out("-- WebAudio --");
    const AC = window.AudioContext || window.webkitAudioContext;
    out(AC ? "+ AudioContext available" : "- NOT AVAILABLE");
    out("");

    // 7. MediaRecorder
    out("-- MediaRecorder --");
    out(typeof MediaRecorder !== "undefined" ? "+ AVAILABLE" : "- NOT AVAILABLE");
    out("");

    // 8. SpeechRecognition (Web Speech API)
    out("-- SpeechRecognition --");
    const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
    out(SR ? "+ AVAILABLE" : "- NOT AVAILABLE");
    out("");

    // 9. SpeechSynthesis (TTS)
    out("-- SpeechSynthesis --");
    out(window.speechSynthesis
      ? "+ AVAILABLE (" + window.speechSynthesis.getVoices().length + " voices)"
      : "- NOT AVAILABLE");
    out("");

    // 10. Permissions API
    out("-- Permissions API --");
    if (navigator.permissions) {
      out("+ PRESENT");
      for (const perm of ["microphone", "camera", "notifications"]) {
        try {
          const status = await navigator.permissions.query({ name: perm });
          out("  " + perm + ": " + status.state);
        } catch (_) {
          out("  " + perm + ": (query failed)");
        }
      }
    } else {
      out("- NOT AVAILABLE");
    }
    out("");

    // 11. Scan window for rabbit/creation/plugin globals
    out("-- Global scan --");
    const interesting = [];
    const skip = new Set([
      "AudioContext", "webkitAudioContext", "AudioNode", "AudioParam",
      "AudioBuffer", "AudioListener", "AudioDestinationNode", "AudioWorklet",
      "AudioWorkletNode", "AudioScheduledSourceNode", "AudioProcessingEvent",
      "AudioBufferSourceNode", "SpeechSynthesis", "SpeechSynthesisEvent",
      "SpeechSynthesisUtterance", "SpeechSynthesisVoice", "speechSynthesis",
    ]);
    for (const k of Object.getOwnPropertyNames(window)) {
      const kl = k.toLowerCase();
      if ((kl.includes("rabbit") || kl.includes("creation") ||
          kl.includes("plugin") || kl.includes("r1") ||
          kl.includes("stt") || kl.includes("tts") ||
          kl.includes("speech") || kl.includes("voice") ||
          kl.includes("mic") || kl.includes("audio")) && !skip.has(k)) {
        interesting.push(k);
      }
    }
    if (interesting.length) {
      interesting.forEach((k) => out("  " + k + ": " + typeof window[k]));
    } else {
      out("  (none found)");
    }
    out("");

    // 12. User agent
    out("-- User Agent --");
    const ua = navigator.userAgent;
    for (let i = 0; i < ua.length; i += 60) {
      out(ua.substring(i, i + 60));
    }
    out("");

    out("=== PROBE COMPLETE ===");

    // Send results to Warren as a new session
    if (typeof Warren !== "undefined" && Warren.connected) {
      out("");
      out("Sending to Warren...");
      try {
        await Warren.createSession(
          null,
          "[R1 PROBE RESULTS]\n" + lines.join("\n"),
          "R1-Probe"
        );
        out("+ Sent! Check Warren.");
      } catch (err) {
        out("- Send failed: " + err.message);
      }
    } else {
      out("");
      out("(Warren not connected)");
    }

    out("Triple-tap title to re-run");
  }

  return { attach };
})();
