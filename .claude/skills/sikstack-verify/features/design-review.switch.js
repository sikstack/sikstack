async session => {
  // The in-place state switch (`design-review.md`), run with `playwright-cli -s=<session> --raw run-code --filename=<copy>`
  // after replacing __START__ (a share link), __SHOTS__ (the evidence folder) and __NAME__ (the shots' prefix). On the
  // landed page: each step on from the first state to the last, then a far pick from the menu (the first state), a
  // double step on (two clicks 25 ms apart), Back twice and Forward twice; then three picks, a page switch from the drawer (the page
  // with the most states) and one pick there, Back five times and Forward five times. Each move's readout: the frame's address (`?page=&state=`), the bar's states control and count,
  // the framed page's address and `data-design-current`, the loads on the iframe (one element kept: a listener on it),
  // the framed page's document requests, whether a tag set on the framed window before the move is still there, every
  // `data-design-current` the framed page showed during the move (each animation frame and each change), the time from
  // the click to agreement, the focus, and history.length. Returns JSON; page and console errors too.
  const START = "__START__";
  const SHOTS = "__SHOTS__";
  const NAME = "__NAME__";
  // A tab of its own: `history.length` stops at 50, and the session's tab has walked before.
  const page = await session.context().newPage();
  const errors = [];
  page.on("pageerror", (e) => errors.push({ where: page.url(), error: String(e).slice(0, 200) }));
  page.on("console", (m) => {
    if (m.type() === "error") errors.push({ where: page.url(), console: m.text().slice(0, 200) });
  });
  const docs = [];
  page.on("request", (r) => {
    if (r.resourceType() === "document" && r.frame() !== page.mainFrame()) docs.push(r.url());
  });
  const out = { name: NAME, moves: [], history: [] };
  const shot = async (n) => {
    await page.screenshot({ path: `${SHOTS}/${NAME}-${n}.png` });
    return `${NAME}-${n}.png`;
  };
  // Bar, frame and framed page agree: the framed page is the frame's page, in the frame's state, and draws it. Set in
  // the page once (no string is evaluated there: a design host's policy may refuse it).
  const agreeing = () =>
    page.evaluate(() => {
      window.__agreeing = () => {
        const q = new URLSearchParams(location.search);
        const f = document.querySelector("iframe.rf-design");
        try {
          const w = f.contentWindow;
          if (w.document.readyState !== "complete" || decodeURI(w.location.pathname) !== q.get("page")) return false;
          const framed = new URLSearchParams(w.location.search).get("state");
          if (q.get("state") !== null && framed !== q.get("state")) return false;
          const current = w.document.querySelector("[data-design-current]")?.getAttribute("data-design-current");
          return current == null || framed === null || current === framed;
        } catch {
          return false;
        }
      };
    });
  // The frame's listener on its one iframe, and the framed window's tag and sampler, set again after a reload.
  const watch = () =>
    page.evaluate(() => {
      const f = document.querySelector("iframe.rf-design");
      if (!f.__watched) {
        f.__watched = true;
        window.__loads = 0;
        f.addEventListener("load", () => (window.__loads += 1));
      }
      const w = f.contentWindow;
      if (!w.__tag) {
        w.__tag = "kept";
        const read = () => w.document.querySelector("[data-design-current]")?.getAttribute("data-design-current") ?? null;
        const note = () => {
          const v = read();
          if (w.__seen && w.__seen[w.__seen.length - 1] !== v) w.__seen.push(v);
        };
        const tick = () => {
          note();
          w.requestAnimationFrame(tick);
        };
        w.requestAnimationFrame(tick);
        new w.MutationObserver(note).observe(w.document.documentElement, {
          subtree: true,
          attributes: true,
          attributeFilter: ["data-design-current"],
          childList: true,
        });
      }
      w.__seen = [w.document.querySelector("[data-design-current]")?.getAttribute("data-design-current") ?? null];
      return { tag: w.__tag, loads: window.__loads, frames: document.querySelectorAll("iframe.rf-design").length };
    });
  const read = () =>
    page.evaluate(() => {
      const f = document.querySelector("iframe.rf-design");
      const w = f.contentWindow;
      return {
        url: location.pathname + location.search,
        bar: document.querySelector(".rf-pick-btn")?.getAttribute("aria-label") ?? null,
        count: document.querySelector(".rf-pick-pos")?.textContent ?? null,
        framedAt: decodeURI(w.location.pathname) + w.location.search,
        current: w.document.querySelector("[data-design-current]")?.getAttribute("data-design-current") ?? null,
        tag: w.__tag ?? null,
        seen: w.__seen ?? null,
        loads: window.__loads,
        watched: f.__watched === true,
        listOpen: w.document.querySelector("[data-design-states] [data-design-state]") !== null,
        widgets: [...w.document.querySelectorAll("[data-design-states]")].map((el) => getComputedStyle(el).display),
        focus: document.activeElement?.className ?? null,
        focusInFrame: document.activeElement === f,
        length: history.length,
      };
    });
  // One move: what `act` does, then agreement at a new address (or `want`'s), and the readout.
  const move = async (label, act, want = null) => {
    await watch();
    const before = await read();
    const requests = docs.length;
    const started = Date.now();
    await act();
    await page.waitForFunction(
      ({ was, want }) =>
        (want ? location.pathname + location.search === want : location.pathname + location.search !== was) &&
        window.__agreeing(),
      { was: before.url, want },
      { timeout: 15000 },
    );
    const ms = Date.now() - started;
    await page.waitForTimeout(400);
    const after = await read();
    const step = {
      move: label,
      ms,
      ...after,
      loadsAdded: after.loads - before.loads,
      docRequests: docs.slice(requests).map((u) => new URL(u).pathname + new URL(u).search),
      lengthAdded: after.length - before.length,
      from: before.current,
    };
    return step;
  };

  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto(START);
  await page.waitForSelector(".rf-bar", { timeout: 20000 });
  await agreeing();
  await page.waitForFunction(() => window.__agreeing(), null, { timeout: 20000 });
  await page.waitForTimeout(1200);
  out.landed = await read();

  // 1: step on from the first state to the last, then the first again from the menu.
  const stepOn = ".rf-pick-steps .rf-pick-step:nth-child(2)";
  if (await page.$(stepOn)) {
    for (let i = 0; i < 30; i++) {
      if ((await page.getAttribute(stepOn, "aria-disabled")) === "true") break;
      out.moves.push(await move(`step ${i + 1}`, () => page.click(stepOn)));
    }
    out.moves.push(
      await move("menu: first", async () => {
        await page.click(".rf-pick-btn");
        await page.locator(".rf-pick-menu .menu-item").first().click();
      }),
    );
    out.shotSteps = await shot("1440-switch");
  }

  // 1b: from the first state, two clicks on step on 25 ms apart (on `push`, whose widget lands 80 ms late, the second
  // move starts while the first switch waits), then Back twice and Forward twice; each lands where the address says.
  if (out.moves.length > 2) {
    const keys = await page.evaluate(async () => {
      const entry = new URLSearchParams(location.search).get("page");
      const read = await (await fetch("/_review/api/build")).json();
      return (read.pages.find((p) => p.entry === entry)?.states ?? []).map((s) => s.key);
    });
    const from = (await read()).url;
    const want = (key) => from.replace(/([?&]state=)[^&]*/, `$1${encodeURIComponent(key)}`);
    out.double = [
      await move(
        "double step",
        () =>
          page.evaluate((sel) => {
            document.querySelector(sel).click();
            setTimeout(() => document.querySelector(sel).click(), 25);
          }, stepOn),
        want(keys[2]),
      ),
    ];
    for (const [i, key] of [[1, keys[1]], [2, keys[0]]])
      out.double.push(await move(`double back ${i}`, () => page.evaluate(() => history.back()), want(key)));
    for (const [i, key] of [[1, keys[1]], [2, keys[2]]])
      out.double.push(await move(`double forward ${i}`, () => page.evaluate(() => history.forward()), want(key)));
  }

  // 2: three picks, a page switch, one pick; then Back and Forward five times each.
  const pick = (n) => async () => {
    await page.click(".rf-pick-btn");
    await page.locator(".rf-pick-menu .menu-item").nth(n).click();
  };
  const rows = await page.evaluate(async () => {
    const read = await (await fetch("/_review/api/build")).json();
    // The frame's pages: the round's, when the build has one.
    const listed = read.round ? read.pages.filter((p) => read.round.pages.includes(p.entry)) : read.pages;
    return listed.map((p) => ({ entry: p.entry, states: (p.states ?? []).length }));
  });
  const landedEntry = new URLSearchParams(new URL(page.url()).search).get("page");
  const other = rows.filter((r) => r.entry !== landedEntry && r.states > 2).sort((a, b) => b.states - a.states)[0];
  if (out.moves.length > 2 && other) {
    const addresses = [(await read()).url];
    for (const n of [1, 2, 3]) {
      out.history.push(await move(`pick ${n + 1}`, pick(n)));
      addresses.push(out.history[out.history.length - 1].url);
    }
    out.history.push(
      await move(`page ${other.entry}`, async () => {
        await page.click(".rf-switch");
        await page.waitForSelector("dialog.rf-sheet[open]");
        await page.locator(`.rf-pages a[href*="${encodeURIComponent(other.entry)}"]`).first().click();
      }),
    );
    addresses.push(out.history[out.history.length - 1].url);
    out.history.push(await move("pick 3 there", pick(2)));
    addresses.push(out.history[out.history.length - 1].url);
    out.addresses = addresses;
    for (let i = 1; i <= 5; i++)
      out.history.push(await move(`back ${i}`, () => page.evaluate(() => history.back()), addresses[5 - i]));
    for (let i = 1; i <= 5; i++)
      out.history.push(await move(`forward ${i}`, () => page.evaluate(() => history.forward()), addresses[i]));
    out.shotHistory = await shot("1440-history");
  }
  out.errors = errors;
  await page.close();
  return JSON.stringify(out);
}
