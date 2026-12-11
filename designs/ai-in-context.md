# AI in context: a proposal

**Status: drawn as Round 9 on the canvas (2026-11-30), boards `TA-34`…`TA-45`; corrected after a
four-part review in version 66; data sources decided in version 68. Built (2026-12-07): the skill page entries, the shared side panel and its dock, the dialog drawer, the editor Improve with AI, Needs attention Worth a look, the inline Connect form, and the Advanced navigation change (`TA-39`, `TA-40`: no AI group on Advanced, a "Looking for the AI tools?" map, and the AI service as a section of Settings). Differences from the boards: the map rows follow what was built, a skill's page also has Check for overlap, and the old `#/advanced/ai-*` routes, the palette and the tool-page left nav (a collapsed AI group) are kept so nothing bookmarked breaks. The skill page, New skill and editor entries that were missing were added on 2026-12-10; the Quality page's long-skill and weak-description findings offer Shorten with AI and Improve with AI (2026-12-10; this note had wrongly said there was no long-skill row). Quality has no list of risky patterns, because only reviews and the second-opinion tool run the risk scan, and Skill copies compares two selected copies of one skill with the Needs attention view and its AI explanation (2026-12-10; choosing a version there uses the page's Sync, not the board's two buttons). Acceptance check against the five rules and the placement table (2026-12-10): fixed five places that still offered AI with the switch off, one AI button styled as primary, and the missing facts in Make these match. On 2026-12-11, the web API was exercised with a [live local Ollama model](../docs/06-progress-log.md#2026-12-11--first-run-against-a-real-local-model). The run included successful responses and model output that the API rejected. The maintainer’s review remains open.**

The maintainer's direction: AI features should not live on their own pages in
Advanced. People should find each one next to the ordinary feature it helps.

This proposal follows the surface map in
`docs/59-ai-everywhere-research-2026-11-22.md` ("Coverage map: every surface")
and the rules in `docs/39`. It uses only AI routes the app already has.

## The problem today

- The Advanced page has an "AI assist" group of 14 tool pages: Connection,
  Ask, Draft, Shorten, Profile, Trigger test, Improve, Budget, Does it help,
  Earn its place, Contradictions, Overlap, Explain risk and Porting notes
  (`skillsmgr/webui/model.js:581-620`).
- To use one, you leave the skill you're looking at, open Advanced, find the
  tool, and pick the skill again from a dropdown.
- The skill page hides five AI actions under a collapsed "AI maintenance"
  heading (`skillsmgr/webui/index.html:369-371`). Two of them are only links
  back to Advanced.
- Most problems these tools solve are already reported elsewhere without AI:
  "Over the listing budget" on Quality, risk findings in reviews, near-duplicate
  pairs, an over-long description. The fix is on a different page from the
  problem.

## Five rules

1. **The AI action goes next to the problem or task it helps.** It appears
   where the user already is: by the description field, the size figure, a
   risk finding, the budget bar, or the agent they're copying a skill to.
2. **Free facts first, AI on request; never the primary button.** Many tools already have a part that
   runs without a model: overlap candidates, porting facts, budget figures,
   risk findings, trigger-test setup. Show that part straight away. The AI step
   is a second button that judges or explains it. The model is never called
   without a click (it costs the user money).
3. **One panel, same steps everywhere.** On a page, every AI action opens the
   same side panel (the existing A15 side panel). The skill is already chosen.
   On a wide screen the page moves aside so the panel never covers what it talks
   about; on a narrow one a scrim dims the page. Opening moves focus to the
   panel's heading, Escape closes it and focus returns to the button. Inside a
   dialog, a review or a form (Add to agent, Update review, Skill copies, New
   skill) a panel would sit on top of a modal, so the same steps are drawn in
   place instead. The steps are always: not connected → what will be sent (To,
   Size, Today) → sending → result, error or over limit → apply through the
   usual review. Stop hides the result; a request already sent may still be
   billed, because the app can't cancel it. The user never leaves the page.
4. **AI never saves anything by itself.** Results are proposals. Applying one
   goes through the reviews that exist today: source-update review, batch
   preview or a confirm dialog (docs/59, "No auto-apply").
5. **One switch, honest state.** The "AI assist" tool group in What to track
   already turns AI on or off. When it is off, every AI action disappears
   everywhere. When it is on but no service is connected, the actions still
   show, and the panel opens on a short "Connect an AI service" form instead
   of sending the user to Settings.

## Where each AI feature goes

| AI feature (route) | Today | New home: where and when it shows |
|---|---|---|
| Connection (`settings`, `test-connection`) | Advanced → Connection | **Settings → AI service** (provider, key, spending caps, test, past runs). Also the inline "Connect" form in the AI panel. |
| Edit with AI (`edit-skill`, `edit-select`) | Editor toolbar | Unchanged in the editor. Also an **"Edit with AI"** button beside Edit on the skill page, which opens the editor with the dialog open. |
| Compare outputs (`compare-edit`) | Collapsed in the Edit with AI review | A step in the **Edit with AI review** and the **update review**: "Test old vs new on the same requests". |
| Improve a description (`improve-description`) | Advanced | **Editor, under the Description field:** "Improve with AI". Rewrites come back with their measured pick rate, and choosing one fills the field. Also on the skill page next to the description. |
| Shorten (`concise`) | Advanced | **Skill page, next to the size figure** ("1,840 tokens · Shorten with AI"). Also on the Quality page row that flags a long skill. |
| Trigger test (`trigger-test`, `prompt-sets`) | Advanced | **Skill page "Testing" section:** "Test which requests pick it". Also in **Why didn't this skill run?** (already simulates a request), and in the editor after the description changes: "Test this description". |
| Does it help? (`evals`) | Advanced | **Skill page "Testing" section:** last result, or "Run tests". With no `evals/evals.json`, it says how to add test cases instead of showing a dead button. |
| Earn its place (`ablate`) | Advanced | **Skill page "Testing" section** ("Does it still earn its place?"). Not offered for "unused" skills: `hygiene.py` says usage can't be inferred. |
| Why didn't it run (diagnosis) | Skill page dialog | Unchanged (TA-32). Its "Fix with AI" already opens Edit with AI. |
| Porting notes (`porting-notes`) | Advanced + skill page link | **Add to another agent** dialog (TA-26). After picking the agent, show the free facts ("Codex ignores `allowed-tools`"), plus "Explain with AI". The same in **Make these match** (TA-30). |
| Explain risk (`explain-findings`) | Advanced + link in install | **Beside every risk finding:** install review, update review, the skill page's checks and the Quality page. Labelled "Second opinion". |
| Review briefing (`review-briefing`) | Install and update review (not drawn) | Unchanged place: **"Explain with AI"** at the top of the install and update reviews. |
| Copy differences (`copy-diff`) | Compare copies (not drawn) | Unchanged place: **"Explain these differences"** under the compare view on **Skill copies**. |
| Ask your library (`ask`) | Advanced + skill page link | **Skills page filter box.** When a filter finds nothing, or the text reads like a question, a row offers "Ask AI which skill fits". The skill page gets a "Similar skills" list with "Find more with AI". |
| Draft a skill (`draft-skill`) | Advanced + a link at the bottom of New skill | **New skill, as an equal first choice:** "Write it yourself" or "Describe it and let AI draft it". The draft lands in the same form for review. |
| Overlap (`overlap-judge`) | Advanced | **Needs attention:** the free near-duplicate pairs show as items ("2 skills may overlap", a text match) with "Ask AI to judge". Also in the skill page's "Similar skills" list. |
| Fit the listing budget (`fit-budget`) | Advanced | **Quality page budget bar** when it reads "Over the listing budget": "Fit with AI". Also a Needs attention item when an agent is over budget. |
| Contradictions (`conflicts`) | Advanced | **Where agents look**, which already lists CLAUDE.md and AGENTS.md: "Check for contradictions". Also an optional step on **Add project** (ATA-08). |
| Suggest a profile (`suggest-profile`) | Advanced + skill page link | **Profiles** ("Suggest from a project") and **Add project** ("Suggest which skills this project needs"). |

After this, the Advanced page has no AI group. Old `#/advanced/ai-*` links
redirect to the new home, and the command palette keeps an entry for every AI
action (for example "Shorten a skill with AI" → choose a skill → open its page
with the panel open).

## Pages that change

| Page | Board | Change |
|---|---|---|
| Skill page | A04 | Replace "AI maintenance" with actions in place: "Edit with AI", "Shorten" beside the size, a "Testing" section (trigger test, does it help, earns its place), "Similar skills", and "Second opinion" on checks |
| Editor | A05 | "Edit with AI" in the toolbar (missing from the board today), "Improve with AI" under Description |
| New skill | A06 | Two equal starting choices; AI draft lands in the form |
| Skills | A01 | "Ask AI which skill fits" row in the filter |
| Needs attention | A08 | Overlap, budget and unused items, each with its AI next step |
| Settings | A12 | "AI service" section: connection, caps, past runs |
| Advanced | TA-00 | AI group removed |
| Quality | TA-06 | "Fit with AI" on the budget bar, "Second opinion" on findings |
| Where agents look | TA-07 | "Check for contradictions" |
| Add to agent / Make these match | TA-26, TA-30 | Porting facts and "Explain with AI" |
| Install / Update review | TA-01, TA-04 | "Explain with AI" briefing and "Test old vs new" |
| Skill copies | TA-05 | "Explain these differences" |
| New: AI panel | — | One board showing every panel state: not connected, what will be sent, sending, result, nothing to fix, over the spending cap, error |

## What this needs in code

- **Mostly frontend.** The AI components already accept a chosen skill
  (`target` in `skillsmgr/webui/ai-center.js`; `openSkillTool` in `app.js`).
  The work is mounting them in the side panel on each page instead of on an
  Advanced route.
- **No new routes, Store methods or CLI commands. No schema change.** Where
  each free fact comes from (decided 2026-11-30, after an audit of the code):
  - **Similar skills** on the skill page and the **"may overlap"** item in
    Needs attention: the `near-duplicate` findings already in
    `GET /api/doctor?scope=all&hygiene=1` (`hygiene.near_duplicate_candidates`,
    info severity, "heuristic"; the Quality page reads the same report). Read
    it once after the page has drawn, and show each pair with the evidence the
    finding carries (shared description words, similar name or headings).
    Call it a text match, never a duplicate. Needs attention lists it under
    "Worth a look", after the things to fix; "Skip for now" lasts for the
    session, as it does today.
  - **The listing budget** item: the `claude-listing-budget` finding in the
    same report.
  - **"No test cases yet"** and the case count: `POST /api/validate` with
    `evals: true` already returns the skill's cases (`load_cases`).
  - **The last "Does it help?" result**: the one addition. The lasting record
    is the skill's eval folder (`<data>/evals/<name>-workspace/iteration-N/benchmark.json`);
    `GET /api/ai/runs` is not enough, because it lists the newest 20 of the
    50 runs kept across every AI feature, so an older result would wrongly
    read "not tested". Add a read-only `latest` block to the existing
    `evals` answer of `POST /api/validate` (no runs given):
    `{"iteration", "finished", "cases", "with_skill_pass_rate",
    "without_skill_pass_rate", "without_skill_cases", "verdict", "changed_since", "changed_at"}`, or `null` when
    no iteration exists. `changed_since` is true when any file in the skill's
    folder is newer than that `benchmark.json`; the card then says "Out of
    date" and when the skill changed, as test dashboards do with a last-run
    time. It is also true when the file names differ from the `skill-files.json`
    saved beside the result (added 2026-12-10, so a removal or rename counts);
    no time is known then, so `changed_at` is `null` and the card names the
    change instead. Library skills only, as the eval runner is.
- **Dropped:** "unused" skills (`hygiene.py` says usage can't be inferred), and
  a permanent "Not a problem" on an overlap item (the app has no stored
  dismissals; it has "Skip for now").
- **One behaviour change:** in the editor, "Improve with AI" puts the chosen
  rewrite in the Description field and the user saves it with the editor's
  Save (and its Undo). Today's tool saves it straight away with a `PATCH`
  after a `confirm()` and keeps a snapshot.
- One check during the build: "Improve a description" tests the *saved*
  description. In the editor, with unsaved changes, the panel should say so,
  or ask the user to save first.

## Dialogs get a drawer, pages get the dock (Round 11, 2026-12-07)

A dialog is one modal, so its AI step opens as a drawer **inside the same dialog** (one scrim, Tab stays inside,
Escape closes the drawer first and returns focus to the button, Escape again closes the dialog). Boards `TA-47C`
(Add to agent) and `TA-48` (Why didn't it run) draw it; on a narrow screen the drawer stacks under the dialog. A page
(Profiles, Add project, install review, Skills, Quality, Where agents look) gets the dock, as built. This replaces
"draw the steps in place" for dialogs (Round 9, `TA-43`). Boards `TA-49` to `TA-51` draw Profiles, Add project and
the install review.

## Not drawn yet (before Round 11)

Rows above that have no Round 9 board: Suggest a profile on Profiles and Add
project, "Explain with AI" on the install review, the contradiction step on
Add project, and "Test this description" in Why didn't this skill run?. The
Round 7 boards for them carry a "Replaced" note pointing here.

## Not in this proposal

New AI features from docs/59 (library health, model-upgrade recheck, merge
two overlapping skills, a natural-language command bar) need new routes and
the maintainer's approval. The layout above leaves room for them: library
health would join Needs attention, and merge would join the overlap item.
