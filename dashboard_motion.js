// Native tabs, metrics and Vega charts remain the source of navigation and data.
const reduced = () => matchMedia("(prefers-reduced-motion: reduce)").matches;
const bandTitle = ".st-key-study_header [data-risk-band]";
const numberFields = ".st-key-metrics [data-testid=stMetricValue], .st-key-holdings .holding-weight";
const chartLines = ".st-key-performance svg.marks .mark-line path";
const chartArcs = ".st-key-holdings svg.marks .mark-arc";
const ease = "cubic-bezier(.22,.72,.22,1)";

function slideTabs(list) {
  const tabs = [...list.querySelectorAll("[role=tab]")];
  const panels = tabs.map(tab => document.getElementById(tab.getAttribute("aria-controls")));
  let index = tabs.findIndex(tab => tab.ariaSelected === "true");
  const moving = new Map();
  function clear(panel) {
    moving.get(panel)?.cancel();
    moving.delete(panel);
    panel.classList.remove("desk-tab-leaving");
    panel.inert = false;
    panel.style.removeProperty("--exit-top");
  }
  const observer = new MutationObserver(() => {
    const next = tabs.findIndex(tab => tab.ariaSelected === "true");
    if (next < 0 || next === index || !panels[next]) return;
    const incoming = panels[next], outgoing = panels[index];
    const direction = next > index ? 1 : -1;
    index = next;
    const current = new Map([...moving.keys()].map(el => [el, {
      transform: getComputedStyle(el).transform, opacity: getComputedStyle(el).opacity
    }]));
    [...moving.keys()].forEach(clear);
    if (!outgoing || reduced() || !incoming.animate) return;
    const distance = Math.min(incoming.clientWidth * .23, 164) * direction;
    outgoing.style.setProperty("--exit-top", incoming.offsetTop + "px");
    outgoing.classList.add("desk-tab-leaving");
    outgoing.inert = true;
    const run = (el, frames) => {
      const animation = el.animate(frames, {duration: 315, easing: ease});
      moving.set(el, animation);
      animation.onfinish = () => { if (moving.get(el) === animation) clear(el); };
    };
    run(outgoing, [current.get(outgoing) || {transform: "none", opacity: 1},
      {transform: `translateX(${-distance}px)`, opacity: 0}]);
    run(incoming, [current.get(incoming) || {transform: `translateX(${distance}px)`, opacity: 0},
      {transform: "none", opacity: 1}]);
  });
  observer.observe(list, {subtree: true, attributes: true, attributeFilter: ["aria-selected"]});
  return () => { observer.disconnect(); [...moving.keys()].forEach(clear); };
}

