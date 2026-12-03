// node --test tests/browser_asset_experiment.cjs
// Uses the app's Python environment; PYTHON, PLAYWRIGHT_MODULE and BROWSER_CHANNEL may override defaults.
const {test, before, after} = require("node:test");
const assert = require("node:assert/strict");
const {spawn} = require("node:child_process");
const {once} = require("node:events");
const {existsSync, mkdtempSync, rmSync} = require("node:fs");
const {createServer} = require("node:net");
const {tmpdir} = require("node:os");
const path = require("node:path");
const {setTimeout: delay} = require("node:timers/promises");
const {chromium} = require(process.env.PLAYWRIGHT_MODULE || "playwright");

// Replace the network price source. The real app, optimizer, backtester and widgets still run.
const entry = `
import sys
import numpy as np
import pandas as pd
import data
from streamlit.web import cli

def prices(tickers, start, end):
    if "VNQ" in tickers:
        raise ValueError("VNQ history unavailable in the browser fixture")
    dates = pd.bdate_range(start, end, inclusive="left")
    frame = pd.DataFrame(index=dates)
    for ticker in tickers:
        rng = np.random.default_rng(sum(map(ord, ticker)))
        frame[ticker] = 100 * (1 + rng.normal(.0003, .008, len(dates))).cumprod()
    frame.attrs.update(provider="Browser fixture", retrieved_at="2026-01-02T12:00:00Z")
    return frame

data.load_prices = prices
sys.argv = ["streamlit", "run", "app.py", "--server.address=127.0.0.1", "--server.fileWatcherType=none",
            "--server.port=" + sys.argv[1], "--server.headless=true", "--browser.gatherUsageStats=false"]
cli.main()
`;
const root = path.join(__dirname, "..");
let browser, server, url, scratch;
before(async () => {
  const socket = createServer().listen(0, "127.0.0.1");
  await once(socket, "listening");
  const {port} = socket.address();
  await new Promise(resolve => socket.close(resolve));
  const localPython = path.join(root, ".venv", process.platform === "win32" ? "Scripts/python.exe" : "bin/python");
  scratch = mkdtempSync(path.join(tmpdir(), "com3115-universe-"));
  server = spawn(process.env.PYTHON || (existsSync(localPython) ? localPython : "python"), ["-c", entry, String(port)], {
    cwd:root, windowsHide:true, stdio:["ignore","ignore","pipe"],
    env:{...process.env, COM3115_CHAT_DB:path.join(scratch,"chat.sqlite3"), DEEPSEEK_API_KEY:""},
  });
  let stderr = "";
  server.stderr.on("data", data => { stderr = (stderr + data).slice(-2000); });
  let spawnError;
  server.on("error", error => { spawnError = error; });
  url = "http://127.0.0.1:" + port;
  const deadline = Date.now() + 30000;
  while (true) {
    if (spawnError) throw spawnError;
    if (server.exitCode !== null || Date.now() > deadline) throw Error("Streamlit fixture failed to start. " + stderr);
    if (await fetch(url + "/_stcore/health").then(r => r.ok).catch(() => false)) break;
    await delay(150);
  }
  browser = await chromium.launch({channel:process.env.BROWSER_CHANNEL});
});
after(async () => {
  await browser?.close();
  if (server?.pid && server.exitCode === null && !server.signalCode) {
    const exited = once(server,"exit");
    server.kill();
    await exited;
  }
  if (scratch) rmSync(scratch,{recursive:true,force:true});
});

async function openDashboard(t, mobile = false) {
  const page = await browser.newPage({viewport:mobile ? {width:320,height:740} : {width:1280,height:850},
    isMobile:mobile, hasTouch:mobile, reducedMotion:"reduce"});
  t.after(() => page.close());
  page.setDefaultTimeout(20000);
  await page.goto(url);
  await page.locator(".st-key-universe_comparison").waitFor();
  await page.locator(".wb-new:enabled").waitFor();
  return page;
}
async function choose(page, label, touch = false) {
  const option = page.locator(".st-key-asset_universe_choice label").filter({
    has:page.getByRole("radio",{name:new RegExp(label + "$")}),
  });
  if (touch) {
    await option.evaluate(el => el.scrollIntoView({block:"center"}));
    await option.tap();
  } else {
    await option.click();
  }
}
const panel = (page, id) => page.locator(".st-key-" + id);

