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
  function _beep() {
    try {
      const ctx = new (window.AudioContext || window.webkitAudioContext)();
      const osc = ctx.createOscillator();
      const gain = ctx.createGain();
      osc.type = "square";
      osc.frequency.value = 440;
      gain.gain.value = 0.15;
      osc.connect(gain);
      gain.connect(ctx.destination);
      osc.start();
      osc.stop(ctx.currentTime + 0.15);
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
    if (Date.now() - _lastInputTime < QUIET_THRESHOLD_MS) return;
    _beep();
    _flash();
  }

  return { markActivity, fire };
})();
