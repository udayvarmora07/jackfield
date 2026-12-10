# Jackfield Paper UX review

**Version 1.0.0**

**AI manifest**: Paper interface walkthrough, fixes and remaining
maintainer acceptance checks.

**[NOTE]** Review evidence from the recorded working tree.

2026-11-30. Reviewed the Paper interface at `5bb4c0c` and retested the
keyboard and phone fixes in the working tree. The walkthrough used disposable files
and no connected model. The reviewer played a developer managing copies
across multiple coding agents. Product captures used 1280, 1440 and 1920 px
desktop widths and a 390 px phone viewport in both themes.

## Summary

The walkthrough found design differences in Settings, What to track and
first launch. The palette now shows direct skill matches before matches on
agent names. The structured stress test found a blocker in New skill after
a connection drop. The retry check now lets the user recover the draft and
try again.
Keyboard focus fixes were checked against the existing keyboard contract.
The latest local changes passed all 160 Chromium scenarios in CSS coverage
mode against `24d3e8c`.

### Walkthrough

- At 390 px, the first-launch summary led to Skills and search found a
  divergent skill. The file reader and the comparison were reachable on the
  phone layout. Choosing a version enabled the write action. Applying it
  brought the selected copy into agreement and Undo restored the difference.
- Diagnosis showed the checks it could observe with **Actually loaded**
  as **Unknown**. New skill previewed the target and bytes before creating
  a synthetic skill. Browser Back from the edited draft opened a
  **Discard your changes?** prompt. **Keep editing** preserved the content
  and saving opened the updated reader.
- At 1440 px, a missing Codex copy showed **Add to Codex** in the place
  panel. After the write the square showed **On** and Undo was available.
  The keyboard Skills walkthrough independently verified the Codex-only
  toggle and exact file restoration.

### Structured review

