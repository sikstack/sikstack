async page => {
  // The versions walk (`design-review.md`), run like `design-review.walk.js` after replacing __START__ (the app's open
  // route on the newest version of a design), __SHOTS__ and __NAME__. At 1440: the bar names the version on screen
  // among how many; its menu lists them newest first with their notes; choosing the earlier one opens it on its own
  // host at the same page (the frame's step route), marked Earlier, its notes read only, with the way back; that way
  // back opens the newest again. Then the earlier version at 390. Returns JSON: each step's address, the version
  // control's label, the menu's rows, the notes and the foot's words, and page and console errors.
  const START = "__START__";
  const SHOTS = "__SHOTS__";
  const NAME = "__NAME__";
  const errors = [];
  page.on("pageerror", (e) => errors.push({ where: page.url(), error: String(e).slice(0, 200) }));
  page.on("console", (m) => {
    if (m.type() === "error") errors.push({ where: page.url(), console: m.text().slice(0, 200) });
  });
  const out = { name: NAME, steps: [] };
  const shot = async (n) => {
    await page.screenshot({ path: `${SHOTS}/${NAME}-${n}.png` });
    return `${NAME}-${n}.png`;
  };
  const settle = async () => {
    await page.waitForSelector(".rf-bar", { timeout: 20000 });
    await page.waitForFunction(
      () => {
        const f = document.querySelector("iframe.rf-design");
        try {
          return f.contentDocument.readyState === "complete";
        } catch {
          return false;
        }
      },
      null,
      { timeout: 20000 },
    );
    await page.waitForTimeout(900);
  };
  const look = () =>
    page.evaluate(() => ({
      host: location.host,
      url: location.pathname + location.search,
      src: document.querySelector("iframe.rf-design")?.getAttribute("src") ?? null,
      version: document.querySelector(".rf-ver-btn")?.getAttribute("aria-label") ?? null,
      earlier: document.querySelector(".rf-ver-btn")?.hasAttribute("data-earlier") ?? false,
      feedback: document.querySelector(".rf-end")?.innerText.replace(/\s+/g, " ") ?? null,
    }));
  const notes = () =>
    page.evaluate(() => ({
      notes: [...document.querySelectorAll(".rf-note")].map((n) => n.innerText.replace(/\s+/g, " ").trim()),
      foot: document.querySelector(".rf-foot")?.innerText.replace(/\s+/g, " ").trim() ?? null,
      closed: document.querySelector(".rf-foot.is-closed") !== null,
      compose: document.querySelector(".rf-compose textarea") !== null,
      removes: document.querySelectorAll(".rf-note-remove").length,
    }));

  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto(START);
  await settle();
  const newest = await look();
  out.steps.push({ step: "newest", ...newest, shot: await shot("1440-newest") });

  await page.click(".rf-ver-btn");
  await page.waitForSelector(".rf-ver-menu");
  const rows = await page.evaluate(() =>
    [...document.querySelectorAll(".rf-ver-menu .menu-item")].map((a) => ({
      name: a.querySelector(".menu-name")?.innerText.replace(/\s+/g, " ").trim(),
      notes: a.querySelector(".menu-end")?.innerText.trim(),
      current: a.getAttribute("aria-current"),
      href: a.getAttribute("href"),
    })),
  );
  out.steps.push({ step: "menu", rows, shot: await shot("1440-menu") });

  // The earlier version: the frame's step route moves the browser to that build's own host, at the same page.
  await Promise.all([
    page.waitForURL((u) => u.host !== newest.host && u.pathname.startsWith("/_review/"), { timeout: 20000 }),
    page.locator(".rf-ver-menu .menu-item", { hasText: "Version 1" }).click(),
  ]);
  await settle();
  const earlier = await look();
  await page.getByRole("button", { name: /^Feedback/ }).first().click();
  await page.waitForSelector(".rf-fb", { timeout: 10000 });
  await page.waitForTimeout(800);
  out.steps.push({ step: "earlier", ...earlier, ...(await notes()), shot: await shot("1440-earlier") });

  // A narrow window on the earlier version.
  await page.setViewportSize({ width: 390, height: 844 });
  await page.waitForTimeout(800);
  out.steps.push({ step: "earlier 390", ...(await look()), shot: await shot("390-earlier") });
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.waitForTimeout(500);

  // The way back to the newest, from where the note would be written.
  const back = page.getByRole("link", { name: /^Open version / });
  await Promise.all([
    page.waitForURL((u) => u.host === newest.host && u.pathname.startsWith("/_review/"), { timeout: 20000 }),
    back.first().click(),
  ]);
  await settle();
  out.steps.push({ step: "back", ...(await look()), shot: await shot("1440-back") });
  out.errors = errors;
  return JSON.stringify(out);
}
