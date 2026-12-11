/* Exact-instance operations for the skill library. No inferred targets. */
(function () {
  "use strict";
  const { post, batchPlan } = window.SkillManagerDomain;
  const key = (r) => JSON.stringify([r.name, r.scope, r.physical_path || r.path || ""]);
  const exact = (r) => ({ name: r.name, scope: r.scope, path: r.path || r.physical_path || "", physical_path: r.physical_path || r.path || "" });

  /* Copy states, most specific first; "Different" means it is not the version most copies of that name hold. */
  const STATES = [["on", "On"], ["off", "Off"], ["different", "Different"], ["unreadable", "Can’t read"]];
  const observe = (r) => window.SkillManagerDomain.observeRecord(r);
  const unreadable = (o) => o.malformedDocument || o.linkEscape || o.notAddressable;
  const versionCounts = (records) => {
    const byName = new Map();
    for (const r of records) {
      if (!r.content_hash || unreadable(observe(r))) continue;
      if (!byName.has(r.name)) byName.set(r.name, new Map());
      const counts = byName.get(r.name);
      counts.set(r.content_hash, (counts.get(r.content_hash) || 0) + 1);
    }
    return byName;
  };
  const differs = (r, counts) => {
    if (!r.content_hash || !counts || counts.size < 2) return false;
    const mine = counts.get(r.content_hash);
    return [...counts].some(([hash, n]) => hash !== r.content_hash && n >= mine);
  };
  const copyState = (r, counts) => {
    const o = observe(r);
    if (unreadable(o)) return "unreadable";
    if (o.isDisabled) return "off";
    return differs(r, counts) ? "different" : "on";
  };
  const stateNote = (r) => {
    const o = observe(r);
    if (o.linkEscape) return "Linked outside root";
    if (o.notAddressable) return "Not addressable";
    return o.malformedDocument ? "Document needs review" : "";
  };

  const LibraryTools = {
    props: { records: Array, scopes: Array, catalog: Object, compareEvidence: Function, readCopies: Function, aiAvailable: Boolean },
    emits: ["changed", "catalog-changed", "inspect", "source", "removed", "switched"],
    data() { return { comparing: null, selected: [], cap: 200, busy: false, error: "", result: null, notice: "", operation: "", frozen: [], excluded: [], plan: null, reviewed: null, targets: [], force: false, tags: "", tagOperation: "add", profile: "", profileChoice: "", profileBase: null, opener: null, sequence: 0, query: "", scopeFilter: "all", tagFilter: "", stateFilter: "all" }; },
    computed: {
      copies() {
        const seen = new Map();
        for (const r of this.records || []) if (!seen.has(key(r))) seen.set(key(r), r);
        return [...seen.values()];
      },
      states() {
        const counts = versionCounts(this.copies);
        return new Map(this.copies.map(r => [key(r), copyState(r, counts.get(r.name))]));
      },
      chips() {
        const totals = {};
        for (const state of this.states.values()) totals[state] = (totals[state] || 0) + 1;
        return [{ id: "all", label: "All", count: this.copies.length }, ...STATES.map(([id, label]) => ({ id, label, count: totals[id] || 0 }))];
      },
      rows() {
        const query = this.query.trim().toLowerCase();
        return this.copies.filter(r => this.matchesState(r) && this.matchesQuery(r, query) && this.matchesFilters(r));
      },
      moreOn() { return Number(this.scopeFilter !== "all") + Number(!!this.tagFilter); },
      single() { return this.selectedRows.length === 1 && this.writable(this.selectedRows[0]) ? this.selectedRows[0] : null; },
      dialogTitle() {
        const n = this.plural(this.frozen.length, "copy", "copies");
        return { tags: "Edit tags", profile: "Save selection as profile", enable: `Turn on ${n}?`, disable: `Turn off ${n}?`,
          sync: "Copy to other places", remove: `Move ${n} to Trash?` }[this.operation] || "";
      },
      confirmLabel() {
        const n = this.plural(this.frozen.length, "copy", "copies");
        return { enable: `Turn on ${n}`, disable: `Turn off ${n}`, sync: "Copy to places", remove: "Move to Trash" }[this.operation] || "";
      },
      switching() { return ["enable", "disable", "remove"].includes(this.operation); },
      afterState() { return { enable: ["on", "On"], disable: ["off", "Off"], remove: ["missing", "In Trash"] }[this.operation] || null; },
      profileNames() { return Object.keys(this.catalog?.profiles || {}).sort(); },
      tagOptions() { return [...new Set(Object.values(this.catalog?.tags || {}).flat())].sort(); },
      shown() { return this.rows.slice(0, this.cap); },
      selectedRows() { const ids = new Set(this.selected); return (this.records || []).filter(r => ids.has(key(r))); },
      hidden() { const ids = new Set(this.rows.map(key)); return this.selected.filter(id => !ids.has(id)).length; },
      /* Two selected copies of one skill can be read side by side. */
      comparable() {
        const copies = [...new Map(this.selectedRows.map(r => [key(r), r])).values()];
        return copies.length === 2 && copies[0].name === copies[1].name ? copies.map(exact) : null;
      },
      comparison() { return this.comparing ? this.compareEvidence(this.comparing) : null; },
      writableScopes() { return (this.scopes || []).filter(s => s.writable); },
      syncAmbiguous() { return this.operation === "sync" && new Set(this.frozen.map(r => r.name)).size !== this.frozen.length; },
    },
    watch: { selected() { this.comparing = null; } },
    methods: {
      ...window.SkillsV2Model.scopeMethods,
      compare() {
        this.comparing = this.comparable;
        this.readCopies(this.comparing);
        this.$nextTick(() => this.$el.querySelector(".copy-compare h3")?.focus());
      },
      key,
      readOnly(r) { return window.SkillManagerDomain.observeRecord(r).readOnly; },
      writable(r) { const observed=window.SkillManagerDomain.observeRecord(r);return r.addressable !== false && !observed.linkEscape && !observed.readOnly && this.writableScopes.some(s => s.id === r.scope); },
      selectable(r) {return window.SkillsV2Model.validName(r.name);},
      stateOf(r) { return this.states.get(key(r)) || "unknown"; },
      stateNote,
      markOf(r) { return window.SkillsV2Model.agentMark(r.scope, this.scopeLabel(r.scope)).mark; },
      folder(r) { return window.SkillsV2Model.homePath(r.physical_path || r.path || ""); },
      matchesState(r) { return this.stateFilter === "all" || this.stateOf(r) === this.stateFilter; },
      matchesQuery(r, query) {
        return !query || [r.name, this.scopeLabel(r.scope), ...this.tagsFor(r)].some(text => String(text).toLowerCase().includes(query));
      },
      matchesFilters(r) {
        if (this.scopeFilter !== "all" && r.scope !== this.scopeFilter) return false;
        if (this.tagFilter === "__untagged") return !this.tagsFor(r).length;
        return !this.tagFilter || this.tagsFor(r).includes(this.tagFilter.slice(4));
      },
      tagsFor(r) {
        const tags = this.catalog?.tags?.[r.name];
        return Array.isArray(tags) ? tags : [];
      },
      selectShown() { this.selected = [...new Set([...this.selected, ...this.shown.filter(r=>this.selectable(r)&&this.writable(r)).map(key)])]; },
      begin(operation) {
        this.opener = document.activeElement; this.operation = operation; this.error = ""; this.plan = null; this.reviewed = null;
        if (operation === "profile") { this.profile = ""; this.profileChoice = ""; this.profileBase = null; }
        const metadata=["tags","profile"].includes(operation);
        this.frozen = this.selectedRows.filter(metadata?this.selectable:this.writable).map(exact);
        this.excluded=metadata?[]:this.selectedRows.filter(r=>!this.writable(r)).map(exact);this.targets = []; this.force = false;
        this.$nextTick(() => this.$refs.review.showModal());
        if (["enable", "disable", "remove"].includes(operation)) this.preview();
      },
      close() { if (!this.busy) { ++this.sequence; this.$refs.review.close(); } },
      restoreFocus() { if (this.opener?.isConnected) this.opener.focus(); },
      invalidate() { this.plan = null; this.reviewed = null; this.error = ""; },
      async preview() {
        if (this.busy || !this.frozen.length || this.syncAmbiguous) return;
        const seq = ++this.sequence;
        this.busy = true; this.error = ""; this.plan = null;
        const payload = { operation: this.operation, targets: this.frozen.map(r => ({...r})), to_scopes: [...this.targets], force: this.force };
        try { const reviewed = await batchPlan(payload); if (seq === this.sequence) { this.plan = reviewed.plan; this.reviewed = reviewed; } }
        catch (e) { if (seq === this.sequence) this.error = e.message; }
        finally { if (seq === this.sequence) this.busy = false; }
      },
      /* Results are in the order of the reviewed copies. Undo must leave a copy
       * that was already on or off as it was. */
      offerUndo(results) {
        if (this.operation === "remove") return this.$emit("removed", results.filter(r => r.trash_path));
        const copies = this.frozen.filter((_, i) => results[i]?.status === "ok" && results[i].result !== "already-set");
        if (["enable", "disable"].includes(this.operation) && copies.length) this.$emit("switched", { operation: this.operation, copies });
      },
      async execute() {
        if (this.busy || !this.plan?.plan_id || !this.reviewed) return;
        this.busy = true; this.error = "";
        try {
          this.result = await this.reviewed.execute();
          this.offerUndo(this.result.results || []);
          this.selected = []; this.$refs.review.close(); this.$emit("changed");
        } catch (e) { this.error = e.message; this.plan = null; this.reviewed = null; }
        finally { this.busy = false; }
      },
      async updateTags() {
        if (this.busy || !this.tags.trim()) return;
        this.busy = true; this.error = "";
        try { const catalog = await post("/api/catalog/tags", { names: [...new Set(this.frozen.map(r => r.name))], operation: this.tagOperation, tags: this.tags.split(",").map(t => t.trim()).filter(Boolean) }); this.notice=`Tags updated for ${this.plural(new Set(this.frozen.map(r=>r.name)).size, "skill")}.`;this.$refs.review.close(); this.$emit("catalog-changed", catalog); }
        catch (e) { this.error = e.message; } finally { this.busy = false; }
      },
      chooseProfile() {
        const previous = this.catalog?.profiles?.[this.profileChoice];
        this.profileBase = previous ? JSON.parse(JSON.stringify(previous)) : null;
        this.error = "";
      },
      async saveProfile() {
        const name = this.profileChoice || this.profile.trim(), previous = this.profileBase;
        if (this.busy || !name || (this.profileChoice && !previous)) return;
        if (!this.profileChoice && Object.prototype.hasOwnProperty.call(this.catalog?.profiles || {}, name)) {
          this.error = `A profile named ${name} already exists. Choose it from the list to add to it.`; return;
        }
        this.busy = true; this.error = "";
        const payload = { ...(previous || {}), name, expected_profile: previous,
          skills: [...new Set([...(previous?.skills || []), ...this.frozen.map(r => r.name)])],
          targets: [...new Set([...(previous?.targets || []), ...this.frozen.map(r => r.scope)])] };
        try { const catalog = await post("/api/catalog/profiles", payload); this.notice = `Selection saved to ${name}.`; this.$refs.review.close(); this.$emit("catalog-changed", catalog); }
        catch (e) { this.error = e.message; } finally { this.busy = false; }
      },
    },
    template: `
      <section class="v2-instances" aria-label="Skill copies">
        <div class="copies-filters">
          <div class="tp-chips" role="group" aria-label="Show copies"><button type="button" v-for="chip in chips" :key="chip.id" :aria-pressed="stateFilter===chip.id ? 'true' : 'false'" @click="stateFilter=chip.id">{{chip.label}} <b>{{chip.count}}</b></button></div>
          <input class="field copies-query" type="search" v-model="query" autocomplete="off" aria-label="Filter by name, agent or tag" placeholder="Filter by name, agent or tag">
        </div>
        <details class="tp-more"><summary>More filters<span v-if="moreOn" class="tp-count"> · {{moreOn}} on</span></summary><div class="instance-filters"><label>Location<select class="field" v-model="scopeFilter"><option value="all">All locations</option><option v-for="scope in scopes" :key="scope.id" :value="scope.id">{{scopeLabel(scope.id)}}</option></select></label><label>Tag<select aria-label="Tag" class="field" v-model="tagFilter"><option value="">All tags</option><option value="__untagged">Untagged</option><option v-for="tag in tagOptions" :key="tag" :value="'tag:' + tag">{{tag}}</option></select></label></div></details>
        <p class="state-note" v-if="notice" role="status">{{notice}}</p>
        <copy-comparison v-if="comparison" :evidence="comparison" from-label="First copy" to-label="Second copy" :reload="() => readCopies(comparing, true)" :ai-available="aiAvailable"></copy-comparison>
        <div class="instance-results card" v-if="result" role="status"><h2 class="h2">Batch results</h2><p>{{ result.partial || result.partial_failure ? 'Some targets failed. Successful changes remain in place.' : 'The operation finished. Review each target below.' }}</p><ul><li v-for="(r,i) in result.results || []" :key="i"><b>{{ r.name || r.target?.name }} · {{ r.scope || r.target?.scope }}</b> — {{ r.result === 'already-set' ? 'Already set; no change' : r.status }}<span v-if="r.error"> · {{ r.error }}</span><span v-if="r.result && r.result !== 'already-set'"> · {{ typeof r.result === 'string' ? r.result : JSON.stringify(r.result) }}</span></li></ul><button type="button" class="sm-btn" @click="result=null">Dismiss results</button></div>
        <table v-if="rows.length" class="tp-table tp-boxed copies-table" role="table" aria-label="Copies on disk">
          <thead role="rowgroup"><tr role="row"><th role="columnheader" scope="col"><span class="sr-only">Select</span></th><th role="columnheader" scope="col">Skill</th><th role="columnheader" scope="col">Agent</th><th role="columnheader" scope="col">Folder</th><th role="columnheader" scope="col">State</th><th role="columnheader" scope="col">Tags</th></tr></thead>
          <tbody role="rowgroup"><tr role="row" :class="['instance-row', {'is-selected': selected.includes(key(r))}]" v-for="r in shown" :key="key(r)">
            <td role="cell" class="copies-pick"><label><input type="checkbox" :value="key(r)" v-model="selected" :disabled="!selectable(r) || !writable(r)" :aria-label="'Select ' + r.name + ' in ' + scopeLabel(r.scope)"></label></td>
            <td role="cell" class="copies-skill"><button type="button" class="copies-name" :aria-label="'Open ' + r.name + ' in ' + scopeLabel(r.scope)" @click="$emit('inspect',r)">{{r.name}}</button></td>
            <td role="cell" class="copies-agent"><span class="agm" :data-a="markOf(r)" aria-hidden="true"></span> {{scopeLabel(r.scope)}}</td>
            <td role="cell" class="copies-folder"><code>{{folder(r)}}</code><small v-if="readOnly(r)">linked copy is read-only</small><small v-else-if="!writable(r)">file writes unavailable</small></td>
            <td role="cell" class="copies-state"><jf-status :status="stateOf(r)"></jf-status><small v-if="stateNote(r)">{{stateNote(r)}}</small></td>
            <td role="cell" class="copies-tags"><span class="instance-tags"><span v-for="tag in tagsFor(r)" :key="tag">{{tag}}</span></span></td>
          </tr></tbody>
        </table>
        <p class="state-note" v-if="!rows.length">No exact copies match these filters.</p>
        <div class="instance-bar"><span>Showing {{shown.length}} of {{plural(copies.length,'copy','copies')}}. Your selection is kept while you filter.</span><button type="button" class="tp-link" v-if="shown.length" @click="selectShown">Select shown copies</button></div>
        <button type="button" class="sm-btn" v-if="rows.length>shown.length" @click="cap+=200">Show {{Math.min(200,rows.length-shown.length)}} more copies</button>
        <div class="copies-bar" v-if="selected.length" role="region" aria-label="Selected copies">
          <p><b>{{ plural(selected.length, 'copy', 'copies') }} selected</b><span v-if="hidden"> · {{ hidden }} hidden by filters</span></p>
          <button type="button" class="sm-btn" @click="begin('enable')">Turn on</button>
          <button type="button" class="sm-btn sm-btn--accent" @click="begin('disable')">Turn off…</button>
          <button type="button" class="sm-btn" @click="begin('sync')">Copy to…</button>
          <button type="button" class="sm-btn" @click="begin('tags')">Tags…</button>
          <button type="button" class="sm-btn" @click="begin('remove')">Move to Trash…</button>
          <button type="button" class="sm-btn" @click="begin('profile')">Save as profile…</button>
          <button type="button" class="sm-btn" v-if="comparable" @click="compare">Compare</button>
          <button type="button" class="sm-btn" v-if="single" @click="$emit('source',single)">Review update</button>
          <button type="button" class="sm-btn copies-clear" @click="selected=[]">Clear</button>
        </div>
        <dialog class="instance-dialog" ref="review" aria-labelledby="instance-review-title" @cancel.prevent="close" @close="restoreFocus"><h2 id="instance-review-title" class="h2">{{dialogTitle}}</h2><p class="tp-fine">{{plural(frozen.length, 'exact copy', 'exact copies')}} · {{plural(new Set(frozen.map(r=>r.name)).size, 'skill name')}}</p><p v-if="syncAmbiguous" role="alert" class="state-note err">Select one source copy per skill name before syncing. Multiple selected sources could disagree.</p>
          <div class="instance-targets" tabindex="0" role="group" aria-label="Selected skill copies"><table class="tp-table" role="table" aria-label="Copies and what changes">
            <thead role="rowgroup"><tr role="row"><th role="columnheader" scope="col">Copy</th><th role="columnheader" scope="col">Now</th><th v-if="afterState" role="columnheader" scope="col">After</th></tr></thead>
            <tbody role="rowgroup"><tr role="row" v-for="r in frozen" :key="key(r)"><td role="cell"><b>{{r.name}}</b> · {{scopeLabel(r.scope)}}<code>{{folder(r)}}</code></td><td role="cell"><jf-status :status="stateOf(r)"></jf-status></td><td v-if="afterState" role="cell"><jf-status :status="afterState[0]" :label="afterState[1]"></jf-status></td></tr></tbody>
          </table></div>
          <p v-if="operation==='disable'">Nothing else changes. The folders stay where they are: turning a copy off renames its SKILL.md so the agent skips it.</p>
          <p v-if="operation==='enable'">Nothing else changes. Turning a copy on renames its file back to SKILL.md so the agent reads it.</p>
          <p v-if="operation==='remove'">Each copy moves to that agent's own trash folder. You can restore it from Trash &amp; backups while the copy is still there, and the result toast offers Undo.</p>
          <template v-if="operation==='sync'"><fieldset><legend>Copy to these places</legend><label v-for="s in writableScopes" :key="s.id"><input type="checkbox" v-model="targets" :value="s.id" :disabled="busy" @change="invalidate">{{scopeLabel(s.id)}}</label></fieldset><label><input type="checkbox" v-model="force" :disabled="busy" @change="invalidate">Overwrite existing copies</label><button type="button" class="sm-btn" :disabled="busy || !targets.length || syncAmbiguous" @click="preview">Review places</button></template>
          <template v-if="operation==='tags'"><p>Tags apply to every copy of these skills. They're stored in Jackfield, not in the skill files.</p><label>Operation<select class="field" v-model="tagOperation"><option value="add">Add</option><option value="remove">Remove</option></select></label><label>Tags, separated by commas<input class="field" v-model="tags"></label></template>
          <template v-if="operation==='profile'"><p>Add selected names and locations to a profile. Saving does not change skill files.</p><label>Choose a profile<select aria-label="Choose a profile" class="field" v-model="profileChoice" @change="chooseProfile"><option value="">Create a new profile</option><option v-for="name in profileNames" :key="name" :value="name">{{name}}</option></select></label><label v-if="!profileChoice">Profile name<input class="field" v-model="profile"></label></template>
          <p class="state-note" v-if="excluded.length">{{plural(excluded.length, 'selected copy', 'selected copies')}} {{excluded.length === 1 ? 'is' : 'are'}} excluded because file writes are unavailable. Tags and profile metadata can still be changed for those names.</p><ul class="instance-targets" v-if="excluded.length"><li v-for="r in excluded" :key="key(r)">{{r.name}} · {{scopeLabel(r.scope)}}<code>{{r.physical_path}}</code></li></ul><p class="state-note" v-if="!frozen.length">No selected copies support this operation.</p>
          <p class="state-note" v-if="busy" role="status">Working…</p><p class="state-note err" v-if="error" role="alert">{{error}}</p><button type="button" class="sm-btn" v-if="!plan && frozen.length && !busy && switching" @click="preview">Review again</button><p class="tp-fine" v-if="plan">{{plural(plan.target_count, 'copy', 'copies')}} reviewed. The selected copies, places and options are fixed for this review, but file contents may change before you apply it. Each place can succeed or fail independently.</p>
          <div class="instance-actions"><button type="button" class="sm-btn" :disabled="busy" @click="close">Cancel</button><button type="button" v-if="operation==='tags'" class="sm-btn sm-btn--dark" :disabled="busy||!tags.trim()" @click="updateTags">Update tags</button><button type="button" v-else-if="operation==='profile'" class="sm-btn sm-btn--dark" :disabled="busy||(!profileChoice && !profile.trim())" @click="saveProfile">Save profile</button><button type="button" v-else class="sm-btn sm-btn--dark" :disabled="busy||!plan?.plan_id" @click="execute">{{confirmLabel}}</button></div>
          <p class="tp-fine instance-esc">Esc cancels.<template v-if="switching"> You can undo afterwards.</template></p>
        </dialog>
      </section>`,
  };
  window.Jackfield.register((app) => {
    app.component("library-tools", LibraryTools);
  });
})();