| # | Problem | Where | Severity | Evidence | Proposed fix | Status |
| --- | --- | --- | --- | --- | --- | --- |
| 5 | A failed creation left the chosen place unavailable after the connection returned. | New skill, S5/F4 | Blocker | Disconnect during **Create**, then reconnect. The old form left the selected destination disabled after inventory recovered. | **Check failed places** refreshes inventory and checks each failed destination on disk. An absent destination becomes eligible for an explicit second **Create**. The draft and existing files are kept. | Fixed |
| 1 | The effect of changing agent tracking is hard to compare before choosing an agent. | What to track, S14 | Major | Open What to track at 1440 px in either theme. The shipped list has no always-visible TablePreview. Each agent's **Only here** count is available only after expanding **Details**. Board ATA-05 and its dark twin show both up front. | Restore the table preview and visible per-agent counts using the existing observed inventory. Keep the confirmation's explanation that nothing on disk changes. | Fixed (2026-12-09): each tracked agent row shows its skills and "only here" count, and a Skills table preview lists the tracked columns |
| 2 | The AI connection controls sit on a separate tool page. | Settings, S11 | Major | Open Settings from Advanced. The product uses the Advanced sidebar, select-based appearance controls, and security and index sections. AI Connection is a separate tool, while ATA-04 and its dark twin place connection and upkeep on Settings. | Decide where the AI connection belongs, then align the live page and S11. | Done 2026-12-07: the AI service settings moved into Settings and the Advanced AI group was removed. S11 now follows TA-39 (2026-12-09): the section stays visible with a Show AI actions switch while AI assist is off |
| 3 | Keyboard focus goes to the document body when Undo removes its button. | Skills table, S1/F2 | Major | Turn off one agent copy, focus the Undo button and press Enter. On the baseline, the file is restored and the next Tab starts at the top of the page. | Return focus to that skill and place after refresh if the user has stayed on the same visit and has left focus with Undo. | Fixed and covered on desktop and phone |
| 4 | Agent labels could crowd out skill name and description matches. | Global search, S12 | Major | Enter `code` in a fixture containing many Claude Code copies. Unrelated rows used to appear before direct matches. | Rank name and description matches first while keeping category and agent matches in **Show all**. A synthetic browser check verified the first result and all 19 matching rows. | Fixed |
| 6 | Saving tracking settings drops focus from the active control. | What to track, T2/T4/T5/T6 | Major | With Tab and Space or an arrow key, change the agent checkbox, the project-count switch, the shown project, or a tool-group switch. The active control was disabled during the save and focus moved to the page body. | Keep the control focusable and retain the checked state until the server confirms a change. | Fixed and checked with a held response and a refused save |
| 7 | Dismissing a Skills notice or opening a copy preview can drop focus. | Skills and Skill, T7/F3; first launch, F9 | Major | Press Enter on **Track** in the new-agent notice or **Compare the two versions** in the copy panel. The focused button is replaced. **Show my skills** also removes the welcome button. | Continue at the relevant heading and return to the comparison action on Back. | Fixed and checked on desktop and phone |
| 8 | The phone Undo bar squeezes the message alongside its buttons. | Trash & backups, 390 px | Major | Move the synthetic library skill to Trash. At 390 px dark, the Undo bar was about half the viewport width and wrapped the message into about nine lines. | Use the available width between the phone gutters and preserve space for the actions. | Fixed; the same message wraps to two lines |
| 9 | A switched-off tool loses the context for turning its group back on. | Advanced tool page, S10 | Major | Switch off AI assist and open the Shorten a skill bookmark. The live page offers **Turn it on** and **Open What to track** under a generic heading. ATA-09 shows the tool title and description and explains that enabling the group restores the other AI tools and connection settings. | Keep the group heading, add the tool's title and description, and say that turning the group on brings back the other named tools and their kept settings. | Fixed (2026-12-09); covered in the browser suite |
| 10 | Initial version cards can show identical excerpts for different files. | Needs attention, S7 | Minor | In a synthetic Different item, both cards showed the same opening lines. The changed text appeared in the full comparison after selecting a version. The initial fix button was disabled and the selection left all file hashes unchanged. | Show the lines where the versions first differ (one line of context before), and say so when the instruction text is identical and only the settings or supporting files differ. | Fixed (2026-12-09); unit-tested, browser check recorded in the progress log |
| 11 | A square's spoken pressed state can be confused with the copy's On or Off status. | Skills table, S1/F2 | Minor | Orca read the unselected Codex square as “On toggle button not pressed.” After Undo returned focus to that square with its panel open, Orca read “On toggle button pressed.” Both announcements describe the same on-disk state. | Review how the square communicates whether its copy panel is open. | Fixed (2026-12-09): the square no longer says “pressed”; it says whether its panel is expanded and which panel it controls, and its name keeps the On or Off status. Orca re-check (2026-12-10): “demo-skill in Codex: On collapsed push button” with the panel closed and “… On expanded push button” with it open; no “pressed” |
| 12 | A first scan gives less progress context than the board. | Skills, S1/F9 | Major | With the fixture's inventory response held, the live page showed “Looking for your agents…” and “Reading skill folders…”. A16/D16 also show per-agent progress and tell users that the scan only reads files. The live welcome card appeared once the scan finished. | Review the wait screen and which progress details the app can verify. | Fixed (2026-12-09): the wait names the agents it reads and says it only reads; per-folder progress is not shown because the app reads everything in one request |
| 13 | An unavailable Add action still looks ready after a folder error. | Add other agent and Add project folder, S16/S18 | Minor | A rejected path previously left Add with its solid primary style while the preview asked for a path. | Use the unavailable style and explain what is blocking the action. Offer Check folder again when the check itself could not complete. | Fixed |
| 14 | A tracking save error provides unclear recovery guidance. | What to track, S14 | Minor | An interrupted write previously showed “Failed to fetch.” A stale revision asked the user to reload after fresh settings were already shown. | Distinguish rejected, unconfirmed and confirmed saves. Offer a read-only Reload when the current settings could not be read. | Fixed and checked with a competing write, a lost response and a read failure |
| 15 | Keyboard Save and Undo could leave focus on the document body. | Editor, S4/F5 | Major | Use Ctrl+S in the editor and then Tab to Undo. The editor closes after saving and the Undo button disappears after activation. | Keep Save focusable during the write and restore the Skill heading when focus is lost after Save or Undo. Desktop and phone walkthroughs restored the fixture bytes. | Fixed |
| 16 | Backup review omitted the effect of Replace on current entries. | Trash & backups, S8 | Major | Round 7 TA-24 and TD-24 explain that current copies are overwritten and never appear in Trash. The shipped preview listed Replace without that explanation. | Show the warning for reviewed Replace entries and reject unsupported preview rows before enabling Load. | Fixed |
| 17 | The Open Connection label had low contrast. | Unconfigured AI tool, S10 | Major | The label measured 2.87:1 on light and 1.86:1 on dark. The ordinary link color overrode the filled button's foreground. | Use the filled button's foreground for links with the same button style. | Fixed and checked on desktop and phone, including hover |
| 18 | A late registry response could reopen an obsolete artifact review. | Install, Registry | Major | Start a synthetic exact-ID lookup, switch to Package command, change the source and return to Registry. Releasing the lookup previously reopened the old artifact beside the new source. Its trust box was unchecked. | Clear review and trust on a source or tab change and ignore the superseded response. | Fixed and checked with delayed success and failure |

