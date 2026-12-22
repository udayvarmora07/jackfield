/* The selected square's panel receives observations and emits intent only. */
"use strict";

window.Jackfield.register((app) => {
  app.component("copy-comparison", {
    props: {
      evidence: { type: Object, required: true },
      fromLabel: { type: String, required: true },
      toLabel: { type: String, required: true },
      reload: { type: Function, required: true },
      aiAvailable: { type: Boolean, default: false },
    },
    data() { return { unified: false, retrying: false }; },
    computed: {
      errors() { return this.evidence.copies.filter((copy) => copy.error); },
      preview() { return this.evidence.preview; },
    },
    methods: {
      plural(n, one, many) { return window.SkillsV2Model.plural(n, one, many); },
      async retry() {
        if (this.retrying) return;
        this.retrying = true;
        try { await this.reload(); }
        finally {
          this.retrying = false;
          await this.$nextTick();
          if (document.activeElement === document.body) (this.$refs.retryButton || this.$refs.heading)?.focus();
        }
      },
    },
    template: `<section class="copy-compare" aria-label="Document comparison">
      <header class="copy-compare-head">
        <h3 tabindex="-1" ref="heading">Document comparison</h3>
        <button v-if="preview?.status === 'changes'" class="btn btn-line btn-sm compare-layout" type="button"
          :aria-pressed="unified" @click="unified = !unified">Unified view</button>
      </header>
      <dl class="compare-identities">
        <div v-for="(copy, index) in evidence.copies" :key="index">
          <dt>{{ index === 0 ? fromLabel : toLabel }}</dt>
          <dd><b>{{ copy.scope }}</b><code v-if="copy.path" translate="no">{{ copy.path }}</code></dd>
        </div>
      </dl>
      <p class="compare-coverage">Preview covers SKILL.md text. Supporting files haven’t been compared here.</p>
      <div v-if="errors.length" class="compare-error">
        <ul role="alert"><li v-for="copy in errors" :key="copy.scope"><b>{{ copy.scope }}.</b> {{ copy.error }}</li></ul>
        <button type="button" class="btn btn-line btn-sm" ref="retryButton" :disabled="retrying" @click="retry()">{{ retrying ? 'Reading…' : 'Retry comparison' }}</button>
      </div>
      <p v-else-if="!preview" class="compare-status" role="status">Reading both documents…</p>
      <p v-else-if="preview.status === 'too-large'" class="compare-status" role="status">These documents exceed the comparison preview limit. Open the individual copies to review their text.</p>
      <p v-else-if="preview.status === 'same'" class="compare-status" role="status">The returned document text matches.</p>
      <p v-else-if="preview.status === 'line-endings'" class="compare-status" role="status">Only line endings differ in the returned text.</p>
      <template v-else>
        <ul :class="['compare-lines', { unified }]" aria-label="Changed lines with context">
          <li v-for="(row, index) in preview.rows" :key="index" class="compare-row" :class="{ 'compare-context': row.context }">
            <template v-for="side in ['before', 'after']" :key="side">
              <div :class="['compare-line', side, row[side]?.kind || 'gap']" :aria-hidden="row[side] ? null : 'true'">
                <template v-if="row[side]">
                  <span class="sr-only">{{ row[side].kind === 'del' ? 'Removed, original line ' : row[side].kind === 'add' ? 'Added, new line ' : 'Context, line ' }}</span>
                  <span class="compare-number num">{{ row[side].number }}</span>
                  <span class="compare-sign" aria-hidden="true">{{ row[side].kind === 'del' ? '−' : row[side].kind === 'add' ? '+' : '' }}</span>
                  <code translate="no">{{ row[side].text }}</code>
                </template>
              </div>
            </template>
          </li>
        </ul>
        <p v-if="preview.omitted" class="compare-status">Showing the first {{ plural(preview.rows.length, 'row') }}. {{ plural(preview.omitted, 'more row') }} omitted.</p>
        <ai-copy-brief v-if="aiAvailable" :rows="preview.rows" :from-label="fromLabel" :to-label="toLabel"></ai-copy-brief>
      </template>
    </section>`,
  });
  app.component("section-jumps", {
    props: { sections: { type: Array, required: true } },
    methods: {
      jumpTo(id) {
        // The page address already uses the fragment for routing.
        const heading = document.getElementById(id);
        if (!heading) return;
        heading.focus({ preventScroll: true });
        heading.scrollIntoView({ block: "start" });
      },
    },
    template: `<div class="section-jumps" role="group" aria-label="On this page">
      <span aria-hidden="true">On this page</span>
      <button v-for="[id, label] in sections" :key="id" type="button" class="btn btn-line btn-sm" @click="jumpTo(id)">{{ label }}</button>
    </div>`,
  });
  app.component("jf-side-panel", {
    props: ["panel", "focusHeading", "modal"],
    emits: ["primary", "close", "choose-camp", "confirm", "look-again", "open-folder", "open-skill", "why",
      "cancel-preview", "compare-split", "camp-hover", "camp-focus", "confirm-stop"],
    mounted() { if (this.focusHeading || this.modal) this.focusTitle(); },
    watch: {
      focusHeading(value) { if (value) this.focusTitle(); },
      modal(value) { if (value) this.focusTitle(); },
      "panel.state"(value) { if (value === "stop-tracking") this.focusTitle(); },
    },
    methods: {
      focusTitle() { this.$nextTick(() => this.$refs.heading?.focus()); },
      previewTransition(event, action) {
        const opener = event.currentTarget;
        const keyboard = event.detail === 0 && document.activeElement === opener;
        this.$emit(action);
        if (!keyboard) return;
        this.$nextTick(() => {
          const entering = action === "primary";
          if ((this.panel?.state === "preview") !== entering) return;
          if (document.activeElement !== document.body && document.activeElement !== opener) return;
          const target = entering ? this.$refs.heading : this.$refs.primary;
          if (target?.isConnected && !target.disabled && !target.closest("[inert]")) target.focus();
        });
      },
      compareSplit() {
        this.$emit("compare-split");
        this.$nextTick(() => this.$refs.comparison?.focus());
      },
      panelKeys(event) {
        if (event.key === "Escape") {
          event.stopPropagation();
          this.$emit("close");
        } else if (event.key === "Tab" && this.modal) {
          const buttons = [...this.$el.querySelectorAll("button:not(:disabled), summary, [tabindex='0']")].filter((control) =>
            control.getClientRects().length && (control.tagName === "SUMMARY" || !control.closest("details:not([open])")));
          const first = buttons[0], last = buttons.at(-1);
          if (event.shiftKey && (document.activeElement === first || document.activeElement === this.$refs.heading)) {
            event.preventDefault(); last?.focus();
          } else if (!event.shiftKey && document.activeElement === last) {
            event.preventDefault(); first?.focus();
          }
        }
      },
    },
    template: `<aside v-if="panel" id="jf-copy-panel" class="jf-panel" :role="modal ? 'dialog' : null"
        :aria-modal="modal ? 'true' : undefined" aria-labelledby="jf-panel-title" @keydown="panelKeys">
      <div class="jf-panel-top">
        <jf-agent :agent="{name: panel.agent, mark: panel.mark, initials: panel.initials}"></jf-agent>
        <button type="button" class="jf-panel-close" aria-label="Close panel" @click="$emit('close')">×</button>
      </div>
      <h2 id="jf-panel-title" ref="heading" class="jf-panel-title" tabindex="-1">{{ panel.skill }}</h2>
      <p v-if="!modal && panel.path" class="jf-panel-path" translate="no">{{ panel.path }}</p>
      <p v-if="panel.line && panel.state !== 'failed'" class="jf-panel-line">{{ panel.line }}</p>
      <template v-if="panel.state === 'stop-tracking'">
        <p v-for="line in panel.confirm.lines" :key="line" class="jf-panel-line">{{ line }}</p>
        <jf-tracking-preview v-if="panel.confirm.columns.length" :columns="panel.confirm.columns"
          :label="'Table preview for ' + panel.agent"></jf-tracking-preview>
        <p v-if="panel.confirm.preview" class="jf-panel-total">{{ panel.confirm.preview }}</p>
        <details v-if="panel.confirm.names.length" class="jf-panel-details">
          <summary>See the skills that leave</summary>
          <ul><li v-for="name in panel.confirm.names" :key="name">{{ name }}</li></ul>
          <p v-if="panel.confirm.more">And {{ panel.confirm.more }} more.</p>
        </details>
        <button type="button" class="jf-panel-primary jf-panel-stop" :disabled="panel.primaryDisabled"
          @click="$emit('confirm-stop')">{{ panel.confirm.confirm }}</button>
        <button type="button" class="jf-panel-secondary" @click="$emit('close')">Keep tracking</button>
        <p class="jf-panel-safe"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M20 13c0 5-3.5 7.5-7.66 8.95a1 1 0 0 1-.67-.01C7.5 20.5 4 18 4 13V6a1 1 0 0 1 1-1c2 0 4.5-1.2 6.24-2.72a1.17 1.17 0 0 1 1.52 0C14.51 3.81 17 5 19 5a1 1 0 0 1 1 1z"/><path d="m9 12 2 2 4-4"/></svg><span>{{ panel.confirm.safe }}</span></p>
      </template>
      <template v-else-if="panel.state === 'split'">
        <div class="jf-panel-camps">
          <div v-for="camp in panel.camps" :key="camp.id" class="jf-panel-camp"
            @mouseenter="$emit('camp-hover', camp.id)" @mouseleave="$emit('camp-hover', '')">
            <strong>{{ camp.title }}</strong><p>{{ camp.detail }} · {{ camp.facts }}</p>
            <button type="button" :aria-pressed="panel.selectedCamp === camp.id"
              @focus="$emit('camp-focus', camp.id)" @blur="$emit('camp-focus', '')"
              @click="$emit('choose-camp', camp.id)">{{ camp.action }}</button>
          </div>
        </div>
        <button type="button" class="jf-panel-secondary" v-if="!panel.comparison.length"
          @click="compareSplit()">Compare the two versions</button>
        <section v-else class="jf-split-comparison" aria-label="Compare the two versions">
          <h3 ref="comparison" tabindex="-1">Compare the two versions</h3>
          <div v-for="version in panel.comparison" :key="version.id">
            <h4>{{ version.name }}</h4>
            <pre v-if="version.ready" class="jf-panel-excerpt" tabindex="0" role="region"
              :aria-label="version.name + ' instructions'">{{ version.text }}</pre>
            <button v-else-if="version.failed" type="button" class="sm-btn" @click="compareSplit()">Try reading {{ version.name }} again</button>
            <p v-else role="status">Reading {{ version.name }}…</p>
          </div>
        </section>
        <p v-if="panel.preview" class="jf-panel-preview">{{ panel.preview }}</p>
        <button type="button" class="jf-panel-primary" :disabled="panel.selectedCamp == null || panel.primaryDisabled"
          @click="$emit('confirm')">{{ panel.primary }}</button>
        <p v-if="panel.selectedCamp == null" class="jf-panel-hint">Choose a version first</p>
      </template>
      <template v-else-if="panel.state === 'unknown'">
        <div class="jf-panel-checks">
          <div v-for="check in panel.checks" :key="check.label" class="jf-panel-check">
            <span>{{ check.label }}</span><jf-status :status="check.status" :label="check.detail"></jf-status>
          </div>
        </div>
        <button type="button" class="jf-panel-primary" @click="$emit('look-again')">Look again</button>
        <p v-if="panel.what" class="jf-panel-hint">{{ panel.what }}</p>
      </template>
      <template v-else-if="panel.state === 'preview'">
        <p v-if="panel.comparison.length" class="jf-panel-hint">This preview shows the instruction text. A replacement copies the whole folder.</p>
        <details v-for="version in panel.comparison" :key="version.id" class="jf-panel-details">
          <summary>{{ version.name }}’s instructions</summary>
          <pre class="jf-panel-excerpt" tabindex="0" role="region" :aria-label="version.name + ' instructions'">{{ version.text }}</pre>
        </details>
        <div v-if="panel.versionChoices.length" class="jf-panel-choice" aria-label="Version to keep" role="group">
          <button v-for="choice in panel.versionChoices" :key="choice.id" type="button" class="sm-btn"
            :aria-pressed="panel.selectedVersion === choice.id" @click="$emit('choose-camp', choice.id)">{{ choice.label }}</button>
        </div>
        <p class="jf-panel-preview">{{ panel.preview }}</p>
        <jf-pills :now="panel.now" :after="panel.after" :now-status="panel.nowStatus" :after-status="panel.afterStatus"></jf-pills>
        <button type="button" class="jf-panel-primary" :disabled="panel.primaryDisabled" @click="$emit('confirm')">{{ panel.primary }}</button>
        <button type="button" class="jf-panel-secondary" @click="previewTransition($event, 'cancel-preview')">Back</button>
      </template>
      <template v-else>
        <p v-if="panel.state === 'failed'" class="jf-panel-error" role="alert">{{ panel.failureTitle || 'Couldn’t complete the change' }}</p>
        <jf-pills :now="panel.now" :after="panel.after" :now-status="panel.nowStatus" :after-status="panel.afterStatus"
          :working="panel.state === 'working'" :failed="panel.state === 'failed'"></jf-pills>
        <p v-if="panel.state === 'failed' && panel.reason" class="jf-panel-reason">{{ panel.reason }}</p>
        <button type="button" ref="primary" class="jf-panel-primary" :disabled="panel.state === 'working' || panel.primaryDisabled"
          :aria-busy="panel.state === 'working' ? 'true' : undefined" @click="previewTransition($event, 'primary')">
          {{ panel.state === 'working' ? 'Working…' : panel.state === 'failed' ? (panel.verify ? 'Refresh files' : 'Try again') : panel.primary }}
          <kbd v-if="panel.key && !panel.state" class="jf-panel-key" aria-hidden="true">{{ panel.key }}</kbd>
        </button>
        <button v-if="panel.state === 'failed'" type="button" class="jf-panel-secondary" @click="$emit('open-folder')">Copy folder path</button>
        <details v-if="panel.state === 'failed' && panel.details" class="jf-panel-details"><summary>Technical details</summary><p>{{ panel.details }}</p></details>
        <div v-if="panel.what && panel.state !== 'failed'" class="jf-panel-what"><strong>What happens</strong><p>{{ panel.what }}</p></div>
      </template>
      <div v-if="!modal && panel.others?.length" class="jf-panel-others">
        <h3>Other places</h3><div v-for="other in panel.others" :key="other.id" class="jf-panel-other">
          <jf-agent :agent="other"></jf-agent><jf-status :status="other.status" :label="other.label"></jf-status>
        </div>
      </div>
      <div v-if="panel.state !== 'stop-tracking'" class="jf-panel-links">
        <button type="button" @click="$emit('open-skill')">Open skill</button>
        <button type="button" @click="$emit('why')">Why isn’t it running?</button>
      </div>
      <details v-if="modal && panel.others?.length" class="jf-panel-others jf-panel-others-mobile">
        <summary>Other places</summary>
        <div v-for="other in panel.others" :key="other.id" class="jf-panel-other">
          <jf-agent :agent="other"></jf-agent><jf-status :status="other.status" :label="other.label"></jf-status>
        </div>
      </details>
    </aside>`,
  });
});
