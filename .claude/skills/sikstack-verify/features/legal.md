# Legal pages (`/terms`, `/privacy`), the site footer, and the old `/pricing` and `/refund`

**Reach it:** signed out, no `signin` needed: the two pages by address, and from the site footer at the foot of `/` and of the Korean landing `/ko` (after the landing's own footer) and of each of the two pages. Every word is `web/src/content/legal.ts`; nothing comes from the environment. The pages and the footer are `web/src/sikstack/legal/`; the old addresses' redirects are `web/src/app/old-pages-redirect.ts`, read by `web/next.config.ts`.

**Drive it:** `/pricing` and `/refund` answer a permanent redirect (308) to `/`. For each page at 1440 and 375, signed out (cookies cleared): it answers 200; its two versions are `section.lg-version` with `lang="ko"` first, then `lang="en"`; the site footer (`[data-site-footer]`) appears once and reads "Contact: info@sikstack.com" with its mail link; no page names a company (상호, 대표자, 사업장, 사업자등록번호, 통신판매업, 회사), a phone, a plan, a price or Paddle; nothing scrolls sideways. Each landing (`/`, and `/ko`, whose document is `lang="ko"`): the footer appears once, after the landing's own footer, linking Terms then Privacy; the header (bar and Menu) links no `/pricing`; nothing scrolls sideways; shot at its foot. Then `curl` the sitemap, robots and llms.txt: both pages listed, neither old address.

```bash drive
js() { playwright-cli -s="$SESSION" --raw eval "$1"; }
pw() { playwright-cli -s="$SESSION" "$@" >>"$EV/drive.log" 2>&1; }
must() { [ "$2" = "$3" ] && echo "ok   $1" || { echo "FAIL $1: got '$2', want '$3'"; return 1; }; }
NO_COMPANY='/컴퍼니|상호|대표자|사업장|사업자등록번호|통신판매업|회사|\b0\d{1,2}-\d{3,4}-\d{4}\b|\+82-\d|Pricing|Free plan|\bTeam\b|Paddle|환불/'
playwright-cli -s="$SESSION" list | grep -q "$SESSION:" || pw open "$WEB/" # signed out: no signin, so open the session here
pw cookie-clear
for p in pricing refund; do
  must "/$p answers a permanent redirect" "$(curl -s -o /dev/null -w '%{http_code}' "$WEB/$p")" 308
  must "/$p lands on /" "$(curl -sI "$WEB/$p" | tr -d '\r' | sed -n 's/^[Ll]ocation: //p')" /
done
for w in 1440 375; do
  pw resize "$w" 900
  for p in terms privacy; do
    must "/$p answers 200" "$(curl -s -o /dev/null -w '%{http_code}' "$WEB/$p")" 200
    pw goto "$WEB/$p"
    sleep 1
    must "/$p at $w: Korean, then English" "$(js '() => [...document.querySelectorAll("section.lg-version")].map(s => s.lang).join(",")')" '"ko,en"'
    must "/$p at $w: one site footer" "$(js '() => document.querySelectorAll("[data-site-footer]").length')" 1
    must "/$p at $w: the contact" "$(js '() => document.querySelector("[data-site-footer]").innerText.includes("Contact: info@sikstack.com") && !!document.querySelector("[data-site-footer] a[href=\"mailto:info@sikstack.com\"]")')" true
    must "/$p at $w: no company, phone, plan or price" "$(js "() => !$NO_COMPANY.test(document.body.innerText)")" true
    must "/$p at $w: no sideways overflow" "$(js '() => document.documentElement.scrollWidth <= document.documentElement.clientWidth')" true
    pw screenshot --filename="$EV/legal-$p-$w.png" --full-page
  done
  for l in "" ko; do # the landing and the Korean landing
    pw goto "$WEB/$l"
    sleep 1
    if [ "$l" = ko ]; then must "/ko at $w: the document is Korean" "$(js '() => document.documentElement.lang')" '"ko"'; fi
    must "landing /$l at $w: one site footer" "$(js '() => document.querySelectorAll("[data-site-footer]").length')" 1
    must "landing /$l at $w: after the landing's own footer" "$(js '() => !!document.querySelector(".lp-foot ~ [data-site-footer]")')" true
    must "landing /$l at $w: footer links" "$(js '() => [...document.querySelectorAll("[data-site-footer] nav a")].map(a => a.getAttribute("href")).join(",")')" '"/terms,/privacy"'
    must "landing /$l at $w: the contact" "$(js '() => document.querySelector("[data-site-footer]").innerText.includes("Contact: info@sikstack.com")')" true
    must "landing /$l at $w: no pricing link" "$(js '() => document.querySelectorAll("a[href=\"/pricing\"], a[href=\"/refund\"]").length')" 0
    must "landing /$l at $w: no company, phone, plan or price" "$(js "() => !$NO_COMPANY.test(document.body.innerText)")" true
    must "landing /$l at $w: no sideways overflow" "$(js '() => document.documentElement.scrollWidth <= document.documentElement.clientWidth')" true
    js '() => { document.querySelector("[data-site-footer]").scrollIntoView(); return true; }' >/dev/null
    pw screenshot --filename="$EV/legal-landing${l:+-$l}-foot-$w.png" --full-page
  done
done
pw resize 1440 900
curl -s "$WEB/sitemap.xml" >"$EV/sitemap.xml"
curl -s "$WEB/robots.txt" >"$EV/robots.txt"
curl -s "$WEB/llms.txt" >"$EV/llms.txt"
for p in terms privacy; do
  grep -q "<loc>$WEB/$p</loc>" "$EV/sitemap.xml" && echo "ok   sitemap lists /$p" || { echo "FAIL sitemap lacks /$p"; exit 1; }
  grep -q "($WEB/$p)" "$EV/llms.txt" && echo "ok   llms.txt names /$p" || { echo "FAIL llms.txt lacks /$p"; exit 1; }
  ! grep -Eq "^Disallow: /$p" "$EV/robots.txt" && echo "ok   robots leaves /$p open" || { echo "FAIL robots blocks /$p"; exit 1; }
done
! grep -Eq "/(pricing|refund)</loc>" "$EV/sitemap.xml" && echo "ok   sitemap lists neither old address" || { echo "FAIL sitemap lists /pricing or /refund"; exit 1; }
pw goto "$WEB/privacy"
"$RUN" expect "개인정보 보호책임자 연락처: info@sikstack.com" "Privacy officer's contact: info@sikstack.com"
```

**Proof:** every `ok` line above, no `FAIL`; `legal-<page>-1440.png` and `-375.png` for both pages, `legal-landing-foot-1440.png` and `-375.png` for `/` and `legal-landing-ko-foot-1440.png` and `-375.png` for `/ko` in the evidence folder, each showing the site footer (Terms, Privacy, Contact: info@sikstack.com); `sitemap.xml`, `robots.txt` and `llms.txt` saved beside them.
