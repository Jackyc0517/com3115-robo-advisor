// Run with node --test. PLAYWRIGHT_MODULE and BROWSER_CHANNEL select the local browser.
const {after, before, test} = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const {chromium} = require(process.env.PLAYWRIGHT_MODULE || "playwright");
const motion = fs.readFileSync(path.resolve(__dirname, "../dashboard_motion.js"), "utf8");
let browser;
before(async () => { browser = await chromium.launch({channel: process.env.BROWSER_CHANNEL}); });
after(async () => { await browser?.close(); });

async function dashboard(reduced) {
  const page = await browser.newPage({reducedMotion: reduced ? "reduce" : "no-preference"});
  await page.setContent(`
    <div data-testid="stTabs"><div role="tablist"><button role="tab" aria-selected="true" aria-controls="overview">Overview</button></div></div>
    <main id="overview" role="tabpanel">
      <div class="st-key-study_header"><div data-risk-band="balanced"></div></div>
      <div class="st-key-preset_strip"><div class="st-key-preset_aggressive"><button>Higher risk</button></div></div>
      <div class="st-key-asset_universe_choice">
        <label><input name="universe" type="radio" value="TIP" checked>TIP</label>
        <label><input name="universe" type="radio" value="GLD">GLD</label>
      </div>
      <div class="st-key-comparison_benchmarks"><input type="checkbox" aria-label="Benchmarks"></div>
      <div class="st-key-metrics"><span data-testid="stMetricValue">5.00%</span></div>
      <div class="st-key-holdings"><span class="holding-weight">40.0%</span></div>
      <div class="st-key-performance"><svg class="marks"><g class="mark-line"><path d="M0,4L50,7"/></g></svg></div>
    </main>`);
  await page.addScriptTag({type: "module", content: motion + "\nrender();"});
  await page.waitForFunction(() => window[Symbol.for("portfolio.desk.motion")]);
  await page.evaluate(() => {
    window.commit = (value, weight, line) => {
      document.querySelector("[data-testid=stMetricValue]").textContent = value;
      document.querySelector(".holding-weight").textContent = weight;
      document.querySelector("path").setAttribute("d", line);
    };
    document.querySelector(".st-key-preset_aggressive button").click();
    document.querySelector("[data-risk-band]").dataset.riskBand = "aggressive";
    window.commit("22.00%", "31.0%", "M0,4L50,2");
  });
  if (!reduced) await page.waitForFunction(() => document.querySelector("[data-motion-value]"));
  return page;
}

for (const control of ["universe", "benchmarks"]) {
  test("a " + control + " change cancels old risk numbers and paths", async () => {
    const page = await dashboard(false);
    try {
      const frames = await page.evaluate(async control => {
        const selector = control === "universe" ? "input[value=GLD]" : ".st-key-comparison_benchmarks input";
        document.querySelector(selector).click();
        window.commit("12.21%", "0.0%", "M0,4L50,5");
        const frames = [];
        for (let i = 0; i < 8; i++) {
          await new Promise(requestAnimationFrame);
          frames.push([document.querySelectorAll("[data-motion-value]").length,
            document.querySelector("path").getAnimations().length]);
        }
        return frames;
      }, control);
      assert(frames.every(([overlays, paths]) => overlays === 0 && paths === 0));
    } finally { await page.close(); }
  });
}

test("a subsequent render cannot paint an obsolete number over its restored value", async () => {
  const page = await dashboard(false);
  try {
    await page.evaluate(() => window.commit("5.00%", "40.0%", "M0,4L50,7"));
    await page.evaluate(() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve))));
    assert.equal(await page.locator("[data-motion-value]").count(), 0);
  } finally { await page.close(); }
});

test("reduced motion uses the committed values immediately", async () => {
  const page = await dashboard(true);
  try {
    await page.evaluate(() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve))));
    assert.equal(await page.locator("[data-motion-value]").count(), 0);
    assert.equal(await page.locator("path").evaluate(el => el.getAnimations().length), 0);
    assert.equal(await page.locator(".holding-weight").innerText(), "31.0%");
  } finally { await page.close(); }
});
