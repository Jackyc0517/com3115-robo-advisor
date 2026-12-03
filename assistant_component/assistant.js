const assistantStateKey = Symbol.for("portfolio.desk.assistant");
const chartRegions = new Set(["performance", "market_chart"]);
const modal = '[role="dialog"][aria-modal="true"],[data-testid="stDialog"] [role="dialog"],[data-testid="stDialog"][role="dialog"],[role="dialog"] [data-testid="stDialog"]';
const excluded = [
  "form", "input", "textarea", "select", "button", "option", "script", "style", "svg", "canvas",
  "[contenteditable]:not([contenteditable=false])", "[hidden]", "[aria-hidden=true]", "[role=dialog]:not([aria-modal=false])",
  "[role=combobox]", "[role=listbox]", '[data-testid="stSelectbox"]', '[data-testid="stDialog"]', ".pda",
].join(",");

function activeTab() {
  return document.querySelector('[role="tab"][aria-selected="true"]')?.textContent.trim() || "";
}
function regionsOnPage(labels, domKeys) {
  const visible = [];
  for (const id of Object.keys(labels)) {
    const escaped = CSS.escape(id);
    const selector = '.st-key-' + CSS.escape(domKeys[id] || id) + ',.st-key-assistant_region_' + escaped + ',[data-assistant-region="' + escaped + '"]';
    for (const el of document.querySelectorAll(selector)) {
      if (el.closest('[role="dialog"]:not([aria-modal=false]),[data-testid="stDialog"],[hidden],[inert],[aria-hidden=true],.pda') || !el.getClientRects().length) continue;
      const rect = el.getBoundingClientRect();
      if (rect.width > 0 && rect.height > 0) visible.push({id, el, rect});
    }
  }
  return visible;
}
function intersects(a, b) {
  return a.left < b.right && a.right > b.left && a.top < b.bottom && a.bottom > b.top;
}
function plotRange(el, area) {
  const surface = el.querySelector("svg.marks .mark-group.role-frame.root > g > path.background");
  if (!surface) return null;
  const plot = surface.getBoundingClientRect();
  if (!plot.width || !plot.height || !intersects(plot, area)) return null;
  const start = Math.max(0, (area.left - plot.left) / plot.width);
  const end = Math.min(1, (area.right - plot.left) / plot.width);
  return end > start ? [Number(start.toFixed(5)), Number(end.toFixed(5))] : null;
}
function selectedText(el, area) {
  const notes = [];
  const walker = document.createTreeWalker(el, NodeFilter.SHOW_TEXT);
  const range = document.createRange();
  let total = 0;
  while (walker.nextNode() && total < 260 && notes.length < 7) {
    const node = walker.currentNode;
    if (!node.textContent.trim() || node.parentElement.closest(excluded) ||
        !node.parentElement.checkVisibility({visibilityProperty: true, opacityProperty: true})) continue;
    range.selectNodeContents(node);
    if (![...range.getClientRects()].some(rect => intersects(area, rect))) continue;
    const words = [];
    for (const match of node.textContent.matchAll(/\S+/g)) {
      range.setStart(node, match.index);
      range.setEnd(node, match.index + match[0].length);
      const readable = [...range.getClientRects()].some(rect => {
        if (!intersects(area, rect)) return false;
        // A scrolled or clipped word can still report a rectangle. Check the actual surface below the picker.
        const x = (Math.max(area.left, rect.left) + Math.min(area.right, rect.right)) / 2;
        const y = (Math.max(area.top, rect.top) + Math.min(area.bottom, rect.bottom)) / 2;
        const target = document.elementsFromPoint(x, y).find(element => !element.closest(".pda"));
        return target && (target.contains(node.parentElement) || node.parentElement.contains(target));
      });
      if (readable) words.push(match[0]);
      if (words.length >= 22) break;
    }
    const snippet = words.join(" ").slice(0, Math.min(105, 260 - total));
    if (snippet && !notes.includes(snippet)) { notes.push(snippet); total += snippet.length; }
  }
  return notes;
}
function capture(labels, area, domKeys) {
  const scope = {regions: [], excerpts: {}, xRanges: {}, tab: activeTab()};
  const tool = document.querySelector(".study-detail-host[data-assistant-region]:not([hidden])");
  const cover = tool?.getBoundingClientRect();
  for (const {id, el, rect} of regionsOnPage(labels, domKeys)) {
    if (!intersects(area, rect) || scope.regions.includes(id)) continue;
    if (cover && !tool.contains(el) && Math.max(rect.left, area.left) >= cover.left
        && Math.min(rect.right, area.right) <= cover.right && Math.max(rect.top, area.top) >= cover.top
        && Math.min(rect.bottom, area.bottom) <= cover.bottom) continue;
    scope.regions.push(id);
    const excerpt = selectedText(el, area);
    if (excerpt.length) scope.excerpts[id] = excerpt;
    const fraction = chartRegions.has(id) && plotRange(el, area);
    if (fraction) scope.xRanges[id] = fraction;
  }
  return scope;
}
function chartDateLabel(domain, fractions) {
  if (!Array.isArray(domain) || domain.length !== 2) return "";
  const endpoints = domain.map(value => Date.parse(String(value).slice(0, 10) + "T00:00:00Z"));
  if (!endpoints.every(Number.isFinite) || endpoints[1] < endpoints[0]) return "";
  const format = new Intl.DateTimeFormat("en-GB", {day:"numeric", month:"short", year:"numeric", timeZone:"UTC"});
  const days = fractions.map(fraction => new Date(endpoints[0] + (endpoints[1] - endpoints[0]) * fraction));
  return format.formatRange(days[0], days[1]);
}
function studySelection() {
  const root = document.querySelector(".study-apps");
  if (!root) return {};
  const {activeTool, firstBand, secondBand, modelRequestId} = root.dataset;
  return {activeTool, firstBand, secondBand, modelRequestId: modelRequestId || null};
}

function selectionScene(scope) {
  const {activeTool, firstBand, secondBand} = studySelection();
  const tool = scope.regions.includes(activeTool) ? activeTool : "";
  return JSON.stringify([activeTab(), tool, ...(tool === "comparison" ? [firstBand, secondBand] : [])]);
}

const imageLimit = 6, imageBytes = 2 * 1024 * 1024, totalImageBytes = 8 * 1024 * 1024;
const imageQuestion = "What do these images show?";

function dataUrlFromBlob(blob) {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(reader.result);
    reader.onerror = () => reject(new Error("The image could not be read."));
    reader.readAsDataURL(blob);
  });
}

async function imageBlob(file) {
  const bytes = new Uint8Array(await file.slice(0, 12).arrayBuffer());
  const header = String.fromCharCode(...bytes);
  let mime;
  if (header.startsWith("\x89PNG\r\n\x1a\n")) mime = "image/png";
  else if (bytes[0] === 255 && bytes[1] === 216 && bytes[2] === 255) mime = "image/jpeg";
  else if (header.startsWith("RIFF") && header.slice(8) === "WEBP") mime = "image/webp";
  if (!mime) throw new Error("Choose a PNG, JPEG or WebP image.");
  return file.slice(0, file.size, mime);
}

