# StatusMark

The statuses of a skill in one agent, each a shape plus a word: On, Off, Off in settings, Different, Can't read, Not here, and (v13) Version 1, Version 2, Unknown and Working….

Use `<span class="sm-status is-on"><span class="sm-mk"></span>On</span>` with one of `is-on`, `is-off`, `is-settings`, `is-different`, `is-unreadable`, `is-missing`, `is-version-1`, `is-version-2`, `is-unknown`, `is-working`. The mark is `aria-hidden` decoration; the word carries the meaning. Shapes differ (dot, ring, dashed ring, diamond, cross, dash, filled and hollow diamond, question mark, open ring) so the set works without colour. "Off in settings" must never look like On.

- **Version 1 / Version 2** replace Different when a skill is evenly split (two places hold one version, two the other), so no place is the odd one out. Version 1 is the filled diamond, Version 2 the hollow one.
- **Unknown** is for a square the app could not check (for example the agent's settings file can't be read). It never borrows the On mark.
- **Working…** shows only on the square being changed, and only until the change has really happened on disk. The ring stops turning under reduced motion.
- A change that **failed** keeps the square's true word (still On); the reason lives in the SidePanel, not in the square.
