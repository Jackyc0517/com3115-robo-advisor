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

function assetResultContent(result) {
  const {ticker, baseline, expanded, delta, period, execution} = result;
  const columns = ["Original", "With " + ticker, "Change"];
  function number(value, suffix = "", signed = false) {
    if (!Number.isFinite(value)) return "—";
    if (value !== 0 && Math.abs(value) < 0.01) {
      return (value < 0 ? "−" : signed ? "+" : "") + "<0.01" + suffix;
    }
    const rounded = Number(value.toFixed(2));
    return (signed && rounded > 0 ? "+" : "") + rounded.toFixed(2) + suffix;
  }
  function performance(title, field) {
    const measures = [["Total return", "total_return_pct"], ["Annualised growth", "cagr_pct"],
      ["Annualised volatility", "annualized_volatility_pct"], ["Maximum drawdown", "max_drawdown_pct"],
      ["Sharpe ratio", "sharpe_ratio"]];
    return table(title, ["Metric", ...columns], measures.map(([label, key]) => {
      const ratio = key === "sharpe_ratio";
      return [label, number(baseline[field][key], ratio ? "" : "%"), number(expanded[field][key], ratio ? "" : "%"),
        number(delta[field][key], ratio ? "" : " pp", true)];
    }));
  }
  const weight = expanded.weights_pct[ticker], drawdownChange = delta.metrics.max_drawdown_pct;
  const summary = [
    node("h4", "", "Original portfolio vs. original + " + ticker),
    node("p", "study-impact", `${ticker} weight ${number(weight, "%")} · Total return ${number(delta.metrics.total_return_pct, " pp", true)} · Maximum drawdown ${number(drawdownChange, " pp", true)}${drawdownChange > 0 ? " (deeper)" : drawdownChange < 0 ? " (shallower)" : ""}.`),
  ];
  if (weight === 0) summary.push(node("p", "study-note", `The optimizer assigned ${ticker} a 0% weight. The expanded equal-weight benchmark still includes it.`));
  const details = [
    node("p", "study-note", `Model estimates: ${period.estimation_start} to ${period.estimation_end}. Backtest: ${period.test_start} to ${period.test_end}.`),
    node("p", "study-note", `${result.model.risk_label ? result.model.risk_label + " · " : ""}${execution.currency} ${Number(execution.initial_value).toLocaleString("en-US")} starting capital · ${execution.transaction_cost_bps} bps per trade · ${execution.rebalance === "daily" ? "daily rebalancing" : "buy and hold"} · risk aversion ${result.model.risk_aversion} · ${result.model.max_weight_pct}% cap per ETF.`),
    performance("Portfolio performance", "metrics"),
    node("p", "study-note", "Equal-weight benchmarks start at 25% per ETF across four ETFs and 20% per ETF across five."),
    performance("Equal-weight benchmarks", "equal_weight_metrics"),
    table("Initial portfolio weights", ["ETF", ...columns], expanded.tickers.map(symbol =>
      [symbol, number(baseline.weights_pct[symbol] ?? 0, "%"), number(expanded.weights_pct[symbol], "%"),
        number(delta.weights_pp[symbol], " pp", true)])),
  ];
  return {summary, details};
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

  const modelPanel = panels.get("model_estimates");
  const assetPage = modelPanel.querySelector('[data-model-page="asset"]');
  const assetEl = selector => assetPage.querySelector(selector);
  const assetTicker = assetEl('[name="assetTicker"]');
  const objective = assetEl('[name="assetObjective"]');
  const assetButtons = Object.fromEntries([...assetPage.querySelectorAll("[data-asset-action]")]
    .map(el => [el.dataset.assetAction, el]));
  let displayedExperiment = null;

  function drawAsset() {
    const draft = state.asset;
    const candidates = model.assetCandidates || [];
    const active = draft.open && candidates.length > 0;
    for (const control of modelPanel.querySelectorAll("[data-model-view]")) {
      control.setAttribute("aria-pressed", String((control.dataset.modelView === "asset") === Boolean(active)));
    }
    modelPanel.querySelector(".study-model-views").hidden = !candidates.length;
    modelPanel.querySelector('[data-model-page="weights"]').hidden = Boolean(active);
    assetPage.hidden = !active;
    if (!candidates.length) return;
    const selected = candidates.find(c => c.ticker === draft.ticker);
    const proposed = model.assetSuggestion;
    const result = model.assetExperiment;
    const busy = Boolean(draft.pending || state.pending);
    const canAsk = Boolean(model.assetAIAvailable);
    const newProposal = proposed && proposed.requestId !== draft.dismissedProposal && !draft.pending && !draft.suggestError;
    const suggested = newProposal && candidates.find(c => c.ticker === proposed.ticker);
    const showResult = result && selected?.ticker === result.ticker && result.requestId !== draft.dismissedResult &&
      !draft.compareError && draft.pending?.action !== "asset_compare";
    assetTicker.value = selected?.ticker || "";
    if (objective.value !== (draft.objective || "")) objective.value = draft.objective || "";
    assetEl("details").open = Boolean(draft.askOpen);
    assetEl("[data-asset-description]").textContent = selected ? [selected.asset_class, selected.exchange_market, selected.currency].filter(Boolean).join(" · ") : "";
    assetEl("[data-asset-no-model]").hidden = canAsk;
    assetTicker.disabled = busy;
    objective.disabled = busy || !canAsk;
    assetButtons.suggest.disabled = busy || !canAsk;
    assetButtons.compare.disabled = busy || !selected;
    assetButtons.choose.disabled = busy;
    assetEl("[data-asset-proposal]").hidden = !suggested;
    if (suggested) {
      assetEl("[data-asset-suggested-name]").textContent = suggested.ticker + " · " + suggested.name;
      assetEl("[data-asset-reason]").textContent = proposed.reason;
    }
    const suggestStatus = assetEl("[data-asset-suggest-status]");
    suggestStatus.textContent = draft.pending?.action === "asset_suggest" ? "Requesting an ETF suggestion…" :
      draft.suggestError || (newProposal && !suggested ? proposed.reason || "No candidate matched the research question." : "");
    suggestStatus.toggleAttribute("data-error", Boolean(draft.suggestError));
    const compareStatus = assetEl("[data-asset-compare-status]");
    compareStatus.textContent = draft.pending?.action === "asset_compare" ? "Running both backtests…" : draft.compareError ||
      (draft.stale && !showResult ? "The study settings changed. Compare portfolios again to refresh the results." :
      result && selected && !showResult ? "Compare portfolios to see results for the selected ETF." : "");
    compareStatus.toggleAttribute("data-error", Boolean(draft.compareError));
    const resultId = showResult ? result.requestId : null;
    if (displayedExperiment !== resultId) {
      const content = resultId ? assetResultContent(result) : {summary:[], details:[]};
      assetEl("[data-asset-summary]").replaceChildren(...content.summary);
      assetEl("[data-asset-results]").replaceChildren(...content.details);
      displayedExperiment = resultId;
    }
    assetButtons.explain.hidden = !resultId;
    assetButtons.explain.disabled = busy || !canAsk;
  }

  function updateAsset() {
    const draft = state.asset;
    if (draft.revision != null && draft.revision !== (model.studyRevision ?? 0)) {
      draft.stale = Boolean(draft.ticker || draft.pending);
      draft.dismissedProposal = draft.lastProposal;
      draft.dismissedResult = draft.lastResult;
      draft.suggestError = draft.compareError = "";
      draft.pending = null;
    }
    draft.revision = model.studyRevision ?? 0;
    const reply = model.actionResult;
    if (draft.pending && reply?.requestId === draft.pending.requestId && reply.action === draft.pending.action) {
      const field = reply.action === "asset_suggest" ? "suggestError" : "compareError";
      draft[field] = reply.error || "";
      draft.pending = null;
      if (!reply.error && reply.action === "asset_compare") draft.stale = false;
    }
    draft.lastResult = model.assetExperiment?.requestId;
    draft.lastProposal = model.assetSuggestion?.requestId;
    if (draft.ticker == null) draft.ticker = model.assetExperiment?.ticker || "";
    assetTicker.replaceChildren(new Option("Choose an ETF", ""),
      ...(model.assetCandidates || []).map(c => new Option(c.ticker + " · " + c.name, c.ticker)));
    drawAsset();
  }

  function chooseAsset(ticker) {
    state.asset.ticker = ticker;
    state.asset.compareError = "";
    state.asset.dismissedProposal = model.assetSuggestion?.requestId;
    drawAsset();
    publish();
  }
  assetTicker.onchange = () => chooseAsset(assetTicker.value);
  objective.oninput = () => {
    state.asset.objective = objective.value;
    state.asset.dismissedProposal = model.assetSuggestion?.requestId;
    state.asset.suggestError = "";
    drawAsset();
  };
  assetEl("details").ontoggle = () => { state.asset.askOpen = assetEl("details").open; };
  assetButtons.choose.onclick = () => {
    if (model.assetSuggestion?.ticker) chooseAsset(model.assetSuggestion.ticker);
    assetTicker.focus({preventScroll: true});
  };
  function requestAsset(action, fields) {
    const draft = state.asset;
    if (state.pending || draft.pending) return;
    const requestId = globalThis.crypto?.randomUUID?.() || Date.now() + "-" + Math.random().toString(36).slice(2);
    draft.pending = {action, requestId};
    if (action === "asset_suggest") {
      draft.dismissedProposal = model.assetSuggestion?.requestId;
      draft.suggestError = "";
    } else {
      draft.dismissedResult = model.assetExperiment?.requestId;
      draft.compareError = "";
    }
    drawAsset();
    showRunState();
    publish();
    try {
      dispatch("run", {action, requestId, contextKey: model.contextKey, studyRevision: model.studyRevision ?? 0, ...fields});
    } catch {
      draft.pending = null;
      draft[action === "asset_suggest" ? "suggestError" : "compareError"] = "Could not send the request. Try again.";
      drawAsset();
      showRunState();
    }
  }
  assetButtons.suggest.onclick = () => requestAsset("asset_suggest", {objective: objective.value.trim()});
  assetButtons.compare.onclick = () => requestAsset("asset_compare", {ticker: assetTicker.value});
  assetButtons.explain.onclick = () => {
    if (displayedExperiment) document.dispatchEvent(new CustomEvent("explain-asset-experiment", {detail: {requestId: displayedExperiment}}));
  };
  for (const control of modelPanel.querySelectorAll("[data-model-view]")) {
    control.onclick = () => {
      state.asset.open = control.dataset.modelView === "asset";
      drawAsset();
      syncWindow();
      publish();
    };
  }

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
      form.querySelector("button").disabled = Boolean(state.pending || state.asset.pending);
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
      if (state.pending || state.asset.pending || !form.reportValidity()) return;
      const requestId = globalThis.crypto?.randomUUID?.() || Date.now() + "-" + Math.random().toString(36).slice(2);
      const request = {action, contextKey: model.contextKey, studyRevision: model.studyRevision ?? 0, requestId};
      for (const input of form.querySelectorAll("[name]")) request[input.name] =
        input.type === "number" ? input.valueAsNumber : input.value;
      state.pending = {action, requestId};
      showRunState();
      drawAsset();
      try {
        dispatch("run", request);
      } catch {
        state.pending = null;
        state.replies[action] = {error: "Could not send the request. Try again."};
        showRunState();
        drawAsset();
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

  function visibleTool() {
    return state.activeTool === "model_estimates" && !assetPage.hidden ? "asset_experiment" : state.activeTool;
  }
  function publish() {
    root.dataset.activeTool = visibleTool();
    root.dataset.firstBand = state.firstBand;
    root.dataset.secondBand = state.secondBand;
    if (visibleTool() === "asset_experiment" && displayedExperiment) root.dataset.experimentRequestId = displayedExperiment;
    else delete root.dataset.experimentRequestId;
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
      host.dataset.assistantRegion = visibleTool();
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
    const assetCompleted = selection.asset?.pending?.action === "asset_compare" &&
      selection.asset.pending.requestId === nextModel.actionResult?.requestId && !nextModel.actionResult.error;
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
      updateAsset();
      showRunState();
      const capital = model.backtestSettings;
      panels.get("assumptions").querySelector(".study-run-results").replaceChildren(
        ...(capital ? [table("Capital after trading costs (" + capital.currency + ")",
          ["Value", "Portfolio", "Equal weight"], model.capitalRows)] : []),
        table("Historical metrics", ["Metric", "Portfolio", "Equal weight"],
          (model.metrics || []).map(row => [row.label, row.portfolio, row.benchmark])),
        node("p", "study-note", model.assumptions));
      panels.get("model_estimates").querySelector(".study-run-results").replaceChildren(...scenarioContent(model));
      if (["backtest", "model"].includes(completed) && !model.actionResult.error) {
        const panel = panels.get(completed === "backtest" ? "assumptions" : "model_estimates");
        revealResults(panel.querySelector(".study-run-results"));
      }
    }
    syncWindow();
    publish();
    if (assetCompleted && visibleTool() === "asset_experiment" && displayedExperiment) {
      const sidebar = root.closest(".wb-side-scroll");
      if (sidebar?.clientHeight) sidebar.scrollTop += assetEl("[data-asset-summary]").getBoundingClientRect().top - sidebar.getBoundingClientRect().top - 7;
    }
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
    const previousAsset = state?.asset;
    const preserveAsset = previousAsset?.open && state.activeTool === "model_estimates";
    state = {context, activeTool: preserveAsset ? "model_estimates" : "", firstBand: data.activeBand || "", secondBand: "",
      asset: preserveAsset ? {open:true, ticker:previousAsset.ticker, stale:true,
        dismissedResult:previousAsset.lastResult, dismissedProposal:previousAsset.lastProposal} : {}};
    window[memoryKey] = state;
  }
  state.drafts ||= {};
  state.replies ||= {};
  state.asset ||= {};
  root[controllerKey] ||= createView(root);
  root[controllerKey].update(data, state, setTriggerValue);
  return () => { root[controllerKey].disconnect(); root.remove(); };
}