async function prepareImage(source, remaining) {
  const limit = Math.min(imageBytes, remaining);
  if (limit <= 0) throw new Error("The images have reached the 8 MiB total. Remove an image to make room.");
  const blob = typeof source === "string" ? null : await imageBlob(source);
  const src = blob ? URL.createObjectURL(blob) : source;
  try {
    let size = blob?.size;
    if (!blob) {
      const header = /^data:image\/(?:png|jpeg|webp);base64,/i.exec(src);
      if (!header) throw new Error("The captured image was unreadable.");
      size = (src.length - header[0].length) * 3 / 4 - (src.endsWith("==") ? 2 : src.endsWith("=") ? 1 : 0);
    }
    const img = new Image();
    img.src = src;
    try { await img.decode(); } catch { throw new Error("This image could not be decoded."); }
    const width = img.naturalWidth, height = img.naturalHeight;
    const longest = Math.max(width, height);
    const maxScale = Math.min(1, 8000 / longest, Math.sqrt(16_777_216 / (width * height)));
    if (size <= limit && maxScale === 1) return {src: blob ? await dataUrlFromBlob(blob) : src, bytes: size};
    const canvas = document.createElement("canvas");
    let scale = size <= limit ? maxScale : Math.min(maxScale, 2400 / longest, Math.sqrt(limit / size));
    for (let i = 0; i < 5; i++) {
      canvas.width = Math.max(1, Math.floor(width * scale));
      canvas.height = Math.max(1, Math.floor(height * scale));
      canvas.getContext("2d").drawImage(img, 0, 0, canvas.width, canvas.height);
      const reduced = await new Promise(resolve => canvas.toBlob(resolve, "image/webp", .88));
      if (!reduced) break;
      if (reduced.size <= limit) return {src: await dataUrlFromBlob(reduced), bytes: reduced.size};
      scale *= Math.min(.78, .92 * Math.sqrt(limit / reduced.size));
    }
    throw new Error("This image could not fit the 2 MiB image and 8 MiB total limits. Try a smaller image.");
  } finally {
    if (blob) URL.revokeObjectURL(src);
  }
}

