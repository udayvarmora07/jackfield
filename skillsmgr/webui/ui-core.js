/* Shared shell components and icons. */
"use strict";

/* Icons: constant, trusted markup. Lucide 1.91.0 (ISC), copied unchanged from branding/sneck/icons/app-icons.json;
   lucide/LICENSE ships with the package. Never redraw one: add the Lucide file there and run build.py --seal. */
const PATHS = {
  search: '<path d="m21 21-4.34-4.34"/><circle cx="11" cy="11" r="8"/>',
  ok: '<circle cx="12" cy="12" r="10"/><path d="m16 9-5.5 5.5L8 12"/>',
  check: '<path d="M20 6 9 17l-5-5"/>',
  grid: '<rect width="7" height="7" x="3" y="3" rx="1"/><rect width="7" height="7" x="14" y="3" rx="1"/><rect width="7" height="7" x="14" y="14" rx="1"/><rect width="7" height="7" x="3" y="14" rx="1"/>',
  menu: '<path d="M4 5h16"/><path d="M4 12h16"/><path d="M4 19h16"/>',
  warn: '<path d="m21.73 18-8-14a2 2 0 0 0-3.48 0l-8 14A2 2 0 0 0 4 21h16a2 2 0 0 0 1.73-3"/><path d="M12 9v4"/><path d="M12 17h.01"/>',
  bad: '<circle cx="12" cy="12" r="10"/><path d="m15 9-6 6"/><path d="m9 9 6 6"/>',
  off: '<circle cx="12" cy="12" r="10"/><path d="M8 12h8"/>',
  dash: '<path d="M5 12h14"/>',
  close: '<path d="M18 6 6 18"/><path d="m6 6 12 12"/>',
  info: '<circle cx="12" cy="12" r="10"/><path d="M12 16v-4"/><path d="M12 8h.01"/>',
  help: '<circle cx="12" cy="12" r="10"/><path d="M9 9.5a3 2.5 0 0 1 6 0c0 2-2 2-3 3.5"/><path d="M12 17h.01"/>',
  download: '<path d="M12 15V3"/><path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><path d="m7 10 5 5 5-5"/>',
  restore: '<path d="M3 12a9 9 0 1 0 9-9 9.75 9.75 0 0 0-6.74 2.74L3 8"/><path d="M3 3v5h5"/><path d="M12 7v5l4 2"/>',
  arrow: '<path d="M5 12h14"/><path d="m12 5 7 7-7 7"/>',
  refresh: '<path d="M3 12a9 9 0 0 1 9-9 9.75 9.75 0 0 1 6.74 2.74L21 8"/><path d="M21 3v5h-5"/><path d="M21 12a9 9 0 0 1-9 9 9.75 9.75 0 0 1-6.74-2.74L3 16"/><path d="M8 16H3v5"/>',
  undo: '<path d="M9 14 4 9l5-5"/><path d="M4 9h10.5a5.5 5.5 0 0 1 5.5 5.5 5.5 5.5 0 0 1-5.5 5.5H11"/>',
  trash: '<path d="M10 11v6"/><path d="M14 11v6"/><path d="M19 6v14a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V6"/><path d="M3 6h18"/><path d="M8 6V4a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2"/>',
  share: '<rect width="14" height="14" x="8" y="8" rx="2" ry="2"/><path d="M4 16c-1.1 0-2-.9-2-2V4c0-1.1.9-2 2-2h10c1.1 0 2 .9 2 2"/>',
  list: '<path d="M3 5h.01"/><path d="M3 12h.01"/><path d="M3 19h.01"/><path d="M8 5h13"/><path d="M8 12h13"/><path d="M8 19h13"/>',
  map: '<path d="M14.106 5.553a2 2 0 0 0 1.788 0l3.659-1.83A1 1 0 0 1 21 4.619v12.764a1 1 0 0 1-.553.894l-4.553 2.277a2 2 0 0 1-1.788 0l-4.212-2.106a2 2 0 0 0-1.788 0l-3.659 1.83A1 1 0 0 1 3 19.381V6.618a1 1 0 0 1 .553-.894l4.553-2.277a2 2 0 0 1 1.788 0z"/><path d="M15 5.764v15"/><path d="M9 3.236v15"/>',
  tools: '<path d="M10 5H3"/><path d="M12 19H3"/><path d="M14 3v4"/><path d="M16 17v4"/><path d="M21 12h-9"/><path d="M21 19h-5"/><path d="M21 5h-7"/><path d="M8 10v4"/><path d="M8 12H3"/>',
  plus: '<path d="M5 12h14"/><path d="M12 5v14"/>',
  upload: '<path d="M12 3v12"/><path d="m17 8-5-5-5 5"/><path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/>',
  sun: '<circle cx="12" cy="12" r="4"/><path d="M12 2v2"/><path d="M12 20v2"/><path d="m4.93 4.93 1.41 1.41"/><path d="m17.66 17.66 1.41 1.41"/><path d="M2 12h2"/><path d="M20 12h2"/><path d="m6.34 17.66-1.41 1.41"/><path d="m19.07 4.93-1.41 1.41"/>',
  moon: '<path d="M20.985 12.486a9 9 0 1 1-9.473-9.472c.405-.022.617.46.402.803a6 6 0 0 0 8.268 8.268c.344-.215.825-.004.803.401"/>',
  auto: '<rect width="20" height="14" x="2" y="3" rx="2"/><line x1="8" x2="16" y1="21" y2="21"/><line x1="12" x2="12" y1="17" y2="21"/>',
  bolt: '<path d="M15.914 4a1.5 1.5 0 0 0-2.474-1.561l-9 9A1.5 1.5 0 0 0 5.5 14h4.002a.5.5 0 0 1 .471.666L8.086 20a1.5 1.5 0 0 0 2.475 1.56l9-9A1.5 1.5 0 0 0 18.5 10h-3.997a.5.5 0 0 1-.472-.667z"/>',
  pencil: '<path d="M21.174 6.812a1 1 0 0 0-3.986-3.987L3.842 16.174a2 2 0 0 0-.5.83l-1.321 4.352a.5.5 0 0 0 .623.622l4.353-1.32a2 2 0 0 0 .83-.497z"/><path d="m15 5 4 4"/>',
};
window.Jackfield.icons = PATHS;
const PLACE_MARKS = new Set(["SH", "PJ", "Custom agent"]);

