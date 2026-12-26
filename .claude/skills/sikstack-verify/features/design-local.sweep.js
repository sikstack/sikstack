async page => {
  // The design-local sweep (run it with `playwright-cli -s=<guest> --raw run-code --filename=<copy>`, after replacing
  // __LINK__ with the build's share link and __SHOTS__ with the evidence folder). A signed-out browser holding only the
  // share link lands in the build's review frame (`/_review/?page=<first page>`); at 1440 and 375 it opens the build's
  // page list (`/_pages`, written by the host, its links into the frame) and clicks a page and a state from it; then it
  // walks the build by click inside the frame at both widths: every page from the framed front page's links (the frame
  // follows a link to one of its pages), then every state picked from the frame's own states menu. A modal state (a
  // `showModal()` dialog in the framed page) is closed with its own Cancel before the next pick when it can be (a busy
  // one, its Cancel disabled, is left: the frame's states control sits outside the framed page, so it never holds it). It records where
  // each click lands, the status of each document, page and console errors, and every link that leaves the build's
  // host (production's own links to outside sites apart); it returns JSON.
  const LINK = "__LINK__";
  const SHOTS = "__SHOTS__";
  const errors = [];
  const docs = [];
  page.on("pageerror", e => errors.push({ where: page.url(), error: String(e).slice(0, 200) }));
  page.on("console", m => { if (m.type() === "error") errors.push({ where: page.url(), console: m.text().slice(0, 200) }); });
  page.on("response", r => {
    const t = r.request().resourceType();
    if (t === "document") docs.push({ url: r.url(), status: r.status() });
  });
  await page.goto(LINK);
  await page.waitForLoadState("networkidle");
  const origin = new URL(page.url()).origin;
  const out = { link: LINK, landed: page.url(), origin, sizes: [] };
  // The framed page: the frame's one iframe, once its page has loaded.
  const framed = async () => {
    const f = await (await page.waitForSelector("iframe.rf-design", { timeout: 15000 })).contentFrame();
    await f.waitForLoadState("load");
    return f;
  };
  // A link off the build's host that leads into sikstack (the app, another build, any *.localhost or sikstack.com host,
  // or anything not https or mailto) fails the sweep; production's own links to outside sites (the landing's GitHub link,
  // A316-hn) are kept apart in externalLinks.
  const links = where => where.$$eval("a[href]", (as, o) => as.map(a => a.href).filter(u => !u.startsWith(o + "/") && !u.startsWith("javascript:")), origin);
  const outside = u => {
    try {
      const h = new URL(u);
      // A mail link (the landing's contact address) opens the reader's mail app, never a page of sikstack.
      if (h.protocol === "mailto:") return true;
      return h.protocol === "https:" && !h.hostname.endsWith("localhost") && !/(^|\.)sikstack\.com$/.test(h.hostname);
    } catch { return false; }
  };
  const external = new Set();
  const offBuild = async () => {
    const all = [...(await links(page)), ...(await links(await framed()))];
    all.filter(outside).forEach(u => external.add(u));
    return all.filter(u => !outside(u));
  };
  const closeModal = async () => { // an open modal in the framed page: "cancel" when its own Cancel closed it, "busy" when disabled
    const f = await framed();
    const dialog = f.locator("dialog:modal");
    if (!(await dialog.count())) return null;
    const cancel = dialog.getByRole("button", { name: "Cancel", exact: true });
    if (!(await cancel.count()) || (await cancel.isDisabled())) return "busy";
    await cancel.dispatchEvent("click");
    await f.waitForFunction(() => !document.querySelector("dialog:modal"), null, { timeout: 5000 });
    return "cancel";
  };
  const top = () => new URL(page.url()).searchParams;
  const toList = async () => { await page.goto(origin + "/_pages"); await page.waitForLoadState("networkidle"); };
  const toFront = async () => {
    await page.goto(origin + "/_review/?page=%2F");
    await page.waitForLoadState("networkidle");
    return framed();
  };
  for (const [w, h] of [[1440, 900], [375, 812]]) {
    await page.setViewportSize({ width: w, height: h });
    const size = { width: w, pages: [] };
    // The page list (`/_pages`, written by the host): its links, no sideways overflow, one page and one state clicked
    // from it (each lands in the frame).
    await toList();
    const list = { url: page.url() };
    list.overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
    list.pageHrefs = await page.$$eval("main .design-page-name > a", as => as.map(a => a.getAttribute("href")));
    list.stateHrefs = await page.$$eval("main .design-page-states a", as => as.map(a => a.getAttribute("href")));
    list.text = (await page.innerText("main")).slice(0, 400);
    await page.screenshot({ path: `${SHOTS}/design-local-${w}-list.png`, fullPage: true });
    const pick = list.pageHrefs.find(href => href !== "/_review/?page=%2F");
    if (pick) {
      await page.click(`main .design-page-name > a[href="${pick}"]`);
      await page.waitForLoadState("networkidle");
      list.pageClick = { href: pick, landed: page.url(), framed: (await framed()).url() };
    }
    if (list.stateHrefs.length) {
      const st = list.stateHrefs[list.stateHrefs.length - 1];
      await toList();
      await page.click(`main .design-page-states a[href="${st}"]`);
      await page.waitForLoadState("networkidle");
      list.stateClick = { href: st, landed: page.url(), framed: (await framed()).url() };
    }
    size.list = list;
    let front = await toFront();
    const entries = await front.$$eval("main li > div > a", as => [...new Set(as.map(a => a.getAttribute("href")))]);
    size.frontEntries = entries.length;
    size.frontStateLinks = (await front.$$eval("main a[href*='state=']", as => as.length));
    await page.screenshot({ path: `${SHOTS}/design-local-${w}-00-front.png` });
    let n = 0;
    for (const href of entries) {
      n += 1;
      const rec = { href, states: [], stateFailures: [], modalsClosed: [], modalsBusy: [], offBuildLinks: [] };
      front = await toFront();
      await front.evaluate(() => localStorage.clear()); // a state another page picked lives in the build's storage
      const path = new URL(href, origin).pathname;
      await front.click(`main a[href="${href}"]`);
      try {
        await page.waitForFunction(p => {
          const f = document.querySelector("iframe.rf-design");
          return new URLSearchParams(location.search).get("page") === p && f?.contentWindow?.location.pathname === p;
        }, path, { timeout: 10000 });
      } catch {
        // Recorded below as where it landed.
      }
      let f = await framed();
      await f.waitForLoadState("networkidle").catch(() => {});
      rec.landed = page.url();
      rec.framed = f.url();
      rec.path = new URL(f.url()).pathname;
      rec.onBuild = page.url().startsWith(origin + "/_review/") && f.url().startsWith(origin + "/");
      rec.offBuildLinks.push(...(await offBuild()));
      await page.screenshot({ path: `${SHOTS}/design-local-${w}-${String(n).padStart(2, "0")}.png` });
      // The page's state count, from the control's own `n / m` (none: a page with no states).
      const count = Number(((await page.locator(".rf-pick-pos").textContent({ timeout: 1000 }).catch(() => "")) ?? "").split("/")[1] ?? 0) || 0;
      for (let i = 0; i < count; i += 1) {
        let key = null;
        try {
          const was = top().get("state");
          const closed = await closeModal();
          if (closed === "cancel") rec.modalsClosed.push(was);
          if (closed === "busy") rec.modalsBusy.push(was);
          await page.click(".rf-pick-btn", { timeout: 5000 });
          const row = page.locator(".rf-pick-menu .menu-item").nth(i);
          if ((await row.getAttribute("aria-current", { timeout: 5000 })) !== "true") {
            const before = page.url();
            await row.click({ timeout: 5000 });
            await page.waitForFunction(b => location.href !== b, before, { timeout: 5000 });
          } else {
            await page.keyboard.press("Escape");
            await page.waitForSelector(".rf-pick-menu", { state: "detached", timeout: 5000 });
          }
          key = top().get("state");
          await page.waitForFunction(k => {
            const fw = document.querySelector("iframe.rf-design")?.contentWindow;
            return fw && new URLSearchParams(fw.location.search).get("state") === k && fw.document.readyState === "complete";
          }, key, { timeout: 10000 });
          f = await framed();
          await f.waitForLoadState("networkidle").catch(() => {});
          rec.states.push({ key, via: "bar", onBuild: f.url().startsWith(origin + "/") && page.url().startsWith(origin + "/_review/") });
          rec.offBuildLinks.push(...(await offBuild()));
          if (await f.locator("dialog:modal").count()) {
            await page.screenshot({ path: `${SHOTS}/design-local-${w}-${String(n).padStart(2, "0")}-modal-${key}.png` });
          }
        } catch (e) {
          rec.stateFailures.push({ key: key ?? `#${i + 1}`, error: String(e).split("\n")[0].slice(0, 160), url: page.url() });
        }
      }
      if ((await closeModal()) === "cancel") rec.modalsClosed.push(top().get("state"));
      rec.offBuildLinks = [...new Set(rec.offBuildLinks)];
      size.pages.push(rec);
    }
    out.sizes.push(size);
  }
  out.externalLinks = [...external];
  out.errors = errors;
  out.badDocs = docs.filter(d => d.status >= 400);
  out.docCount = docs.length;
  return JSON.stringify(out);
}