Advanced uses two columns and tool search where ATA-03 uses a three-column
layout. Round 7 TA-00 also uses two columns, with narrower cards than the
product. TA-05 shows a centered confirmation. S9 width and Q12 review remain
open. Round 7 keeps the full Connection form on its own page. Its Settings
summary is still open for review.
The S3 review paired A04/D04 with the live Skill reader at 1280, 1440,
1920 and 390 px in both themes. The fixture used the board’s TDD document,
five places and two intentionally divergent copies. The board shows one
different copy and a selected panel with no inline copy selector. At
390 px its desktop layout adapts to the viewport, while the product uses
a two-column place grid and a bottom sheet. Heavier board font weights
were synthesized locally. The comparison covers layout and states.

A long project path pushed **Read copy** above the selector on desktop
and phone. Keeping the label beside the selector brought the first
document paragraph about 30 px higher at every checked width. The phone
selector stayed 44 px tall, and the page did not scroll horizontally.
The path and comparison controls still precede the document in the product.
Selecting OpenCode in the comparison picker also exposed a handoff to
Codex’s review. The review now uses the selected pair in either order.
When the action cannot safely address both folders, the reader keeps its
read-only comparison and links to Needs attention. Closing a review opened
with Enter returns focus to the review button. The square remains the return
target when the user opens the panel from a square.

The reference captures cover all 50 default boards at four widths. Product
captures cover the primary routes with synthetic data, including an aligned
142-skill inventory and a copy of the board's TDD document. Some board and
product states still differ in sample data or loading state. The phone
versions of Skills and What to track have their own board references. The
other boards depict the desktop layout. Full visual acceptance still
depends on matching the remaining states and resolving the design decisions.
The missing-skill comparison covered a typo with a live suggestion and the
two recovery actions. A settled populated Trash sample showed the name,
origin, last-changed time and Restore at both desktop and phone widths.
The exact four-row history and metadata from the Trash board differ from
the fixture. Library-only permanent removal follows the recorded S8 decision.

The follow-up paired A15/D15 with the live split, Unknown, Working and
Failed panels at all four widths in both themes. In the split fixture
neither version was preselected. Invalid OpenCode settings produced Unknown.
A held synthetic file lock kept the square Working, with the active file
still present until the lock released. A failed preview left the file On
and offered **Try again**. A blocked execution response left the file On
and offered **Refresh files** because the client could not confirm the
write. The board depicts a known write refusal. At 390 px the product
uses a bottom sheet and the reference still shows its desktop table.

The paired Needs attention and editor captures used the same Different
item and a changed TDD draft with the divergent OpenCode copy unchecked.
The editor's formatting controls and metadata disclosure shift the
document lower. The number of places and selected save destinations
reflect the synthetic data. The switched-off AI tool was captured after
opening two bookmarks. Turning the group on restored the selected route
and offered Undo. The test made no provider call.

The next visual pass added 136 pairs at the four widths and in both
themes. It covered the six What to track modes, filled and invalid add
forms, an empty project, the `code` palette, four Skills page states, and
one structural comparison for the tool template. For the loading samples,
the browser held the request until after capture. The empty Skills sample
used a disposable filesystem with zero skills and zero places. The live
empty state has Add a folder and Look again. A03/D03 also list the paths
checked. The changed-file notice followed a real rename in a synthetic
agent folder, before Refresh. It uses amber where the boards use blue.

What to track falls back to detected agents when the settings file cannot
be read. Recovery checks after the fix covered a competing change, a
committed save and Undo with lost responses, and an unavailable read.
At 390 px, keyboard Reload reached the current settings without another
write and returned focus to the What to track heading. A competing change
to the same agent left the edit draft visible and blocked a second save.
The filled Add agent
preview shows the total and the column change. The filled project shows
the skill folders and total. The boards also show skill names and
per-folder counts, respectively, and the project board previews whether
the table will show the project immediately.

