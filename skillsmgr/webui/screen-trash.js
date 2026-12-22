/* Trash and backup review receive observed state and emit intent to the app. */
"use strict";

window.Jackfield.register((app) => {
  const { archiveImportPlaces: places, archiveImportActions: actions, archiveImportHasChanges } = window.SkillManagerDomain;
  const PAGE_SIZE = 50;

  app.component("jf-trash-screen", {
    props: {
      rows: { type: Array, default: () => [] }, trashErrors: { type: Array, default: () => [] },
      trashLoading: Boolean, canEmpty: Boolean, libraryTrashError: Boolean, libraryTrashCount: Number, busy: Boolean, restored: Object,
      recent: { type: Array, default: () => [] }, historyError: String,
      exportPending: Boolean, exportError: String, lastDownload: String,
      importFileName: String, importForce: Boolean, importFull: Boolean, importPending: Boolean,
      importError: String, importPlan: Object, importResult: Object,
    },
    emits: ["restore", "retry-trash", "empty", "download", "pick-import", "set-force", "set-full",
      "preview", "apply", "cancel-preview", "retry-history"],
    data: () => ({ dropDepth: 0, trashLimit: PAGE_SIZE, recentLimit: PAGE_SIZE, planLimit: PAGE_SIZE, onlyReadable: false, places, actions }),
    computed: {
      disabled() { return this.busy || this.exportPending || this.importPending; },
      partial() { return this.trashLoading || this.trashErrors.length > 0; },
      emptyReason() {
        if (this.trashLoading) return "Wait until Trash has been read.";
        if (this.libraryTrashError) return "Library trash could not be read. Retry trash first.";
        if (!this.libraryTrashCount) return "Library trash is empty. Agent trash is not emptied here.";
        if (this.disabled) return "Wait for the current operation to finish.";
        return "";
      },
      hasPlanChanges() { return archiveImportHasChanges(this.importPlan); },
      /* The preview says what is new, what is already here and what is left out.
       * It does not say whether a copy that is already here differs. */
      planCounts() {
        const entries = Array.isArray(this.importPlan?.entries) ? this.importPlan.entries : [];
        const count = (test) => entries.filter(test).length;
        const here = (entry) => entry?.action === "skip" && entry.reason === "already exists";
        return { add: count((e) => e?.action === "add"), replace: count((e) => e?.action === "replace"), here: count(here),
          out: count((e) => e?.action === "skip" && !here(e)), library: entries.every((e) => e?.action === "skip" || e?.place === "library") };
      },
      applyLabel() {
        const { add, replace, library } = this.planCounts;
        if (!this.hasPlanChanges) return "Load backup";
        const noun = (n) => (library ? (n === 1 ? "skill" : "skills") : (n === 1 ? "item" : "items"));
        if (!replace) return `Add ${add} ${noun(add)}`;
        if (!add) return `Replace ${replace} ${noun(replace)}`;
        return `Add ${add} and replace ${replace} ${noun(replace)}`;
      },
      hasReplacements() { return Array.isArray(this.importPlan?.entries) && this.importPlan.entries.some((entry) => entry?.action === "replace"); },
      planEntries() { return Array.isArray(this.importPlan?.entries) ? this.importPlan.entries : []; },
      hasCheckedSkills() {
        const o = this.checkOverview();
        return !!(o && (o.checked || o.partly));
      },
      replaceHereLabel() {
        const here = this.planCounts.here;
        return here === 1 ? "Replace this one with the backup’s copy"
          : `Replace these ${here} with the backup’s copies`;
      },
      readableCount() { return this.planEntries.filter((entry) => this.hasSomethingToRead(entry)).length; },
      showReadableToggle() { return this.planEntries.length > 10; },
      filteredPlanEntries() {
        return this.onlyReadable ? this.planEntries.filter((entry) => this.hasSomethingToRead(entry)) : this.planEntries;
      },
      visiblePlanEntries() { return this.filteredPlanEntries.slice(0, this.planLimit); },
      nextPlanCount() { return Math.min(PAGE_SIZE, Math.max(0, this.filteredPlanEntries.length - this.planLimit)); },
      planFilteredEmpty() { return this.filteredPlanEntries.length === 0; },
      nextTrashCount() { return Math.min(PAGE_SIZE, this.rows.length - this.trashLimit); },
      nextRecentCount() { return Math.min(PAGE_SIZE, this.recent.length - this.recentLimit); },
    },
    watch: {
      importPlan(plan) {
        this.planLimit = PAGE_SIZE;
        this.onlyReadable = false;
        if (plan) this.$nextTick(() => this.$refs.planHeading?.focus());
      },
    },
    methods: {
      pickFiles(event) {
        if (!this.disabled && event.target.files.length) this.$emit("pick-import", event.target.files);
        event.target.value = "";
      },
      dropFiles(event) {
        this.dropDepth = 0;
        const files = event.dataTransfer.files;
        if (!this.disabled && files.length) this.$emit("pick-import", files);
      },
      /* A different answer is a different change, so it is reviewed again. */
      replaceInPlan(value) {
        this.$emit("set-force", value);
        this.$emit("preview");
      },
      cancelPlan() {
        this.$emit("cancel-preview");
        this.$nextTick(() => (this.$refs.previewButton || this.$refs.chooseFile)?.focus());
      },
      showMore(limit, list) {
        const offset = this[limit];
        this[limit] += PAGE_SIZE;
        this.$nextTick(() => this.$refs[list]?.children[offset]?.focus());
      },
      showMorePlan() {
        const offset = this.planLimit;
        this.planLimit += PAGE_SIZE;
        this.$nextTick(() => {
          const rows = this.$refs.planRows;
          const target = rows ? Array.from(rows.querySelectorAll("tr.jf-trash-entry-row"))[offset] : null;
          target?.focus();
        });
      },
      toggleReadable(value) {
        this.onlyReadable = Boolean(value);
        this.planLimit = PAGE_SIZE;
      },
      listedCount(list, total) {
        if (typeof total === "number" && Number.isFinite(total)) return total;
        return Array.isArray(list) ? list.length : 0;
      },
      hasSomethingToRead(entry) {
        const check = entry?.check;
        if (!check || typeof check !== "object") return false;
        if (check.status !== "checked") return true;
        const problems = Array.isArray(check.problems) ? check.problems.length : 0;
        return Boolean(problems || this.listedCount(check.scripts, check.scripts_total) ||
          this.listedCount(check.permissions, check.permissions_total) ||
          this.listedCount(check.findings, check.findings_total));
      },
      checkHighCount(check) {
        const list = Array.isArray(check?.findings) ? check.findings : [];
        return list.filter((item) => item?.severity === "high").length;
      },
      checkOverview() {
        const entries = this.planEntries.filter((entry) => entry && entry.check);
        if (!entries.length) return null;
        const checked = entries.filter((entry) => entry.check.status === "checked");
        const partly = entries.filter((entry) => entry.check.status === "partly");
        const notChecked = entries.filter((entry) =>
          entry.check.status !== "checked" && entry.check.status !== "partly");
        return {
          total: entries.length,
          checked: checked.length,
          partly: partly.length,
          notChecked: notChecked.length,
          withSomething: checked.filter((entry) => this.hasSomethingToRead(entry)).length +
            partly.filter((entry) => this.hasCheckDetails(entry.check)).length,
          add: entries.filter((entry) => entry.action === "add").length,
          clean: checked.filter((entry) => !this.hasSomethingToRead(entry)).length,
          high: entries.filter((entry) => this.checkHighCount(entry.check)).length,
        };
      },
      checkOverviewText() {
        const o = this.checkOverview();
        if (!o) return "";
        const parts = [];
        if (o.checked) parts.push(`Checked ${o.checked} ${o.checked === 1 ? "skill" : "skills"}.`);
        else if (!o.partly) parts.push("Nothing was checked.");
        if (o.withSomething) parts.push(`${o.withSomething} ${o.withSomething === 1 ? "has" : "have"} something to read${o.add ? ` before you add ${o.withSomething === 1 ? "it" : "them"}` : ""}.`);
        if (o.clean) parts.push(`Nothing to point out in ${o.clean}.`);
        if (o.partly) parts.push(`${o.partly} ${o.partly === 1 ? "was" : "were"} only partly checked.`);
        if (o.notChecked) parts.push(`${o.notChecked} could not be checked.`);
        return parts.join(" ");
      },
      hasCheckDetails(check) {
        if (!check || typeof check !== "object") return false;
        return Boolean((check.problems?.length) || (check.scripts?.length) ||
          (check.permissions?.length) || (check.findings?.length));
      },
      findingGroups(check) {
        const findings = Array.isArray(check?.findings) ? check.findings : [];
        const rank = (item) => item?.severity === "high" ? 0 : item?.severity === "medium" ? 1 : 2;
        const sorted = findings.slice().sort((a, b) => rank(a) - rank(b));
        const groups = [];
        const byKey = new Map();
        for (const finding of sorted) {
          const file = String(finding?.file || "");
          const line = finding?.line;
          const key = file + ":" + (line == null ? "" : line);
          let group = byKey.get(key);
          if (!group) {
            group = {
              key, file, line,
              label: line == null || line === "" ? file : file + ", line " + line,
              findings: [], excerpt: "", high: false,
            };
            byKey.set(key, group);
            groups.push(group);
          }
          const text = typeof finding?.text === "string" ? finding.text : "";
          if (finding?.severity === "high") group.high = true;
          if (!group.findings.some((existing) => existing.text === text)) {
            group.findings.push({ severity: finding?.severity || "", text, high: finding?.severity === "high" });
          }
          const excerpt = typeof finding?.excerpt === "string" ? finding.excerpt.trim() : "";
          if (!group.excerpt && excerpt) group.excerpt = excerpt;
        }
        return groups;
      },
      problemLabel(level) { return ["error", "fail"].includes(String(level)) ? "Problem" : "Check"; },
      problemText(text) { return String(text || "").replace(/'([^']+)'/g, "‘$1’"); },
      checkSummary(check) {
        if (!check || typeof check !== "object") return "";
        const reason = typeof check.reason === "string" && check.reason.trim() ? check.reason.trim() : "";
        if (check.status === "not-checked") return reason ? "Not checked: " + reason : "Not checked";
        const parts = [];
        const problems = Array.isArray(check.problems) ? check.problems.length : 0;
        if (problems) parts.push(problems + (problems === 1 ? " problem" : " problems"));
        const scripts = this.listedCount(check.scripts, check.scripts_total);
        if (scripts) parts.push(scripts + (scripts === 1 ? " script" : " scripts"));
        const permissions = this.listedCount(check.permissions, check.permissions_total);
        if (permissions) parts.push("asks for tool access");
        const findings = this.listedCount(check.findings, check.findings_total);
        if (findings) parts.push(findings + (findings === 1 ? " thing worth reading" : " things worth reading"));
        if (check.status === "partly") {
          const prefix = reason ? "Partly checked: " + reason : "Partly checked";
          return parts.length ? prefix + " · " + parts.join(" · ") : prefix;
        }
        return parts.length ? parts.join(" · ") : "No problems found by these checks.";
      },
    },
    template: `<div class="jf-trash-screen">
      <header class="jf-trash-heading">
        <h1 id="h1" tabindex="-1">Trash &amp; backups</h1>
        <p>Restore skill folders from Trash or back up your library.</p>
      </header>
      <div class="jf-trash-cards">
        <section class="jf-trash-card" aria-labelledby="rec-trash">
          <header class="jf-trash-card-header">
            <h2 id="rec-trash" tabindex="-1">Trash <span v-if="rows.length || !partial">· {{ rows.length }}{{ partial ? ' shown' : '' }}</span></h2>
            <button type="button" class="sm-btn sm-btn--quiet" :disabled="disabled || !canEmpty || trashLoading" :aria-describedby="emptyReason ? 'jf-empty-reason' : null" @click="$emit('empty')">
              <ic name="trash" cls="i-s"></ic>Empty library trash…
            </button>
          </header>
          <p v-if="emptyReason" id="jf-empty-reason" class="sm-hint jf-trash-message">{{ emptyReason }}</p>
          <div v-if="restored" class="jf-trash-message jf-trash-restored">
            <p role="status">{{ restored.message || ('Restored ' + restored.name + ' to ' + restored.scopeLabel + '.') }}</p>
            <jf-status v-if="restored.status" :status="restored.status"></jf-status>
            <a v-if="restored.href" :href="restored.href">Show restored copy</a>
          </div>
          <ul v-if="rows.length" ref="trashRows" class="jf-trash-rows" role="list">
            <li v-for="row in rows.slice(0, trashLimit)" :key="row.id" tabindex="-1" class="jf-trash-row jf-trash-entry">
              <span class="jf-trash-entry-name"><strong translate="no">{{ row.name }}</strong><span v-if="row.detail" class="sm-hint">{{ row.detail }}</span></span>
              <span class="jf-trash-entry-origin">
                <jf-agent v-if="row.agent" :agent="{ ...row.agent, name: row.origin, path: '' }"></jf-agent>
                <span v-else>From {{ row.scopeLabel }}</span>
              </span>
              <span class="sm-hint jf-trash-entry-time" :title="row.when">{{ row.shortWhen || row.when }}</span>
              <button type="button" class="sm-btn jf-trash-entry-action" :disabled="disabled || trashLoading || row.canRestore === false"
                :aria-label="row.restoreLabel || ('Restore ' + row.name + ' in ' + row.scopeLabel)" @click="$emit('restore', row.id)">
                <ic name="restore" cls="i-s"></ic>Restore
              </button>
            </li>
          </ul>
          <p v-if="nextTrashCount > 0" class="jf-trash-message"><button type="button" class="sm-btn" @click="showMore('trashLimit', 'trashRows')">Show {{ nextTrashCount }} more {{ nextTrashCount === 1 ? 'trash item' : 'trash items' }}</button> <span class="sm-hint">Showing {{ trashLimit }} of {{ rows.length }}</span></p>
          <p v-if="trashLoading" class="jf-trash-message" role="status">Reading Trash…</p>
          <p v-else-if="!rows.length && !trashErrors.length" class="jf-trash-message"><svg class="jf-face" viewBox="0 0 256 256" aria-hidden="true"><use href="#sneck-asleep-small"></use></svg><span>Trash is empty. Removed skills and copies replaced by a fix appear here.</span></p>
          <div v-if="trashErrors.length" class="jf-trash-error">
            <ul role="alert"><li v-for="entry in trashErrors" :key="entry.scope"><strong>{{ entry.label }}.</strong> {{ entry.message }}</li></ul>
            <button type="button" class="sm-btn" :disabled="disabled || trashLoading" @click="$emit('retry-trash')">Retry trash</button>
          </div>
          <p class="sm-hint jf-trash-note">Restore uses the original folder when Sneck recorded it. Older copies return to the place’s usual skill folder.</p>
        </section>

        <section class="jf-trash-card" aria-labelledby="rec-history">
          <header class="jf-trash-card-header"><h2 id="rec-history" tabindex="-1">Recent changes</h2><span class="sm-hint">Today and yesterday</span></header>
          <ul v-if="recent.length" ref="recentRows" class="jf-trash-rows" role="list">
            <li v-for="event in recent.slice(0, recentLimit)" :key="event.id" tabindex="-1" class="jf-trash-row jf-trash-recent">
              <span>{{ event.text }}</span><span class="sm-hint">{{ event.when }}</span>
            </li>
          </ul>
          <p v-if="nextRecentCount > 0" class="jf-trash-message"><button type="button" class="sm-btn" @click="showMore('recentLimit', 'recentRows')">Show {{ nextRecentCount }} more {{ nextRecentCount === 1 ? 'change' : 'changes' }}</button> <span class="sm-hint">Showing {{ recentLimit }} of {{ recent.length }}</span></p>
          <div v-if="historyError" class="jf-trash-error">
            <p role="alert">{{ historyError }}</p>
            <button type="button" class="sm-btn" :disabled="disabled" @click="$emit('retry-history')">Retry recent changes</button>
          </div>
          <p v-else-if="!recent.length" class="jf-trash-message">No library changes recorded today or yesterday.</p>
        </section>

        <section class="jf-trash-card jf-trash-backups" aria-labelledby="rec-backup">
          <h2 id="rec-backup" tabindex="-1">Backups</h2>
          <p>A backup holds skills in your library. Skills stored in agent folders need a separate backup.</p>
          <div class="jf-trash-backup-options">
            <section class="jf-trash-backup-option" aria-labelledby="rec-download-title">
              <h3 id="rec-download-title">Download a backup</h3>
              <p v-if="lastDownload" class="sm-hint">{{ lastDownload }}</p>
              <p class="sm-hint">The full archive also includes library trash, templates, and catalog metadata. It does not include archived skills or edit history.</p>
              <p v-if="exportPending" class="sm-hint" role="status">Preparing backup…</p>
              <p v-if="exportError" class="jf-trash-backup-error" role="alert">{{ exportError }}</p>
              <div class="jf-trash-backup-buttons">
                <button type="button" class="sm-btn sm-btn--accent" :disabled="disabled" @click="$emit('download', false)">
                  <ic name="download" cls="i-s"></ic>Download backup
                </button>
                <button type="button" class="sm-btn" :disabled="disabled" @click="$emit('download', true)">Download full archive</button>
              </div>
            </section>
            <section class="jf-trash-backup-option" :class="{ 'is-over': dropDepth > 0 }" aria-labelledby="rec-import"
              @dragenter.prevent="dropDepth++" @dragover.prevent @dragleave="dropDepth = Math.max(0, dropDepth - 1)" @drop.prevent="dropFiles">
              <h3 id="rec-import" tabindex="-1">Load a backup</h3>
              <p class="sm-hint">You’ll see what changes in the library before anything is written.</p>
              <p v-if="importFileName" class="jf-trash-file sm-hint" translate="no">{{ importFileName }}</p>
              <div class="jf-trash-backup-buttons">
                <input id="imp-file" ref="file" type="file" accept=".tar.gz,.tgz,.tar,.zip" :disabled="disabled" hidden @change="pickFiles">
                <button type="button" class="sm-btn" ref="chooseFile" :disabled="disabled" @click="$refs.file.click()">
                  <ic name="upload" cls="i-s"></ic>Choose a backup file…
                </button>
              </div>
            </section>
          </div>

          <div v-if="importFileName || importError || importResult" class="jf-trash-backup-review">
            <template v-if="importFileName">
              <div class="jf-trash-review-options">
                <label v-if="!importPlan"><input class="sm-checkbox" type="checkbox" :checked="importForce" :disabled="disabled" @change="$emit('set-force', $event.target.checked)">Replace matching entries</label>
                <label><input class="sm-checkbox" type="checkbox" :checked="importFull" :disabled="disabled" @change="$emit('set-full', $event.target.checked)">Include library trash, templates, and catalog metadata</label>
              </div>
              <p v-if="importPending" class="sm-hint" role="status">{{ importPlan ? 'Loading backup…' : 'Reading backup for preview…' }}</p>
              <button v-if="!importPlan" type="button" class="sm-btn jf-trash-preview-button" ref="previewButton" :disabled="disabled" @click="$emit('preview')">Preview backup</button>
              <section v-else aria-labelledby="jf-trash-plan-heading" class="jf-trash-plan">
                <h3 id="jf-trash-plan-heading" ref="planHeading" tabindex="-1">Backup preview</h3>
                <p v-if="!hasPlanChanges" class="sm-hint">No entries will change.</p>
                <dl class="jf-trash-tiles">
                  <div><dt>Added</dt><dd><b>{{ planCounts.add }}</b><span>not here now</span></dd></div>
                  <div v-if="importForce"><dt>Replaced</dt><dd><b>{{ planCounts.replace }}</b><span>overwritten by the backup’s copy</span></dd></div>
                  <div v-else><dt>Already here</dt><dd><b>{{ planCounts.here }}</b><span>{{ planCounts.here ? 'kept as they are unless you tick below' : 'nothing matches' }}</span></dd></div>
                  <div><dt>Left out</dt><dd><b>{{ planCounts.out }}</b><span>{{ planCounts.out ? 'the table says why' : 'nothing is refused' }}</span></dd></div>
                </dl>
                <p v-if="checkOverviewText()" class="jf-trash-check-overview"><strong>{{ checkOverviewText() }}</strong></p>
                <p v-if="hasCheckedSkills" class="sm-hint jf-trash-check-note">Sneck checked the files, scripts and requested permissions of the checked skills. These checks can miss things, so read a skill you don’t know before you use it.</p>
                <label v-if="showReadableToggle" class="jf-trash-check-filter">
                  <input class="sm-checkbox" type="checkbox" :checked="onlyReadable" @change="toggleReadable($event.target.checked)">
                  Only skills with something to read ({{ readableCount }})
                </label>
                <div v-if="importPlan.entries.length" class="jf-trash-table" tabindex="0" role="group" aria-label="What each entry does">
                  <table>
                    <thead><tr><th scope="col">Name</th><th class="jf-trash-col-place" scope="col">Where</th><th class="jf-trash-col-action" scope="col">What happens</th></tr></thead>
                    <tbody ref="planRows">
                      <template v-for="(entry, index) in visiblePlanEntries" :key="entry.place + ':' + entry.name + ':' + index">
                        <tr class="jf-trash-entry-row" tabindex="-1">
                          <th scope="row" translate="no">
                            <span class="jf-trash-entry-name">{{ entry.name }}</span>
                            <span class="jf-trash-entry-mobile sm-hint">{{ places[entry.place] }} · {{ actions[entry.action] }}<template v-if="entry.reason"> · {{ entry.reason }}</template></span>
                          </th>
                          <td class="jf-trash-col-place">{{ places[entry.place] }}</td>
                          <td class="jf-trash-col-action">{{ actions[entry.action] }}<template v-if="entry.reason"> · <span class="sm-hint">{{ entry.reason }}</span></template></td>
                        </tr>
                        <tr v-if="entry.check" class="jf-trash-check-row">
                          <td colspan="3">
                            <div class="jf-trash-check">
                              <p class="jf-trash-check-summary"><strong v-if="checkHighCount(entry.check)" class="jf-trash-check-high">Read this first</strong>{{ checkHighCount(entry.check) ? ' ' : '' }}{{ checkSummary(entry.check) }}</p>
                              <details v-if="hasCheckDetails(entry.check)" class="jf-trash-check-details">
                                <summary :aria-label="'Check details for ' + entry.name">Details</summary>
                                <div class="jf-trash-check-lists">
                                  <template v-if="entry.check.problems?.length">
                                    <h4>Problems</h4>
                                    <ul class="jf-trash-check-list">
                                      <li v-for="(problem, problemIndex) in entry.check.problems" :key="problemIndex">
                                        <strong>{{ problemLabel(problem.level) }}</strong>: {{ problemText(problem.message) }}<span v-if="problem.fix" class="jf-trash-check-fix">Fix: {{ problemText(problem.fix) }}</span>
                                      </li>
                                    </ul>
                                  </template>
                                  <template v-if="entry.check.scripts?.length">
                                    <h4>Scripts</h4>
                                    <ul class="jf-trash-check-list">
                                      <li v-for="(script, scriptIndex) in entry.check.scripts" :key="scriptIndex" translate="no"><code>{{ script }}</code></li>
                                    </ul>
                                    <p v-if="entry.check.scripts_total > entry.check.scripts.length" class="sm-hint jf-trash-check-more">Showing {{ entry.check.scripts.length }} of {{ entry.check.scripts_total }} scripts.</p>
                                  </template>
                                  <template v-if="entry.check.permissions?.length">
                                    <h4>Requested permissions</h4>
                                    <ul class="jf-trash-check-list">
                                      <li v-for="(permission, permissionIndex) in entry.check.permissions" :key="permissionIndex" translate="no"><code>{{ permission }}</code></li>
                                    </ul>
                                    <p v-if="entry.check.permissions_total > entry.check.permissions.length" class="sm-hint jf-trash-check-more">Showing {{ entry.check.permissions.length }} of {{ entry.check.permissions_total }} permissions.</p>
                                  </template>
                                  <template v-if="entry.check.findings?.length">
                                    <h4>Worth reading</h4>
                                    <div v-for="(group, groupIndex) in findingGroups(entry.check)" :key="groupIndex" class="jf-trash-check-group">
                                      <p class="jf-trash-check-where">{{ group.label }}</p>
                                      <ul class="jf-trash-check-list">
                                        <li v-for="(finding, findingIndex) in group.findings" :key="findingIndex">
                                          <strong v-if="finding.high" class="jf-trash-check-high">Read this first</strong>
                                          {{ finding.text }}
                                        </li>
                                      </ul>
                                      <p v-if="group.excerpt" class="jf-trash-check-excerpt"><code>{{ group.excerpt }}</code></p>
                                    </div>
                                    <p v-if="entry.check.findings_total > entry.check.findings.length" class="sm-hint jf-trash-check-more">Showing {{ entry.check.findings.length }} of {{ entry.check.findings_total }}.</p>
                                  </template>
                                </div>
                              </details>
                            </div>
                          </td>
                        </tr>
                      </template>
                    </tbody>
                  </table>
                </div>
                <p v-if="onlyReadable && planFilteredEmpty" class="sm-hint jf-trash-check-empty">No skills have something to read.</p>
                <p v-if="nextPlanCount > 0" class="jf-trash-message jf-trash-check-more-entries">
                  <button type="button" class="sm-btn" @click="showMorePlan()">Show {{ nextPlanCount }} more {{ nextPlanCount === 1 ? 'entry' : 'entries' }}</button>
                  <span class="sm-hint">Showing {{ visiblePlanEntries.length }} of {{ filteredPlanEntries.length }}</span>
                </p>
                <label v-if="importForce || planCounts.here" class="jf-trash-replace"><input class="sm-checkbox" type="checkbox" :checked="importForce" :disabled="disabled" @change="replaceInPlan($event.target.checked)">{{ importForce ? 'Replace matching entries with the backup’s copies' : replaceHereLabel }}</label>
                <p v-if="hasReplacements" id="jf-trash-replace-warning" class="sm-hint">Items marked Replace overwrite matching entries. The replaced entries do not go to Trash.</p>
                <div class="jf-trash-backup-buttons">
                  <button type="button" class="sm-btn sm-btn--accent" :disabled="disabled || !hasPlanChanges" :aria-describedby="hasReplacements ? 'jf-trash-replace-warning' : null" @click="$emit('apply')">{{ applyLabel }}</button>
                  <button type="button" class="sm-btn" :disabled="disabled" @click="cancelPlan">Cancel</button>
                </div>
                <p class="sm-hint">Only your Sneck library changes. Agent folders don’t, until you copy skills to them from the Skills table.</p>
              </section>
            </template>
            <p v-if="importError" class="jf-trash-backup-error" role="alert">{{ importError }}</p>
            <div v-if="importResult">
              <p role="status">{{ importResult.summary }}</p>
              <details v-if="importResult.reasons?.length"><summary>Skipped entries</summary>
                <ul><li v-for="(reason, index) in importResult.reasons" :key="index">{{ reason }}</li></ul>
              </details>
            </div>
          </div>
        </section>
        <slot></slot>
      </div>
    </div>`,
  });
});
