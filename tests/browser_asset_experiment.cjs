// node --test tests/browser_asset_experiment.cjs (optional PLAYWRIGHT_MODULE / BROWSER_CHANNEL)
const {test, before, after} = require("node:test");
const assert = require("node:assert/strict");
const {readFileSync} = require("node:fs");
const path = require("node:path");
const {chromium} = require(process.env.PLAYWRIGHT_MODULE || "playwright");
const asset = name => readFileSync(path.join(__dirname, "..", name), "utf8");

const candidates = [
  {ticker:"GLD", name:"Gold Shares", asset_class:"Gold", currency:"USD", exchange_market:"NYSE Arca"},
  {ticker:"TIP", name:"Inflation-Protected Bonds", asset_class:"Bonds", currency:"USD", exchange_market:"NYSE Arca"},
];
const metrics = {total_return_pct:10, cagr_pct:4.9, annualized_volatility_pct:12, max_drawdown_pct:8, sharpe_ratio:0.5};
function experiment(ticker, requestId) {
  const weights = {VTI:40, VXUS:0, IEF:23, SHY:37};
  const baseline = {tickers:Object.keys(weights), weights_pct:weights, metrics, equal_weight_metrics:metrics};
  const expandedWeights = {...weights, [ticker]:0};
  return {ticker, requestId, candidate:candidates.find(c => c.ticker === ticker), baseline,
    expanded:{...baseline, tickers:Object.keys(expandedWeights), weights_pct:expandedWeights,
      equal_weight_metrics:{...metrics, total_return_pct:12}},
    delta:{weights_pp:Object.fromEntries(Object.keys(expandedWeights).map(s => [s,0])),
      metrics:Object.fromEntries(Object.keys(metrics).map(s => [s,0])),
      equal_weight_metrics:{...Object.fromEntries(Object.keys(metrics).map(s => [s,0])), total_return_pct:2}},
    period:{estimation_start:"2020-01-02", estimation_end:"2022-12-30", test_start:"2024-01-02", test_end:"2025-12-31"},
    model:{risk_aversion:3, max_weight_pct:40},
    execution:{currency:"USD", initial_value:10000, transaction_cost_bps:10, rebalance:"buy_and_hold"}};
}

let browser;
before(async () => { browser = await chromium.launch({channel:process.env.BROWSER_CHANNEL}); });
after(async () => { await browser?.close(); });

async function openTool(t, available, mobile = false) {
  const page = await browser.newPage({viewport:mobile ? {width:320,height:740} : {width:1280,height:850},
    hasTouch:mobile, isMobile:mobile, reducedMotion:"reduce"});
  page.setDefaultTimeout(6000);
  t.after(() => page.close());
  await page.setContent(`<meta name="viewport" content="width=device-width,initial-scale=1">
    <style>body{margin:0}${asset("study_component/tools.css")}${asset("assistant_component/assistant.css")}
    ${asset("assistant_component/workbench_motion.css")}</style><body>
    ${asset("assistant_component/assistant.html")}${asset("study_component/tools.html")}`);
  await page.evaluate(async ({script, data}) => {
    const portal = document.querySelector(".pda-template").content.firstElementChild.cloneNode(true);
    Object.assign(portal.dataset, {open:"true", mobile:"tools"});
    portal.querySelector(".pda-launch").hidden = true;
    document.body.append(portal);
    window.requests = [];
    window.explanations = [];
    const {default:render} = await import("data:text/javascript," + encodeURIComponent(script));
    window.update = patch => render({parentElement:document.body, data:Object.assign(data,patch),
      setTriggerValue:(type, payload) => window.requests.push({type, ...payload})});
    document.addEventListener("explain-asset-experiment", event => window.explanations.push(event.detail));
    window.update({});
    document.dispatchEvent(new CustomEvent("open-study-tool",{detail:"model_estimates"}));
  }, {script:asset("study_component/tools.js"), data:{contextKey:"historical", studyRevision:1, activeBand:"balanced",
    assetCandidates:candidates, assetAIAvailable:available}});
  await page.getByRole("button", {name:"Add an ETF"}).click();
  return page;
}
const requests = page => page.evaluate(() => window.requests);
async function reply(page, action, patch = {}, error = "") {
  await page.evaluate(({action,patch,error}) =>
    window.update({...patch, actionResult:{action:action.action, requestId:action.requestId, error}}), {action,patch,error});
}

