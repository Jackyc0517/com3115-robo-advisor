// Both panes read this single height, so the separator follows the pointer without a server round trip.
function mountWorkbenchResize(portal, state, modeChanged) {
  const grip = portal.querySelector(".wb-resize-grip");
  const panel = portal.querySelector(".pda-panel");
  const root = document.documentElement;
  const storageKey = "portfolio.workbench.heightPercent";
  const defaultPercent = 40;
  const events = new AbortController();
  function listen(target, type, handler) {
    target.addEventListener(type, handler, {signal: events.signal});
  }
  if (!Number.isFinite(state.workbenchHeightPercent)) {
    let saved = NaN;
    try { saved = Number.parseFloat(localStorage.getItem(storageKey)); } catch {}
    state.workbenchHeightPercent = saved > 0 && saved < 100 ? saved : defaultPercent;
  }
  let drag = null;
  let lastTap = null;
  let displayed = null, target = null, frame = 0;
  const reduced = matchMedia("(prefers-reduced-motion: reduce)");

  function limits(height = window.innerHeight) {
    // Keep the composer usable and a section of the dashboard reachable on short displays.
    const h = Math.max(1, height);
    return {min: Math.ceil(Math.min(35, 18000 / h)), max: Math.floor(100 - Math.min(24, 14000 / h))};
  }
  function clamp(value, {min, max}) { return Math.min(max, Math.max(min, value)); }
  function paint(value) {
    displayed = value;
    root.style.setProperty("--desk-workbench-height", value + "dvh");
  }
  function stopMotion() { cancelAnimationFrame(frame); frame = 0; }
  function sync(bounds = limits(), animate = false) {
    const chosen = clamp(state.workbenchHeightPercent, bounds);
    const value = state.expanded ? clamp(Math.max(76, chosen + 10), bounds) : chosen;
    grip.setAttribute("aria-valuemin", String(bounds.min));
    grip.setAttribute("aria-valuemax", String(bounds.max));
    grip.setAttribute("aria-valuenow", String(value));
    grip.setAttribute("aria-valuetext", Math.round(value) + " percent of the window");
    if (value === target && (frame || value === displayed)) return;
    target = value;
    stopMotion();
    if (!animate || reduced.matches || drag || displayed === null) { paint(value); return; }
    const from = displayed, began = performance.now();
    const step = time => {
      const t = Math.min(1, Math.max(0, (time - began) / 150));
      paint(t === 1 ? value : from + (value - from) * (1 - (1 - t) ** 3));
      frame = t < 1 ? requestAnimationFrame(step) : 0;
    };
    frame = requestAnimationFrame(step);
  }
  function remember() {
    try { localStorage.setItem(storageKey, String(state.workbenchHeightPercent)); } catch {}
  }
  function change(value, bounds = limits(), animate = false) {
    state.workbenchHeightPercent = Math.round(clamp(value, bounds) * 100) / 100;
    if (state.expanded) {
      state.expanded = false;
      modeChanged(animate);
    }
    sync(bounds, animate);
  }
  function reset() {
    change(defaultPercent, limits(), true);
    remember();
  }
  function finish(cancelled) {
    if (!drag) return;
    const gesture = drag;
    drag = null;
    root.removeAttribute("data-workbench-resizing");
    if (grip.hasPointerCapture(gesture.id)) grip.releasePointerCapture(gesture.id);
    if (!gesture.moved) { sync(undefined,true); return; }
    if (cancelled) {
      state.workbenchHeightPercent = gesture.original;
      state.expanded = gesture.wasExpanded;
      modeChanged();
    } else remember();
  }
  listen(grip, "pointerdown", event => {
    if (drag || !event.isPrimary || event.button !== 0) return;
    event.preventDefault();
    grip.focus({preventScroll:true});
    const box = panel.getBoundingClientRect();
    stopMotion();
    const height = window.innerHeight;
    drag = {id:event.pointerId, y:event.clientY, x:event.clientX, offset:event.clientY - box.top,
      bottom:box.bottom, height, bounds:limits(height), moved:false,
      original:state.workbenchHeightPercent, wasExpanded:Boolean(state.expanded)};
    grip.setPointerCapture(event.pointerId);
    root.setAttribute("data-workbench-resizing","");
  });
  function move(event) {
    if (!drag || drag.id !== event.pointerId) return;
    if (!drag.moved && Math.abs(event.clientY - drag.y) < 2) return;
    drag.moved = true;
    change(100 * (drag.bottom - event.clientY + drag.offset) / drag.height, drag.bounds);
  }
  listen(grip, "pointermove", move);
  listen(grip, "pointerup", event => {
    if (!drag || drag.id !== event.pointerId) return;
    move(event);
    const tap = !drag.moved && event.pointerType === "touch";
    finish(false);
    if (tap && lastTap && event.timeStamp - lastTap.time < 350 &&
        Math.hypot(event.clientX - lastTap.x, event.clientY - lastTap.y) < 24) {
      lastTap = null;
      reset();
    } else lastTap = tap ? {x:event.clientX, y:event.clientY, time:event.timeStamp} : null;
  });
  listen(grip, "pointercancel", () => finish(true));
  listen(grip, "lostpointercapture", () => finish(false));
  listen(grip, "dblclick", reset);
  listen(grip, "keydown", event => {
    if (event.altKey || event.metaKey || event.ctrlKey) return;
    const bounds = limits();
    const step = event.shiftKey ? 10 : 2;
    const values = {ArrowUp:target + step, ArrowDown:target - step,
      Home:bounds.min, End:bounds.max, Enter:defaultPercent};
    if (!Object.hasOwn(values, event.key)) return;
    event.preventDefault();
    change(values[event.key], bounds, event.key !== "ArrowUp" && event.key !== "ArrowDown");
    remember();
  });
  const cancel = event => {
    if (drag && event.key === "Escape") {
      event.preventDefault(); event.stopImmediatePropagation(); finish(true);
    }
  };
  document.addEventListener("keydown", cancel, {capture:true, signal:events.signal});
  listen(window, "resize", () => { finish(false); sync(); });
  listen(window, "blur", () => finish(false));
  listen(reduced, "change", () => { if (reduced.matches && frame) { stopMotion(); paint(target); } });
  sync();
  return {sync, dispose() { finish(false); stopMotion(); events.abort(); }};
}
