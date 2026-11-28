/* Shared shell components. App-specific transitions are handled by app.js. */
"use strict";

window.Jackfield.register((app) => {
  app.component("jf-nav", {
    props: ["activePlace", "attention", "themeLabel", "themeIcon", "blocked", "skillsHero"],
    emits: ["search", "theme", "help"],
    data: () => ({ places: window.Jackfield.palette.places }),
    template: "#jf-nav-template",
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
  app.component("jf-menu", {
    props: ["label"],
    template: '<details class="jf-menu"><summary>{{ label }}</summary><div class="jf-menu-items"><slot></slot></div></details>',
  });
});