test("the Overview ETF choice updates historical metrics, market focus and current weights", async t => {
  const page = await openDashboard(t);
  const tab = name => page.getByRole("tab", {name,exact:true}).click();
  const holdings = panel(page,"holdings");
  const metricValues = panel(page,"metrics").locator('[data-testid="stMetricValue"]');
  const original = await metricValues.allTextContents();
  await choose(page,"GLD");
  await holdings.getByText("GLD",{exact:true}).first().waitFor();
  assert.ok(await panel(page,"metrics").getByText("Return with GLD",{exact:true}).isVisible());
  const table = holdings.getByRole("table");
  assert.equal(await table.getByRole("rowheader").count(),5);
  assert.match(await table.getByRole("row",{name:/^GLD/}).getByRole("cell").first().innerText(),/0\.0%/);
  const plottedLines = count => page.waitForFunction(expected =>
    document.querySelectorAll(".st-key-performance svg.marks g.mark-line").length === expected, count);
  await plottedLines(2);
  await panel(page,"performance").getByText("Show equal-weight benchmarks",{exact:true}).click();
  await plottedLines(4);
  await panel(page,"preset_aggressive").getByRole("button").click();
  await page.locator('[data-risk-band="aggressive"]').waitFor();
  assert.ok(await table.getByRole("columnheader",{name:"With GLD"}).isVisible());
  await panel(page,"preset_balanced").getByRole("button").click();
  await page.locator('[data-risk-band="balanced"]').waitFor();
  await tab("Market data");
  await panel(page,"market_focus").getByText("GLD",{exact:true}).waitFor();
  await tab("Current allocation");
  await page.getByRole("button",{name:"Calculate current weights"}).click();
  await panel(page,"current_holdings").getByText("GLD",{exact:true}).first().waitFor();
  await tab("Overview");
  await choose(page,"Original four ETFs");
  await holdings.getByText("GLD",{exact:true}).first().waitFor({state:"detached"});
  assert.deepEqual(await metricValues.allTextContents(),original);
  await tab("Market data");
  await panel(page,"market_focus").getByText("VTI",{exact:true}).waitFor();
  await page.getByRole("button",{name:"Allocation model",exact:true}).click();
  assert.ok(await page.getByRole("button",{name:"Run scenario"}).isVisible());
  assert.equal(await page.locator(".study-apps [data-asset-action],.study-apps [data-model-view]").count(),0);
});

test("on mobile a missing ETF has a recovery path and a different ETF can be compared", async t => {
  const page = await openDashboard(t,true);
  await choose(page,"VNQ",true);
  const controls = panel(page,"universe_comparison");
  try {
    await controls.getByText(/VNQ history unavailable in the browser fixture/).waitFor();
  } catch (error) {
    throw Error(await controls.ariaSnapshot(),{cause:error});
  }
  assert.ok(await page.getByRole("button",{name:"Retry comparison"}).isVisible());
  assert.equal(await panel(page,"holdings").getByText("VNQ",{exact:true}).count(),0);
  await choose(page,"TIP",true);
  await panel(page,"holdings").getByText("TIP",{exact:true}).first().waitFor();
  assert.equal(await page.getByText(/VNQ history unavailable in the browser fixture/).count(),0);
  assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1));
  await panel(page,"universe_comparison").getByRole("button",{name:"Configure AI for analysis"}).last().click();
  await page.locator(".pda-settings").waitFor();
});

test("the comparison on Overview can be selected across tabs and captured as an image", async t => {
  const page = await openDashboard(t);
  await choose(page,"GLD");
  await page.locator('.st-key-universe_comparison[data-wb-module="asset_experiment"]').waitFor();
  const host = panel(page,"universe_comparison");
  const description = host.locator(".universe-status span").first();
  await description.waitFor();
  await description.scrollIntoViewIfNeeded();
  const point = await description.boundingBox();
  await page.mouse.move(point.x+12,point.y+point.height/2);
  await page.mouse.down();
  await page.locator(".st-key-universe_comparison[data-wb-selectable]").waitFor();
  await page.mouse.up();
  await description.click();
  await page.locator(".st-key-universe_comparison[data-wb-staged]").waitFor();
  await page.getByRole("tab",{name:"Market data",exact:true}).click();
  await page.getByRole("tab",{name:"Overview",exact:true}).click();
  await page.locator(".st-key-universe_comparison[data-wb-staged]").waitFor();
  await page.locator(".wb-module-add").click();
  await page.locator(".wb-context .wb-chip").filter({hasText:"ETF universe experiment"}).waitFor();
  await page.locator(".wb-attach summary").click();
  await page.locator(".pda-pick").click();
  await page.locator(".pda-overlay").waitFor();
  const textBox = await description.boundingBox();
  const x = Math.floor(textBox.x+2), y = Math.floor(textBox.y);
  await page.mouse.move(x,y);
  await page.mouse.down();
  await page.mouse.move(x+Math.min(230,textBox.width-4),y+textBox.height,{steps:6});
  await page.mouse.up();
  await page.locator(".pda-preview-current").waitFor({timeout:40000});
  assert.match(await page.locator(".pda-attachment-label").first().innerText(), /ETF universe experiment/);
});