function starterQuestion(scope, currentReady) {
  const ids = scope?.regions || [];
  if (Object.keys(scope?.xRanges || {}).length) return "What changed during the selected period?";
  if (ids.length > 1) return "How do the selected figures relate to each other?";
  if (ids.length) {
    const prompts = {
      holdings: "How do the displayed ETF weights compare?",
      market_chart: "How did the displayed ETF prices change over this period?",
      asset_experiment: "How do the original and expanded ETF universes compare?",
      market_stats: "What do these volatility and correlation figures tell me?",
      comparison: "How do the two selected portfolios differ?",
      current_holdings: "How should I read these latest estimated weights?",
      recent_prices_panel: "What do the latest closing prices show?",
      performance: "How did this portfolio perform against equal weight?",
      metrics: "How should I interpret these return and risk figures?",
    };
    return prompts[ids[0]] || "Explain the selected area in plain English.";
  }
  const tab = activeTab();
  if (tab === "Market data") return "How did the selected ETF perform?";
  if (tab === "Current allocation") return currentReady ? "Explain my current allocation." : "How are current weights estimated?";
  const {activeTool, firstBand, secondBand} = studySelection();
  if (activeTool === "comparison" && firstBand && secondBand && firstBand !== secondBand) {
    return "Compare the two selected risk profiles.";
  }
  return "How did this backtest compare with equal weight?";
}
function addElement(parent, tag, className, text) {
  const el = document.createElement(tag);
  if (className) el.className = className;
  if (text) el.textContent = text;
  parent.append(el);
  return el;
}
function answerText(parent, answer) {
  let list;
  for (const line of String(answer || "").split(/\n/)) {
    if (!line.trim()) { list = null; continue; }
    const bullet = /^\s*[-*]\s+/.test(line);
    if (bullet && !list) list = addElement(parent, "ul");
    if (!bullet) list = null;
    const paragraph = addElement(list || parent, bullet ? "li" : "p");
    const content = line.replace(/^\s*[-*]\s+|^#{1,6}\s+/, "");
    for (const fragment of content.split(/(\*\*[^*]+\*\*|`[^`]+`)/g)) {
      if (fragment.startsWith("**") && fragment.endsWith("**")) addElement(paragraph, "strong", "", fragment.slice(2, -2));
      else if (fragment.startsWith("`") && fragment.endsWith("`")) addElement(paragraph, "code", "", fragment.slice(1, -1));
      else paragraph.append(document.createTextNode(fragment));
    }
  }
}

const providers = {
  deepseek: {protocol: "openai", baseUrl: "https://api.deepseek.com/v1"},
  openai: {protocol: "openai", baseUrl: "https://api.openai.com/v1"},
  anthropic: {protocol: "anthropic", baseUrl: "https://api.anthropic.com/v1"},
  custom: {protocol: "openai", baseUrl: ""},
};

function sameEndpoint(a, b) {
  const normal = value => (value || "").trim().replace(/\/+$/, "")
    .replace(/^https:\/\/api\.deepseek\.com\/v1$/i, "https://api.deepseek.com");
  return a.provider === b.provider && a.protocol === b.protocol && normal(a.baseUrl) === normal(b.baseUrl);
}

function modelSettings(portal, state, result, trigger, viewChanged) {
  const field = name => portal.querySelector(".pda-" + name);
  const form = field("settings"), provider = field("provider"), protocol = field("protocol");
  const url = field("base"), secret = field("key"), models = field("model"), manual = field("manual");
  const status = field("settings-status"), refresh = field("refresh"), save = field("save"), reset = field("reset");
  const active = result.active || result;
  const allowLoopback = Boolean(result.allowLoopback ?? active.allowLoopback);
  let timer;
  function start() {
    const id = Object.hasOwn(providers, active.provider) ? active.provider : "deepseek";
    const draft = {provider: id, protocol: active.protocol || providers[id].protocol,
      baseUrl: active.baseUrl || providers[id].baseUrl, model: active.model || "",
      models: [], reuse: Boolean(active.configured), tried: false, manual: false, message: "", error: false};
    if (sameEndpoint(draft, result) && Array.isArray(result.models)) draft.models = result.models;
    draft.tried = draft.models.length > 0;
    state.settingsDraft = draft;
    state.settingsConfirmation = "";
    show();
    viewChanged(true);
    queue();
  }

  function cancel() {
    clearTimeout(timer);
    secret.value = "";
    state.settingsDraft = null;
    viewChanged(false);
  }
  function loopback(endpoint) { return ["127.0.0.1", "[::1]", "localhost"].includes(endpoint.hostname); }
  function localEndpoint(draft) {
    try { return allowLoopback && loopback(new URL(draft.baseUrl)); } catch { return false; }
  }
  function endpointProblem(draft) {
    if (!draft.baseUrl.trim()) return "";
    try {
      const endpoint = new URL(draft.baseUrl);
      const local = loopback(endpoint);
      if (local && !allowLoopback) return "This session accepts only public HTTPS endpoints.";
      const allowed = endpoint.protocol === "https:" || (allowLoopback && local && endpoint.protocol === "http:");
      if (allowed && !endpoint.username && !endpoint.password && !endpoint.search && !endpoint.hash) return "";
    } catch { /* Incomplete addresses are common while editing. */ }
    return allowLoopback
      ? "Use HTTPS for a public endpoint or a loopback URL for a local server. Omit credentials, query parameters and fragments."
      : "Enter a public HTTPS base URL without credentials, query parameters or a fragment.";
  }
  function canRequest(draft) {
    return Boolean(draft.baseUrl.trim()) && !endpointProblem(draft)
      && (localEndpoint(draft) || draft.reuse || Boolean(secret.value.trim()));
  }
  function buttons() {
    const d = state.settingsDraft;
    if (!d) return;
    refresh.disabled = Boolean(d.pending) || !canRequest(d);
    save.disabled = refresh.disabled || !d.model.trim();
    reset.disabled = Boolean(d.pending && d.action !== "discover");
  }
  function show() {
    const d = state.settingsDraft;
    if (!d) return;
    provider.value = d.provider; protocol.value = d.protocol;
    if (url.value !== d.baseUrl) url.value = d.baseUrl;
    const local = localEndpoint(d);
    secret.placeholder = local ? "Optional for this local server" : d.reuse ? "Session credential available" : "Enter API key";
    portal.querySelector("#pda-key-description").textContent = local
      ? "The app server loads models from this local endpoint. Enter a key if your local server requires one."
      : "The app server uses the key to load available models from this public HTTPS endpoint.";
    const hasList = d.models.length > 0;
    const listedNone = d.action === "discover" && d.tried && !d.pending && !hasList;
    const custom = d.manual || listedNone || Boolean(hasList && d.model && !d.models.includes(d.model));
    field("model-list").hidden = !hasList && custom;
    field("model-id").hidden = !custom;
    const placeholder = hasList ? "Choose a model" : d.pending ? "Loading models…" : "Enter connection details";
    models.replaceChildren(new Option(placeholder, ""));
    for (const id of d.models) models.add(new Option(id, id));
    if (!hasList && d.model && !custom) models.add(new Option(d.model, d.model));
    const other = new Option("Enter a model ID…", "");
    other.dataset.manual = "true";
    models.add(other);
    if (custom) models.selectedIndex = models.options.length - 1;
    else models.value = d.model;
    models.disabled = !hasList && !d.model && !custom;
    if (manual.value !== d.model) manual.value = d.model;
    const problem = endpointProblem(d);
    status.textContent = problem || d.message || "";
    status.toggleAttribute("data-error", Boolean(problem || d.error));
    refresh.textContent = d.error ? "Retry discovery" : "Refresh models";
    buttons();
  }
  function send(action) {
    clearTimeout(timer);
    const d = state.settingsDraft;
    if (!d || (action !== "reset" && !canRequest(d)) || (action === "save" && !d.model.trim())) return;
    const requestId = globalThis.crypto?.randomUUID?.() || String(Date.now()) + "-" + Math.random().toString(36).slice(2);
    const payload = {action, requestId, provider: d.provider, protocol: d.protocol, baseUrl: d.baseUrl.trim()};
    if (action === "save") payload.model = d.model.trim();
    if (action !== "reset" && secret.value.trim()) payload.apiKey = secret.value.trim();
    if (action !== "reset" && d.discoveryId) payload.discoveryId = d.discoveryId;
    secret.value = "";
    d.pending = requestId; d.action = action; d.tried = true; d.error = false;
    d.message = {discover: "Finding available models…", save: "Saving settings…", reset: "Restoring server default…"}[action];
    show();
    trigger("configure", payload);
  }
  function queue() {
    clearTimeout(timer);
    const d = state.settingsDraft;
    if (d && !d.tried && !d.pending && canRequest(d)) timer = setTimeout(() => send("discover"), 750);
  }
  function endpointChanged() {
    const d = state.settingsDraft;
    secret.value = "";
    Object.assign(d, {provider: provider.value, protocol: protocol.value, baseUrl: url.value,
      model: "", models: [], pending: "", discoveryId: "", tried: false, manual: false, message: "", error: false});
    d.reuse = sameEndpoint(d, active) && Boolean(active.configured);
    show(); queue();
  }
  provider.onchange = () => {
    const preset = providers[provider.value];
    protocol.value = preset.protocol; url.value = preset.baseUrl;
    endpointChanged();
  };
  protocol.onchange = endpointChanged;
  url.oninput = endpointChanged;
  secret.oninput = () => {
    const d = state.settingsDraft;
    Object.assign(d, {models: [], pending: "", discoveryId: "", tried: false, error: false, message: "",
      reuse: sameEndpoint(d, active) && Boolean(active.configured)});
    show(); queue();
  };
  models.onchange = () => {
    const d = state.settingsDraft;
    d.manual = Boolean(models.selectedOptions[0]?.dataset.manual);
    d.model = models.value;
    show();
    if (d.manual) manual.focus();
  };
  manual.oninput = () => { state.settingsDraft.model = manual.value; buttons(); };
  refresh.onclick = () => send("discover");
  reset.onclick = () => send("reset");
  form.onsubmit = event => { event.preventDefault(); if (!save.disabled) send("save"); };

  const d = state.settingsDraft;
  if (d && d.pending && d.pending === result.requestId && d.action === result.action) {
    d.pending = ""; d.error = Boolean(result.error);
    d.message = (typeof result.error === "string" && result.error) || result.message || "";
    if (result.action === "discover") {
      d.models = Array.isArray(result.models) ? result.models : [];
      d.reuse = Boolean(result.canReuseKey);
      d.discoveryId = d.reuse ? result.requestId : "";
      if (!d.error && !d.message) d.message = d.models.length ? "Available models loaded." : "Enter a model ID.";
    } else if (!d.error) {
      state.settingsConfirmation = result.message || (result.action === "reset" ? "Server default restored." : "Model saved for this session.");
      state.settingsDraft = null;
    } else if ("canReuseKey" in result) d.reuse = Boolean(result.canReuseKey);
  }
  if (state.settingsDraft) { show(); queue(); }
  return {start, cancel, dispose() { clearTimeout(timer); secret.value = ""; }};
}

function browserId() {
  if (crypto.randomUUID) return crypto.randomUUID();
  const bytes = crypto.getRandomValues(new Uint8Array(16));
  bytes[6] = (bytes[6] & 15) | 64; bytes[8] = (bytes[8] & 63) | 128;
  const h = [...bytes].map(b => b.toString(16).padStart(2, "0")).join("");
  return [h.slice(0,8), h.slice(8,12), h.slice(12,16), h.slice(16,20), h.slice(20)].join("-");
}
function browserValue(key, value) {
  try {
    if (value === undefined) return localStorage.getItem(key);
    localStorage.setItem(key, value);
  } catch { /* The current page continues to work when browser storage is unavailable. */ }
  return null;
}
export default function render({parentElement, data, setTriggerValue}) {
  const template = parentElement.querySelector(".pda-template");
  if (!template) return;
  const model = data || {};
  const labels = model.regions || {};
  const domKeys = Object.fromEntries((model.regionCatalog || []).filter(entry => entry.domKey)
    .map(entry => [entry.region, entry.domKey]));
  const wb = model.workbench || {};
  const state = window[assistantStateKey] ||= {draft: "", scope: null};
  state.opened ??= true;
  state.mobileView ||= "chat";
  if (!state.ownerId) {
    const savedOwner = browserValue("portfolio.workbench.owner") || "";
    state.ownerId = /^[\da-f]{8}(?:-[\da-f]{4}){3}-[\da-f]{12}$/i.test(savedOwner) ? savedOwner : browserId();
  }
  browserValue("portfolio.workbench.owner", state.ownerId);
  const storageKey = "portfolio.workbench.last." + state.ownerId;
  const synced = wb.ownerId === state.ownerId && Boolean(wb.conversationId);
  const turns = synced ? (wb.history || []) : [];
  state.attachments ||= [];
  if (state.contextKey !== model.contextKey) { state.scope = null; state.contextKey = model.contextKey; }
  if (synced) browserValue(storageKey, wb.conversationId);
  const pending = state.pending;
  const acknowledged = pending && wb.ownerId === state.ownerId && wb.responseId === pending.requestId;
  let sentModules = [];
  if (acknowledged) {
    if (!wb.error) {
      if (pending.action === "send") {
        state.attachments = state.attachments.filter(item => !pending.attachments.includes(item));
        if (state.draft === pending.draft) state.draft = "";
        if (state.chart === pending.chart) state.chart = null;
        sentModules = pending.modules || [];
      } else if (pending.action === "new" || pending.action === "open") {
        state.draft = ""; state.attachments = []; state.chart = null; state.scope = null; state.mobileView = "chat";
      }
    }
    state.pending = null;
  }
  if (state.dispose) state.dispose();
  const portal = template.content.firstElementChild.cloneNode(true);
  document.body.append(portal);
  const $ = selector => portal.querySelector(selector);
  const launch = $(".pda-launch"), panel = $(".pda-panel"), log = $(".pda-feed");
  const question = $(".pda-question"), send = $(".pda-send"), overlay = $(".pda-overlay");
  const selection = $(".pda-selection"), rect = $(".pda-rect"), select = $(".pda-select"), notice = $(".pda-notice");
  const viewer = $(".pda-preview-dialog"), enlarged = $(".pda-preview-image");
  const zoom = $(".pda-preview-zoom"), hint = $(".pda-hint span");
  const addImages = $(".pda-add-images"), fileInput = $(".pda-file-input"), imageList = $(".pda-attachment-list");
  const attachMenu = $(".wb-attach");
  const mobileScreen = matchMedia("(max-width:720px)");
  const reducedMotion = matchMedia("(prefers-reduced-motion: reduce)");
  log.tabIndex = -1;
  const enableMotion = () => { portal.dataset.wbAnimate = ""; };
  portal.addEventListener("click", enableMotion, true);
  portal.addEventListener("keydown", enableMotion, true);
  let panelTimer;
  const feedDirection = (action, direction) => {
    if (action === "new") return [20,0];
    if (action === "open") return [-20,0];
    if (action === "history_page") return [0,direction === "earlier" ? -16 : 16];
    return null;
  };
  let chartDisposers = [];
  let modulePicker = null;
  const dispatch = (action, details = {}) => {
    if (state.pending || (action !== "init" && !synced)) return false;
    const requestId = browserId();
    state.pending = {action, requestId, ...details};
    state.settingsConfirmation = "";
    $(".pda-settings-confirmation").hidden = true;
    const toSend = {action, ownerId: state.ownerId, conversationId: wb.conversationId || null, requestId, ...details};
    delete toSend.attachments; delete toSend.draft;
    if (action === "history_page") log.focus({preventScroll:true});
    drawHistory(); updateControls();
    const travel = feedDirection(action, details.direction);
    if (travel) {
      log.style.setProperty("--wb-depart", (-travel[0]/2) + "px " + (-travel[1]/2) + "px");
      log.dataset.wbLeaving = "";
    }
    try { setTriggerValue("workbench", toSend); }
    catch { delete log.dataset.wbLeaving; state.pending = null; drawHistory(); updateControls(); notice.textContent = "Could not send the request. Please try again."; return false; }
    return true;
  };
  let start = null;
  let picking = false;
  let captureRequest = null;
  const requestFrame = cb => requestAnimationFrame(() => { if (portal.isConnected) cb(); });
  function openImage(src, label) {
    if (!src || document.querySelector(modal)) return;
    viewer.removeAttribute("data-original");
    zoom.setAttribute("aria-pressed", "false"); zoom.textContent = "Actual size";
    enlarged.alt = label || "Attached image";
    enlarged.src = src;
    state.preview = {src,label};
    viewer.showModal();
  }
  zoom.onclick = () => {
    const original = viewer.toggleAttribute("data-original");
    zoom.setAttribute("aria-pressed", String(original));
    zoom.textContent = original ? "Fit to window" : "Actual size";
  };
  function closeImage() {
    state.preview = null;
    viewer.close();
  }
  $(".pda-preview-close").onclick = closeImage;
  viewer.oncancel = event => { event.preventDefault(); closeImage(); };
  viewer.onclick = event => {
    if (event.target !== viewer) return;
    const bounds = viewer.getBoundingClientRect();
    if (event.clientX < bounds.left || event.clientX > bounds.right || event.clientY < bounds.top || event.clientY > bounds.bottom) closeImage();
  };
  function thumbnail(parent, item, index, historical = false) {
    const button = addElement(parent, "button", "pda-preview-thumb " + (historical ? "pda-preview-history" : "pda-preview-current"));
    button.type = "button";
    button.setAttribute("aria-label", "Enlarge image " + (index + 1) + ": " + item.label);
    button.setAttribute("aria-haspopup", "dialog");
    button.title = item.label;
    button.disabled = !item.src;
    if (item.src) {
      const img = addElement(button, "img"); img.alt = ""; img.src = item.src;
      button.onclick = () => openImage(item.src, item.label);
    } else button.textContent = "Loading…";
  }
  function renderAttachments() {
    const items = state.attachments;
    $(".pda-draft-images").hidden = !items.length;
    imageList.replaceChildren();
    for (const [index, item] of items.entries()) {
      const entry = addElement(imageList, "li", "pda-attachment");
      thumbnail(entry, item, index);
      const caption = addElement(entry, "span", "pda-attachment-label", item.label);
      caption.title = item.label;
      const remove = addElement(entry, "button", "pda-remove-image", "×");
      remove.type = "button"; remove.setAttribute("aria-label", "Remove image " + (index + 1) + ": " + item.label);
      remove.onclick = () => {
        state.attachments = state.attachments.filter(current => item !== current);
        state.imageError = ""; notice.textContent = "";
        renderAttachments();
        const remaining = imageList.querySelectorAll(".pda-remove-image");
        (remaining[Math.min(index, remaining.length - 1)] || addImages).focus({preventScroll: true});
      };
    }
    const active = model.providerSettings?.active || model.providerSettings;
    $(".pda-image-sharing").textContent = items.length
      ? items.length + "/" + imageLimit + " images · Shared with " + (active?.model || "the current model") + " when you send."
      : "";
    question.placeholder = items.length ? imageQuestion : "Ask about this portfolio or paste an image…";
    if (state.imageError) notice.textContent = state.imageError;
    updateSend();
  }
  state.refreshImages = renderAttachments;
  function remainingBytes() {
    return totalImageBytes - state.attachments.reduce((sum, item) => sum + item.bytes, 0);
  }
  function importFiles(files, pasted) {
    if (!files.length) return;
    const free = imageLimit - state.attachments.length;
    if (files.length > free) {
      state.imageError = "A question can include up to six images. " + (free ? "Choose " + free + " or fewer." : "Remove one to add another.");
      notice.textContent = state.imageError;
      return;
    }
    state.imageError = ""; notice.textContent = "";
    for (const file of files) {
      const item = {src: "", bytes: 0, label: pasted ? "Pasted image" : (file.name || "Uploaded image"), selection: null};
      state.attachments.push(item);
      state.imageQueue = (state.imageQueue || Promise.resolve()).then(async () => {
        if (!state.attachments.includes(item)) return;
        try {
          const prepared = await prepareImage(file, remainingBytes());
          Object.assign(item, prepared);
        } catch (error) {
          if (state.attachments.includes(item)) {
            state.attachments = state.attachments.filter(current => current !== item);
            state.imageError = item.label + ": " + error.message;
          }
        }
        state.refreshImages?.();
      });
    }
    renderAttachments();
  }
  addImages.onclick = () => { $(".wb-attach").open = false; fileInput.click(); };
  fileInput.onchange = () => { const files = Array.from(fileInput.files); fileInput.value = ""; importFiles(files, false); };
  $(".pda-chat").addEventListener("paste", event => {
    const clipboard = event.clipboardData;
    if (!clipboard) return;
    const files = clipboard.files.length ? Array.from(clipboard.files)
      : Array.from(clipboard.items).filter(item => item.kind === "file").map(item => item.getAsFile()).filter(Boolean);
    if (!files.length) return;
    event.preventDefault();
    importFiles(files, true);
    const text = clipboard.getData("text/plain");
    if (text && event.target === question) {
      question.setRangeText(text.slice(0, question.maxLength - question.value.length + question.selectionEnd - question.selectionStart),
        question.selectionStart, question.selectionEnd, "end");
      state.draft = question.value; updateSend();
    }
  });
  const resize = mountWorkbenchResize(portal, state, animate => layout(animate));
  function layout(animateHeight = false) {
    portal.dataset.mobile = state.mobileView;
    portal.dataset.expanded = String(Boolean(state.expanded));
    resize.sync(undefined, animateHeight);
    $(".wb-mobile-switch").textContent = state.mobileView === "tools" ? "Chat" : "Tools";
    const expand = $(".wb-expand");
    expand.setAttribute("aria-pressed", String(Boolean(state.expanded)));
    expand.title = state.expanded ? "Restore workbench height" : "Expand workbench";
    expand.setAttribute("aria-label", expand.title);
    const toggle = $(".wb-rail-toggle");
    $(".wb-toolrail").hidden = Boolean(state.railHidden);
    toggle.title = state.railHidden ? "Show study tool rail" : "Hide study tool rail";
    toggle.setAttribute("aria-label", toggle.title);
    toggle.setAttribute("aria-expanded", String(!state.railHidden));
    portal.toggleAttribute("data-rail-hidden", Boolean(state.railHidden));
    $(".wb-toolrail").inert = Boolean(state.railHidden);
    $(".wb-main").inert = mobileScreen.matches && state.mobileView === "tools";
    $(".wb-side").inert = mobileScreen.matches && state.mobileView === "chat";
  }
  const screenChanged = () => layout();
  mobileScreen.addEventListener("change", screenChanged);
  function settingsView(entering) {
    const editing = Boolean(state.settingsDraft);
    $(".pda-settings").hidden = !editing;
    $(".pda-chat").hidden = editing;
    $(".pda-chat").inert = editing;
    $(".pda-settings").inert = !editing;
    $(".pda-back").hidden = !editing;
    $(".pda-heading").textContent = editing ? "Model settings" : "Portfolio assistant";
    const confirmation = $(".pda-settings-confirmation");
    confirmation.hidden = !state.settingsConfirmation;
    confirmation.textContent = state.settingsConfirmation || "";
    if (typeof entering === "boolean") {
      state.mobileView = "chat"; layout();
      $(entering ? ".pda-provider" : ".pda-settings-open").focus({preventScroll: true});
    }
  }
  const settings = modelSettings(portal, state, model.providerSettings || {}, setTriggerValue, settingsView);
  $(".pda-settings-open").onclick = settings.start;
  $(".pda-back").onclick = settings.cancel;
  settingsView();
  $(".wb-expand").onclick = () => { state.expanded = !state.expanded; layout(true); };
  $(".wb-mobile-switch").onclick = () => { state.mobileView = state.mobileView === "tools" ? "chat" : "tools"; layout(); };
  $(".wb-new").onclick = () => {
    if (state.settingsDraft) settings.cancel();
    dispatch("new");
  };
  $(".wb-rail-toggle").onclick = () => { state.railHidden = !state.railHidden; layout(); };
  $(".wb-side").addEventListener("click", event => {
    if (state.railHidden && event.target.closest(".study-close")) $(".wb-rail-toggle").focus({preventScroll:true});
  });
  for (const el of portal.querySelectorAll("[data-wb-tool]")) el.onclick = () => {
    document.dispatchEvent(new CustomEvent("open-study-tool", {detail: el.dataset.wbTool}));
  };
  const presetQuestions = {overview:"Review this historical backtest against equal weight.", market:"Explain the selected ETF's market data.", current:"Explain my current allocation and investment amounts."};
  for (const el of portal.querySelectorAll("[data-wb-preset]")) el.onclick = () => sendQuestion(presetQuestions[el.dataset.wbPreset], el.dataset.wbPreset);
  function displayTools() {
    enableMotion();
    state.mobileView = "tools"; open(true, false); layout();
  }
  const externalToolClick = event => { if (event.target.closest?.("[data-open-study-tool]")) displayTools(); };
  document.addEventListener("open-study-tool", displayTools);
  document.addEventListener("click", externalToolClick, true);
  const historyWrap = $(".wb-history-wrap"), historyOpen = $(".wb-history-open"), historyPanel = $(".wb-history-pop");
  function showHistory(visible, focus = true) {
    state.historyVisible = visible;
    historyPanel.hidden = !visible;
    historyPanel.inert = !visible;
    historyOpen.setAttribute("aria-expanded", String(visible));
    if (!focus) return;
    if (!visible) { historyOpen.focus({preventScroll:true}); return; }
    const current = $(".wb-history [aria-current=true]") || $(".wb-history button") || $(".wb-history-close");
    current.focus({preventScroll:true});
    if (current !== $(".wb-history-close")) current.scrollIntoView({block:"nearest",inline:"nearest"});
  }
  historyOpen.onclick = () => showHistory(historyPanel.hidden);
  $(".wb-history-close").onclick = () => showHistory(false);
  function dismissHistory(event) {
    if (!historyPanel.hidden && !historyWrap.contains(event.target)) showHistory(false, false);
  }
  document.addEventListener("pointerdown", dismissHistory, true);
  document.addEventListener("focusin", dismissHistory);
  historyPanel.onkeydown = event => {
    const items = [...historyPanel.querySelectorAll(".wb-history button:not(:disabled)")];
    if (!items.length) return;
    const index = items.indexOf(document.activeElement);
    const targets = {ArrowDown:Math.min(index+1,items.length-1),ArrowUp:Math.max(index-1,0),Home:0,End:items.length-1};
    if (Object.hasOwn(targets,event.key)) {
      event.preventDefault();items[targets[event.key]].focus();
    }
  };
  for (const item of synced ? wb.conversations || [] : []) {
    const label = item.title || "New conversation";
    const button = addElement($(".wb-history"), "button", "", label);
    button.type = "button"; button.title = label; button.setAttribute("aria-current", String(wb.conversationId === item.id));
    button.dataset.conversation = item.id;
    button.onclick = () => {
      showHistory(false);
      if (state.settingsDraft) settings.cancel();
      if (item.id !== wb.conversationId) dispatch("open", {conversationId:item.id});
      else { state.mobileView = "chat"; layout(); question.focus({preventScroll:true}); }
    };
  }
  if (!$(".wb-history button")) addElement($(".wb-history"), "p", "wb-history-empty", "No conversations yet.");
  showHistory(Boolean(state.historyVisible), false);
  attachMenu.open = Boolean(state.attachOpen);
  attachMenu.ontoggle = () => { state.attachOpen = attachMenu.open; $(".pda-tools").inert = !attachMenu.open; };
  $(".pda-tools").inert = !attachMenu.open;
  function chips(parent, entries, editable) {
    for (const entry of entries || []) {
      const chip = addElement(parent, "span", "wb-chip", entry.label || entry.region);
      chip.title = entry.tab + " · " + (entry.label || entry.region);
      if (editable) {
        const remove = addElement(chip, "button", "", "×"); remove.type = "button";
        remove.setAttribute("aria-label", "Remove " + (entry.label || entry.region));
        remove.onclick = () => modulePicker?.remove(entry);
      }
    }
  }
  const drawModules = entries => { const row = $(".wb-context"); row.replaceChildren(); chips(row, entries, true); updateSend(); };
  if (typeof mountWorkbenchSelection === "function") {
    modulePicker = mountWorkbenchSelection({portal, model, onChange:drawModules});
    for (const entry of sentModules) modulePicker.remove(entry);
    drawModules(modulePicker.getSelected());
  }
  function drawChartContext() { $(".wb-chart-context").hidden = !state.chart; }
  $(".wb-chart-context button").onclick = () => { state.chart = null; drawChartContext(); updateSend(); };
  drawChartContext(); layout();

  function updateSelection() {
    const ids = state.scope?.regions || [];
    selection.hidden = !ids.length;
    selection.querySelector("span").textContent = ids.map(id => labels[id] || id).join(" · ");
    const dateLabels = Object.entries(state.scope?.xRanges || {}).map(([id, range]) => chartDateLabel(model.chartDomains?.[id], range)).filter(Boolean);
    const dates = $(".pda-dates");
    dates.hidden = !dateLabels.length;
    dates.textContent = dateLabels.length ? "Approx. " + dateLabels.join(" · ") + ". The answer uses trading dates." : "";
    const starter = $(".pda-suggestion");
    if (starter) starter.textContent = starterQuestion(state.scope, model.availablePresets?.current);
    select.value = "";
    if (ids.length) select.setAttribute("title", "Choose a different section");
  }
  function updateSections() {
    const tab = activeTab();
    if (state.scope?.tab && tab && state.scope.tab !== tab) {
      const ids = state.scope.regions;
      if (ids.length === 1 && ids[0] === studySelection().activeTool) state.scope.tab = tab;
      else state.scope = null;
    }
    const ids = [...new Set(regionsOnPage(labels, domKeys).map(item => item.id))];
    if (state.scope?.regions.some(id => !ids.includes(id))) state.scope = null;
    select.replaceChildren(new Option("Choose section", ""));
    for (const id of ids) select.add(new Option(labels[id], id));
    select.disabled = !ids.length;
    $(".pda-pick").disabled = !ids.length || state.attachments.some(item => !item.src);
    updateSelection();
  }
  function drawHistory() {
    for (const dispose of chartDisposers) dispose();
    chartDisposers = [];
    log.replaceChildren();
    function historyButton(label, cursor, direction) {
      if (!Number.isSafeInteger(cursor)) return;
      const button = addElement(log, "button", "wb-history-page", label);
      button.type = "button"; button.disabled = Boolean(state.pending);
      button.onclick = () => dispatch("history_page", {cursor, direction});
    }
    if (synced) historyButton("Earlier messages", wb.historyPage?.earlier, "earlier");
    if (!turns.length && state.pending?.action !== "send") {
      addElement(log, "div", "pda-empty", "What would you like to explore?");
      addElement(log, "p", "wb-gesture-hint", "Drag a dashboard module here. Hold longer to select across tabs.");
      const starter = addElement(log, "button", "pda-suggestion", starterQuestion(state.scope, model.availablePresets?.current));
      starter.type = "button"; starter.disabled = !synced || Boolean(state.pending);
      starter.onclick = () => sendQuestion(starter.textContent);
    }
    function userMessage(text, images, modules) {
      const bubble = addElement(log, "div", "pda-message pda-user", text);
      if (modules?.length) chips(addElement(bubble,"div","wb-message-chips"),modules,false);
      if (images?.length) {
        const row = addElement(bubble, "div", "pda-message-images");
        images.forEach((image,index) => thumbnail(row, typeof image === "string" ? {src:image,label:"Attached image"} : image,index,true));
      }
    }
    for (const turn of turns) {
      userMessage(turn.question, turn.images, turn.modules);
      const answer = addElement(log, "div", "pda-message pda-answer");
      if (typeof renderWorkbenchAnswer === "function") {
        const cleanup = renderWorkbenchAnswer(answer, turn.answer, option => {
          state.chart = option; drawChartContext(); updateSend(); question.focus({preventScroll:true});
        }, turn.images || []);
        if (typeof cleanup === "function") chartDisposers.push(cleanup);
      } else answerText(answer, turn.answer);
      if (turn.suggestions?.length) {
        const row = addElement(answer, "div", "wb-followups");
        for (const suggestion of turn.suggestions) {
          const button = addElement(row, "button", "wb-followup", suggestion);
          button.type = "button"; button.disabled = Boolean(state.pending);
          button.onclick = () => sendQuestion(suggestion, null, turn.id);
        }
      }
    }
    if (synced) historyButton("Newer messages", wb.historyPage?.newer, "newer");
    if (state.pending?.action === "send") {
      userMessage(state.pending.question, state.pending.attachments, state.pending.modules);
      addElement(log,"div","pda-pending","Reading your question…");
    } else if (wb.ownerId === state.ownerId && wb.error) {
      addElement(log,"div","pda-error",wb.error);
      if (!synced) {
        const retry = addElement(log, "button", "pda-suggestion", "Reconnect conversation");
        retry.type = "button"; retry.onclick = () => dispatch("init",{conversationId:browserValue(storageKey) || null});
      }
    }
    const saved = state.feedPosition;
    const keepPosition = saved?.conversationId === wb.conversationId && saved?.lastId === turns.at(-1)?.id
      && saved?.fromBottom > 32 && state.pending?.action !== "send";
    const intoNewer = acknowledged && pending.action === "history_page" && !wb.error && pending.direction === "newer";
    requestFrame(() => { log.scrollTop = keepPosition ? saved.top : intoNewer ? 0 : log.scrollHeight; });
  }
  function updateControls() {
    const blocked = Boolean(state.pending) || !synced;
    $(".wb-new").disabled = blocked;
    historyOpen.disabled = !synced;
    for (const b of portal.querySelectorAll(".wb-history button")) b.disabled = blocked;
    for (const b of portal.querySelectorAll("[data-wb-preset]")) {
      b.disabled = blocked || !model.availablePresets?.[b.dataset.wbPreset];
      if (!model.availablePresets?.[b.dataset.wbPreset]) b.title = b.dataset.wbPreset === "current" ? "Calculate current weights to enable this analysis" : "Load the page data to enable this analysis";
    }
    updateSend();
  }
  function updateSend() {
    const loading = state.attachments.some(item => !item.src);
    const hasMaterial = Boolean(state.attachments.length || state.chart || modulePicker?.getSelected()?.length);
    const interpret = !question.value.trim() && hasMaterial;
    send.querySelector(".wb-send-label").hidden = !interpret;
    send.toggleAttribute("data-interpret", interpret);
    send.title = interpret ? "Interpret selected material" : "Send question";
    send.setAttribute("aria-label", send.title);
    send.disabled = (!question.value.trim() && !hasMaterial) || loading || Boolean(state.pending) || !synced;
    $(".pda-pick").disabled = select.disabled || loading;
  }
  function updateVisibility() {
    const visible = state.opened && !picking;
    portal.dataset.open = String(visible);
    portal.toggleAttribute("data-picking",picking);
    launch.hidden = visible || picking; panel.hidden = !visible;
    launch.inert = visible; panel.inert = !visible;
    launch.setAttribute("aria-expanded", String(visible));
    overlay.hidden = !picking;
  }
  function open(visible, focus) {
    if (state.opened !== visible) {
      panel.dataset.wbRevealing = "";
      if (!panel.hidden) panel.getBoundingClientRect();
      clearTimeout(panelTimer);
      panelTimer = setTimeout(() => { delete panel.dataset.wbRevealing; }, 245);
    }
    state.opened = visible;
    if (!visible && state.settingsDraft) settings.cancel();
    updateVisibility();
    if (visible) { updateSections(); if (focus) question.focus({preventScroll: true}); }
    else if (focus) launch.focus({preventScroll: true});
  }
  function finishPick(message) {
    picking = false;
    captureRequest = null;
    start = null;
    rect.hidden = true;
    hint.textContent = "Drag across a chart or figures";
    notice.textContent = message;
    open(true, true);
  }
  launch.onclick = () => open(true, true);
  $(".pda-min").onclick = () => open(false, true);
  $(".pda-pick").onclick = () => {
    $(".wb-attach").open = false;
    if (document.querySelector(modal)) return;
    if (state.attachments.length >= imageLimit) {
      notice.textContent = "A question can include up to six images. Remove one to add another."; return;
    }
    picking = true;
    notice.textContent = "";
    updateVisibility();
    $(".pda-hint button").focus({preventScroll: true});
  };
  $(".pda-hint button").onclick = () => finishPick("Selection cancelled.");
  $(".pda-clear").onclick = () => { state.scope = null; notice.textContent = ""; updateSelection(); };
  select.onchange = () => {
    if (!select.value) return;
    const id = select.value;
    $(".wb-attach").open = false;
    if (modulePicker) {
      modulePicker.addRegion(id, activeTab()); select.value = ""; question.focus({preventScroll: true}); return;
    }
    state.scope = {regions: [id], excerpts: {}, xRanges: {}, tab: activeTab()};
    notice.textContent = "";
    updateSelection();
    question.focus({preventScroll: true});
  };
  function box(point) {
    return {left: Math.min(start.x, point.clientX), right: Math.max(start.x, point.clientX),
            top: Math.min(start.y, point.clientY), bottom: Math.max(start.y, point.clientY)};
  }
  overlay.onpointerdown = event => {
    if (captureRequest || !event.isPrimary || event.button !== 0 || event.target.closest("button")) return;
    event.preventDefault();
    start = {x: event.clientX, y: event.clientY, pointer: event.pointerId};
    overlay.setPointerCapture(event.pointerId);
  };
  overlay.onpointermove = event => {
    if (!start || start.pointer !== event.pointerId) return;
    const b = box(event);
    Object.assign(rect.style, {left: b.left + "px", top: b.top + "px", width: (b.right - b.left) + "px", height: (b.bottom - b.top) + "px"});
    rect.hidden = false;
  };
  overlay.onpointerup = async event => {
    if (!start || start.pointer !== event.pointerId) return;
    const b = box(event);
    start = null;
    b.width = b.right - b.left; b.height = b.bottom - b.top;
    if (b.width < 8 || b.height < 8) { finishPick("Drag a larger rectangle around the area you want to select."); return; }
    const selected = capture(labels, b, domKeys);
    if (!selected.regions.length) { finishPick("No dashboard section here. Try a chart or a figure."); return; }
    const scene = selectionScene(selected);
    const imageSelection = {...selected, studyTools: studySelection(), contextKey: model.contextKey,
      experimentRequestId: model.regionCatalog?.find(entry => entry.region === "asset_experiment")?.facts.requestId || null,
      currentPlanKey: model.currentPlanKey, moduleVersions: Object.fromEntries((model.regionCatalog || [])
        .filter(entry => entry.tab === selected.tab && selected.regions.includes(entry.region))
        .map(entry => [entry.region, entry.version]))};
    captureRequest = selected;
    hint.textContent = "Preparing selection preview…";
    let prepared, failure;
    try {
      const src = await captureSelectionPreview(b);
      prepared = await prepareImage(src, remainingBytes());
    } catch (error) { failure = error; }
    if (captureRequest !== selected || !portal.isConnected) return;
    if (selectionScene(selected) !== scene) { finishPick("The dashboard changed. Select the area again."); return; }
    if (!prepared) {
      finishPick("Could not attach this area. " + (failure?.message || "Try selecting it again.")); return;
    }
    state.attachments.push({...prepared, label: selected.regions.map(id => labels[id] || id).join(" · "), selection: imageSelection});
    state.imageError = ""; renderAttachments();
    finishPick("");
  };
  overlay.onpointercancel = () => finishPick("Selection cancelled.");
  question.value = state.draft;
  question.oninput = () => { state.draft = question.value; updateSend(); };
  question.onkeydown = event => {
    if (event.key === "Enter" && !event.shiftKey && !event.isComposing) {
      event.preventDefault();
      if (!send.disabled) $(".pda-form").requestSubmit();
    }
  };
  function sendQuestion(explicit, preset, followupTurnId, experimentRequestId) {
    if (state.pending || !synced || (!explicit && state.attachments.some(item => !item.src))) return;
    const modules = explicit ? [] : modulePicker?.getSelected() || [];
    const text = explicit || question.value.trim() || (state.attachments.length ? imageQuestion : state.chart ? "Explain this chart." : modules.length ? "Explain the selected dashboard modules." : "");
    if (!text) return;
    updateSections();
    const scope = (!explicit && state.scope) || {regions: [], excerpts: {}, xRanges: {}};
    const attachments = explicit ? [] : state.attachments.slice();
    state.mobileView = "chat"; layout();
    const payload = {...scope,question:text,tab:activeTab(),contextKey:model.contextKey,studyTools:studySelection(),modules,
      attachments,draft:explicit ? null : state.draft,images:attachments.map(item=>item.src),imageSelections:attachments.map(item=>item.selection)};
    if (!explicit && state.chart) payload.chart = state.chart;
    if (preset) payload.preset = preset;
    if (followupTurnId) payload.followupTurnId = followupTurnId;
    if (experimentRequestId) payload.experimentRequestId = experimentRequestId;
    dispatch("send",payload);
  }
  function experimentAction(event) {
    const control = event.target.closest?.("[data-configure-experiment-ai],[data-explain-asset-experiment]");
    if (!control || control.disabled) return;
    enableMotion();
    if (control.hasAttribute("data-configure-experiment-ai")) {
      state.mobileView = "chat"; open(true,false); layout();
      if (state.settingsDraft) settingsView(true);
      else settings.start();
      return;
    }
    const requestId = control.dataset.explainAssetExperiment;
    if (!requestId) return;
    if (state.settingsDraft) settings.cancel();
    state.mobileView = "chat"; open(true,false); layout();
    if (!synced || state.pending) {
      notice.textContent = "Wait for the active conversation to finish loading, then choose Explain this comparison again.";
      return;
    }
    notice.textContent = "";
    sendQuestion("Explain the historical ETF universe comparison and its benchmarks.", "asset_experiment", null, requestId);
  }
  document.addEventListener("click", experimentAction);
  $(".pda-form").onsubmit = event => { event.preventDefault(); if (!send.disabled) sendQuestion(); };
  function keydown(event) {
    if (viewer.open || document.querySelector(modal)) return;
    if (event.key !== "Escape") return;
    if (!historyPanel.hidden) { event.preventDefault(); event.stopPropagation(); showHistory(false); }
    else if (picking) { event.preventDefault(); event.stopPropagation(); finishPick("Selection cancelled."); }
    else if ($(".wb-attach").open) { $(".wb-attach").open = false; $(".wb-attach summary").focus(); }
    else if (event.defaultPrevented) return;
    else if (state.opened && portal.contains(event.target)) {
      event.preventDefault();
      if (state.settingsDraft) settings.cancel();
      else open(false, true);
    }
  }
  document.addEventListener("keydown", keydown, true);
  const toolsChanged = () => { if (state.opened && !picking) updateSections(); };
  document.addEventListener("study-tools-change", toolsChanged);
  const tablist = document.querySelector('[role="tablist"]');
  const observer = new MutationObserver(() => { if (state.opened && !picking) updateSections(); });
  if (tablist) observer.observe(tablist, {subtree: true, attributes: true, attributeFilter: ["aria-selected"]});
  updateVisibility(); updateControls();
  document.dispatchEvent(new CustomEvent("workbench-mounted", {detail:{portal}}));
  if (!synced && !state.pending && !state.initAttempted) {
    requestFrame(() => {
      if (!state.pending && !state.initAttempted) {
        state.initAttempted = true;
        dispatch("init",{conversationId:browserValue(storageKey) || null});
      }
    });
  }
  if (synced) state.initAttempted = false;
  if (state.opened) updateSections();
  drawHistory();
  renderAttachments();
  if (state.preview && state.opened) {
    const trigger = [...portal.querySelectorAll(".pda-preview-thumb img")].find(img => img.src === state.preview.src);
    trigger?.parentElement.focus({preventScroll:true});
    openImage(state.preview.src,state.preview.label);
  }
  if (acknowledged && !wb.error && !reducedMotion.matches && state.opened) {
    const travel = feedDirection(pending.action, pending.direction);
    if (travel && !log.closest("[inert]")) {
      log.animate([{transform:"translate(" + travel[0] + "px," + travel[1] + "px)",opacity:.67},
        {transform:"none",opacity:1}],{duration:205,easing:"cubic-bezier(.22,.72,.28,1)"});
    }
  }
  if (state.panelFocus && state.opened) {
    const target = $(state.panelFocus);
    requestFrame(() => {
      const fallback = $(state.settingsDraft ? ".pda-provider" : ".pda-settings-open");
      (target?.checkVisibility() && !target.disabled ? target : fallback).focus({preventScroll: true});
    });
  }
  if (acknowledged && !wb.error && ["new", "open"].includes(pending.action) && state.opened && !state.preview) {
    requestFrame(() => question.focus({preventScroll:true}));
  }
  state.panelFocus = null;
  function dispose() {
    resize.dispose();
    if (log.clientHeight) state.feedPosition = {conversationId:wb.conversationId, lastId:turns.at(-1)?.id,
      top:log.scrollTop, fromBottom:log.scrollHeight - log.scrollTop - log.clientHeight};
    const focused = portal.contains(document.activeElement) ? document.activeElement : null;
    state.panelFocus = focused && ["pda-key", "pda-provider", "pda-protocol", "pda-model", "pda-manual",
      "pda-base", "pda-question", "pda-settings-open", "pda-back", "pda-save", "pda-reset", "pda-refresh",
      "wb-history-close", "wb-history-open", "wb-new", "wb-rail-toggle", "wb-mobile-switch", "wb-expand", "wb-resize-grip", "pda-feed"]
      .map(name => "." + name).find(selector => focused.matches(selector));
    if (focused?.dataset.conversation) state.panelFocus = '[data-conversation="' + CSS.escape(focused.dataset.conversation) + '"]';
    if (focused === attachMenu.querySelector("summary")) state.panelFocus = ".wb-attach summary";
    state.attachOpen = attachMenu.open;
    clearTimeout(panelTimer);
    mobileScreen.removeEventListener("change", screenChanged);
    settings.dispose();
    modulePicker?.dispose();
    for (const cleanup of chartDisposers) cleanup();
    document.removeEventListener("pointerdown", dismissHistory, true);
    document.removeEventListener("focusin", dismissHistory);
    document.removeEventListener("open-study-tool",displayTools);
    document.removeEventListener("click",externalToolClick,true);
    if (state.refreshImages === renderAttachments) state.refreshImages = null;
    captureRequest = null;
    if (viewer.open) viewer.close();
    observer.disconnect();
    document.removeEventListener("keydown", keydown, true);
    document.removeEventListener("study-tools-change", toolsChanged);
    document.removeEventListener("click", experimentAction);
    portal.remove();
    if (state.dispose === dispose) state.dispose = null;
  }
  state.dispose = dispose;
  return dispose;
}
