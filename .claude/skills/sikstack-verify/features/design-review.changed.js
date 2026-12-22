async page => {
  // What a version changed, alone (`design-review.md`), run like `design-review.versions.js` after replacing __START__
  // (the app's open route on a version with changes on two of its round's three pages, naming no page) and __SHOTS__.
  // Returns JSON: at each step the page and state on screen, which of `Changed` and `All` is on with their counts, the
  // place among the steps, how many states the menu and how many pages the sheet list; and page and console errors.
  const errors = [];
  page.on("pageerror", (e) => errors.push({ where: page.url(), error: String(e).slice(0, 200) }));
  page.on("console", (m) => {
    if (m.type() === "error") errors.push({ where: page.url(), console: m.text().slice(0, 200) });
  });
  const steps = {};
  const shot = (n) => page.screenshot({ path: `__SHOTS__/review-changed-${n}.png` });
  const see = async (name) => {
    await page.waitForSelector(".rf-shown", { timeout: 20000 });
    await page.waitForTimeout(900);
    const hasMenu = (await page.$(".rf-pick-btn")) !== null;
    if (hasMenu) await page.click(".rf-pick-btn");
    steps[name] = await page.evaluate(() => {
      const q = new URLSearchParams(location.search);
      const [changed, all] = [...document.querySelectorAll(".rf-shown .design-shown-n")].map((e) => Number(e.textContent));
      return {
        entry: q.get("page"),
        // The state on screen: the landing address names none.
        state: new URLSearchParams(document.querySelector("iframe.rf-design").contentWindow.location.search).get("state"),
        on: document.querySelector('.rf-shown [aria-pressed="true"]')?.firstChild?.textContent ?? null,
        changed,
        all,
        count: document.querySelector(".rf-pick-pos")?.textContent ?? null,
        menu: document.querySelectorAll(".rf-pick-menu .menu-item").length,
        sheet: document.querySelectorAll(".rf-sheet .rf-page").length,
      };
    });
    if (hasMenu) await page.click(".rf-pick-anchor .menu-scrim", { position: { x: 5, y: 500 } });
  };
  const show = (word) => page.locator(".rf-shown .seg-item", { hasText: word }).click();

  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto("__START__");
  await see("landed");
  await shot("landed");
  await page.click('.rf-pick-step[aria-label="Next change"]');
  await see("next");
  await shot("next");
  await page.click('.rf-pick-step[aria-label="Previous change"]');
  await page.waitForTimeout(600);
  await show("All");
  await see("all");
  await page.click(".rf-switch");
  await page.waitForTimeout(400);
  await shot("sheet");
  await page.locator(".rf-sheet .rf-page.is-unchanged").first().click();
  await see("unchanged");
  await show("Changed");
  await see("again");
  // Landing on something unchanged is `All`, and stepping from there onto a change leaves it so.
  const before = steps.landed;
  const other = await page.evaluate(
    async ({ entry, state }) => (await (await fetch("/_review/api/build")).json()).pages.find((p) => p.entry === entry).states.find((s) => s.key !== state).key,
    before,
  );
  await page.goto(`${new URL(page.url()).origin}/_review/?page=${encodeURIComponent(before.entry)}&state=${encodeURIComponent(other)}`);
  await see("landed unchanged");
  await page.click('.rf-pick-step[aria-label="Previous state"]');
  await see("stepped onto a change");
  return JSON.stringify({ steps, errors });
}