function presetTransitions() {
  let stop = () => {};
  // A risk transition is meaningful only while the same instruments are on screen.
  const universeInputs = ".st-key-asset_universe_choice, .st-key-comparison_benchmarks, .st-key-use_etf_suggestion, .st-key-retry_comparison";
  function universe(panel) {
    const ticker = panel.querySelector(".st-key-asset_universe_choice input:checked")?.value;
    const benchmarks = panel.querySelector(".st-key-comparison_benchmarks input")?.checked;
    return [ticker, Boolean(benchmarks)].join("|");
  }
  function cancelUniverseTransition(event) {
    if (event.target.closest(universeInputs)) stop();
  }
  function click(event) {
    const button = event.target.closest(".st-key-preset_strip button");
    if (!button) { cancelUniverseTransition(event); return; }
    const key = [...button.closest("[class*=st-key-preset_]:not(.st-key-preset_strip)").classList]
      .find(name => name.startsWith("st-key-preset_")).slice("st-key-preset_".length);
    const startingBand = document.querySelector(bandTitle)?.dataset.riskBand;
    if (!startingBand || key === startingBand || reduced()) { stop(); return; }
    const panel = button.closest("[role=tabpanel]");
    if (!panel) { stop(); return; }
    const startUniverse = universe(panel);

    const numbers = [...document.querySelectorAll(numberFields)].map(el => ({
      from: parseFloat(el.dataset.motionValue || el.textContent), original: el.textContent.trim()
    }));
    const oldLines = [...document.querySelectorAll(chartLines)].map(path => ({
      original: path.getAttribute("d"), painted: getComputedStyle(path).d
    }));
    const initialArc = document.querySelector(chartArcs)?.cloneNode(true);
    const arcShape = group => [...group.querySelectorAll("path")].map(path => path.getAttribute("d")).join("|");
    const originalArc = initialArc && arcShape(initialArc);
    stop();
    const animations = [], overlays = [], fields = new Map(), drawn = new WeakMap();
    let repaint, countFrame;
    function count(now) {
      let moving = false;
      for (const [index, {el, from, to, text, decimals, time}] of fields) {
        if (!el.isConnected || el.textContent.trim() !== text) {
          delete el.dataset.motionValue;
          fields.delete(index);
          continue;
        }
        const progress = Math.min(Math.max(0, now - time) / 460, 1);
        if (progress === 1 || reduced()) delete el.dataset.motionValue;
        else {
          el.dataset.motionValue = (to + (from - to) * (1 - progress) ** 3).toFixed(decimals) + "%";
          moving = true;
        }
      }
      if (moving) countFrame = requestAnimationFrame(count);
    }
    function paint() {
      if (universe(panel) !== startUniverse || reduced()) { stop(); return; }
      if (document.querySelector(bandTitle)?.dataset.riskBand !== key) return;
      // Streamlit commits the metrics, holdings and Vega views at different times.
      const elements = [...document.querySelectorAll(numberFields)];
      if (elements.length === numbers.length) elements.forEach((el, i) => {
        const text = el.textContent.trim(), to = parseFloat(text), from = numbers[i].from;
        if (text === numbers[i].original || from === to || !Number.isFinite(from) || !Number.isFinite(to)) return;
        const last = fields.get(i);
        if (el === last?.el && to === last.to) return;
        const decimals = text.split(".")[1]?.replace("%", "").length || 0;
        const time = last?.to === to ? last.time : performance.now();
        if (last && last.el !== el) delete last.el.dataset.motionValue;
        fields.set(i, {el, from, to, text, decimals, time});
      });
      cancelAnimationFrame(countFrame);
      count(performance.now());

      const paths = [...document.querySelectorAll(chartLines)];
      if (paths.length === oldLines.length) paths.forEach((path, i) => {
        const shape = path.getAttribute("d"), old = oldLines[i];
        if (!shape || shape === old.original || drawn.get(path) === shape) return;
        drawn.set(path, shape);
        const frames = old.painted?.startsWith("path(")
          ? [{d:old.painted}, {d:`path("${shape}")`}] : [{opacity:.25}, {opacity:1}];
        animations.push(path.animate(frames, {duration: 440, easing: ease}));
      });
      const arcs = document.querySelector(chartArcs);
      if (arcs && initialArc) {
        const shape = arcShape(arcs);
        if (!shape || shape === originalArc || drawn.get(arcs) === shape) return;
        drawn.set(arcs, shape);
        const old = initialArc.cloneNode(true);
        old.setAttribute("aria-hidden", "true");
        old.style.pointerEvents = "none";
        old.removeAttribute("class");
        arcs.after(old);
        overlays.push(old);
        const options = {duration: 380, easing: ease};
        animations.push(arcs.animate([{opacity:.05},{opacity:1}], options));
        const fading = old.animate([{opacity:1},{opacity:0}], options);
        fading.onfinish = () => old.remove();
        animations.push(fading);
      }
    }
    const observer = new MutationObserver(() => {
      if (!repaint) repaint = requestAnimationFrame(() => { repaint = 0; paint(); });
    });
    observer.observe(panel, {subtree:true, childList:true, characterData:true,
      attributes:true, attributeFilter:["d", "data-risk-band"]});
    const expiry = setTimeout(() => stop(), 5000);
    stop = () => {
      observer.disconnect();
      clearTimeout(expiry);
      cancelAnimationFrame(repaint);
      cancelAnimationFrame(countFrame);
      for (const {el} of fields.values()) delete el.dataset.motionValue;
      for (const animation of animations) animation.cancel();
      for (const overlay of overlays) overlay.remove();
    };
  }
  document.addEventListener("click", click, true);
  document.addEventListener("change", cancelUniverseTransition, true);
  return () => {
    document.removeEventListener("click", click, true);
    document.removeEventListener("change", cancelUniverseTransition, true);
    stop();
  };
}

export default function render() {
  const list = document.querySelector('[data-testid="stTabs"] [role="tablist"]');
  if (!list) return;
  const key = Symbol.for("portfolio.desk.motion");
  if (window[key]?.list === list) return;
  window[key]?.dispose();
  const removeTabs = slideTabs(list), removePresets = presetTransitions();
  window[key] = {list, dispose() { removeTabs(); removePresets(); }};
}
