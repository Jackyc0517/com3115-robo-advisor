// Markdown and chart definitions from the model are content, never executable code.
function workbenchChartSpec(input) {
  if (!input || !Array.isArray(input.series) || !input.series.length || input.series.length > 10) return null;
  const label = value => typeof value === "string" ? value.slice(0, 160) : "";
  const isNumber = value => typeof value === "number" && Number.isFinite(value);
  const controls = input.title?.text ? {title: {text: label(input.title.text)}} : {};
  for (const key of ["legend", "tooltip"]) {
    if (typeof input[key] === "boolean" || (input[key] && typeof input[key] === "object" && !Object.keys(input[key]).length))
      controls[key] = input[key];
  }
  const named = source => source?.name ? {name: label(source.name)} : {};
  if (input.series.length === 1 && input.series[0]?.type === "pie") {
    const source = input.series[0];
    if (!Array.isArray(source.data) || !source.data.length || source.data.length > 300 ||
        !source.data.every(row => row && typeof row.name === "string" && isNumber(row.value) && row.value >= 0)) return null;
    return {...controls, series: [{type: "pie", ...named(source), data: source.data.map(
      row => ({name: label(row.name), value: row.value}))}]};
  }
  const categories = input.xAxis?.data;
  if (!Array.isArray(categories) || !categories.length || categories.length > 300 ||
      !categories.every(x => typeof x === "string" || isNumber(x))) return null;
  if (!input.series.every(s => s && ["bar", "line"].includes(s.type) && Array.isArray(s.data) &&
      s.data.length === categories.length && s.data.every(v => v === null || isNumber(v)))) return null;
  return {...controls, xAxis: {type: "category", data: categories.map(x => String(x).slice(0, 120))},
    yAxis: {type: "value", ...named(input.yAxis)}, series: input.series.map(
      s => ({type: s.type, ...named(s), data: s.data.slice()}))};
}

function mountWorkbenchChart(figure, spec, onEdit) {
  const caption = document.createElement("figcaption");
  const title = document.createElement("strong");
  title.textContent = spec.title?.text || "Portfolio chart";
  const edit = document.createElement("button");
  edit.type = "button";
  edit.textContent = "Edit with AI";
  edit.onclick = () => onEdit(spec);
  caption.append(title, edit);
  const plot = document.createElement("div");
  plot.className = "wb-chart-plot";
  plot.setAttribute("role", "img");
  plot.setAttribute("aria-label", title.textContent);
  figure.append(caption, plot);
  const chart = globalThis.echarts.init(plot, null, {renderer: "canvas"});
  const palette = ["#24624f", "#ab643e", "#66829e", "#ac934b", "#76638d", "#54827b"];
  const pie = spec.series[0].type === "pie";
  const option = {color: palette, animation: !matchMedia("(prefers-reduced-motion: reduce)").matches,
    animationDuration: 200, textStyle: {fontFamily: "Segoe UI, sans-serif", color: "#334b3f"},
    tooltip: {show: spec.tooltip !== false, trigger: pie ? "item" : "axis", renderMode: "richText", confine: true},
    legend: {type: "scroll", bottom: 0, textStyle: {fontSize: 11},
      show: spec.legend !== false && (pie || spec.series.some(s => s.name))},
    series: spec.series.map(s => pie ? {...s, radius: ["35%", "65%"], center: ["50%", "42%"],
      label: {show: false}} : {...s, showSymbol: false, barMaxWidth: 40})};
  if (!pie) Object.assign(option, {grid: {top: spec.yAxis.name ? 32 : 14, left: 12, right: 22,
    bottom: option.legend.show ? 39 : 15, containLabel: true}, xAxis: {...spec.xAxis, axisLabel: {hideOverlap: true}},
    yAxis: {...spec.yAxis, splitLine: {lineStyle: {color: "#dce3d9"}}}});
  chart.setOption(option);
  const resize = new ResizeObserver(() => { if (plot.clientWidth) chart.resize(); });
  resize.observe(plot);
  return () => { resize.disconnect(); chart.dispose(); };
}

function renderWorkbenchAnswer(parent, markdown, onEditChart, images = []) {
  const md = globalThis.markdownit({html: false, linkify: false, breaks: true});
  const charts = [];
  const originalFence = md.renderer.rules.fence;
  md.renderer.rules.fence = (tokens, index, ...args) => {
    const token = tokens[index];
    if (token.info.trim().toLowerCase() !== "echarts") return originalFence(tokens, index, ...args);
    let spec;
    try { spec = workbenchChartSpec(JSON.parse(token.content)); } catch { /* Display a readable fallback below. */ }
    if (!spec) return '<p class="wb-chart-error">This chart definition could not be displayed.</p>';
    const chartIndex = charts.push(spec) - 1;
    return '<figure class="wb-answer-chart" data-chart-index="' + chartIndex + '"></figure>';
  };
  md.renderer.rules.image = (tokens, index) => {
    const token = tokens[index], url = token.attrGet("src") || "";
    const match = /^attachment:(\d+)$/.exec(url);
    const image = match && images[Number(match[1]) - 1];
    if (typeof image === "string" && /^data:image\/(png|jpeg|webp);base64,/.test(image))
      return '<img class="wb-inline-image" src="' + md.utils.escapeHtml(image) + '" alt="' + md.utils.escapeHtml(token.content) + '">';
    return md.utils.escapeHtml(token.content || "Image");
  };
  md.renderer.rules.link_open = (tokens, index, options, env, renderer) => {
    tokens[index].attrSet("target", "_blank");
    tokens[index].attrSet("rel", "noopener noreferrer");
    return renderer.renderToken(tokens, index, options);
  };
  const article = document.createElement("div");
  article.className = "wb-markdown";
  article.innerHTML = md.render(String(markdown || ""));
  for (const table of article.querySelectorAll("table")) {
    const wrap = document.createElement("div");
    wrap.className = "wb-table-scroll";
    table.replaceWith(wrap);
    wrap.append(table);
  }
  parent.append(article);
  const cleanups = [...article.querySelectorAll("figure[data-chart-index]")].map(
    el => mountWorkbenchChart(el, charts[Number(el.dataset.chartIndex)], onEditChart));
  return () => cleanups.forEach(cleanup => cleanup());
}