For the A11/D11 comparison the product's Improve a description tool
returned an explicitly synthetic proposal. It shows the current and
proposed descriptions and held-out test results in stacked sections, with
the send preview reached through a button. The board has a numbered
inline preview and side-by-side copy. Its sample shortens a description,
and the live Shorten a skill tool works on a whole skill. The comparison
is evidence about the page structure. No provider call was made.

### Round 7 sample

- **Advanced.** TA-00 and TD-00 and the live directory contain the same entry
  names, filterable by tool text. The live directory uses wider cards at
  1440 px and adds icons and longer descriptions. At 390 px both use one
  column. The `budget` example returned Fit the listing budget.
- **Install.** The live entry has Registry, Package command and Local
  folder tabs, with registry browse and cached-result controls. TA-01 and
  TD-01 use numbered sections and show synthetic search results. A live
  local-folder preview displayed `kilo-only` and kept Import disabled until
  trust was checked. The folder was never imported.
- **Skill copies.** The live list filters exact folders by name, location
  and tag. TA-05 and TD-05 use a denser table and sample actions. The live
  Disable review named the two selected fixture copies and kept confirmation
  separate. Selection was exercised without applying any change.
- **Quality.** The board shows 11 sample findings. The fixture returned 24
  from its observed files. The live page puts project, baseline and listing
  evidence above Findings. At 390 px those sections push the findings list
  further down than TA-06P and TD-06P.
- **Connection and Shorten.** The board depicts a configured model and
  sample results. The fixture had AI off and no calls. Shorten showed its
  Open Connection doorway. The sample covers onboarding, before any send.
  The configured follow-up paired TA-09/TD-09 with the live Anthropic
  fixture at 1280, 1440, 1920 and 390 px in both themes. The live form
  keeps service fields and caps in one panel. The board separates service,
  limits and the test result, and its default example already shows a
  successful test. The static board reconstruction used fallback fonts.
  The live panel measured 928 px across the desktop samples and 354 px
  on the phone-width sample, with no horizontal page overflow. Before the
  change the saved configuration showed “Connected” with no test request.
  The panel now displays “Configured” and reports success only after the
  explicit test passes. An unsaved connection edit disables testing and a
  failed retry clears the last success. The model responses used for the
  interaction checks were mocked.
- **Configured Shorten.** The TA-18/TD-18 result boards and the live
  configured form, preview and scripted proposal were reviewed at 1280,
  1440, 1920 and 390 px in both themes. The product uses a scoped skill
  picker and explicit physical path. The board combines preview and result
  on one page with a sample section-to-file table. The product shows these
  stages in sequence and provides the new text and references for review.
  It measures both the primary document and the combined files, without
  claiming which section moved to each reference. The board measures
  900 px across the desktop cards and 358 px at phone width. The product
  measures 928 and 354 px, with no horizontal page overflow in the 16
  preview and proposal captures.
  Changing the fixture file after preview now rejects Send before the
  model transport. A fresh preview shows the inspected request text,
  destination and output allowance, including the model's thinking
  allowance. Explicit confirmation prepared an ordinary source-update
  review without changing the source file.
- **Help and Backups.** The live shortcuts dialog is centered on desktop
  and a bottom sheet on phone. TA-23 and TD-23 also draw a separate Help
  page. The live backup controls sit below Trash and Recent changes. A
  preview of the downloaded fixture showed Skip for its existing library
  entry with Load unavailable. The archive was never loaded.
- **Empty trash.** A separate fixture had one synthetic library entry. The
  live confirmation scoped permanent deletion to library Trash and focused
  Cancel. TA-25 and TD-25 use a four-item example and show an archive link.
  Cancel at 1440 and 390 px in both themes left the entry's bytes unchanged.
- **Other tools.** The remaining Round 7 tool routes were opened at 1440
  and 390 px. Templates, Profiles and Update from folder showed the fixture's
  starting states. Where agents look and Doctor showed observed evidence.
  With AI off, Porting notes still offered its local form. Contradiction
  check and Explain risk findings also returned local results. Model-backed
  forms and results for these other tools still need comparison.

### Accessibility sample

