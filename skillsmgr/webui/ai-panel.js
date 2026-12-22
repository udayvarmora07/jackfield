/* The AI side panel on the skill page. It hosts the same AI tool a person
 * would otherwise find under Advanced, with the skill already chosen, so the
 * person never leaves the page. Every tool keeps its own connection check,
 * "what will be sent" step and review: opening the panel sends nothing. */
"use strict";

let SERIAL = 0;
/* The two tools a dialog opens beside itself, and when each holds a model's answer. */
const ANSWERED = { "ai-trigger": (center) => !!center.result, "ai-port": (center) => !!center.ported?.notes };
window.Jackfield.register((app) => {
  app.component("jf-ai-panel", {
    props: {
      tool: { type: String, required: true },
      target: { type: Object, default: null },
      seed: { type: String, default: "" },
      records: { type: Array, default: () => [] },
      scopes: { type: Array, default: () => [] },
      modal: { type: Boolean, default: false },
      /* A drawer inside a dialog: the dialog is the one modal, so this is a labelled region. */
      embedded: { type: Boolean, default: false },
      heading: { type: String, default: "" },
      /* In the editor a chosen description fills the field instead of being saved. */
      fillDescription: { type: Boolean, default: false },
      descriptionUnsaved: { type: Boolean, default: false },
      fieldDescription: { type: String, default: "" },
    },
    data() { return { titleId: "jf-ai-title-" + (++SERIAL), answered: false, settings: null }; },
    emits: ["close", "changed", "open-source-review", "open-record", "use-draft", "use-description"],
    computed: {
      item() { return window.SkillsV2Model.toolItem(this.tool) || { name: "AI assist", text: "" }; },
      /* The daily limit counts input tokens, as Settings says. */
      usageLine() {
        const { model, usage, max_day_tokens: limit } = this.settings || {};
        if (!model || !usage || !limit) return "";
        const count = (value) => window.SkillManagerDomain.formatNumber(Number(value) || 0, window.JackfieldPrefs.get("locale"));
        return `${model} · ${count(usage.input_tokens)} of ${count(limit)} input tokens today`;
      },
    },
    mounted() {
      this.$nextTick(() => this.$refs.heading?.focus());
      if (!this.embedded) return;
      const shell = this.$refs.center;
      const center = shell && shell.lazyInner ? shell.lazyInner() : shell;
      this.$watch(() => !!ANSWERED[this.tool]?.(center), (value) => { this.answered = value; }, { immediate: true });
      this.$watch(() => center && center.busy, (busy) => { if (!busy) this.readUsage(); }, { immediate: true });
    },
    methods: {
      async readUsage() {
        try { this.settings = await window.SkillManagerDomain.api("/api/ai/settings"); }
        catch { this.settings = null; }
      },
      keys(event) {
        if (event.key === "Escape") {
          event.stopPropagation();
          this.$emit("close");
        } else if (event.key === "Tab" && this.modal) {
          const controls = [...this.$el.querySelectorAll("button:not(:disabled), a[href], input:not(:disabled), select:not(:disabled), textarea:not(:disabled), summary, [tabindex='0']")]
            .filter((control) => control.getClientRects().length && !control.closest("details:not([open]) > :not(summary)"));
          const first = controls[0], last = controls.at(-1);
          if (event.shiftKey && (document.activeElement === first || document.activeElement === this.$refs.heading)) {
            event.preventDefault(); last?.focus();
          } else if (!event.shiftKey && document.activeElement === last) {
            event.preventDefault(); first?.focus();
          }
        }
      },
    },
    template: `<div class="jf-panel jf-ai-panel" :role="modal && !embedded ? 'dialog' : embedded ? 'region' : 'complementary'" :aria-modal="modal && !embedded ? 'true' : undefined"
        :aria-labelledby="titleId" @keydown="keys">
      <div v-if="embedded" class="jf-drawer-head">
        <h2 :id="titleId" ref="heading" class="jf-drawer-title" tabindex="-1">{{ heading || item.name }}</h2>
        <span class="jf-ai-source">Your AI service</span>
        <button type="button" class="jf-panel-close" aria-label="Close panel" @click="$emit('close')">×</button>
      </div>
      <ol v-if="embedded" class="jf-drawer-steps" aria-label="Progress">
        <li :aria-current="answered ? undefined : 'step'">What will be sent</li><li :aria-current="answered ? 'step' : undefined">Result</li>
      </ol>
      <template v-else>
        <div class="jf-panel-top">
          <span class="jf-ai-kicker">AI assist</span>
          <button type="button" class="jf-panel-close" aria-label="Close panel" @click="$emit('close')">×</button>
        </div>
        <h2 :id="titleId" ref="heading" class="jf-panel-title" tabindex="-1">{{ heading || item.name }}</h2>
        <p class="jf-panel-line"><template v-if="target && target.name">For <b translate="no">{{ target.name }}</b>. </template>Each step shows what will be sent before anything is.</p>
      </template>
      <ai-center ref="center" :page="tool" :tool-name="item.name" :tool-lede="item.text" :records="records" :scopes="scopes" :target="target" :seed="seed"
        :in-panel="true" :compact="embedded" :fill-description="fillDescription" :description-unsaved="descriptionUnsaved" :field-description="fieldDescription" @use-description="$emit('use-description', $event)" @connected="$nextTick(() => $refs.heading?.focus())" @changed="$emit('changed')" @open-source-review="$emit('open-source-review', $event)"
        @open-record="$emit('open-record', $event)" @use-draft="$emit('use-draft', $event)"></ai-center>
      <p v-if="embedded" class="jf-drawer-foot"><span v-if="usageLine">{{ usageLine }}</span><span>Esc closes this step; Esc again closes the dialog</span></p>
    </div>`,
  });
});
