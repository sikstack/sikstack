async page => {
  // The pins walk (`design-review.md`): a reviewer pins two elements through the frame's own controls and sends the note
  // that mentions them; the pins travel with the note, so the host numbers them only at Send. Run like
  // `design-review.walk.js` after replacing __START__ (where the reader lands: the app's open route for a member, a
  // share link for a visitor), __SHOTS__, __NAME__, __MODE__ and __PICK__ (which two of the framed page's elements to
  // pin, as indexes into its headings, paragraphs, buttons and list rows). At 1440:
  // - `draft`: open Feedback, Add a pin and click the first element, Add a pin and click the second, write after the
  //   mentions (a visitor gives a name); answers the note's text and the draft's dashed pins. Nothing is sent: the
  //   host's read shows no new pin while the draft is open.
  // - `send`: Send, then reload the frame and answer the notes and pins the host stored, with their numbers, and the
  //   pins the frame draws.
  // - `guard` (a member, on a fresh shared round): the draft's guards. (1) An element nested 170 levels deep (its
  //   path is past the host's 1,000 characters) is refused at the click with the frame's line: no draft pin, no
  //   mention, no write.
  //   (2) The build is brought to 8 pins (one seed note), the frame drafts `@9 too big` with the caret right after
  //   `@9`; another note takes pin 9 on the host; the member's Remove of the seed note rereads the notes, so the draft
  //   moves to `@10`; the next pin's mention then lands after it, `@10 @11 too big`, and Send stores those numbers.
  // Returns JSON: each step's look, and page and console errors.
  const START = "__START__";
  const SHOTS = "__SHOTS__";
  const NAME = "__NAME__";
  const MODE = "__MODE__";
  const PICK = __PICK__;
  const errors = [];
  page.on("pageerror", (e) => errors.push({ where: page.url(), error: String(e).slice(0, 200) }));
  page.on("console", (m) => {
    if (m.type() === "error") errors.push({ where: page.url(), console: m.text().slice(0, 200) });
  });
  const out = { name: NAME, mode: MODE, steps: [] };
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
  const openFeedback = async () => {
    const button = page.locator(".rf-end .rf-btn", { hasText: "Feedback" }).first();
    if ((await button.getAttribute("aria-pressed")) !== "true") await button.click();
    await page.waitForSelector(".rf-fb", { timeout: 10000 });
    await page.waitForTimeout(600);
  };
  const host = () =>
    page.evaluate(async () => {
      const got = await (await fetch("/_review/api/notes", { cache: "no-store" })).json();
      return { notes: got.notes.map((n) => n.text), pins: got.pins.map((p) => [p.n, p.anchor.css]) };
    });
  const look = () =>
    page.evaluate(() => ({
      text: document.querySelector(".rf-compose textarea")?.value ?? null,
      drafts: [...document.querySelectorAll(".rf-pins .rf-pin[data-draft]")].map((p) => Number(p.innerText)),
      pins: [...document.querySelectorAll(".rf-pins .rf-pin:not(.is-next)")].map((p) => Number(p.innerText)),
      problem: document.querySelector(".rf-problem")?.innerText ?? null,
    }));
  // The framed page's elements a reviewer would pin, in document order.
  const PINNABLE = "main h1, main h2, main h3, main p, main button, main li";
  const pin = async (i) => {
    await page.locator(".rf-fb button", { hasText: "Add a pin" }).click();
    await page.waitForSelector(".rf-mode", { timeout: 5000 });
    await page.frameLocator("iframe.rf-design").locator(PINNABLE).nth(i).click();
    await page.waitForFunction(() => !document.querySelector(".rf-mode"), null, { timeout: 5000 });
    await page.waitForTimeout(300);
  };

  await page.setViewportSize({ width: 1440, height: 900 });
  if (MODE === "draft") {
    await page.goto(START);
    await settle();
    await openFeedback();
    const before = await host();
    await pin(PICK[0]);
    await pin(PICK[1]);
    const field = page.locator(".rf-compose textarea");
    await field.press("End");
    await field.pressSequentially(`these two, from ${NAME}`);
    const name = page.locator(".rf-name input");
    if (await name.count()) await name.fill(`Reviewer ${NAME}`);
    await page.waitForTimeout(600);
    out.steps.push({ step: "draft", ...(await look()), before, host: await host(), shot: await shot("1440-draft") });
  } else if (MODE === "guard") {
    await page.goto(START);
    await settle();
    await openFeedback();
    // (1) An element too deep for a pin's path.
    await page.frameLocator("iframe.rf-design").locator("main").first().evaluate((main) => {
      const doc = main.ownerDocument;
      const root = doc.createElement("div");
      let at = root;
      for (let i = 0; i < 169; i += 1) at = at.appendChild(doc.createElement("div"));
      const p = at.appendChild(doc.createElement("p"));
      p.id = "rf-deep";
      p.textContent = "Deep words";
      main.prepend(root);
    });
    const before = await host();
    await page.locator(".rf-fb button", { hasText: "Add a pin" }).click();
    await page.waitForSelector(".rf-mode", { timeout: 5000 });
    await page.frameLocator("iframe.rf-design").locator("#rf-deep").click();
    await page.waitForFunction(() => !document.querySelector(".rf-mode"), null, { timeout: 5000 });
    await page.waitForTimeout(300);
    out.steps.push({ step: "deep", ...(await look()), before, host: await host(), shot: await shot("1440-deep") });

    // (2) The caret through a reread that moves the draft past a sent pin, gaining a digit.
    const seed = await page.evaluate(async () => {
      const got = await (await fetch("/_review/api/notes", { cache: "no-store" })).json();
      const top = Math.max(0, ...got.pins.map((p) => p.n));
      const read = await (await fetch("/_review/api/build")).json();
      const state = read.pages.find((p) => p.entry === "/feedback/")?.states?.[0]?.key ?? null;
      const want = 8 - top;
      if (want < 1) return { top, status: null };
      const pins = Array.from({ length: want }, (_v, i) => ({
        n: i + 1,
        entry: "/feedback/",
        state,
        anchor: { css: `main > seed:nth-of-type(${i + 1})` },
      }));
      const text = `${pins.map((p) => `@${p.n}`).join(" ")} seed`;
      const res = await fetch("/_review/api/notes", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ text, pins }),
      });
      return { top, status: res.status, state };
    });
    await page.reload();
    await settle();
    await openFeedback();
    await pin(PICK[0]);
    const field = page.locator(".rf-compose textarea");
    await field.press("End");
    await field.pressSequentially("too big");
    await field.press("Home");
    await field.press("ArrowRight");
    await field.press("ArrowRight");
    const drafted = await look();
    const theirs = await page.evaluate(async (state) => {
      const res = await fetch("/_review/api/notes", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          text: "@1 theirs",
          pins: [{ n: 1, entry: "/feedback/", state, anchor: { css: "main > theirs" } }],
        }),
      });
      return { status: res.status, text: (await res.json()).note?.text ?? null };
    }, seed.state ?? null);
    const caret = { step: "caret", seed, drafted, theirs };
    out.steps.push(caret);
    try {
      await page.locator(".rf-note", { hasText: "seed" }).first().locator(".rf-note-remove").click();
      await page.waitForSelector(".rf-note-ask", { timeout: 5000 });
      await page.locator(".rf-note-ask button", { hasText: "Remove" }).first().click();
      // The reread: the seed note leaves the list and the other reviewer's note joins it.
      await page.waitForFunction(
        () => {
          const said = [...document.querySelectorAll(".rf-note")].map((n) => n.textContent ?? "");
          return !said.some((t) => t.includes("seed")) && said.some((t) => t.includes("theirs"));
        },
        null,
        { timeout: 10000 },
      );
      await page.waitForTimeout(600);
      caret.moved = await look();
      caret.shot = await shot("1440-caret-moved");
      await pin(PICK[1]);
      caret.placed = await look();
      await page.locator(".rf-compose button[type=submit]").click();
      await page.waitForFunction(
        () => document.querySelector(".rf-compose textarea")?.value === "" || document.querySelector(".rf-problem"),
        null,
        { timeout: 10000 },
      );
      await page.waitForTimeout(600);
      caret.sent = await look();
      caret.host = await host();
      caret.shot = await shot("1440-caret");
    } catch (e) {
      caret.failed = String(e).slice(0, 400);
      caret.at = await look();
      caret.shot = await shot("1440-caret-failed");
    }
  } else {
    await page.locator(".rf-compose button[type=submit]").click();
    await page.waitForFunction(
      () => document.querySelector(".rf-compose textarea")?.value === "" || document.querySelector(".rf-problem"),
      null,
      { timeout: 10000 },
    );
    out.steps.push({ step: "sent", ...(await look()) });
    await page.reload();
    await settle();
    await openFeedback();
    await page.waitForTimeout(900);
    out.steps.push({ step: "reloaded", ...(await look()), host: await host(), shot: await shot("1440-reloaded") });
  }
  out.errors = errors;
  return JSON.stringify(out);
}
