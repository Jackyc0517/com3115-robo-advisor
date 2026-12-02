const memoryKey = Symbol.for("portfolio.desk.study-tools.selection");
const controllerKey = Symbol.for("portfolio.desk.study-tools.view");
const titles = {
  comparison: "Compare risk profiles",
  assumptions: "Backtest simulator",
  model_estimates: "Allocation scenarios",
};
const metricFields = [
  ["Total return", "total_return_pct"],
  ["Maximum drawdown", "max_drawdown_pct"],
  ["Annualised volatility", "annualized_volatility_pct"],
];

function node(tag, className, text) {
  const el = document.createElement(tag);
  if (className) el.className = className;
  if (text != null) el.textContent = text;
  return el;
}

function table(title, headers, rows) {
  const scroll = node("div", "study-scroll");
  scroll.tabIndex = 0;
  scroll.setAttribute("role", "region");
  scroll.setAttribute("aria-label", title);
  const el = node("table", "study-table");
  el.style.setProperty("--value-columns", String(headers.length - 1));
  el.setAttribute("role", "table");
  el.createCaption().textContent = title;
  const heading = el.createTHead().insertRow();
  heading.parentElement.setAttribute("role", "rowgroup");
  heading.setAttribute("role", "row");
  for (const label of headers) {
    const cell = node("th", "", label);
    cell.scope = "col";
    cell.setAttribute("role", "columnheader");
    heading.append(cell);
  }
  const body = el.createTBody();
  body.setAttribute("role", "rowgroup");
  for (const values of rows) {
    const row = body.insertRow();
    row.setAttribute("role", "row");
    const label = node("th", "", values[0]);
    label.scope = "row";
    label.setAttribute("role", "rowheader");
    row.append(label);
    for (const value of values.slice(1)) {
      const cell = node("td", "", value);
      cell.setAttribute("role", "cell");
      row.append(cell);
    }
  }
  scroll.append(el);
  return scroll;
}

function comparisonContent(model, first, second) {
  if (!first || !second) return [];
  if (first.band === second.band) return [node("p", "study-note", "Choose two different profiles to see their differences.")];
  if (first.error || second.error) return [node("p", "study-notice", first.error || second.error)];
  function values(label, a, b) {
    if (!Number.isFinite(a) || !Number.isFinite(b)) return [label, "—", "—", "—"];
    const delta = Number((b - a).toFixed(2));
    return [label, a.toFixed(2) + "%", b.toFixed(2) + "%", (delta > 0 ? "+" : "") + delta.toFixed(2)];
  }
  const columns = [first.label, second.label, "Difference (pp)"];
  const tickers = Object.keys(first.initial_weights_pct);
  return [
    node("p", "study-note", model.comparisonCaption),
    table("Historical performance", ["Metric", ...columns],
      metricFields.map(([label, field]) => values(label, first[field], second[field]))),
    node("p", "study-note", "Difference is the second profile minus the first, in percentage points. A larger maximum drawdown means a deeper loss."),
    table("Initial ETF weights", ["ETF", ...columns],
      tickers.map(ticker => values(ticker, first.initial_weights_pct[ticker], second.initial_weights_pct[ticker]))),
  ];
}

function scenarioContent(model) {
  const baseline = model.modelBaseline, scenario = model.modelScenario;
  const notes = (model.modelNotes || []).map(text => node("p", "study-note", text));
  if (!baseline || !scenario) return notes;
  function values(label, applied, trial) {
    const delta = Number((trial - applied).toFixed(2));
    return [label, applied.toFixed(2) + "%", trial.toFixed(2) + "%", (delta > 0 ? "+" : "") + delta.toFixed(2)];
  }
  const columns = ["Applied", "Scenario", "Difference (pp)"];
  return [
    node("p", "study-note", `Last completed scenario · risk aversion ${scenario.riskAversion} · ${scenario.maxWeightPct}% cap per ETF. Differences are scenario minus applied, in percentage points.`),
    table("Annual model estimates", ["Measure", ...columns], [
      values("Expected return", baseline.expectedReturnPct, scenario.expectedReturnPct),
      values("Volatility", baseline.volatilityPct, scenario.volatilityPct),
    ]),
    table("Estimated ETF weights", ["ETF", ...columns], Object.entries(baseline.weightsPct).map(([ticker, value]) =>
      values(ticker, value, scenario.weightsPct[ticker]))),
    ...notes,
  ];
}