test("manual ETF experiment works without AI on a narrow screen and expires when settings change", async t => {
  const page = await openTool(t, false, true);
  const compare = page.getByRole("button", {name:"Compare portfolios"});
  const explain = page.getByRole("button", {name:"Explain this comparison"});
  assert.ok(await compare.isDisabled());
  await page.getByText("Ask AI to suggest one").click();
  assert.ok(await page.getByRole("button", {name:"Suggest an ETF"}).isDisabled());
  await page.getByLabel("ETF to add").selectOption("TIP");
  assert.deepEqual(await requests(page), []);
  await compare.click();
  const [run] = await requests(page);
  assert.deepEqual({...run,requestId:"id"}, {type:"run", action:"asset_compare", ticker:"TIP",
    contextKey:"historical", studyRevision:1, requestId:"id"});
  assert.ok(await compare.isDisabled());
  await reply(page, run, {assetExperiment:experiment("TIP",run.requestId)});
  const table = name => page.getByRole("table",{name});
  const returnRow = table("Portfolio performance").getByRole("row",{name:/Total return/});
  assert.deepEqual(await returnRow.getByRole("cell").allTextContents(), ["10.00%","10.00%","0.00 pp"]);
  const benchmarkRow = table("Equal-weight benchmarks").getByRole("row",{name:/Total return/});
  assert.deepEqual(await benchmarkRow.getByRole("cell").allTextContents(), ["10.00%","12.00%","+2.00 pp"]);
  const weight = table("Initial portfolio weights").getByRole("row",{name:/TIP/});
  assert.deepEqual(await weight.getByRole("cell").allTextContents(), ["0.00%","0.00%","0.00 pp"]);
  assert.ok(await page.getByText(/assigned TIP a 0% weight/).isVisible());
  assert.match(await page.locator(".study-impact").innerText(), /TIP weight 0\.00% · Total return 0\.00 pp · Maximum drawdown 0\.00 pp/);
  assert.ok(await page.getByText(/25% per ETF across four ETFs and 20% per ETF across five/).isVisible());
  assert.ok(await explain.evaluate(el => {
    const view = el.closest(".wb-side-scroll").getBoundingClientRect();
    const action = el.getBoundingClientRect(), summary = el.previousElementSibling.getBoundingClientRect();
    return summary.top >= view.top && action.bottom <= view.bottom && action.top >= summary.bottom;
  }), "the summary and its Explain action are in the first visible tool viewport");
  assert.ok(await explain.isDisabled());
  assert.ok(await page.locator(".wb-side-scroll").evaluate(el => el.scrollWidth <= el.clientWidth + 1));
  await page.evaluate(() => window.update({studyRevision:2, assetExperiment:null}));
  assert.ok(await page.getByText(/settings changed/).isVisible());
  assert.equal(await table("Portfolio performance").count(),0);
  assert.ok(await explain.isHidden());
  assert.equal(await page.locator(".study-apps").getAttribute("data-experiment-request-id"),null);
});

test("AI proposes before confirmation, comparison retries safely and Explain carries only the current run ID", async t => {
  const page = await openTool(t, true);
  const picker = page.getByLabel("ETF to add");
  const compare = page.getByRole("button", {name:"Compare portfolios"});
  const explain = page.getByRole("button", {name:"Explain this comparison"});
  await page.getByText("Ask AI to suggest one").click();
  await page.getByLabel("Research question").fill("Explore inflation exposure");
  const suggest = page.getByRole("button",{name:"Suggest an ETF"});
  await suggest.click();
  let run = (await requests(page)).at(-1);
  assert.equal(run.action,"asset_suggest");
  assert.equal(run.objective,"Explore inflation exposure");
  await reply(page,run,{assetSuggestion:{requestId:run.requestId,ticker:null,reason:"No candidate fits this question."}});
  assert.ok(await page.getByText("No candidate fits this question.").isVisible());
  await suggest.click();
  run = (await requests(page)).at(-1);
  await reply(page,run,{assetSuggestion:{requestId:run.requestId,ticker:"TIP",reason:"Its bond coupons adjust for inflation."}});
  assert.ok(await page.getByText("Its bond coupons adjust for inflation.").isVisible());
  assert.equal(await picker.inputValue(),"");
  assert.ok(await compare.isDisabled());
  await page.getByRole("button",{name:"Use this ETF"}).click();
  assert.equal(await picker.inputValue(),"TIP");
  assert.equal((await requests(page)).length,2);
  await compare.click();
  run = (await requests(page)).at(-1);
  await reply(page,run,{},"Price history is incomplete.");
  assert.ok(await page.getByText("Price history is incomplete.").isVisible());
  assert.ok(await explain.isHidden());
  await compare.click();
  run = (await requests(page)).at(-1);
  const nearZero = experiment("TIP",run.requestId);
  nearZero.model.risk_label = "Balanced";
  nearZero.expanded.weights_pct.TIP = nearZero.delta.weights_pp.TIP = 0.002;
  nearZero.expanded.weights_pct.SHY -= 0.002;
  nearZero.delta.weights_pp.SHY = -0.002;
  nearZero.expanded.metrics = {...metrics, max_drawdown_pct:metrics.max_drawdown_pct + 1};
  nearZero.delta.metrics.max_drawdown_pct = 1;
  await reply(page,run,{assetExperiment:nearZero});
  await page.evaluate(() => window.update({}));
  assert.equal((await requests(page)).length,4);
  assert.ok(await page.getByText(/Balanced · USD 10,000 starting capital/).isVisible());
  assert.match(await page.locator(".study-impact").innerText(), /TIP weight <0\.01%.*Maximum drawdown \+1\.00 pp \(deeper\)/);
  assert.equal(await page.getByText(/assigned TIP a 0% weight/).count(),0);
  assert.equal(await page.locator(".study-apps").getAttribute("data-experiment-request-id"),run.requestId);
  await explain.click();
  assert.deepEqual(await page.evaluate(() => window.explanations),[{requestId:run.requestId}]);
  await picker.selectOption("GLD");
  assert.ok(await explain.isHidden());
  assert.equal(await page.locator(".study-apps").getAttribute("data-experiment-request-id"),null);
  await page.getByRole("button",{name:"Tune weights"}).click();
  assert.ok(await page.getByLabel("Risk aversion").isVisible());
  assert.equal(await page.locator(".study-apps").getAttribute("data-active-tool"),"model_estimates");
});
