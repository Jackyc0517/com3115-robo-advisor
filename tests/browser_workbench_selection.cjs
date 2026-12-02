// Run with node --test; PLAYWRIGHT_MODULE and BROWSER_CHANNEL are optional.
const {test} = require("node:test");
const assert = require("node:assert/strict");
const path = require("node:path");
const {chromium} = require(process.env.PLAYWRIGHT_MODULE || "playwright");
const component = path.join(__dirname, "..", "assistant_component");

async function exercise(t, mobile, reducedMotion = "no-preference") {
  const browser = await chromium.launch({headless: true, channel: process.env.BROWSER_CHANNEL});
  t.after(() => browser.close());
  const page = await browser.newPage({viewport: mobile ? {width: 375, height: 760} : {width: 1280, height: 850},
    isMobile: mobile, hasTouch: mobile, reducedMotion});
  page.setDefaultTimeout(6000);
  await page.setContent(`<meta name="viewport" content="width=device-width, initial-scale=1"><style>
    *{box-sizing:border-box}body{font:16px system-ui;margin:12px;min-height:180vh}section{padding:16px;min-height:140px;background:#eef3eb;margin:10px 0}
    #portal{position:fixed;bottom:0;left:0;right:0;height:145px;background:white;border-top:1px solid}
    [data-workbench-drop]{height:95px;background:#ddd}button,input{min-height:30px}
    </style><nav><button role="tab" aria-selected="true">Overview</button><button role="tab">Market data</button><button role="tab">Current allocation</button></nav>
    <article><section class="st-key-metrics"><h3>Historical metrics</h3><div data-testid="stMetric"><span data-testid="stMetricLabel">Actual return</span><b data-testid="stMetricValue">3.25%</b></div><button id="ordinary">Normal action</button></section></article>
    <article hidden><section class="st-key-market_chart"><h3>Market chart</h3><svg class="marks" xmlns="http://www.w3.org/2000/svg" viewBox="0 0 120 30" width="120" height="30"><path id="source-line" fill="none" stroke="green" d="M0 25L60 15L120 3"/></svg></section></article>
    <article hidden><section class="st-key-current_overview"><h3>Current method</h3><label>Budget <input type="number"></label><div data-testid="stDataFrame"><canvas role="grid" width="85" height="22"></canvas></div></section></article>
    <aside id="portal"><div data-workbench-drop>Conversation</div><button data-workbench-cancel-selection hidden>Cancel selection</button>
    <button data-workbench-add-selection>Add <span data-workbench-selection-count></span></button></aside>`);
  await page.addStyleTag({path: path.join(component, "workbench_selection.css")});
  await page.addScriptTag({path: path.join(component, "workbench_selection.js")});
  await page.evaluate(() => {
    const tabs = [...document.querySelectorAll('[role="tab"]')];
    tabs.forEach((button, index) => button.onclick = () => {
      tabs.forEach((el, i) => el.setAttribute("aria-selected", String(i === index)));
      document.querySelectorAll("article").forEach((el, i) => el.hidden = index !== i);
    });
    window.actions = 0;
    document.querySelector("#ordinary").onclick = () => actions++;
    window.catalog = [
      {tab:"Overview",region:"metrics",label:"Historical metrics",facts:{value:1}},
      {tab:"Market data",region:"market_chart",label:"Market chart",facts:{value:2}},
      {tab:"Current allocation",region:"current_overview",label:"Current method",facts:{value:3}},
    ];
    window.mount = id => window.selection = mountWorkbenchSelection({portal:document.querySelector("#portal"),
      model:{regionCatalog:catalog,workbench:{conversationId:id}},onChange: entries => window.delivered = entries});
    mount(null);
  });
  const cdp = mobile && await page.context().newCDPSession(page);
  const touch = (type, x, y) => cdp.send("Input.dispatchTouchEvent", {type,
    touchPoints: x === undefined ? [] : [{x, y, id:1}]});
  const press = (x,y) => mobile ? touch("touchStart",x,y) : page.mouse.move(x,y).then(() => page.mouse.down());
  const move = (x,y) => mobile ? touch("touchMove",x,y) : page.mouse.move(x,y,{steps:4});
  const release = () => mobile ? touch("touchEnd") : page.mouse.up();
  const summary = () => page.evaluate(() => selection.getSelected().map(e => [e.region,e.facts.value]));
  const tab = async name => {
    await page.getByRole("tab",{name}).click();
    await page.waitForFunction(() => document.querySelector("article:not([hidden]) section").hasAttribute("data-wb-module"));
  };
  const at = async id => {
    const box = await page.locator(".st-key-" + id).boundingBox();
    return [Math.round(box.x + box.width / 2), Math.round(box.y + 26)];
  };
  const drop = async () => {
    const box = await page.locator("#portal [data-workbench-drop]").boundingBox();
    await move(Math.round(box.x+box.width/2),Math.round(box.y+40));
    await release();
  };
  const checkbox = label => page.getByRole("checkbox", {name:"Select "+label,exact:true});
  const tapElement = async locator => {
    const box = await locator.boundingBox();
    assert.ok(box, "touch target is visible");
    await press(Math.round(box.x+box.width/2), Math.round(box.y+box.height/2));
    await release();
  };
  const selectCorner = label => tapElement(checkbox(label));

  await page.mouse.move(...await at("metrics"));
  assert.equal(await page.locator("[data-wb-handle]").count(),0,"no resting or hover picker");
  await tapElement(page.locator('[data-testid="stMetricValue"]'));
  assert.deepEqual(await summary(),[],"ordinary module clicks do not enter selection mode");
  await page.locator("#ordinary").click();
  assert.equal(await page.evaluate(() => actions),1);
  await press(...await at("metrics"));
  await page.waitForTimeout(300);
  assert.equal(await page.locator("[data-wb-lifted]").count(),1);
  assert.equal(await page.locator("[data-wb-handle]").count(),0,"early lift does not enter multiselect");
  assert.equal(await page.locator(".wb-drag-metrics b").textContent(),"3.25%");
  assert.equal(await page.locator(".wb-selection-ghost :is(button,input)").count(),0);
  await drop();
  assert.deepEqual(await summary(),[["metrics",1]]);
  await page.evaluate(() => {catalog[0].facts.value=10; mount("first");});
  assert.deepEqual(await summary(),[["metrics",1]],"first server conversation adopts the frozen draft");
  await page.evaluate(() => selection.remove(selection.getSelected()[0]));
  assert.deepEqual(await summary(),[]);
  await press(...await at("metrics"));
  await page.waitForTimeout(750);
  await release();
  assert.equal(await checkbox("Historical metrics").getAttribute("aria-checked"),"false","long hold alone does not stage a module");
  assert.equal(await page.locator("#portal [data-workbench-add-selection]").isVisible(),false);
  const appearance=await page.locator(".st-key-metrics").evaluate(el=>{
    const s=getComputedStyle(el);return {shadow:s.boxShadow,animation:s.animationName,translate:s.translate};
  });
  assert.notEqual(appearance.shadow,"none");
  assert.equal(appearance.animation,reducedMotion==="reduce"?"none":"wb-selection-rock");
  if (reducedMotion==="reduce") assert.equal(appearance.translate,"none");
  await selectCorner("Historical metrics");
  assert.equal(await checkbox("Historical metrics").getAttribute("aria-checked"),"true");
  const checkMotion=await checkbox("Historical metrics").evaluate(el=>getComputedStyle(el,"::after").transitionDuration);
  assert.equal(checkMotion==="0s",reducedMotion==="reduce");
  await tapElement(page.locator('[data-testid="stMetricValue"]'));
  assert.equal(await checkbox("Historical metrics").getAttribute("aria-checked"),"false");
  await tapElement(page.locator('[data-testid="stMetricValue"]'));
  assert.equal(await checkbox("Historical metrics").getAttribute("aria-checked"),"true");
  assert.equal(await page.locator("[data-workbench-selection-count]").textContent(),"1");
  await page.locator("#ordinary").click();
  assert.equal(await page.evaluate(() => actions),2);
  await tab("Market data");
  const svg=page.locator("svg.marks");
  await tapElement(svg);
  assert.equal(await checkbox("Market chart").getAttribute("aria-checked"),"true","plot body toggles the module");
  await tapElement(svg);
  assert.equal(await checkbox("Market chart").getAttribute("aria-checked"),"false");
  await tapElement(svg);
  const chartPoint=await at("market_chart");
  await press(...chartPoint); await page.waitForTimeout(320);
  const ghostImage=page.locator(".wb-selection-ghost img");
  await page.waitForFunction(()=>document.querySelector(".wb-selection-ghost img")?.naturalWidth>0);
  const source=await ghostImage.getAttribute("src");
  await move(chartPoint[0]+20,chartPoint[1]+12);
  assert.equal(await ghostImage.getAttribute("src"),source,"drag reuses the same isolated static SVG image");
  assert.equal(await page.locator("#source-line").count(),1);
  await release();
  assert.equal(await checkbox("Market chart").getAttribute("aria-checked"),"true","a drag back to its module is not a tap");
  await page.evaluate(() => {catalog[1].facts.value=20; mount("first");});
  await tab("Current allocation");
  await page.getByLabel("Budget").fill("12000");
  assert.equal(await page.locator("[data-workbench-selection-count]").textContent(),"2");
  await tapElement(page.locator("canvas[role=grid]"));
  assert.equal(await page.locator("[data-workbench-selection-count]").textContent(),"3");
  await press(...await at("current_overview")); await page.waitForTimeout(300); await drop();
  assert.deepEqual(await summary(),[["metrics",10],["market_chart",2],["current_overview",3]]);
  await page.evaluate(() => selection.clear());
  const focusedModule=page.locator(".st-key-current_overview");
  await focusedModule.focus(); await page.keyboard.press("Space");
  assert.equal(await checkbox("Current method").getAttribute("aria-checked"),"true");
  await page.keyboard.press("Escape");
  assert.equal(await page.locator("[data-wb-handle]").count(),0);
  assert.deepEqual(await summary(),[]);
  await focusedModule.focus(); await page.keyboard.press("Enter");
  await checkbox("Current method").focus(); await page.keyboard.press("Space");
  assert.equal(await checkbox("Current method").getAttribute("aria-checked"),"false");
  await page.keyboard.press("Space");
  await page.locator("#portal [data-workbench-add-selection]").click();
  assert.deepEqual(await summary(),[["current_overview",3]]);
  assert.equal(await page.locator("[data-wb-handle]").count(),0,"attached modules do not show checks after leaving selection mode");
  await page.evaluate(() => mount("other"));
  assert.deepEqual(await summary(),[]);
  if (mobile) {
    const [x,y] = await at("current_overview");
    await touch("touchStart",x,y+80);
    await touch("touchMove",x,y+45);
    await touch("touchMove",x,y-20);
    await release();
    await page.waitForFunction(() => window.scrollY > 0);
    assert.deepEqual(await summary(),[]);
  }
  assert.equal(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth),true);
  await page.evaluate(() => selection.dispose());
  assert.equal(await page.locator(".wb-selection-layer,[data-wb-module]").count(),0);
}

test("mouse and keyboard preserve module snapshots across pages", t => exercise(t, false));
test("touch supports hold, drag, multiselect and ordinary scrolling", t => exercise(t, true));
test("reduced motion preserves checkboxes and elevation without moving the modules", t => exercise(t, false, "reduce"));