function createView(root) {
  const host = root.querySelector(".study-detail-host");
  const heading = host.querySelector(".study-window-title");
  const close = host.querySelector(".study-close");
  const body = host.querySelector(".study-window-body");
  const panels = new Map();
  const selects = {};
  const id = "study-window-" + Math.random().toString(36).slice(2);
  host.id = id;
  heading.id = id + "-title";
  host.setAttribute("aria-labelledby", heading.id);
  let model, state, signature, dispatch;
  let stopSwitch = () => {};
  for (const panel of body.querySelectorAll("[data-panel]")) panels.set(panel.dataset.panel, panel);

  const fields = node("div", "study-fields");
  for (const [key, caption] of [["first", "First profile"], ["second", "Compare with"]]) {
    const label = node("label", "study-field", caption);
    const select = node("select");
    select.dataset.band = key;
    select.onchange = () => {
      state[key + "Band"] = select.value;
      drawComparison();
      revealResults(results);
      publish();
    };
    label.append(select);
    fields.append(label);
    selects[key] = select;
  }
  const results = node("div", "study-results");
  panels.get("comparison").append(fields, results);

  const forms = [...body.querySelectorAll("form[data-action]")];
  function showRunState() {
    for (const form of forms) {
      const action = form.dataset.action;
      const pending = state.pending?.action === action;
      const status = form.querySelector(".study-run-status");
      const result = state.replies[action];
      status.textContent = pending ? (action === "backtest" ? "Running backtest…" : "Calculating scenario…")
        : (result?.error || result?.message || "");
      status.toggleAttribute("data-error", Boolean(result?.error) && !pending);
      form.querySelector("button").disabled = Boolean(state.pending);
      for (const input of form.querySelectorAll("[name]")) input.disabled = pending;
    }
  }
  for (const form of forms) {
    const action = form.dataset.action;
    form.oninput = event => {
      const input = event.target;
      if (!input.name) return;
      state.drafts[action][input.name] = input.value;
      delete state.replies[action];
      showRunState();
    };
    form.onsubmit = event => {
      event.preventDefault();
      if (state.pending || !form.reportValidity()) return;
      const requestId = globalThis.crypto?.randomUUID?.() || Date.now() + "-" + Math.random().toString(36).slice(2);
      const request = {action, contextKey: model.contextKey, studyRevision: model.studyRevision ?? 0, requestId};
      for (const input of form.querySelectorAll("[name]")) request[input.name] =
        input.type === "number" ? input.valueAsNumber : input.value;
      state.pending = {action, requestId};
      showRunState();
      try {
        dispatch("run", request);
      } catch {
        state.pending = null;
        state.replies[action] = {error: "Could not send the request. Try again."};
        showRunState();
      }
    };
  }

  function syncForms() {
    const revision = model.studyRevision ?? 0;
    const reply = model.actionResult, pending = state.pending;
    if (state.revision !== revision) {
      delete state.drafts.backtest;
      delete state.replies.backtest;
      state.revision = revision;
      state.pending = null;
    }
    if (pending && reply?.requestId === pending.requestId && reply.action === pending.action) {
      state.pending = null;
      state.replies[reply.action] = reply;
      if (!reply.error) delete state.drafts[reply.action];
    }
    for (const form of forms) {
      const action = form.dataset.action;
      const defaults = action === "backtest" ? model.backtestSettings : (model.modelScenario || model.modelBaseline);
      const draft = state.drafts[action] ||= {};
      for (const input of form.querySelectorAll("[name]")) {
        draft[input.name] ??= String(defaults?.[input.name] ?? "");
        if (input.value !== draft[input.name]) input.value = draft[input.name];
        if (input.name === "maxWeightPct" && model.modelBaseline)
          input.min = String(100 / Object.keys(model.modelBaseline.weightsPct).length);
      }
    }
    showRunState();
  }

  function drawComparison() {
    const profiles = model.profiles || [];
    const first = profiles.find(p => p.band === state.firstBand);
    const second = profiles.find(p => p.band === state.secondBand);
    results.replaceChildren(...comparisonContent(model, first, second));
  }

  function revealResults(element) {
    if (!element.childElementCount || !element.offsetWidth || matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    for (const effect of element.getAnimations()) effect.cancel();
    element.animate([{opacity: .15, transform: "translateY(5px)"}, {opacity: 1, transform: "none"}],
      {duration: 185, easing: "ease-out"});
  }

  function publish() {
    root.dataset.activeTool = state.activeTool;
    root.dataset.firstBand = state.firstBand;
    root.dataset.secondBand = state.secondBand;
    if (model.modelScenario?.requestId) root.dataset.modelRequestId = model.modelScenario.requestId;
    else delete root.dataset.modelRequestId;
    document.dispatchEvent(new CustomEvent("study-tools-change"));
  }

  function syncWindow() {
    const active = state.activeTool;
    if (active) for (const [key, panel] of panels) panel.hidden = key !== active;
    host.hidden = !active;
    if (active) {
      heading.textContent = titles[active];
      host.dataset.assistantRegion = active;
    } else {
      delete host.dataset.assistantRegion;
    }
    for (const button of document.querySelectorAll("[data-wb-tool]"))
      button.setAttribute("aria-expanded", String(active === button.dataset.wbTool));
  }
  function mountInWorkbench() {
    const slot = document.querySelector("[data-workbench-toolhost]");
    if (slot && root.parentElement !== slot) slot.append(root);
    if (state) syncWindow();
  }
  function switchWindow(previous, next) {
    stopSwitch();
    const sidebar = root.closest(".wb-side-scroll");
    const overview = sidebar?.querySelector(".wb-presets");
    const betweenTools = previous && next;
    const from = previous ? (betweenTools ? panels.get(previous) : host) : overview;
    const to = next ? (betweenTools ? panels.get(next) : host) : overview;
    const rect = from && {left: from.offsetLeft, top: from.offsetTop, width: from.offsetWidth};
    syncWindow();
    if (previous === next || !rect?.width || !to || matchMedia("(prefers-reduced-motion: reduce)").matches) return;

    // Keep the old view visible only for the exit. The new view owns focus and layout immediately.
    const order = ["", ...panels.keys()];
    const travel = next && previous ? 13 * Math.sign(order.indexOf(next) - order.indexOf(previous)) : next ? 13 : -13;
    from.style.setProperty("--study-exit-left", rect.left + "px");
    from.style.setProperty("--study-exit-top", rect.top + "px");
    from.style.setProperty("--study-exit-width", rect.width + "px");
    from.dataset.studyLeaving = "";
    from.inert = true;
    const leave = from.animate([{opacity: 1}, {opacity: 0, transform: `translateY(${-travel}px)`}],
      {duration: 135, easing: "ease-in", fill: "forwards"});
    const enter = to.animate([{opacity: 0, transform: `translateY(${travel}px)`}, {opacity: 1, transform: "none"}],
      {duration: 210, easing: "cubic-bezier(.2,.72,.22,1)"});
    stopSwitch = () => {
      enter.onfinish = null;
      leave.cancel();
      enter.cancel();
      delete from.dataset.studyLeaving;
      for (const name of ["left", "top", "width"]) from.style.removeProperty("--study-exit-" + name);
      from.inert = false;
      stopSwitch = () => {};
    };
    enter.onfinish = stopSwitch;
  }
  function showTool(key, focusCapital = false) {
    mountInWorkbench();
    if (!panels.has(key)) return;
    const previous = state.activeTool;
    state.activeTool = previous === key && !focusCapital ? "" : key;
    switchWindow(previous, state.activeTool);
    publish();
    if (state.activeTool) {
      const scroller = root.closest(".wb-side-scroll");
      if (scroller) scroller.scrollTop = 0;
      if (focusCapital) body.querySelector('[name="capital"]').focus({preventScroll:true});
    }
  }
  close.onclick = () => {
    const previous = state.activeTool;
    showTool(previous);
    document.querySelector('[data-wb-tool="' + previous + '"]')?.focus({preventScroll:true});
  };
  const externalOpen = event => {
    if (event.type === "open-study-tool") showTool(event.detail);
    else if (event.target.closest?.('[data-open-study-tool="assumptions"]')) showTool("assumptions", true);
  };

  function update(nextModel, selection, setTriggerValue) {
    const next = JSON.stringify(nextModel);
    const changed = signature !== next || state !== selection;
    const completed = selection.pending?.requestId && selection.pending.requestId === nextModel.actionResult?.requestId
      ? selection.pending.action : null;
    signature = next;
    model = nextModel;
    state = selection;
    dispatch = setTriggerValue;
    mountInWorkbench();
    document.addEventListener("workbench-mounted", mountInWorkbench);
    document.addEventListener("click", externalOpen);
    document.addEventListener("open-study-tool", externalOpen);
    if (changed) {
      for (const [key, select] of Object.entries(selects)) {
        select.replaceChildren();
        if (key === "second") select.add(new Option("Choose a profile", ""));
        for (const profile of model.profiles || []) select.add(new Option(profile.label, profile.band));
        select.value = state[key + "Band"];
      }
      drawComparison();
      syncForms();
      const capital = model.backtestSettings;
      panels.get("assumptions").querySelector(".study-run-results").replaceChildren(
        ...(capital ? [table("Capital after trading costs (" + capital.currency + ")",
          ["Value", "Portfolio", "Equal weight"], model.capitalRows)] : []),
        table("Historical metrics", ["Metric", "Portfolio", "Equal weight"],
          (model.metrics || []).map(row => [row.label, row.portfolio, row.benchmark])),
        node("p", "study-note", model.assumptions));
      panels.get("model_estimates").querySelector(".study-run-results").replaceChildren(...scenarioContent(model));
      if (completed && !model.actionResult.error) {
        const panel = panels.get(completed === "backtest" ? "assumptions" : "model_estimates");
        revealResults(panel.querySelector(".study-run-results"));
      }
    }
    syncWindow();
    publish();
  }
  function disconnect() {
    stopSwitch();
    document.removeEventListener("workbench-mounted", mountInWorkbench);
    document.removeEventListener("click", externalOpen);
    document.removeEventListener("open-study-tool", externalOpen);
  }
  return {update, disconnect};
}

export default function render({parentElement, data, setTriggerValue}) {
  if (!data) return;
  let root = parentElement[controllerKey];
  if (!root) {
    const template = parentElement.querySelector(".study-template");
    if (!template) return;
    root = template.content.firstElementChild.cloneNode(true);
    parentElement[controllerKey] = root;
  }
  const context = JSON.stringify([data.contextKey, data.activeBand]);
  let state = window[memoryKey];
  if (!state || state.context !== context) {
    state = {context, activeTool: "", firstBand: data.activeBand || "", secondBand: ""};
    window[memoryKey] = state;
  }
  state.drafts ||= {};
  state.replies ||= {};
  root[controllerKey] ||= createView(root);
  root[controllerKey].update(data, state, setTriggerValue);
  return () => { root[controllerKey].disconnect(); root.remove(); };
}
