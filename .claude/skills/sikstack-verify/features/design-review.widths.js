async page => {
  // The page's width (`design-review.md`), run like `design-review.walk.js` after replacing __START__ (the app's open
  // route, or a share link, on the newest version of a design, one earlier version signed), __SHOTS__, __NAME__, __TO__
  // (the number of the version to step to) and __PIN__ (true: place a pin at the phone's width and send its note). The
  // window stays 1440 wide throughout. It reads the version menu (which versions say Signed); then lays the page out at
  // the tablet's and the phone's width, and at the phone's goes over the next state, another page, Back, a reload, a pin
  // and another version (its own host); then the desktop choice; an address naming a width the frame does not know; and
  // the lists' numbers against the bar's. Returns JSON: at each step the window's and the framed page's widths, the
  // choice pressed, the addresses, how many history entries there are, where the pin's box and its element are; and
  // page and console errors.
  const START = "__START__";
  const SHOTS = "__SHOTS__";
  const NAME = "__NAME__";
  const errors = [];
  page.on("pageerror", (e) => errors.push({ where: page.url(), error: String(e).slice(0, 200) }));
  page.on("console", (m) => {
    if (m.type() === "error") errors.push({ where: page.url(), console: m.text().slice(0, 200) });
  });
  const steps = {};
  const shot = (n) => page.screenshot({ path: `${SHOTS}/${NAME}-${n}.png` });
  const settle = async () => {
    await page.waitForSelector(".rf-devices", { timeout: 20000 });
    await page.waitForFunction(
      () => {
        const doc = document.querySelector("iframe.rf-design")?.contentDocument;
        return doc?.readyState === "complete" && doc.location.href !== "about:blank";
      },
      null,
      { timeout: 20000 },
    );
    await page.waitForTimeout(900);
  };
  const see = async (name) => {
    await settle();
    steps[name] = await page.evaluate(() => {
      const f = document.querySelector("iframe.rf-design");
      const doc = f.contentDocument;
      return {
        window: window.innerWidth,
        stage: document.querySelector(".rf-stage").clientWidth,
        page: f.contentWindow.innerWidth,
        laid: doc.documentElement.clientWidth,
        on: [...document.querySelectorAll('.rf-device[aria-pressed="true"]')].map((b) => b.dataset.device),
        host: location.host,
        url: location.pathname + location.search,
        framed: f.contentWindow.location.pathname + f.contentWindow.location.search,
        version: document.querySelector(".rf-ver-btn")?.getAttribute("aria-label") ?? null,
        history: history.length,
      };
    });
  };
  const choose = (device) => page.click(`.rf-device[data-device="${device}"]`);
  // Where the pin's box stands in the window, and where the element it marks does.
  const onPin = () =>
    page.evaluate(() => {
      const f = document.querySelector("iframe.rf-design");
      const at = f.getBoundingClientRect();
      const el = f.contentDocument.querySelector("main h1").getBoundingClientRect();
      const pin = [...document.querySelectorAll(".rf-pins > span")].at(-1);
      const box = pin?.firstElementChild.getBoundingClientRect();
      const round = (r, x = 0, y = 0) => [r.left + x, r.top + y, r.width, r.height].map((n) => Math.round(n));
      return { box: box ? round(box) : null, element: round(el, at.left, at.top) };
    });

  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto(START);
  await settle();
  // Everything listed: the steps and the sheet then go past what the version changed.
  const all = page.locator(".rf-shown .seg-item", { hasText: "All" });
  if (await all.count()) await all.first().click();
  await see("desktop");
  await shot("desktop");

  await page.click(".rf-ver-btn");
  await page.waitForSelector(".rf-ver-menu");
  steps.menu = await page.evaluate(() =>
    [...document.querySelectorAll(".rf-ver-menu .menu-item")].map((a) => a.querySelector(".menu-name").innerText.replace(/\s+/g, " ").trim()),
  );
  await shot("versions");
  await page.keyboard.press("Escape");
  await page.waitForTimeout(300);

  await choose("tablet");
  await see("tablet");
  await shot("tablet");
  await choose("phone");
  await see("phone");
  await shot("phone");
  await page.locator(".rf-pick-step").last().click();
  await see("next state");
  await page.click(".rf-switch");
  await page.waitForTimeout(400);
  await page.locator('.rf-sheet .rf-page:not([aria-current="page"])').last().click();
  await see("another page");
  await page.goBack();
  await see("back");
  await page.goForward();
  await see("forward");
  await page.goBack();
  await see("back again");
  await page.reload();
  await see("reload");

  if (__PIN__) {
    await page.locator(".rf-end .rf-btn", { hasText: "Feedback" }).first().click();
    await page.waitForSelector(".rf-fb", { timeout: 10000 });
    await page.waitForTimeout(500);
    await page.locator(".rf-fb button", { hasText: "Add a pin" }).click();
    await page.waitForSelector(".rf-mode", { timeout: 5000 });
    await page.frameLocator("iframe.rf-design").locator("main h1").first().click();
    await page.waitForFunction(() => !document.querySelector(".rf-mode"), null, { timeout: 5000 });
    await page.waitForTimeout(300); // the frame puts the caret after the mention a frame later
    const field = page.locator(".rf-compose textarea");
    await field.press("End");
    await field.pressSequentially("seen at the phone's width");
    await page.locator(".rf-compose button[type=submit]").click();
    await page.waitForFunction(() => document.querySelector(".rf-compose textarea")?.value === "", null, { timeout: 10000 });
    await see("pinned");
    steps.pinned.pin = await onPin();
    steps.pinned.notes = await page.evaluate(async () => (await (await fetch("/_review/api/notes", { cache: "no-store" })).json()).notes.map((n) => n.text));
    await shot("phone-pin");
    for (const device of ["tablet", "desktop", "phone"]) {
      await choose(device);
      await see(`pin at ${device}`);
      steps[`pin at ${device}`].pin = await onPin();
    }
    await page.locator(".rf-end .rf-btn", { hasText: "Feedback" }).first().click();
    await page.waitForTimeout(400);
  }

  const from = new URL(page.url()).host;
  await page.click(".rf-ver-btn");
  await page.waitForSelector(".rf-ver-menu");
  await Promise.all([
    page.waitForURL((u) => u.host !== from && u.pathname.startsWith("/_review/"), { timeout: 20000 }),
    page.locator(".rf-ver-menu .menu-item", { hasText: "Version __TO__" }).click(),
  ]);
  await see("version");
  await shot("phone-version");
  await choose("desktop");
  await see("desktop again");

  const here = new URL(page.url());
  await page.goto(`${here.origin}/_review/?page=${encodeURIComponent(here.searchParams.get("page"))}&width=900`);
  await see("unknown width");

  // The lists' numbers against the bar's, each item opened, with everything listed.
  await page.goto(START);
  await settle();
  const numbers = { states: [], pages: [] };
  if (await all.count()) await all.first().click();
  await page.waitForTimeout(300);
  const total = await page.evaluate(() => {
    document.querySelector(".rf-pick-btn").click();
    return new Promise((done) => setTimeout(() => done(document.querySelectorAll(".rf-pick-menu .menu-item").length), 400));
  });
  for (let i = 0; i < total; i += 1) {
    if (i > 0) await page.click(".rf-pick-btn");
    const row = page.locator(".rf-pick-menu .menu-item").nth(i);
    const said = await row.locator(".menu-end").innerText();
    await row.click();
    await page.waitForTimeout(500);
    numbers.states.push([said.trim(), (await page.locator(".rf-pick-pos").innerText()).trim()]);
  }
  const pages = await page.locator(".rf-sheet .rf-page").count();
  for (let i = 0; i < pages; i += 1) {
    await page.click(".rf-switch");
    await page.waitForTimeout(400);
    const row = page.locator(".rf-sheet .rf-page").nth(i);
    const said = await row.locator(".rf-page-n").innerText();
    await row.click();
    await settle();
    numbers.pages.push([said.trim(), (await page.locator(".rf-switch .rf-pos").innerText()).trim()]);
  }
  return JSON.stringify({ name: NAME, steps, numbers, errors });
}
