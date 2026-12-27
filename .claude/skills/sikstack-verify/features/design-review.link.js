async page => {
  // A screen's link clicked on another site (`design-review.md`), run like `design-review.widths.js` after replacing
  // __LINK__ (the app's open route on one page and state), __ELSEWHERE__ (a plain page of another site: the API's own
  // address), __SHOTS__ and __NAME__. That page is made to hold the link as a chat does (a new tab), and a frame of
  // the same address.
  // Returns JSON: every request the app's open route got, with its status and the `Sec-Fetch-*` the browser sent; the page
  // the click opened (address, heading, action, look, links); and where its link led (the frame's page and state, what is drawn).
  const link = "__LINK__";
  const asked = [];
  const context = page.context();
  const seen = async (response) => {
    const request = response.request();
    if (!request.url().includes("/api/design/open?")) return;
    const h = await request.allHeaders();
    asked.push({ status: response.status(), site: h["sec-fetch-site"], mode: h["sec-fetch-mode"], dest: h["sec-fetch-dest"] });
  };
  context.on("response", seen);
  await page.goto("__ELSEWHERE__");
  await page.evaluate((href) => {
    const a = Object.assign(document.createElement("a"), { href, target: "_blank", rel: "noopener noreferrer", textContent: "Orders" });
    document.body.replaceChildren(a, Object.assign(document.createElement("iframe"), { src: href }));
  }, link);
  await page.waitForTimeout(1000);
  const [tab] = await Promise.all([context.waitForEvent("page"), page.click("a")]);
  await tab.waitForLoadState();
  // Long enough for a page that moves on by itself to have moved.
  await tab.waitForTimeout(1500);
  const press = await tab.evaluate(() => ({
    url: location.href,
    heading: document.querySelector("h1")?.textContent,
    action: document.querySelector("main a")?.textContent,
    // The page's own style and typeface came through the app's policy.
    face: document.fonts.check('600 22px "IBM Plex Sans"') && getComputedStyle(document.body).backgroundColor === "rgb(242, 244, 247)",
    links: [...document.links].map((a) => a.href),
  }));
  await tab.screenshot({ path: "__SHOTS__/__NAME__-press.png" });
  const before = asked.length;
  await tab.click("a");
  await tab.waitForSelector(".rf-bar, form", { timeout: 20000 });
  await tab.waitForTimeout(900);
  const landed = await tab.evaluate(() => {
    const q = new URLSearchParams(location.search);
    const framed = document.querySelector("iframe.rf-design");
    return {
      path: location.pathname,
      page: q.get("page"),
      state: q.get("state"),
      next: q.get("next"),
      drawn: framed ? framed.contentDocument.querySelector("h1").textContent : null,
    };
  });
  await tab.screenshot({ path: "__SHOTS__/__NAME__-landed.png" });
  await tab.close();
  context.off("response", seen);
  return JSON.stringify({ link, press, before: asked.slice(0, before), pressed: asked.slice(before), landed });
}
