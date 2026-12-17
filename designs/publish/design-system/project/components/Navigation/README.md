# Navigation

The four global places — Skills, Needs attention, Trash & backups, Advanced — as a top bar on desktop and a bottom tab bar on phones.

Desktop (`sm-nav`): the Sneck word (`sm-logo` holding `sk-logo`, 30px tall, 115px wide, links to Skills, `aria-label="Sneck"`), the four links (current page underlined in `ink`, `aria-current="page"`), the attention count in `warn`, then the one search box ("/") and icon buttons for theme and help. Phone: the same word at 29px (111px wide) in the 56px header, and the four places (`sm-tabs`) as 44px+ tabs with stroke icons and labels; search and New skill move to header icon buttons. Never add a fifth top-level place; new tools go under Advanced.

**The logo is artwork, not text.** Use the files in Logos (light and `-dark`), or inline the paths with `fill="currentColor"` inside `.sk-logo`, which takes `ink` and follows the theme. Never retype the word in live text or recolour it. Under 80px wide use the icon; under 40px the small icon.
