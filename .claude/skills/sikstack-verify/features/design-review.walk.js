async page => {
  // The design-review walk (`design-review.md`), run with `playwright-cli -s=<session> --raw run-code --filename=<copy>`
  // after replacing __START__ (a way in: the app's open route, or a share link), __SHOTS__ (the evidence folder) and
  // __NAME__ (the shots' prefix). On the build's review frame, at 1440: where the way in lands, the states menu open and
  // its third state picked, the pages drawer and a move to another page (the mark follows), a click on a link the build
  // lacks, one outside the round and one off the host (each decided from the host's read; the framed page stays), then
  // 390 (the bar and the drawer), Hide and its tab, and a top-level visit to the first page (it lands framed). Returns
  // JSON: each step's bar, the states control's name and count, the framed page's address and in-page state widget, the
  // notice, the drawer's rows, and page and console errors. On a round that names the page's states (the menu's two
  // sections, "This round" then "Not in this round"), the third-state pick gives way to the round's walk: the steps
  // from the round's first to its last (Next off there, `n / N` over the round's), then a pick from "Not in this
  // round" (the framed page and the address follow; the count's place says so). Every request to a notes address is
  // kept (`notes`), and last, four writes to the design host with the status each got (`writes`).
  const START = "__START__";
  const SHOTS = "__SHOTS__";
  const NAME = "__NAME__";
  const errors = [];
  page.on("pageerror", (e) => errors.push({ where: page.url(), error: String(e).slice(0, 200) }));
  page.on("console", (m) => {
    if (m.type() === "error") errors.push({ where: page.url(), console: m.text().slice(0, 200) });
  });
  const out = { name: NAME, steps: [] };
  const asked = [];
  page.on("request", (r) => {
    if (/\/api\/.*notes/.test(new URL(r.url()).pathname)) asked.push(`${r.method()} ${r.url()}`);
  });
  const shot = async (n, full = false) => {
    await page.screenshot({ path: `${SHOTS}/${NAME}-${n}.png`, fullPage: full });
    return `${NAME}-${n}.png`;
  };
  const settle = async () => {
    await page.waitForTimeout(250);
    await page.waitForFunction(
      () => {
        const f = document.querySelector("iframe.rf-design");
        try {
          const here = decodeURI(f.contentWindow.location.pathname) + f.contentWindow.location.search;
          return f.contentDocument.readyState === "complete" && here === f.dataset.src;
        } catch {
          return false;
        }
      },
      null,
      { timeout: 20000 },
    );
    await page.waitForTimeout(700);
  };
  const look = () =>
    page.evaluate(() => {
      const f = document.querySelector("iframe.rf-design");
      const d = f.contentDocument;
      const widgets = [...d.querySelectorAll("[data-design-states]")];
      return {
        url: location.pathname + location.search,
        // Where the frame was last sent (`src` stays its first page).
        src: f.dataset.src,
        framedAt: f.contentWindow.location.pathname + f.contentWindow.location.search,
        framedTitle: d.title,
        bar: Math.round(document.querySelector(".rf-bar")?.getBoundingClientRect().height ?? 0),
        sideways: [document.querySelector(".rf-bar"), document.scrollingElement].some((e) => e && e.scrollWidth > e.clientWidth),
        switchLabel: document.querySelector(".rf-switch")?.getAttribute("aria-label") ?? null,
        states: document.querySelector(".rf-pick-btn")?.getAttribute("aria-label") ?? null,
        count: document.querySelector(".rf-pick-pos")?.textContent ?? null,
        widgets: widgets.map((w) => getComputedStyle(w).display),
        end: document.querySelector(".rf-end")?.innerText.replace(/\s+/g, " ") ?? null,
        notice: document.querySelector(".rf-away")?.innerText.replace(/\s+/g, " ") ?? null,
      };
    });
  const drawer = async () => {
    await page.click(".rf-switch");
    await page.waitForSelector("dialog.rf-sheet[open]");
    return page.evaluate(() => ({
      heading: document.querySelector(".rf-sheet h2")?.textContent,
      count: document.querySelector(".rf-sheet-title .meta")?.textContent,
      pages: [...document.querySelectorAll(".rf-pages a")].map((a) => ({
        name: a.querySelector(".rf-page-name")?.textContent,
        current: a.getAttribute("aria-current"),
        href: a.getAttribute("href"),
      })),
    }));
  };
  const closeDrawer = async () => {
    await page.keyboard.press("Escape");
    await page.waitForFunction(() => !document.querySelector("dialog.rf-sheet[open]"));
  };

  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto(START);
  await page.waitForSelector(".rf-bar", { timeout: 20000 });
  await settle();
  out.landed = page.url();
  const read = await page.evaluate(() => fetch("/_review/api/build").then((r) => r.json()));
  out.read = { title: read.title, round: read.round, pages: read.pages.length };
  out.steps.push({ step: "landed", ...(await look()), shot: await shot("1440-landed") });

  // The states menu lists the page's states, the one on screen current; picking the third puts the page in it, and
  // the control names it.
  if (await page.$(".rf-pick-btn")) {
    await page.click(".rf-pick-btn");
    await page.waitForSelector(".rf-pick-menu");
    const menu = await page.evaluate(() => ({
      rows: [...document.querySelectorAll(".rf-pick-menu .menu-item")].map((a) => a.querySelector(".menu-name")?.textContent),
      current: document.querySelector('.rf-pick-menu [aria-current="true"] .menu-name')?.textContent ?? null,
      // The menu's sections, each its title and its rows (and their numbers); none on a menu of one list.
      parts: [...document.querySelectorAll(".rf-pick-menu .rf-pick-part")].map((part) => ({
        title: part.querySelector(".menu-title")?.textContent ?? null,
        rows: [...part.querySelectorAll(".menu-item")].map((a) => a.querySelector(".menu-name")?.textContent),
        numbers: [...part.querySelectorAll(".menu-item")].map((a) => a.querySelector(".menu-end")?.textContent ?? null),
      })),
    }));
    out.steps.push({ step: "states menu", ...menu, shot: await shot("1440-states-open") });
    const stepOff = (which) =>
      page.evaluate((w) => document.querySelector(`.rf-pick-step[aria-label="${w}"]`)?.getAttribute("aria-disabled"), which);
    if (menu.parts.length === 2) {
      // The round's walk: on its first state Previous is off; Next to its last, where Next is off; then a pick from
      // "Not in this round".
      await page.keyboard.press("Escape");
      const firstAt = await look();
      out.steps.push({ step: "round first", ...firstAt, previousOff: await stepOff("Previous state"), nextOff: await stepOff("Next state") });
      for (let i = 1; i < menu.parts[0].rows.length; i++) {
        await page.click('.rf-pick-step[aria-label="Next state"]');
        await settle();
      }
      out.steps.push({
        step: "round last",
        ...(await look()),
        previousOff: await stepOff("Previous state"),
        nextOff: await stepOff("Next state"),
        shot: await shot("1440-round-last"),
      });
      await page.click(".rf-pick-btn");
      await page.waitForSelector(".rf-pick-menu");
      await page.locator(".rf-pick-menu .rf-pick-part.is-rest .menu-item").first().click();
      await settle();
      out.steps.push({
        step: "round out",
        picked: menu.parts[1].rows[0],
        ...(await look()),
        previousOff: await stepOff("Previous state"),
        nextOff: await stepOff("Next state"),
        shot: await shot("1440-round-out"),
      });
    } else if (menu.rows.length > 2) {
      // The pick keeps the one iframe, and one Back and one Forward bring the address, the frame and the control back
      // together (a pick that added a second history step would leave the first Back to the frame alone). Any other
      // outcome is an error of the walk.
      const was = await look();
      await page.evaluate(() => (document.querySelector("iframe.rf-design").walkKept = true));
      await page.locator(".rf-pick-menu .menu-item").nth(2).click();
      await settle();
      const s3 = await look();
      out.steps.push({ step: "state 3", ...s3, shot: await shot("1440-state3") });
      if (!(await page.evaluate(() => document.querySelector("iframe.rf-design").walkKept === true)))
        errors.push({ where: page.url(), frame: "a pick replaced the iframe" });
      const agree = async (step, want) => {
        await settle();
        const now = await look();
        if (now.url !== want.url || now.framedAt !== want.framedAt || now.states !== want.states)
          errors.push({ where: page.url(), frame: `${step}: ${now.url} | ${now.framedAt} | ${now.states}` });
      };
      await page.goBack();
      await agree("back", was);
      await page.goForward();
      await agree("forward", s3);
    } else await page.keyboard.press("Escape");
  }

  // The drawer: the round's pages in review order, the open one marked; choosing the second opens it, the mark follows.
  const d1 = await drawer();
  const drawerShot = await shot("1440-drawer");
  out.steps.push({ step: "drawer", ...d1, shot: drawerShot });
  if (d1.pages.length > 1) {
    const second = d1.pages.findIndex((p) => p.current !== "page");
    await page.locator(".rf-pages a").nth(second).click();
    await settle();
    out.steps.push({ step: "moved", ...(await look()), shot: await shot("1440-moved") });
    const d2 = await drawer();
    out.steps.push({ step: "drawer after move", ...d2, shot: await shot("1440-drawer-moved") });
    await closeDrawer();
  } else await closeDrawer();

  // A click on a link the design does not cover: decided from the read (manifest), the page stays.
  const key = (p) => p.replace(/\/+$/, "") || "/";
  const all = new Set(read.pages.map((p) => key(p.entry.split(/[?#]/)[0])));
  const round = new Set(
    (read.round ? read.pages.filter((p) => read.round.pages.includes(p.entry)) : read.pages).map((p) => key(p.entry)),
  );
  const frame = page.frameLocator("iframe.rf-design");
  const anchors = await page.evaluate(() => {
    const d = document.querySelector("iframe.rf-design").contentDocument;
    return [...d.querySelectorAll("a[href]")]
      .filter((a) => {
        const r = a.getBoundingClientRect();
        return r.width > 0 && r.height > 0 && r.top >= 0 && r.top < innerHeight;
      })
      .map((a) => ({ href: a.getAttribute("href"), abs: a.href, text: a.textContent.trim().slice(0, 40) }));
  });
  const origin = new URL(page.url()).origin;
  const kinds = { lacks: null, round: null, out: null };
  for (const a of anchors) {
    const u = new URL(a.abs);
    if (u.origin !== origin) kinds.out ??= a;
    else if (!all.has(key(decodeURI(u.pathname)))) kinds.lacks ??= a;
    else if (!round.has(key(decodeURI(u.pathname)))) kinds.round ??= a;
  }
  out.candidates = kinds;
  for (const [kind, a] of Object.entries(kinds)) {
    if (!a) continue;
    const before = (await look()).framedAt;
    await frame.locator(`a[href="${a.href}"]`).first().click();
    await page.waitForSelector(".rf-away", { timeout: 5000 }).catch(() => {});
    await page.waitForTimeout(600);
    const after = await look();
    out.steps.push({ step: `click ${kind}`, link: a, stays: after.framedAt === before, ...after, shot: await shot(`1440-away-${kind}`) });
    const dismiss = page.getByRole("button", { name: "Dismiss" });
    if (await dismiss.count()) await dismiss.click();
  }

  // A narrow window: the bar, then the drawer.
  await page.setViewportSize({ width: 390, height: 844 });
  await page.waitForTimeout(800);
  out.steps.push({ step: "390", ...(await look()), shot: await shot("390") });
  const d3 = await drawer();
  out.steps.push({ step: "390 drawer", ...d3, shot: await shot("390-drawer") });
  await closeDrawer();
  await page.setViewportSize({ width: 1440, height: 900 });

  // Hide and its tab.
  await page.getByRole("button", { name: "Hide", exact: true }).click();
  await page.waitForSelector(".rf-show");
  out.steps.push({ step: "hidden", bar: await page.$(".rf-bar").then((b) => b !== null), shot: await shot("1440-hidden") });
  await page.click(".rf-show");
  await page.waitForSelector(".rf-bar");

  // An old top-level link to a round page lands framed.
  const first = read.round ? read.round.pages[0] : read.pages[0].entry;
  await page.goto(origin + first);
  await page.waitForSelector(".rf-bar", { timeout: 20000 });
  await settle();
  out.steps.push({ step: "top-level visit", visited: first, ...(await look()) });
  // Each refused write is a console error of its own: the walk's errors and its requests are taken before.
  out.errors = [...errors];
  out.notes = [...asked];
  out.writes = await page.evaluate(async () => {
    const got = {};
    for (const [method, path] of [["POST", "/_review/api/notes"], ["DELETE", "/_review/api/notes/n1"], ["POST", "/_review/api/build"], ["POST", "/"]])
      got[`${method} ${path}`] = (await fetch(path, { method, headers: { "Content-Type": "application/json" }, body: "{}" })).status;
    return got;
  });
  return JSON.stringify(out);
}
