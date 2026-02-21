/**
 * Warren notification system.
 * CRT-style audio beep + visual overlay when Claude completes a task.
 */
const Notify = (() => {
  let _lastInputTime = 0;
  const QUIET_THRESHOLD_MS = 5000;

  /** Track user input activity. */
  function markActivity() {
    _lastInputTime = Date.now();
  }

  /** Play a CRT-style beep via Web Audio API. */
  let _audioCtx = null;
  function _beep() {
    try {
      if (!_audioCtx) {
        _audioCtx = new (window.AudioContext || window.webkitAudioContext)();
      }
      const osc = _audioCtx.createOscillator();
      const gain = _audioCtx.createGain();
      osc.type = "square";
      osc.frequency.value = 440;
      gain.gain.value = 0.15;
      osc.connect(gain);
      gain.connect(_audioCtx.destination);
      osc.start();
      osc.stop(_audioCtx.currentTime + 0.15);
      osc.onended = () => { osc.disconnect(); gain.disconnect(); };
    } catch (_) {
      // Web Audio not available — skip silently
    }
  }

  /** Show visual overlay. */
  function _flash() {
    const overlay = document.getElementById("notify-overlay");
    if (!overlay) return;
    overlay.classList.add("visible");
    setTimeout(() => overlay.classList.remove("visible"), 2000);
  }

  /** Fire notification if user has been idle. */
  function fire() {
    const idleMs = Date.now() - _lastInputTime;
    const banner = document.getElementById("debug-banner");
    if (banner) {
      const line = document.createElement("div");
      line.textContent = new Date().toLocaleTimeString() + " NOTIFY idle=" + idleMs + "ms thr=" + QUIET_THRESHOLD_MS;
      banner.appendChild(line);
      banner.scrollTop = banner.scrollHeight;
    }
    if (idleMs < QUIET_THRESHOLD_MS) return;
    _beep();
    _flash();
  }

  return { markActivity, fire };
})();