Twenty axe-core 4.12.1 scans reported zero automated violations across
Skills, Skill, Settings, What to track and Advanced at 1440 and 390 px in
both themes. Manual checking of the highlighted Markdown text measured
minimum contrast of 16.26:1 in light and 14.45:1 in dark. The repository's
headed Chrome test passed at actual 200% and 400% browser zoom. Orca
46.1 completed the F2 and T1 speech spot checks with headed Chrome 158
in an isolated X11 and AT-SPI session. The earlier runs had failed to
connect to Speech Dispatcher. This run used a private dispatcher socket,
the dummy output module, and the local PulseAudio-compatible socket for
module initialization. The dispatcher log confirms delivery to the output
module. The evidence records emitted speech for synthetic data. Physical
phone screen-reader checks remain open.

- **F2.** Space on the `code-review` Codex square announced Working, Off,
  and the available Undo. Only Codex changed to `SKILL.md.disabled`.
  Enter on Undo restored the file and focus to the On square. Orca
  announced the square and “Undone.” The three fixture file hashes matched.
- **T1.** Orca announced “Stop tracking Cursor?” and read “Nothing on disk
  changes” when navigating the dialog. It reported the unchecked control
  after confirmation and “Tracking Cursor again” after Undo. A second
  browser confirmed that the Skills table lost and regained the Cursor
  column. The three file hashes matched throughout.

The follow-up keyboard walkthrough opened the exact F1 file at 1440 and
390 px in both themes. Representative F3–F8 checks covered copying and
Undo, creation bytes, the editor draft guard, diagnosis, repair and Undo,
and a file-change notice with Refresh. Browser Back in the editor was
invoked by the browser tool. F9 and the two new focus regressions exercise
both widths and themes. The tracking pilot covered T1–T9 with synthetic
inputs, including all four width and theme combinations for T8 and T9.
Other manual flow samples cover selected combinations. The short-lived F8
row highlighting was covered by the automated scenario. A separate F8
check changed a disposable Claude Code copy on disk at 1440 and 390 px in
both themes. Starting at the Skills heading, Tab twice reached Refresh
and Enter applied the update, removed the notice and returned focus to the
heading. Both dark captures also recorded the transient highlight on the
affected row. The renamed file's hash matched at each width and theme.

The F5 leave guard kept the draft and restored focus at 1440 and 390 px in
both themes. Keyboard Save and Undo restored the original bytes in one
combination. A later headed Chrome check used Ctrl+R to trigger the native
reload prompt at both widths in both themes. Cancel kept the draft and
editor focus. Confirming a second reload reopened the editor with the
saved text. The file hash matched and a clean reload showed no prompt.
Chromium and Firefox regression tests exercise both choices in fresh tabs.
The T3 keyboard check rejected invalid paths at 390 px dark, then previewed,
tracked and undid Kilo. Preview, save and Undo also passed at 1440 px light.
The fixture file hashes matched. Those two T3 runs checked the tracking
list. The Skills table column was covered by the automated scenario.

## Maintainer walkthrough

Use a disposable local preview. The unauthenticated test server's loopback
binding is its only security boundary. Keep it on the same machine as the
browser.

```bash
output=$(mktemp -d)
python3 tools/e2e_v2/run.py --pilot --output-dir "$output"
```

Use the printed URL and spend approximately 20 minutes on these jobs. Start
from Skills and try to complete each without instructions from the reviewer.

1. Find `markdown-reader` and read its current file.
2. Turn off `same-everywhere` for Codex and undo the change.
3. Decide which version of `majority-minor` to keep, make the copies match,
   and find the previous copy or use Undo.
4. Create a new skill in one place after checking the preview.
5. Edit the new skill, leave once with a pending draft, and then save it.

For S9, open Advanced, find Doctor and Skill copies, and check whether the
directory, page widths and confirmation make sense for those jobs. Q13 still
requires physical iOS and Android evidence for the on-screen keyboard,
VoiceOver or TalkBack, zoom and text scaling.

## Test with other users

Ask three to five developers who use at least two coding agents to try the
disposable preview for about 15 minutes each. Ask where their skills live and
how they tell which copy an agent sees today. Show the home page for five
seconds and ask what they think they can do. Give them the find, toggle, copy
and create scenarios above without the button names. Record pauses,
unexpected outcomes and which jobs they expect to use again.

| Participant | Devices and agents | Jobs attempted | Where they paused or erred | Follow-up |
| --- | --- | --- | --- | --- |
| | | | | |
