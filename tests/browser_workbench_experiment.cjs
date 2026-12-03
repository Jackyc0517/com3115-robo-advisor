// Run with the project's optional Playwright browser tests.
const {test} = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const {chromium} = require(process.env.PLAYWRIGHT_MODULE || "playwright");
const assets = path.join(__dirname, "..", "assistant_component");
const read = name => fs.readFileSync(path.join(assets, name), "utf8");

test("Homepage Configure AI and Explain comparison open the current workbench", async t => {
  const browser = await chromium.launch({channel:process.env.BROWSER_CHANNEL});
  t.after(() => browser.close());
  const page = await browser.newPage({viewport:{width:375,height:800}, reducedMotion:"reduce"});
  const css = ["assistant.css", "workbench_resize.css", "workbench_motion.css"].map(read).join("\n");
  const js = ["workbench_resize.js","assistant.js"].map(read).join("\n").replace("export default function render", "function render");
  await page.route("http://localhost/", route => route.fulfill({contentType:"text/html",body:
    '<meta name="viewport" content="width=device-width"><style>'+css+'</style><main data-testid="stMain">'+
    '<button data-configure-experiment-ai>Configure AI</button></main><div id="mount">'+read("assistant.html")+"</div>"}));
  await page.goto("http://localhost/");
  await page.evaluate(source => {
    const owner = crypto.randomUUID(), conversation = crypto.randomUUID();
    localStorage.setItem("portfolio.workbench.owner", owner);
    const mount = Function(source + "; return render;")();
    window.calls = [];
    window.chatId = conversation;
    window.redraw = configured => mount({
      parentElement:document.querySelector("#mount"), setTriggerValue:(type,event) => window.calls.push({type,event}),
      data:{contextKey:"current",regions:{},regionCatalog:[],workbench:{ownerId:owner,conversationId:conversation,history:[]},
            providerSettings:{active:{provider:"deepseek",protocol:"openai",model:"test",configured}}}
    });
    window.redraw(false);
  }, js);
  await page.locator(".pda-min").click();
  await page.getByRole("button",{name:"Configure AI"}).click();
  assert.equal(await page.locator(".pda-settings").isVisible(),true);
  assert.equal(await page.locator(".pda-provider").evaluate(n=>n===document.activeElement),true);
  assert.equal(await page.evaluate(()=>calls.filter(x=>x.type==="workbench").length),0);
  await page.locator(".pda-back").click();
  await page.locator(".wb-mobile-switch").click();
  await page.evaluate(() => {
    const button = document.querySelector("[data-configure-experiment-ai]");
    button.removeAttribute("data-configure-experiment-ai");
    button.dataset.explainAssetExperiment = "shown-run";
    button.textContent = "Explain comparison";
    window.redraw(true);
  });
  await page.getByRole("button",{name:"Explain comparison"}).click();
  assert.equal(await page.locator(".pda").getAttribute("data-mobile"),"chat");
  const [sent, chatId] = await page.evaluate(()=>[calls.filter(x=>x.type==="workbench").map(x=>x.event),window.chatId]);
  assert.equal(sent.length,1);
  assert.equal(sent[0].action,"send");
  assert.equal(sent[0].preset,"asset_experiment");
  assert.equal(sent[0].experimentRequestId,"shown-run");
  assert.equal(sent[0].conversationId,chatId);
  assert.deepEqual(sent[0].modules,[]);
});
