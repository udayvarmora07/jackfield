# Sneck wireframe

`sneck-wireframe.html` (built with `node designs/wireframe/build.mjs`, not committed) is one clickable page that walks the finalized design: every screen,
state, dialog and AI step, with a site map, notes per screen, an "AI actions" switch, a phone
width, a "Lo-fi" switch and six guided demo tours. Every screen looks exactly as on the canvas:
same colours, fonts, layout and states, because it *is* the canvas board, run live. Open it in a browser; it needs no server. It is published
privately at https://claude.ai/artifact/JSG6pgecRf7i2NmJvLzH2z.

**Not in it yet (2026-12-13):** the Round 10 and 11 boards `TA-46C`, `TA-47C` and `TA-48`…`TA-51`
(the AI drawer on the Add to agent dialog, and the AI docks on Why didn’t it run, Profiles, Add project and
Install review). `build.mjs` also reads only board ids without a letter after the number, so `46C`/`47C` need
that change first. The page stops at Round 9.

## How it is made

Every screen is its canvas board, run live. `build.mjs` copies each board that `src/views.js`
names from `designs/final/light/` (its template, its script and its stylesheet) into the page.
`src/runtime.js` runs one board at a time inside an iframe at the board's own frame width
(1440px, or 390px for phone boards), so the board's markup, media queries, fixed dialogs and
side panels, and its own click logic are what you see. A link on a board to another board opens
that screen; a link to a replaced board opens the board that replaced it (`REPLACED` in
`src/views.js`, taken from the "Replaced" note inside each old board).

The "Lo-fi" switch (off by default) adds `src/lofi.css` and a greyscale filter: no colour,
shadows or motion, and hatched boxes for the logo, the face and the agents’ marks, with the same grid,
regions, copy and states. `src/overlay.css` holds only the tour highlight and note pins.

Deliberate differences from the canvas:

- Desktop boards are scaled to fit the stage ("100%" shows them at full size, scrolling inside the
  stage), and the frame is cut to the window's height with scrolling inside it.
- A screen with no phone board shows its desktop board at 390px with the board's own narrow-width
  rules, and says so.
- Base boards (A04, A05, A06, A08, TA-04…TA-07, TA-26) are the full pages; their Round 9 twins
  (TA-34…TA-45) are offered as the AI states of the same screen. With "AI actions" off, a screen
  opens on its Round 9 "AI off" state.

## Rebuild and check

```bash
node designs/wireframe/build.mjs
```

The two checks need Playwright and Chrome (developer-only; set `PLAYWRIGHT` to the
`node_modules/playwright` path and `CHROME` to the browser if they aren't found):

```bash
node designs/wireframe/check.cjs
```

```bash
node designs/wireframe/compare.cjs
```

- `check.cjs` visits every view and state (desktop and phone, at 1440px and 375px), every AI-off
  fallback and every tour step, and clicks inside boards. It fails on a script error, a board link
  with no screen, a tour highlight or note anchor that finds nothing, or sideways scrolling.
- `compare.cjs` renders each board and state with the generator's `render.js` at the same frame
  size and compares every element's box (±1px), computed colours, borders, shadows and fonts, and
  the page text with the live wireframe frame.

## Research behind the approach (2026-11-30)

How designers make a wireframe from a finished, high-fidelity design:

- Lo-fi wireframes leave out colour, brand fonts, logos and imagery; images become placeholder
  shapes ([Nulab](https://nulab.com/learn/design-and-ux/low-fidelity-wireframes/),
  [Creative Bloq](https://www.creativebloq.com/wireframes/how-design-low-fi-wireframe-91516934)).
  Going "from high to low" means stripping the styling to a small set of fonts, sizes and controls
  while keeping the structure ([Medium](https://medium.com/@madmonkey.works/ux-wireframing-try-to-go-from-high-to-low-daba608e7ec)).
- What stays: layout, hierarchy, content types and navigation
  ([Yale Usability](https://usability.yale.edu/ux/build/design-documentation/wireframes)), and
  real copy, which shows whether content fits
  ([Balsamiq](https://balsamiq.com/blog/practical-tips-for-better-wireframes/)).
- Annotations: numbered callouts on the screen with notes beside it, and every state of an
  interactive element drawn and explained
  ([Balsamiq](https://balsamiq.com/learn/articles/wireframe-annotations/),
  [Adobe XD Ideas](https://xd.adobe.com/ideas/process/wireframing/annotated-wireframes-for-product-design)).
- Tools do this mechanically: Figma plugins such as
  [Lo-Fier](https://www.producthunt.com/products/lo-fier-convert-to-wireframe) turn finished frames
  into wireframes and swap images for grey fills; Sketch's
  [Wireframr](https://github.com/chewbecky/wireframr) does the same. In code, a greyscale filter and
  hatched placeholder boxes do it
  ([MDN grayscale()](https://developer.mozilla.org/en-US/docs/Web/CSS/filter-function/grayscale),
  [Eric Meyer](https://meyerweb.com/eric/thoughts/2017/11/27/generating-wireframe-boxes-with-css-and-html5/)).

So the wireframe is derived from the boards (the plugin approach) rather than redrawn by hand,
which is how the previous wireframe drifted from the canvas.

### Free tools that could give the same UI (2026-11-30)

The maintainer asked for the cheapest way to get a demo identical to the canvas. Checked:

- **Claude Design itself.** Boards link with plain `<a href>`, and Play makes a board clickable
  ([Claude Academy](https://academy.claude.com/tutorials/using-claude-design-for-prototypes-and-ux));
  share links open without an account
  ([Share artifacts](https://support.claude.com/en/articles/9547008-share-artifacts)). But each
  board keeps its own state, links between boards are reported not to navigate in Play
  ([anthropics/claude-code#97274](https://github.com/anthropics/claude-code/issues/97274)), and
  there's no site map, notes or tours. Export offers zip, PDF, PPTX and standalone HTML
  ([help](https://support.claude.com/en/articles/14604416-get-started-with-claude-design)); whether
  the HTML stays clickable isn't documented.
- **Design tools.** Importing HTML into Figma, Penpot or Canva redraws it as vector layers, losing
  the state logic and drifting fonts and layout ([Kite](https://kite.new/compare/claude-design-export),
  [Penpot MCP](https://help.penpot.app/mcp/)).
- **Prototype players** (for example Quant-UX) work from screenshots, so live states are lost.
- **Useful helpers:** [Driver.js](https://github.com/nilbuild/driver.js) (MIT) could replace the
  hand-written tour overlay; [Playwright](https://github.com/microsoft/playwright) runs the checks;
  `agent-browser` opens the `file://` page for screenshots and recordings. `opencli browser`
  drives the user's Chrome but blocks `file://`, so it needs a local server.
- [dc-lite](https://github.com/ua5er/dc-lite) (MIT) renders `.dc.html` boards to static pages.

Verdict: no free tool beats running each board's own HTML, which costs no AI tokens to rebuild
(`node designs/wireframe/build.mjs`) and is checked against the boards element by element.
