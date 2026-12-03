// Run with node --test; PLAYWRIGHT_MODULE and BROWSER_CHANNEL are optional.
const {test, before, after} = require("node:test");
const assert = require("node:assert/strict");
const {readFileSync} = require("node:fs");
const path = require("node:path");
const {chromium} = require(process.env.PLAYWRIGHT_MODULE || "playwright");

const asset = name => readFileSync(path.join(__dirname, "..", name), "utf8");
const styles = [
  "study_component/tools.css", "assistant_component/assistant.css",
  "assistant_component/workbench_motion.css", "assistant_component/workbench_resize.css",
].map(asset).join("\n");

let browser;
before(async () => {
  browser = await chromium.launch({channel: process.env.BROWSER_CHANNEL});
});
after(async () => { await browser?.close(); });

async function mount(page) {
  await page.setContent(`<meta name="viewport" content="width=device-width,initial-scale=1">
    <style>body{margin:0}[data-testid=stMain]{overflow:auto}article{height:200vh}</style>
    <style>${styles}</style><main data-testid="stMain"><article>Historical dashboard</article></main>
    ${asset("assistant_component/assistant.html")}${asset("study_component/tools.html")}`);
  await page.evaluate(async script => {
    const portal = document.querySelector(".pda-template").content.firstElementChild.cloneNode(true);
    Object.assign(portal.dataset, {open: "true", mobile: "tools"});
    portal.querySelector(".pda-launch").hidden = true;
    document.body.append(portal);
    const feed = portal.querySelector(".pda-feed");
    for (let i = 0; i < 24; i++) {
      const message = document.createElement("p");
      message.className = "pda-message";
      message.textContent = "Earlier conversation message";
      feed.append(message);
    }
    const {default: renderStudy} = await import("data:text/javascript;charset=utf-8," + encodeURIComponent(script));
    renderStudy({parentElement: document.body, data: {
      contextKey: "scroll-test", activeBand: "balanced",
      backtestSettings: {capital: 10000, feeBps: 10, rebalance: "buy_and_hold", currency: "USD"},
      capitalRows: ["Starting capital", "Ending value", "Net gain"].map(label => [label, "10,000", "10,000"]),
      metrics: ["Total return", "Annualised growth", "Annualised volatility", "Sharpe ratio", "Maximum drawdown"]
        .map(label => ({label, portfolio: "1.0", benchmark: "1.0"})),
    }, setTriggerValue() {}});
    document.dispatchEvent(new CustomEvent("open-study-tool", {detail: "assumptions"}));
    document.querySelector("[data-testid=stMain]").scrollTop = 120;
    feed.scrollTop = 70;
  }, asset("study_component/tools.js"));
}

const positions = page => page.evaluate(() => ({
  tool: document.querySelector(".wb-side-scroll").scrollTop,
  dashboard: document.querySelector("[data-testid=stMain]").scrollTop,
  chat: document.querySelector(".pda-feed").scrollTop,
  page: window.scrollY,
}));

async function swipe(page, x, y, direction) {
  const cdp = await page.context().newCDPSession(page);
  const touch = (type, points) => cdp.send("Input.dispatchTouchEvent", {type, touchPoints: points});
  try {
    await touch("touchStart", [{x, y}]);
    for (let step = 1; step <= 6; step++) {
      await touch("touchMove", [{x, y: y - direction * step * 10}]);
    }
    await touch("touchEnd", []);
  } finally {
    await cdp.detach();
  }
}

for (const mobile of [false, true]) {
  for (const [name, selector, direction] of [
    ["form field", 'input[name="capital"]', 1],
    ["result table", ".study-table tbody td", -1],
  ]) {
    test(`${mobile ? "touch" : "wheel"} on the ${name} scrolls only the study tools`, async t => {
      const page = await browser.newPage({
        viewport: mobile ? {width: 375, height: 760} : {width: 1280, height: 850},
        isMobile: mobile, hasTouch: mobile, reducedMotion: "reduce",
      });
      t.after(() => page.close());
      await mount(page);
      const point = await page.locator('[data-panel="assumptions"]').locator(selector).first().evaluate(el => {
        el.scrollIntoView({block: "center"});
        const rect = el.getBoundingClientRect();
        const x = rect.x + rect.width / 2, y = rect.y + rect.height / 2;
        if (!el.contains(document.elementFromPoint(x, y))) throw Error("Scroll target is obscured");
        return {x, y};
      });
      const start = await positions(page);
      if (mobile) {
        await swipe(page, point.x, point.y, direction);
      } else {
        await page.mouse.move(point.x, point.y);
        await page.mouse.wheel(0, direction * 110);
      }
      await page.waitForFunction(({top, sign}) =>
        (document.querySelector(".wb-side-scroll").scrollTop - top) * sign >= 12,
        {top: start.tool, sign: direction}, {timeout: 2500});
      const end = await positions(page);
      for (const region of ["dashboard", "chat", "page"]) {
        assert.equal(end[region], start[region], `${region} scrolled with the tool`);
      }
    });
  }
}
