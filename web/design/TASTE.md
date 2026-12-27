# TASTE: sikstack

The product's one-page taste file. The drafter reads it before every draft; the critic judges against it. The
tokens and components say the rest: `src/sikstack/styles/tokens.css`, `@/sikstack/ui`, and the system page at
`/system/` of the design build.

## The operator's standing rules

1. **The page's states sit in a small design-only widget that follows the scroll; it lists only the states of
   the page on screen, and clicking one shows the page in that state.** (`lib/states.tsx`)
   - It floats apart from the design, in one frame around the page, never attached to the page itself; every state
     is the same pill.
   - It never lists the states of other pages.
2. **Not wordy, not generated-looking.** Descriptive text goes and only the essential words stay; a page that is
   long or heavy is cut.
3. **Every page fits a desktop (1440), a tablet (768) and a phone (375, the iPhone 13 mini, in Safari).** The design
   shows all three. 375 is the floor: what fits the mini fits any other phone.

## Widths

- every page: 1440, 768, 375 — rule 3 above

## The look (the signed foundations, "Instrument")

Source: the foundations and Shell design, its signed "Instrument" round: its house style and layout rules.

- **Mood:** Instrument: a precise tool, light by default, one blue accent; a dark scheme beside it.
- **Type:** IBM Plex Sans (IBM Plex Sans KR for Korean) in five steps: 12 meta, 14 text, 16 head, 22 title,
  28 figure; weights 400, 500 for names and labels, 600 for headings and figures. Figures are tabular.
- **The reader's exceptions:** inside the document and chapter reader Hangul is set in Pretendard (Latin stays IBM
  Plex Sans), and a text's headings are 24, 20 and 18 px at the default size. Source: design 1 of the reader,
  signed.
- **Space and shape:** one control height, 44 px, for every button, field, menu row and link target; radii 6
  for controls and panels, 4 for marks; a centred column of at most 1200 px; container queries in em, never
  px media queries.
- **Colour:** only the roles in `tokens.css`. The accent is for the primary action, links, what is live and
  focus; danger only for a destructive confirm and an error. State is never colour alone.
- **Copy:** English chrome in sentence case; no exclamation mark, no "please", no "oops". One `h1` a page, named
  for the thing. A way back names where it goes ("< Personal"). Korean appears as data, never broken inside a
  word.

## Never

- An eyebrow over a heading, a subtitle that restates the title, a line under a control saying what it does.
- More than one primary button a screen; an action far from the thing it acts on.
- SVG artwork. Marks are drawn in CSS.
