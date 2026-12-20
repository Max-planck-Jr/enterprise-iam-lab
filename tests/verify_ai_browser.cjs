// CI only. Run our own local server and exercise the same buttons a presenter uses.
const {chromium} = require("playwright-core");
const {spawn} = require("node:child_process");
const {once} = require("node:events");
const assert = require("node:assert/strict");

async function smoke(){
  const lab = spawn("python3", ["scripts/ai_agents.py"], {stdio:["ignore","pipe","inherit"]});
  let browser;
  try {
    const [chunk] = await Promise.race([
      once(lab.stdout,"data"),
      once(lab,"exit").then(()=>{throw Error("Server stopped before startup");})
    ]);
    const origin = chunk.toString().match(/http:\/\/127\.0\.0\.1:\d+/)[0];
    browser = await chromium.launch({channel:"chrome", headless:true});
    const page = await browser.newPage();
    const errors = [];
    page.on("pageerror", error=>errors.push(error.message));
    page.setDefaultTimeout(5000);
    const check = (selector, text) => page.locator(selector).filter({hasText:text}).waitFor();
    const run = async text => {await page.click("#run"); await check("#outcome",text);};
    await page.goto(origin);
    await check("#name","Finance Assistant");
    await run("10.0%");
    await page.selectOption("#person","robin");
    await run("lacks the Finance role");
    await page.click("#hr");
    await run("no active delegation");
    await page.click("#controls button");
    await check("#policy","Active");
    await run("10 days");
    await page.click("#controls button");
    await check("#policy","Inactive");
    await run("no active delegation");
    await page.click("#shadow");
    await run("Unregistered workload detected");
    await check("#status","Potential shadow");
    await page.click("#controls button");
    await check("#status","Shadow agent");
    await page.click("#controls button");
    await check("#status","Contained");
    await run("Execution blocked");
    const [report] = await Promise.all([page.context().waitForEvent("page"),page.click('a[href="/report"]')]);
    await report.locator("summary").filter({hasText:"Contained"}).waitFor({timeout:5000});
    await page.setViewportSize({width:375,height:812});
    assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth <= innerWidth), true);
    assert.deepEqual(errors, []);
    console.log("Agent walkthrough passed in Chrome.");
  } finally {
    lab.kill();
    if (browser) await browser.close();
  }
}
smoke().catch(error=>{console.error(error); process.exitCode=1;});
