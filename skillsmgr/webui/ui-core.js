/* Shared shell components and icons. */
"use strict";

/* Icons: constant, trusted markup. */
const PATHS = {
  search: '<circle cx="11" cy="11" r="7"/><path d="m20 20-3.5-3.5"/>',
  ok: '<circle cx="12" cy="12" r="9"/><path d="m8 12.5 3 3 5-6"/>',
  check: '<path d="m5 12.5 4.5 4.5L19 7.5"/>',
  grid: '<rect x="4" y="4" width="6.5" height="6.5" rx="1"/><rect x="13.5" y="4" width="6.5" height="6.5" rx="1"/><rect x="4" y="13.5" width="6.5" height="6.5" rx="1"/><rect x="13.5" y="13.5" width="6.5" height="6.5" rx="1"/>',
  menu: '<path d="M4 6h16M4 12h16M4 18h16"/>',
  warn: '<path d="M12 3.5 2.8 19.5h18.4L12 3.5Z"/><path d="M12 10v4M12 17v.01"/>',
  bad: '<circle cx="12" cy="12" r="9"/><path d="m9 9 6 6M15 9l-6 6"/>',
  off: '<circle cx="12" cy="12" r="9"/><path d="M8 12h8"/>',
  dash: '<path d="M7 12h10"/>',
  close: '<path d="m6 6 12 12M18 6 6 18"/>',
  info: '<circle cx="12" cy="12" r="9"/><path d="M12 11v5M12 7.5v.01"/>',
  help: '<circle cx="12" cy="12" r="9"/><path d="M9.5 9.5a2.5 2.5 0 1 1 3.5 2.3c-.6.3-1 .8-1 1.5v.4M12 17v.01"/>',
  download: '<path d="M12 4v11M8 11l4 4 4-4"/><path d="M5 15v3a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2v-3"/>',
  restore: '<path d="M4 12a8 8 0 1 0 2.6-5.9L4 8.5"/><path d="M4 4v4.5h4.5"/>',
  arrow: '<path d="M5 12h14M13 6l6 6-6 6"/>',
  refresh: '<path d="M20 7v5h-5M4 17v-5h5"/><path d="M5.6 9a7 7 0 0 1 11.7-2L20 12M4 12l2.7 5a7 7 0 0 0 11.7-2"/>',
  undo: '<path d="M9 14 4 9l5-5"/><path d="M4 9h10a6 6 0 0 1 0 12h-3"/>',
  trash: '<path d="M4 7h16"/><path d="M9 7V4h6v3"/><path d="M6 7l1 13h10l1-13"/>',
  share: '<rect x="8" y="8" width="12" height="12" rx="2"/><path d="M16 8V6a2 2 0 0 0-2-2H6a2 2 0 0 0-2 2v8a2 2 0 0 0 2 2h2"/>',
  list: '<path d="M8 6h12M8 12h12M8 18h12"/><path d="M4 6h.01M4 12h.01M4 18h.01"/>',
  map: '<path d="m3 6 6-3 6 3 6-3v15l-6 3-6-3-6 3Z"/><path d="M9 3v15M15 6v15"/>',
  tools: '<path d="M4 7h9M17 7h3M4 17h3M11 17h9"/><circle cx="15" cy="7" r="2"/><circle cx="9" cy="17" r="2"/>',
  plus: '<path d="M12 5v14M5 12h14"/>',
  upload: '<path d="M12 15V4M8 8l4-4 4 4"/><path d="M5 15v3a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2v-3"/>',
  sun: '<circle cx="12" cy="12" r="4"/><path d="M12 3v2M12 19v2M3 12h2M19 12h2M5.6 5.6 7 7M17 17l1.4 1.4M5.6 18.4 7 17M17 7l1.4-1.4"/>',
  moon: '<path d="M20 14.5A8 8 0 0 1 9.5 4 8 8 0 1 0 20 14.5Z"/>',
  auto: '<rect x="3" y="4" width="18" height="13" rx="2"/><path d="M8 21h8M12 17v4"/>',
  pencil: '<path d="M4 20h4L19 9l-4-4L4 16v4Z"/><path d="m13.5 6.5 4 4"/>',
};
window.Jackfield.icons = PATHS;

window.Jackfield.register((app) => {
  app.component("ic", {
    props: { name: String, cls: { type: String, default: "" } },
    computed: { path() { return PATHS[this.name] || PATHS.info; } },
    template: '<svg :class="[\'i\', cls]" viewBox="0 0 24 24" aria-hidden="true" v-html="path"></svg>',
  });
  app.component("logo", {
    props: { agent: Object, size: { type: String, default: "" } },
    /* The visible agent name also labels the decorative mark or initials. */
    template: '<span :class="[\'logo\', size]" aria-hidden="true">'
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
