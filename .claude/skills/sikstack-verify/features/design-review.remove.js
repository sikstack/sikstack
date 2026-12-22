async page => {
  // The removals walk (`design-review.md`), run like `design-review.walk.js` after replacing __START__ (where the
  // reader lands: the app's open route for a member, a share link for a visitor), __SHOTS__, __NAME__ and __REMOVE__
  // (words of the note to remove, as a JSON string; "" removes none). At 1440: the bar's end, and Feedback when it
  // opens (its notes, Remove controls, compose, Add a pin, its foot and the pins on the page); with __REMOVE__, Remove
  // on that note asks once, and its answer takes the note off the list and its pins off the page (the host's read
  // agrees). Then the same at 390. Returns JSON: each step's look, and page and console errors.
  const START = "__START__";
  const SHOTS = "__SHOTS__";
  const NAME = "__NAME__";
  const REMOVE = __REMOVE__;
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
    page.evaluate(() => {
      const fbButton = [...document.querySelectorAll(".rf-end .rf-btn")].find((b) => b.innerText.startsWith("Feedback"));
      const text = (el) => el?.innerText.replace(/\s+/g, " ").trim() ?? null;
      return {
        url: location.pathname + location.search,
        end: text(document.querySelector(".rf-end")),
        bar: Math.round(document.querySelector(".rf-bar")?.getBoundingClientRect().height ?? 0),
        feedbackOff: fbButton ? fbButton.disabled : null,
        panel: document.querySelector(".rf-fb") !== null,
        view: document.querySelector(".rf-fb")?.getAttribute("data-view") ?? null,
        notes: [...document.querySelectorAll(".rf-note")].map((n) => text(n)),
        removes: document.querySelectorAll(".rf-note-remove").length,
        compose: document.querySelector(".rf-compose") !== null,
        addPin: [...document.querySelectorAll(".rf-fb button")].some((b) => b.innerText.trim() === "Add a pin"),
        foot: text(document.querySelector(".rf-foot")),
        closed: document.querySelector(".rf-foot.is-closed") !== null,
        pins: [...document.querySelectorAll(".rf-pins .rf-pin:not(.is-next)")].map((p) => Number(p.innerText)),
        ask: text(document.querySelector(".rf-note-ask")),
      };
    });
  const hostNotes = () =>
    page.evaluate(async () => {
      const got = await (await fetch("/_review/api/notes", { cache: "no-store" })).json();
      return { notes: got.notes.length, pins: got.pins.map((p) => p.n) };
    });
  const openFeedback = async () => {
    const button = page.locator(".rf-end .rf-btn", { hasText: "Feedback" }).first();
    if (await button.isDisabled()) return;
    if ((await button.getAttribute("aria-pressed")) !== "true") await button.click();
    await page.waitForSelector(".rf-fb", { timeout: 10000 });
    await page.waitForTimeout(900);
  };

  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto(START);
  await settle();
  await openFeedback();
  out.steps.push({ step: "1440", ...(await look()), shot: await shot("1440") });

  if (REMOVE) {
    const before = (await look()).notes.length;
    const note = page.locator(".rf-note", { hasText: REMOVE }).first();
    await note.locator(".rf-note-remove").click();
    await page.waitForSelector(".rf-note-ask", { timeout: 5000 });
    out.steps.push({ step: "ask", ...(await look()), shot: await shot("1440-ask") });
    await note.locator(".rf-note-ask button", { hasText: "Remove" }).click();
    await page.waitForFunction((n) => document.querySelectorAll(".rf-note").length < n, before, { timeout: 10000 });
    // The pins are measured on a timer: let it pass.
    await page.waitForTimeout(900);
    out.steps.push({ step: "removed", ...(await look()), host: await hostNotes(), shot: await shot("1440-removed") });
  }

  await page.setViewportSize({ width: 390, height: 844 });
  await page.waitForTimeout(900);
  out.steps.push({ step: "390", ...(await look()), shot: await shot("390") });
  out.errors = errors;
  return JSON.stringify(out);
}
