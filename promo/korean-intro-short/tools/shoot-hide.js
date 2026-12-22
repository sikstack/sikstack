// Run by `render.sh shoot` (playwright-cli run-code) before each sikstack.com screenshot.
// - Hides the account menu (its label carries the signed-in email) and any toast or dialog.
// - When the URL ends in `#keep=<phase-id>` (the backlog shot), hides every other phase:
//   each element showing another phase id is hidden up to its largest ancestor that does
//   not show the kept phase (a stream row, a list row, a whole panel), plus every section
//   without the kept phase and the counts ("3 streams", "9 phases"). It fails if another
//   phase id is still visible, or if the kept phase is not on the page.
// - Fails if an email address is still visible. Waits for fonts first.
async (page) => {
  await page.waitForLoadState("networkidle");
  const keep = new URL(page.url()).hash.match(/keep=([^&]+)/)?.[1] ?? "";
  const problem = await page.evaluate(async (keep) => {
    const hide = (el) => { el.style.display = "none"; };
    for (const el of document.querySelectorAll(
      '[aria-label^="Account"], [role="dialog"], [role="status"], [data-sonner-toaster]',
    )) {
      el.style.visibility = "hidden";
    }
    // Another phase's id anywhere in an element's own text ("P12-ab", "P12-ab.S4", "P12-ab · REVIEW").
    const ids = (text) => [...text.matchAll(/\bP\d+-[a-z0-9]+/g)].map((m) => m[0]);
    const other = (el) => ids(own(el)).some((id) => id !== keep);
    const own = (el) => [...el.childNodes].filter((n) => n.nodeType === 3).map((n) => n.nodeValue.trim()).join("");
    const shows = (el, id) => el.textContent.includes(id);
    const visible = (el) => el.checkVisibility();
    if (keep) {
      const main = document.querySelector("main") || document.body;
      if (!shows(main, keep)) return `phase ${keep} is not on this page`;
      for (const el of main.querySelectorAll("*")) {
        if (!other(el)) continue;
        let top = el;
        while (top.parentElement && top.parentElement !== main && !shows(top.parentElement, keep)) top = top.parentElement;
        hide(top);
      }
      for (const sec of main.querySelectorAll("section")) if (!shows(sec, keep)) hide(sec);
      for (const el of main.querySelectorAll("*")) {
        if (/^\d+\s+(streams?|phases?|tasks?)$/i.test(own(el))) el.style.visibility = "hidden";
      }
      const left = [...main.querySelectorAll("*")].filter((el) => other(el) && visible(el));
      if (left.length) return `another phase is still visible: ${left.length} element(s)`;
    }
    const mail = [...document.querySelectorAll("body *")].filter((e) => /@[a-z0-9-]+\.[a-z]{2,}/i.test(own(e)) && visible(e));
    if (mail.length) return `an email address is still visible (${mail.length} element(s))`;
    await document.fonts.ready;
    return "";
  }, keep);
  if (problem) throw new Error(problem);
}
