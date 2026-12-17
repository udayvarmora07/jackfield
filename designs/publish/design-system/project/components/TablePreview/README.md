# TablePreview

A few real rows of the Skills table, drawn small inside the side panel, so a change to what the table shows can be seen before it happens.

Used by What to track: idle, it shows the columns the table will have; while a confirm is open, the leaving column is hatched (`is-leaving`: dashed tile, diagonal hatch in `line-subtle`) and rows that would disappear are struck out (`is-gone`). Pointing at or tabbing to a list row lights its column (`is-hl`, `accent-soft`).

Grid: a corner cell ("Skill") and one header cell per column (`sm-preview__hd`, 20px agent tile, no words), then per row a name (`sm-preview__name`, path mono) and one cell per column: a dot (`sm-preview__dot`, `accent`) where the place has the skill, a dash (`sm-preview__dash`, `mute`, 5.8:1 light) where it does not. Set the columns inline: `grid-template-columns: minmax(0,1fr) repeat(N, 34px)`. Show 5–7 rows chosen to include every column, and the rows that a pending change would remove.

It is a picture, not a table: mark it `aria-hidden="true"` and put a sentence beside it in `sm-sr` ("Grok Build column leaves the table. Of the rows shown, cursor-rules and react-review live only there."). The full list of what leaves stays behind a "See the 12 skills" button.
