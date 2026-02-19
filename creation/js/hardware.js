/**
 * R1 hardware input bindings.
 * Maps physical inputs to app actions.
 */
const Hardware = (() => {
  const callbacks = {
    scrollUp: null,
    scrollDown: null,
    sideClick: null,
    longPressStart: null,
    longPressEnd: null,
  };

  function bind(event, fn) {
    callbacks[event] = fn;
  }

  // R1 Creations SDK events
  if (typeof creation !== "undefined") {
    if (creation.onScrollUp) {
      creation.onScrollUp(() => callbacks.scrollUp && callbacks.scrollUp());
    }
    if (creation.onScrollDown) {
      creation.onScrollDown(() => callbacks.scrollDown && callbacks.scrollDown());
    }
    if (creation.onSideClick) {
      creation.onSideClick(() => callbacks.sideClick && callbacks.sideClick());
    }
    if (creation.onLongPressStart) {
      creation.onLongPressStart(() => callbacks.longPressStart && callbacks.longPressStart());
    }
    if (creation.onLongPressEnd) {
      creation.onLongPressEnd(() => callbacks.longPressEnd && callbacks.longPressEnd());
    }
  }

  // Keyboard fallbacks for browser testing
  document.addEventListener("keydown", (e) => {
    switch (e.key) {
      case "ArrowUp":
        e.preventDefault();
        callbacks.scrollUp && callbacks.scrollUp();
        break;
      case "ArrowDown":
        e.preventDefault();
        callbacks.scrollDown && callbacks.scrollDown();
        break;
      case "Enter":
        callbacks.sideClick && callbacks.sideClick();
        break;
    }
  });

  return { bind };
})();
