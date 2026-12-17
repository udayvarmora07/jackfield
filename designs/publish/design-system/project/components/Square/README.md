# Square

One cell of the Skills table: one skill in one agent, shown as a StatusMark inside a button.

A square is a real `<button class="sm-square">` at least `square` (64px) tall, with an `aria-label` that reads the whole fact ("code-review in Codex: On"). Clicking selects it (`aria-pressed="true"`: `accent-soft` fill and an `accent` inset outline) and fills the SidePanel. Arrow keys move between squares; Space runs the panel's primary action. A square never changes its status until the change has really happened on disk.

**While changing (v13).** The square being changed shows Working… (`is-working`, `aria-busy="true"`) and the other squares keep working. It shows the new status only once the change is done; if it fails, it goes back to its true word and the SidePanel says why. **Evenly split.** The squares of an evenly split skill read Version 1 or Version 2; pointing at or focusing a version in the SidePanel marks its squares with `is-camp` (`warn-soft` fill), so you see where each version lives before you choose.
