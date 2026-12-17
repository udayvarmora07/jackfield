# Chip

A toggle with a tick, for short, filter-like choices. Choosing places is not done with chips: the New skill page and the Editor both use checkbox rows (see Field). They show each place's mark, name and folder, line up for 5–8 places and leave room for a note.

Use a real `<button class="sm-chip" aria-pressed="true|false">` with a `sm-chip__box` holding a tick icon, then the place's icon (`agm` with `data-a`, 20px) and name. Pressed: `accent` box with an `on-accent` tick, `accent-soft` fill, `ink` text. A chip can carry a short tag after the name in `warn` when a place needs care ("· different copy"). Chips sit in a group with a visible label (`role="group"` + `aria-labelledby`). They are 36px tall on desktop and 44px on phones. When each place needs its own note, use Field's checkbox rows instead.

**Tags are not chips.** A short label on a row that is not a control uses `sm-tag`: `New` (`accent-soft` with `accent`, 5.4:1 light) for something just found, and the quiet tag (`sm-tag--quiet`: `raise`, `mute`, a `line` edge) for facts such as `Custom` or `Automatic`. At most one or two per row, after the name.
