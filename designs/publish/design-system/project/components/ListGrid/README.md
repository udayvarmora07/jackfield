# ListGrid

A settings list where each row is one thing you can switch, with the numbers that help you decide, lined up in columns.

Used by What to track (agents, project folders, tool groups). One `sm-list` card per section: a head with the section name (`title-banner`) and a count ("5 of 7 tracked"); an optional one-line definition (`mute`) for any number column whose meaning is not obvious ("“Only here” counts skills that no other tracked agent has."); a column head in `caption`; rows; a foot with the section's add button and its reassurance line ("Removing one never touches its files.").

Row grid (`sm-list__cols`): native checkbox or radio (`sm-checkbox`, `sm-radio`) · agent tile (`sm-ag`) · name (`ui` at 600) with a status line (`sm-list__status`) · number columns (`sm-list__num`, right-aligned, tabular; `is-strong` for a number that should be read first) · a quiet row action (`sm-btn--quiet sm-list__btn`, e.g. Details). Rows are at least 56px. The whole name is the checkbox label. Untracked rows (`is-untracked`) turn the name and numbers `mute`; the row a side panel is talking about is `is-hot` (`accent-soft`).

**Pending:** while a confirm for a row is open, the row's status reads "Waiting for you to confirm" (`is-pending`, `accent` at 500) and the checkbox keeps its old value until the change is confirmed. Starting another change replaces the pending one.

**Phone (≤640px):** number columns and the column head hide; the status line carries them in words ("19 skills · 12 only here"); row actions grow to `touch`.

Numbers in columns always have hidden words for screen readers ("12 only here"), because the column head is not announced.
