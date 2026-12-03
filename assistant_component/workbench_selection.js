// Keep only the user's explicit module snapshots across Streamlit component remounts.
function mountWorkbenchSelection({portal, model, onChange}) {
  const memory = Symbol.for("portfolio.desk.workbench.moduleSelection");
  const store = window[memory] ||= {owner: null, added: new Map(), staged: new Map(), multi: false};
  store.dispose?.();
  const owner = model.workbench?.conversationId;
  const account = model.workbench?.ownerId;
  if ((owner && store.owner && owner !== store.owner) || (account && store.account && account !== store.account)) {
    store.added.clear();
    store.staged.clear();
    store.multi = false;
  }
  if (owner) store.owner = owner;
  if (account) store.account = account;
  const keyOf = entry => JSON.stringify([entry.tab, entry.region]);
  const snapshot = ({tab, region, label, facts}) => ({tab, region, label, facts: structuredClone(facts)});
  const catalog = new Map((model.regionCatalog || []).map(entry => [keyOf(entry), entry]));
  const getSelected = () => Array.from(store.added.values(), snapshot);
  const interactive = 'button,a,input,textarea,select,label,form,summary,video,iframe,[contenteditable]:not([contenteditable="false"]),[role="button"],[role="slider"],[role="scrollbar"],[role="spinbutton"],[role="switch"],[role="checkbox"],[role="radio"],[role="menuitem"],[role="combobox"],[role="listbox"],.vega-actions,.vega-embed details';
  const grid = '[role="grid"],[data-testid="stDataFrame"]';
  const controller = new AbortController();
  const listen = (target, type, fn, options = {}) => target.addEventListener(type, fn, {...options, signal: controller.signal});
  const layer = document.createElement("div");
  layer.className = "wb-selection-layer";
  layer.innerHTML = '<div class="wb-selection-ghost" aria-hidden="true" hidden></div><div class="wb-selection-fallback" data-workbench-drop hidden>Drop into AI workspace</div><div class="wb-selection-bar" role="group" aria-label="Module selection" hidden><span></span><button type="button" data-workbench-add-selection>Add to AI</button><button type="button" data-wb-cancel>Cancel</button></div><span class="wb-selection-announcer" role="status" aria-live="polite"></span>';
  document.body.append(layer);
  const ghost = layer.querySelector(".wb-selection-ghost");
  const fallback = layer.querySelector(".wb-selection-fallback");
  const bar = layer.querySelector(".wb-selection-bar");
  const announcer = layer.querySelector(".wb-selection-announcer");
  const handles = new Map(), keyboardAttrs = new Map();
  const instructions = document.createElement("span");
  instructions.id = "wb-module-instructions";
  instructions.className = "wb-selection-announcer";
  instructions.textContent = "Press Space to select this module. Select more modules, then use Add. Escape cancels.";
  layer.append(instructions);
  let hosts = new Map();
  let gesture = null, frame = 0, disposed = false, suppressClick = null;

  function activeTabName() {
    return document.querySelector('[role="tab"][aria-selected="true"]')?.textContent.trim();
  }
  function blocked() {
    return !!document.querySelector('dialog[open],[role="dialog"][aria-modal="true"],.pda-overlay:not([hidden])');
  }
  function insideViewport(rect, minHeight = 1) {
    return rect && Math.min(innerWidth, rect.right) - Math.max(0, rect.left) > 15
      && Math.min(innerHeight, rect.bottom) - Math.max(0, rect.top) >= minHeight;
  }
  function controlVisible(selector, height) {
    return [...portal.querySelectorAll(selector)].some(el => insideViewport(el.getBoundingClientRect(), height)
      && el.checkVisibility({visibilityProperty: true, opacityProperty: true}));
  }
  function announce(message) { announcer.textContent = message; }
  function setMode(enabled) {
    store.multi = enabled;
    if (!enabled) store.staged.clear();
    refresh();
  }
  function stage(entry) {
    const key = keyOf(entry);
    if (store.added.has(key)) { announce(entry.label + " is already attached."); return; }
    if (store.staged.has(key)) store.staged.delete(key);
    else store.staged.set(key, snapshot(entry));
    refresh();
    announce(store.staged.size + " selected.");
  }
  function add(entries) {
    let count = 0;
    for (const entry of entries) {
      const key = keyOf(entry);
      if (!store.added.has(key)) { store.added.set(key, snapshot(entry)); count++; }
      store.staged.delete(key);
    }
    refresh();
    if (count) {
      announce(count === 1 ? "Module added to AI workspace." : count + " modules added to AI workspace.");
      onChange?.(getSelected());
    }
    return count > 0;
  }
  function commit() {
    const entries = [...store.staged.values()];
    if (!entries.length) return;
    store.multi = false;
    add(entries);
  }
  function remove(entry) {
    if (!entry || !store.added.delete(keyOf(entry))) return false;
    refresh();
    onChange?.(getSelected());
    return true;
  }
  function clear() {
    const hadEntries = store.added.size > 0;
    store.added.clear();
    setMode(false);
    if (hadEntries) onChange?.([]);
  }
  function addRegion(region, tab) {
    const entry = catalog.get(keyOf({tab, region}));
    return !!entry && add([entry]);
  }
  function enableKeyboard(host, entry) {
    if (keyboardAttrs.has(host)) return;
    const attrs = {tabindex: "0", role: "group", "aria-label": entry.label, "aria-describedby": instructions.id};
    for (const name of Object.keys(attrs)) {
      if (host.hasAttribute(name)) delete attrs[name];
      else host.setAttribute(name, attrs[name]);
    }
    keyboardAttrs.set(host, attrs);
  }
  function clearHost(host) {
    delete host.dataset.wbModule;
    delete host.dataset.wbSelectable;
    delete host.dataset.wbStaged;
    delete host.dataset.wbLifted;
    for (const [name, value] of Object.entries(keyboardAttrs.get(host) || {}))
      if (host.getAttribute(name) === value) host.removeAttribute(name);
    keyboardAttrs.delete(host);
  }
  function syncHosts() {
    const next = new Map();
    const tab = activeTabName();
    if (!blocked()) for (const entry of catalog.values()) {
      if (tab && tab !== entry.tab) continue;
      const id = CSS.escape(entry.region);
      const selector = '.st-key-' + CSS.escape(entry.domKey || entry.region) + ',[data-assistant-region="' + id + '"]';
      for (const host of document.querySelectorAll(selector)) {
        if (portal.contains(host) || host.closest('[inert],[hidden],[aria-hidden="true"]')
            || !host.getClientRects().length) continue;
        const old = hosts.get(host);
        if (old && old.region !== entry.region) clearHost(host);
        next.set(host, entry);
      }
    }
    for (const host of hosts.keys()) if (!next.has(host)) clearHost(host);
    hosts = next;
    if (gesture && !hosts.has(gesture.host)) finish();
    refresh();
  }
  function refresh() {
    if (disposed) return;
    const active = new Set();
    const suspended = blocked();
    for (const [host, entry] of hosts) {
      const key = keyOf(entry);
      enableKeyboard(host, entry);
      host.dataset.wbModule = entry.region;
      host.toggleAttribute("data-wb-selectable", store.multi && !suspended);
      host.toggleAttribute("data-wb-staged", store.staged.has(key));
      const r = host.getBoundingClientRect();
      if (!store.multi || suspended || !insideViewport(r) || r.width < 62) continue;
      let handle = handles.get(key);
      if (!handle) {
        handle = document.createElement("button");
        handle.type = "button";
        handle.setAttribute("role", "checkbox");
        handle.className = "wb-module-handle";
        handle.dataset.wbHandle = key;
        layer.append(handle);
        handles.set(key, handle);
      }
      active.add(key);
      const attached = store.added.has(key);
      const title = (attached ? "Already attached: " : "Select ") + entry.label;
      if (handle.getAttribute("aria-label") !== title) { handle.setAttribute("aria-label", title); handle.title = title; }
      handle.disabled = attached;
      handle.setAttribute("aria-checked", String(store.staged.has(key)));
      // An overlay control must not cover a native chart menu, input, or workbench panel.
      const right = Math.min(innerWidth - 38, r.right - 38);
      const top = r.top + 5;
      const spot = [[right,top],[right-38,top],[right,top+36],[right-38,top+36]].find(([x,y]) => {
        if (x < r.left || x+36 > r.right || y < 0 || y+36 > Math.min(innerHeight,r.bottom)) return false;
        return [[5,5],[30,5],[5,30],[30,30]].every(([dx,dy]) => {
          const underneath = document.elementsFromPoint(x + dx, y + dy).find(el => !layer.contains(el));
          return underneath && host.contains(underneath) && !underneath.closest(interactive);
        });
      });
      handle.hidden = !spot;
      if (spot) handle.style.transform = "translate(" + Math.round(spot[0]) + "px," + Math.round(spot[1]) + "px)";
    }
    for (const [key, handle] of handles) if (!active.has(key)) {
      handles.delete(key);
      if (store.multi || suspended || handle.hidden || matchMedia("(prefers-reduced-motion: reduce)").matches) {
        handle.remove();
      } else {
        handle.disabled = true;
        handle.tabIndex = -1;
        handle.removeAttribute("data-wb-handle");
        handle.setAttribute("aria-hidden", "true");
        handle.style.pointerEvents = "none";
        const exit = handle.animate([{opacity: 1}, {opacity: 0}], {duration: 110, fill: "forwards"});
        exit.finished.then(() => handle.remove(), () => handle.remove());
      }
    }
    for (const button of portal.querySelectorAll("[data-workbench-add-selection]")) {
      button.disabled = !store.staged.size;
      button.hidden = !store.multi || !store.staged.size;
    }
    for (const button of portal.querySelectorAll("[data-workbench-cancel-selection]")) button.hidden = !store.multi;
    for (const count of portal.querySelectorAll("[data-workbench-selection-count]"))
      count.textContent = String(store.staged.size);
    bar.hidden = !store.multi || suspended || !!gesture?.dragging || controlVisible("[data-workbench-cancel-selection]", 22);
    bar.querySelector("span").textContent = store.staged.size + " selected";
    bar.querySelector("[data-workbench-add-selection]").hidden = !store.staged.size;
    fallback.hidden = !gesture?.dragging || controlVisible("[data-workbench-drop]", 80);
  }
  function schedule() {
    if (!frame && !disposed) frame = requestAnimationFrame(() => { frame = 0; syncHosts(); });
  }
  function lookup(target) {
    if (!(target instanceof Element)) return null;
    if (portal.contains(target) || layer.contains(target) || target.closest(interactive)
        || (!store.multi && target.closest(grid))) return null;
    for (let el = target; el && el !== document.body; el = el.parentElement)
      if (hosts.has(el)) return {host: el, entry: hosts.get(el)};
    return null;
  }
  function buildDragPreview(g) {
    const group = [...store.staged.values()];
    const primary = group.length && !store.staged.has(keyOf(g.entry)) ? group[0] : g.entry;
    const host = primary === g.entry ? g.host : [...hosts].find(([, entry]) => keyOf(entry) === keyOf(primary))?.[0];
    ghost.innerHTML = '<div class="wb-drag-heading"><strong></strong><span></span></div><div class="wb-drag-content"></div>';
    ghost.querySelector("strong").textContent = primary.label;
    ghost.querySelector(".wb-drag-heading span").textContent = group.length > 1 ? group.length + " modules" : primary.tab;
    ghost.toggleAttribute("data-wb-stack", group.length > 1);
    const preview = ghost.querySelector(".wb-drag-content");
    const plot = host?.querySelector("svg.marks");
    const canvas = host?.querySelector("canvas");
    const metrics = host ? [...host.querySelectorAll('[data-testid="stMetric"]')] : [];
    if (plot) {
      // An SVG loaded as an image has an isolated ID namespace and no interactive live widgets.
      const graphic = plot.cloneNode(true);
      for (const el of graphic.querySelectorAll("script,style,foreignObject,image,animate,set")) el.remove();
      const img = document.createElement("img");
      img.alt = ""; img.draggable = false;
      g.previewUrl = URL.createObjectURL(new Blob([new XMLSerializer().serializeToString(graphic)], {type:"image/svg+xml"}));
      img.src = g.previewUrl;
      preview.append(img);
    } else if (canvas?.width && canvas.height) {
      const thumbnail = document.createElement("canvas");
      thumbnail.width = 440;
      thumbnail.height = Math.max(1, Math.min(210, Math.round(440 * canvas.height / canvas.width)));
      const height = Math.min(canvas.height, thumbnail.height * canvas.width / thumbnail.width);
      thumbnail.getContext("2d").drawImage(canvas, 0, 0, canvas.width, height, 0, 0, thumbnail.width, thumbnail.height);
      preview.append(thumbnail);
    } else if (metrics.length) {
      preview.classList.add("wb-drag-metrics");
      preview.style.backgroundColor = getComputedStyle(host).backgroundColor;
      for (const metric of metrics.slice(0, 3)) {
        const cell = document.createElement("div"), name = document.createElement("span"), value = document.createElement("b");
        const labelSource = metric.querySelector('[data-testid="stMetricLabel"] p,[data-testid="stMetricLabel"]');
        const valueSource = metric.querySelector('[data-testid="stMetricValue"]');
        if (labelSource) {
          name.textContent = labelSource.innerText; name.style.color = getComputedStyle(labelSource.querySelector("p") || labelSource).color;
        }
        if (valueSource) { value.textContent = valueSource.innerText; value.style.color = getComputedStyle(valueSource).color; }
        cell.append(name, value); preview.append(cell);
      }
    } else {
      const rows = host ? [...host.querySelectorAll("h1,h2,h3,h4,.holding-row,tr,p,li,figcaption")]
        .filter(el => el.getClientRects().length && !el.closest("form,input,textarea,select,[aria-hidden=true]"))
        .map(el => el.innerText.trim().replace(/\s+/g, " ")) : group.map(entry => entry.label);
      const lines = [...new Set(rows)].filter(Boolean).slice(0, 4);
      for (const text of lines) { const line = document.createElement("div"); line.textContent = text.slice(0, 140); preview.append(line); }
      if (!lines.length) preview.textContent = primary.tab;
      preview.classList.add("wb-drag-lines");
    }
  }
  function drawGhost(g) {
    if (!g.previewSize) buildDragPreview(g);
    ghost.hidden = false;
    g.previewSize ||= {width: ghost.offsetWidth, height: ghost.offsetHeight};
    const x = Math.max(7, Math.min(g.x + 14, innerWidth - g.previewSize.width - 10));
    const above = g.y - g.previewSize.height - 12;
    const y = Math.max(6, Math.min(above < 6 ? g.y + 15 : above, innerHeight - g.previewSize.height - 10));
    ghost.style.transform = "translate3d(" + x + "px," + y + "px,0)";
  }
  function dropAt(x, y) {
    return document.elementFromPoint(x, y)?.closest("[data-workbench-drop]");
  }
  function highlightDrop(target) {
    for (const el of [fallback, ...portal.querySelectorAll("[data-workbench-drop]")])
      el.toggleAttribute("data-wb-over", el === target);
  }
  function finish() {
    if (!gesture) return;
    clearTimeout(gesture.liftTimer);
    clearTimeout(gesture.multiTimer);
    if (gesture.previewUrl) URL.revokeObjectURL(gesture.previewUrl);
    delete gesture.host.dataset.wbLifted;
    gesture = null;
    ghost.hidden = fallback.hidden = true;
    ghost.replaceChildren();
    highlightDrop(null);
  }
  function begin(event) {
    suppressClick = null;
    if (gesture && event.pointerId !== gesture.pointerId) { finish(); return; }
    if (event.button !== 0 || !event.isPrimary || blocked() || event.ctrlKey || event.metaKey || event.altKey || event.shiftKey) return;
    const found = lookup(event.target);
    if (!found) return;
    const g = gesture = {...found, pointerId: event.pointerId, originX: event.clientX, originY: event.clientY,
      x: event.clientX, y: event.clientY, lifted: false, dragging: false, enteredMulti: false};
    g.liftTimer = setTimeout(() => {
      if (gesture !== g) return;
      g.lifted = true;
      g.host.dataset.wbLifted = "";
      drawGhost(g);
    }, 250);
    if (!store.multi) g.multiTimer = setTimeout(() => {
      if (gesture !== g || g.dragging) return;
      g.enteredMulti = true;
      setMode(true);
      ghost.hidden = true;
      announce("Selection mode. Tap a module or its checkbox to select it. Tap again to remove it.");
    }, 700);
  }
  function move(event) {
    const g = gesture;
    if (!g || event.pointerId !== g.pointerId) return;
    g.x = event.clientX; g.y = event.clientY;
    if (Math.hypot(g.x - g.originX, g.y - g.originY) > 8) {
      if (!g.lifted && store.multi && event.pointerType === "mouse" && store.staged.has(keyOf(g.entry))) g.lifted = true;
      if (!g.lifted) { finish(); return; }
      clearTimeout(g.multiTimer);
      if (!g.dragging) {
        g.dragging = true;
        refresh();
      }
    }
    if (g.lifted) {
      if (event.cancelable) event.preventDefault();
      if (!g.enteredMulti || g.dragging) drawGhost(g);
      if (g.dragging) highlightDrop(dropAt(g.x, g.y));
    }
  }
  function end(event) {
    const g = gesture;
    if (!g || g.pointerId !== event.pointerId) return;
    const drop = g.dragging && dropAt(event.clientX, event.clientY);
    const tap = store.multi && !g.lifted && !g.dragging
      && Math.hypot(event.clientX - g.originX, event.clientY - g.originY) <= 8
      && lookup(document.elementFromPoint(event.clientX, event.clientY))?.host === g.host;
    finish();
    if (!g.lifted && !tap) return;
    if (event.cancelable) event.preventDefault();
    // Suppress only the synthetic click from this gesture; leave the next genuine click alone.
    suppressClick = {host: g.host, key: keyOf(g.entry), until: performance.now() + 450};
    if (tap) { stage(g.entry); return; }
    if (drop) {
      if (store.staged.size) commit();
      else { setMode(false); add([g.entry]); }
    }
    refresh();
  }
  function click(event) {
    const el = event.target instanceof Element ? event.target : null;
    if (!el) return;
    if (event.detail && suppressClick && performance.now() < suppressClick.until
        && (suppressClick.host.contains(el) || el.closest("[data-wb-handle]")?.dataset.wbHandle === suppressClick.key)) {
      event.preventDefault(); event.stopPropagation(); suppressClick = null; return;
    }
    if (el.closest("[data-workbench-add-selection]") && (layer.contains(el) || portal.contains(el))) commit();
    else if ((el.closest("[data-wb-cancel]") && layer.contains(el)) ||
      (el.closest("[data-workbench-cancel-selection]") && portal.contains(el))) setMode(false);
    else if (el.closest("[data-wb-handle]") && layer.contains(el)) {
      const checkbox = el.closest("[data-wb-handle]");
      const entry = catalog.get(checkbox.dataset.wbHandle);
      if (store.multi && !checkbox.disabled && entry) stage(entry);
    }
  }
  listen(document, "pointerdown", begin, {capture: true});
  listen(document, "pointermove", move, {capture: true, passive: false});
  listen(document, "pointerup", end, {capture: true});
  listen(document, "pointercancel", () => { finish(); refresh(); }, {capture: true});
  listen(document, "touchmove", e => { if (gesture?.lifted && e.cancelable) e.preventDefault(); }, {capture: true, passive: false});
  listen(document, "contextmenu", e => { if (gesture?.lifted && gesture.host.contains(e.target)) e.preventDefault(); }, {capture: true});
  listen(document, "click", click, {capture: true});
  listen(document, "keydown", e => {
    if (e.key === "Escape" && (gesture || store.multi) && !blocked()) {
      finish(); setMode(false); e.preventDefault(); e.stopImmediatePropagation();
    } else if ((e.key === " " || e.key === "Enter") && hosts.has(e.target) && !blocked()
               && !e.altKey && !e.ctrlKey && !e.metaKey && !e.shiftKey) {
      e.preventDefault();
      if (!e.repeat) { setMode(true); stage(hosts.get(e.target)); }
    }
  });
  listen(window, "blur", () => { finish(); refresh(); });
  listen(document, "scroll", schedule, {capture: true, passive: true});
  listen(window, "resize", schedule, {passive: true});
  listen(document, "study-tools-change", schedule);
  const observer = new MutationObserver(mutations => {
    if (mutations.some(m => !layer.contains(m.target) && (!portal.contains(m.target)
        || m.target.matches?.(".pda-overlay,dialog,[data-workbench-drop]")))) schedule();
  });
  observer.observe(document.body, {subtree: true, childList: true, attributes: true,
    attributeFilter: ["hidden", "inert", "aria-selected", "aria-hidden", "data-assistant-region", "open"]});
  function dispose() {
    if (disposed) return;
    disposed = true;
    controller.abort();
    observer.disconnect();
    cancelAnimationFrame(frame);
    finish();
    for (const host of hosts.keys()) clearHost(host);
    layer.remove();
    if (store.dispose === dispose) delete store.dispose;
  }
  store.dispose = dispose;
  syncHosts();
  return {getSelected, clear, remove, addRegion, dispose};
}