window.Jackfield.register((app) => {
  app.component("ic", {
    props: { name: String, cls: { type: String, default: "" } },
    computed: { path() { return PATHS[this.name] || PATHS.info; } },
    template: '<svg :class="[\'i\', cls]" viewBox="0 0 24 24" aria-hidden="true" v-html="path"></svg>',
  });
  app.component("logo", {
    props: { agent: Object, size: { type: String, default: "" } },
    /* The visible agent name also labels the decorative mark or initials. An agent shows its maker's own icon with
       no tile around it; the places (shared folder, a project, a custom agent) and initials keep the small tile. */
    computed: { bare() { const m = this.agent.mark; return !!m && !PLACE_MARKS.has(m); } },
    template: '<span :class="[bare ? \'logo-bare\' : \'logo\', size]" aria-hidden="true">'
      + '<span v-if="agent.mark" class="agm" :data-a="agent.mark"></span>'
      + '<span v-else>{{ agent.initials }}</span></span>',
  });
  app.component("jf-nav", {
    props: ["activePlace", "attention", "themeLabel", "themeIcon", "blocked", "skillsHero"],
    emits: ["search", "theme", "help"],
    data: () => ({ places: window.Jackfield.palette.places }),
    template: "#jf-nav-template",
  });
  /* The agents' own rules quote keys in backticks: show those as code, never as HTML. */
  app.component("jf-inline-code", {
    props: { text: String },
    computed: {
      parts() {
        const parts = String(this.text).split("`");
        if (parts.length % 2 === 0) return [{ text: String(this.text), code: false }];
        return parts.map((part, index) => ({ text: part, code: index % 2 === 1 })).filter((part) => part.text);
      },
    },
    template: '<template v-for="(part, i) in parts" :key="i"><code v-if="part.code" translate="no">{{ part.text }}</code><template v-else>{{ part.text }}</template></template>',
  });
  app.component("jf-sheet", {
    props: ["labelledBy"],
    template: '<div class="dlg" role="dialog" aria-modal="true" :aria-labelledby="labelledBy" tabindex="-1"><slot></slot></div>',
  });
  app.component("jf-undo-bar", {
    props: ["notes", "blocked", "busy"],
    emits: ["hold", "undo", "dismiss"],
    template: "#jf-undo-template",
  });
  app.component("jf-tracking-preview", {
    props: { columns: Array, label: String, formatCount: { type: Function, default: String } },
    template: `<div class="trk-mini trk-mini-responsive">
      <table class="trk-mini-t" :aria-label="label">
        <thead><tr><th v-for="column in columns" :key="column.id" scope="col" :class="{ leaving: column.leaving }">
          {{ column.name }}<span v-if="column.leaving" class="sr-only"> (leaves the table)</span>
        </th></tr></thead>
        <tbody><tr><td v-for="column in columns" :key="column.id" :class="['num', { leaving: column.leaving }]">
          {{ formatCount(column.count) }}
        </td></tr></tbody>
      </table>
      <dl class="trk-mini-list" :aria-label="label">
        <div v-for="column in columns" :key="column.id" :class="{ leaving: column.leaving }">
          <dt>{{ column.name }}<span v-if="column.leaving" class="sr-only"> (leaves the table)</span></dt>
          <dd class="num">{{ formatCount(column.count) }}</dd>
        </div>
      </dl>
    </div>`,
  });
  app.component("jf-title-row", {
    props: ["title", "breadcrumb"],
    template: '<header class="jf-title-row"><p v-if="breadcrumb" class="sm-hint">{{ breadcrumb }}</p><h1 id="h1" tabindex="-1">{{ title }}</h1><slot></slot></header>',
  });
  app.component("jf-empty", {
    template: '<div class="jf-empty"><slot></slot></div>',
  });
  app.component("jf-notice", {
    props: { error: Boolean },
    template: '<div class="state-note" :class="{ err: error }" :role="error ? \'alert\' : \'status\'"><slot></slot></div>',
  });
  app.component("jf-placeholder", {
    data: () => ({ show: false, timer: null }),
    mounted() { this.timer = setTimeout(() => { this.show = true; }, 300); },
    beforeUnmount() { clearTimeout(this.timer); },
    template: '<div class="jf-placeholder rooms" aria-hidden="true"><div v-if="show" class="skeleton"></div><div v-if="show" class="skeleton"></div><div v-if="show" class="skeleton"></div></div>',
  });
});
