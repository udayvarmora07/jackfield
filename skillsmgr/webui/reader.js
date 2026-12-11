/* The skill reader and the document-body cache, skill history and snapshots, sync of differing copies. */
"use strict";

(function () {
const Domain = window.SkillManagerDomain;
const Model = window.SkillsV2Model;
const Jack = window.Jackfield;
const { api, post, enc } = Domain;
const Router = Jack.router;
const { markRaw } = Vue;
const { join, homePath, BROKEN_WHY, documentPreview, renderDoc, stripFrontmatter, testSummary } = Model;
const { TABLE_WORDS, tableChoice, tableKey, columnScopes, tableWritable, tableSource } = Jack.table;

/* Document reads an explicit Retry has replaced. A superseded read may still
 * settle, but it was issued before the retry and must not report its outcome. */
const SUPERSEDED_READS = new WeakSet();
Jack.feature({
  data() {
    return { historyGen: 0, readCopyPath: "", readCopyScope: "", readCopyName: "", skillHistoryError: "", skillHistory: [],
      bodies: {}, bodyInflight: {}, bodyErrors: {}, highlight: true, compareWith: "", leadOpen: false,
      readerResult: null, readerGeneration: 0, readerSnapshots: [], readerSnapshotsError: "", readerSnapshotsGeneration: 0,
      readerEvals: null, readerEvalsGeneration: 0, readerSize: null, readerRisk: null };
  },
  computed: {
    /* A description longer than about four reader lines is folded so the
     * document itself starts above the fold on a 768px-tall laptop. */
    leadLong() { return (this.refCopy?.description || this.skill?.description || "").length > 360; },
    skill() { return this.m && this.route.page === "skill" ? this.m.byName.get(this.route.name) || null : null; },
    readerCompareCopies() {
      const hash = this.refCopy?.hash;
      return hash ? this.skill.copies.filter((copy) => copy.hash && copy.hash !== hash) : [];
    },
    cmp() {
      return this.readerCompareCopies.find((c) => this.bodyKey(c) === this.compareWith) || this.readerCompareCopies[0] || null;
    },
    readerComparisonTarget() {
      if (!this.skill || this.skill.ref.ambiguous || !this.refCopy || !this.cmp) return null;
      const selected = [this.bodyKey(this.refCopy), this.bodyKey(this.cmp)];
      const scopes = [this.refCopy.scope, this.cmp.scope];
      for (const agent of this.tableColumns) {
        if (!columnScopes(agent).some((scope) => scopes.includes(scope))) continue;
        const choice = tableChoice(this.skill, agent, this.tableColumns);
        if (choice.status !== "different" || !choice.source || !choice.copy || !choice.writable ||
            !tableWritable(choice.copy) || !this.canReplaceTableCopies([choice.copy])) continue;
        const pair = [this.bodyKey(choice.source), this.bodyKey(choice.copy)];
        if (selected.includes(pair[0]) && selected.includes(pair[1])) return agent;
      }
      return null;
    },
    refCopy() {
      const s = this.skill;
      if (!s) return null;
      const { copyScope, copyPath } = this.route;
      if (copyScope && copyPath) {
        return s.copies.find((copy) => copy.scope === copyScope && copy.path === copyPath) || null;
      }
      if (this.readCopyName === s.name && this.readCopyScope) {
        return s.copies.find(c => c.scope === this.readCopyScope && c.path === this.readCopyPath) || null;
      }
      return s.ref.holders[0] || s.primary;
    },
    readerPlaces() {
      if (!this.skill) return [];
      return this.tableColumns.map((agent) => {
        const key = tableKey(this.skill.name, agent.id);
        const status = this.tableWorking.includes(key) ? "working" : Model.squareStatus(this.skill, agent, null, this.tableColumns);
        return { ...agent, path: this.homeTail(agent.path), status, label: TABLE_WORDS[status], selected: this.route.selected === key };
      });
    },
    readerVerdict() { return this.skill ? Model.rowVerdict(this.skill, this.tableColumns) : ""; },
    readerNativeCopies() { return this.skill?.copies.filter((copy) => copy.record.native_state) || []; },
    readerTrashCopies() {
      if (!this.skill) return [];
      const counts = new Map();
      for (const copy of this.skill.squareCopies) counts.set(copy.scope, (counts.get(copy.scope) || 0) + 1);
      return this.skill.copies.filter((copy) => tableWritable(copy) && this.agentOf(copy.scope).writable &&
        counts.get(copy.scope) === 1);
    },
    readerUniqueScope() {
      const c = this.refCopy;
      return !!c && this.skill.squareCopies.filter((copy) => copy.scope === c.scope).length === 1;
    },
    readerKey() {
      const copy = this.refCopy;
      return !this.route.screen && this.bodyFetchable(copy) && copy.path && copy.hash
        ? JSON.stringify([this.bodyKey(copy), copy.record.path, copy.record.disabled]) : "";
    },
    readerChecks() {
      return this.readerSizeKey && this.readerRisk?.key === this.readerSizeKey ? this.readerRisk : null;
    },
    /* "Nothing found" is only said when every listed file was read. */
    readerRiskVerdict() {
      const checks = this.readerChecks;
      if (checks?.findings?.some((finding) => finding.severity !== "low")) return { tone: "bad", text: "Risky" };
      if (checks?.total) return { tone: "warn", text: "Worth a look" };
      return checks?.unread === 0 ? { tone: "ok", text: "Nothing risky found" } : { tone: "warn", text: "Partly checked" };
    },
    readerView() {
      return this.readerResult?.key === this.readerKey ? this.readerResult?.document : null;
    },
    readerError() {
      return this.readerResult?.key === this.readerKey ? this.readerResult?.error || "" : "";
    },
    readerFileName() {
      return this.readerView?.filename || (this.refCopy?.record.disabled ? "SKILL.md.disabled" : "SKILL.md");
    },
    /* The estimate is asked by name and scope, so it is only shown when that names this one copy.
     * A project copy is left out: the request cannot say which project it means. */
    readerSizeKey() {
      return this.readerUniqueScope && this.agentOf(this.refCopy.scope).kind !== "project" ? this.readerKey : "";
    },
    readerTokens() {
      return this.readerSizeKey && this.readerSize?.key === this.readerSizeKey ? this.readerSize.tokens : null;
    },
    readerDifference() {
      const names = this.readerPlaces.filter((place) => place.status === "different").map((place) => place.name);
      if (!names.length) return `The document differs from ${this.agentOf(this.cmp.scope).name}’s copy.`;
      return `${join(names)} ${names.length === 1 ? "has its own version" : "have their own versions"}.`;
    },
    /* Test cases and results belong to library skills, as the eval runner does. */
    readerEvalsKey() {
      return this.aiOnSkillPage && this.refCopy.scope === "global" ? this.bodyKey(this.refCopy) : "";
    },
    readerTests() { return this.readerEvals && this.readerEvals.key === this.readerEvalsKey ? this.readerEvals : null; },
    readerSnapshotsKey() {
      const c = this.refCopy;
      return !this.route.screen && this.readerUniqueScope && this.bodyFetchable(c) && !c.readOnly
        ? this.bodyKey(c) : "";
    },
    docHtml() {
      const s = this.skill;
      if (!s) return "";
      const text = this.readerView?.body ?? stripFrontmatter(this.bodyOf(this.refCopy));
      let marks = new Set();
      if (this.cmp && this.highlight && this.bodyReady(this.cmp)) {
        const theirs = new Set(stripFrontmatter(this.bodyOf(this.cmp)).split("\n").map((l) => l.trim()));
        marks = new Set(text.split("\n").map((l) => l.trim()).filter((l) => l && !theirs.has(l)));
      }
      return renderDoc(text, marks);
    },
    /* A copy this tool never reads (a link it refuses to follow, or a folder
     * name it cannot address) is not "still loading": it is unreadable here,
     * and the reader says why instead of waiting forever. */
    docPending() {
      if (this.readerKey) return !this.readerView && !this.readerError;
      const copy = this.refCopy;
      return !!this.skill && this.bodyFetchable(copy) && !this.bodyReady(copy) && !this.bodyErrorOf(copy);
    },
    docWhy() {
      const c = this.refCopy;
      if (!c && (this.route.copyScope || (this.readCopyName === this.skill?.name && this.readCopyScope))) {
        return { title: "Selected copy is no longer listed", text: "Refresh files or choose another copy using Read copy.", missing: true };
      }
      if (!c || this.bodyFetchable(c)) return null;
      const why = BROKEN_WHY[c.kind];
      return why ? { title: why[0], text: why[1] } : { title: "Not readable here", text: "" };
    },
    docError() { return this.readerKey ? this.readerError : this.bodyErrorOf(this.refCopy); },
    shareTargets() {
      if (!this.skill || !this.m || !this.readerUniqueScope || !tableSource(this.refCopy)) return [];
      const have = new Set(this.skill.copies.map((c) => c.scope));
      return this.m.agents.filter((a) => !a.library && a.writable && !have.has(a.id));
    },
    brokenText() { const b = this.skill && this.skill.broken[0]; return b ? (BROKEN_WHY[b.kind] || BROKEN_WHY.invalid)[1] : ""; },
    brokenAction() { const p = this.m && this.skill ? this.m.problems.find((x) => x.id === "bad:" + this.skill.name) : null; return p ? p.action : "Show me how"; },
  },
  watch: {
    "route.name"() { this.readerReviewOpener = null; this.compareWith = ""; this.leadOpen = false; this.loadSkillHistory(); this.primeBodies(); },
    "route.page"() { this.readerReviewOpener = null; },
    "route.selected"(value) {
      if (this.readerReviewOpener && value !== this.readerReviewOpener.selection) this.readerReviewOpener = null;
    },
    readerKey() { this.loadReaderView(); },
    readerSnapshotsKey() { this.loadReaderSnapshots(); },
    readerSizeKey() { this.loadReaderSize(); this.loadReaderRisk(); },
    readerEvalsKey() { this.loadReaderEvals(); },
    /* A run in the side panel saves a new result. */
    aiPanel(tool) { if (!tool) this.loadReaderEvals(); },
    skill(s) { if (!s && this.edit) this.edit = null; if (s) this.ensureBodies(s.copies); },
    /* Add to another agent: look up the free facts for each agent as it is ticked, and
     * close the AI drawer if the agent it explains is unticked. */
    "dialog.chosen": {
      deep: true,
      handler() {
        const d = this.dialog;
        if (!d?.share) return;
        if (d.aiDrawer?.agent && !d.chosen.includes(d.aiDrawer.agent)) this.closeAiDrawer();
        this.loadShareFacts(d);
      },
    },
  },
  methods: {
    readerCopyValue(copy) { return copy ? JSON.stringify([copy.scope, copy.path]) : ""; },
    readerRouteOptions() {
      const { file, copyScope, copyPath } = this.route;
      return { view: file ? "file" : "", scope: copyScope, copy: copyPath };
    },
    readerWhyHref() { return Router.skillHref(this.skill.name, "why", this.readerRouteOptions()); },
    readerHref() { return Router.skillHref(this.route.name, "", this.readerRouteOptions()); },
    chooseReaderCopy(value) {
      const chosen = this.skill.copies.find((copy) => this.readerCopyValue(copy) === value);
      if (!chosen) return;
      this.compareWith = "";
      this.leadOpen = false;
      const href = Router.skillHref(this.skill.name, "", { ...this.readerRouteOptions(), scope: chosen.scope,
        copy: chosen.path, sel: this.route.selected });
      Router.replace(href);
      this.route = Router.parseRoute(href);
    },
    showReaderFile(file) {
      const href = Router.skillHref(this.skill.name, "", { ...this.readerRouteOptions(), view: file ? "file" : "", sel: this.route.selected });
      Router.replace(href);
      this.route = Router.parseRoute(href);
    },
    closeReaderSquare() {
      const place = this.tableSelection?.agent, name = this.route.name;
      const review = this.readerReviewOpener;
      const restoreReview = review && this.route.page === "skill" && this.route.name === review.name &&
        this.route.selected === review.selection;
      this.tableClose();
      this.$nextTick(() => {
        if (this.route.page !== "skill" || this.route.name !== name || this.route.selected) return;
        if (restoreReview && this.readerComparisonTarget?.id === place && this.bodyKey(this.refCopy) === review.ref &&
            this.bodyKey(this.cmp) === review.cmp && review.element?.isConnected && !review.element.disabled) {
          review.element.focus({ preventScroll: true });
          return;
        }
        const opener = [...this.$refs.readerPlaces?.querySelectorAll("[data-place]") || []]
          .find((element) => element.dataset.place === place);
        opener?.querySelector("button")?.focus();
      });
    },

    async loadReaderView() {
      const gen = ++this.readerGeneration;
      const key = this.readerKey;
      this.readerResult = null;
      if (!key) return;
      const { name, scope, hash, path, record } = this.refCopy;
      const query = new URLSearchParams({ scope, view: "reader", target_path: record.path || path });
      try {
        const document = await api(`/api/skills/${enc(name)}?${query}`);
        if (document.path !== path || document.content_hash !== hash) {
          throw new Error("The file changed since it was checked. Refresh files and try again.");
        }
        if (gen === this.readerGeneration) this.readerResult = { key, document };
      } catch (error) {
        if (gen === this.readerGeneration) this.readerResult = { key, error: this.friendly(error.message) };
      }
    },
    async refreshReaderView() {
      const key = this.readerKey;
      await this.refresh();
      if (key && key === this.readerKey) await this.loadReaderView();
    },
    readerListingSpace(listing) {
      if (listing.listing === "hidden") return "It takes none of the estimated skill list space.";
      if (!(listing.budget_chars > 0)) return "The Claude Code skill list estimate is unavailable.";
      const percent = 100 * listing.entry_chars / listing.budget_chars;
      const what = listing.listing === "name-only" ? "Only its name is listed, taking" : "Its description takes";
      const amount = percent < 0.1 ? "less than 0.1%" : `about ${this.fmt(Number(percent.toFixed(1)))}%`;
      return `${what} ${amount} of the estimated skill list space.`;
    },
    /* The local risk scan only: no model is asked and nothing leaves this computer. */
    async loadReaderRisk() {
      const key = this.readerSizeKey;
      if (!key) return;
      const { name, scope } = this.refCopy;
      let risk;
      try {
        const answer = await post("/api/ai/explain-findings", { scope, name, local_only: true });
        risk = { key, findings: answer.findings, total: answer.findings_total, unread: answer.files_unread };
      } catch { risk = { key, failed: true }; }
      if (key === this.readerSizeKey) this.readerRisk = risk;
    },
    async loadReaderSize() {
      const key = this.readerSizeKey;
      if (!key) return;
      const { name, scope } = this.refCopy;
      let tokens = null;
      try { tokens = (await api("/api/tokens?name=" + enc(name) + "&scope=" + enc(scope))).tokens ?? null; }
      catch { /* The card simply leaves the token sentence out. */ }
      if (key === this.readerSizeKey) this.readerSize = { key, tokens };
    },
    /* "22 Nov", with the year once it is not this one. */
    shortDate(value) {
      const date = new Date(value);
      if (Number.isNaN(date.getTime())) return String(value || "Date unavailable");
      const options = { day: "numeric", month: "short" };
      if (date.getFullYear() !== new Date().getFullYear()) options.year = "numeric";
      return Domain.formatDate(date, this.formatLocale, options);
    },

    async loadReaderEvals() {
      const gen = ++this.readerEvalsGeneration;
      const key = this.readerEvalsKey;
      if (!key) { this.readerEvals = null; return; }
      try {
        const answer = await post("/api/validate", { name: this.refCopy.name, scope: "global", evals: true });
        if (gen === this.readerEvalsGeneration) this.readerEvals = { key, summary: testSummary(answer.evals) };
      } catch (error) {
        if (gen === this.readerEvalsGeneration) this.readerEvals = { key, error: this.friendly(error.message) };
      }
    },

    async loadReaderSnapshots() {
      const gen = ++this.readerSnapshotsGeneration;
      this.readerSnapshots = [];
      this.readerSnapshotsError = "";
      if (!this.readerSnapshotsKey) return;
      const { name, scope } = this.refCopy;
      try {
        const snapshots = await this.snapshotIds(name, scope);
        if (gen === this.readerSnapshotsGeneration) this.readerSnapshots = snapshots;
      } catch (error) {
        if (gen === this.readerSnapshotsGeneration) this.readerSnapshotsError = this.friendly(error.message);
      }
    },

    /* ----- loading ----- */
    async loadSkillHistory() {
      const gen = ++this.historyGen;
      this.skillHistory = [];this.skillHistoryError="";
      if (this.route.page !== "skill" || this.route.screen) return;
      const name = this.route.name;
      try {
        const rows = await api("/api/history?limit=20&name=" + enc(name));
        if (gen === this.historyGen) this.skillHistory = (Array.isArray(rows) ? rows : []).slice(0, 3);
      } catch (e) { if (gen === this.historyGen) this.skillHistoryError=this.friendly(e.message); }
    },
    /* ----- documents (fetched only where a view needs one) -----
     * The list request omits document bodies; this fetches one lazily. The
     * cache key includes the observed content hash, so a changed document
     * always refetches, and two callers asking for the same copy share one
     * request. A body is never assumed loaded: `bodyLoaded` tells an empty
     * document from one that has not been read yet. */
    bodyKey(c) { return JSON.stringify([c?.scope, c?.name, c?.path, c?.hash]); },
    /* `key in` goes through the reactive proxy's tracked `has` trap;
     * Object.prototype.hasOwnProperty.call does not, so a computed that read
     * it never re-ran when the body arrived (Edit stayed disabled). */
    bodyReady(c) { if (!c) return false; return !!c.bodyLoaded || this.bodyKey(c) in this.bodies; },
    bodyOf(c) { if (!c) return ""; if (c.bodyLoaded) return c.body || ""; const key = this.bodyKey(c); return key in this.bodies ? this.bodies[key] : ""; },
    bodyErrorOf(c) { return c ? this.bodyErrors[this.bodyKey(c)] || "" : ""; },
    applyBody(c, body) { c.body = body; c.bodyLoaded = true; this.bodyErrors[this.bodyKey(c)] = ""; },
    /* The one predicate for "this tool can read this copy's document at all".
     * A linked entry is deliberately not followed and a folder name that is
     * not a valid skill name cannot be addressed, so neither is requested. */
    bodyFetchable(c) {
      return !!(c && c.name && c.scope && c.state !== "link" && (!c.record || c.record.addressable !== false));
    },
    /* A recursive scope can hold two instances of one name; a name-addressed
     * read would then serve one document to both copies. The pair key is what
     * those two share. */
    bodyPairKey(c) { return `${c && c.scope ? c.scope : ""}\u0000${(c && c.name) || ""}`; },
    modelCopies() { return this.m ? this.m.skills.reduce((all, s) => all.concat(s.copies), []) : []; },
    /* (scope, name) → the copies the current model holds for that pair. The
     * record's own `duplicated` state is not used: in the merged view it is
     * raised for one skill held by several agents, which is ordinary and is
     * still read exactly by name. */
    bodyPairs(copies) {
      const pairs = new Map();
      const add = (c) => {
        if (!c || !c.name || !c.scope) return;
        const key = this.bodyPairKey(c);
        const held = pairs.get(key);
        if (!held) pairs.set(key, [c]); else if (held.indexOf(c) < 0) held.push(c);
      };
      const pool = this.modelCopies();
      for (const c of (pool.length ? pool : (Array.isArray(copies) ? copies : [copies]))) add(c);
      return pairs;
    },
    bodyDuplicated(c, pairs) {
      const held = c && pairs ? pairs.get(this.bodyPairKey(c)) : null;
      return !!(held && held.length > 1);
    },
    pairCopies(c) {
      const mine = this.modelCopies().filter((x) => this.bodyPairKey(x) === this.bodyPairKey(c));
      return mine.length ? mine : [c];
    },
    /* Rows from one scoped list read, keyed by the physical path that tells
     * the copies apart. A name-addressed read cannot make that distinction. */
    bodiesByPath(c, rows) {
      const byPath = new Map();
      for (const r of rows) {
        if (!r || String(r.name) !== String(c.name)) continue;
        if (r.scope && c.scope && String(r.scope) !== String(c.scope)) continue;
        const path = r.physical_path || r.path || "";
        if (path && typeof r.body === "string") byPath.set(path, r.body);
      }
      return byPath;
    },
    /* `fresh` (an explicit Retry) never joins a read already in flight: that read
     * was issued before the retry and may be answering for a failure the user
     * has since fixed. The replaced read is marked superseded so it is ignored. */
    replaceBodyRead(flightKey, fresh) {
      const request = this.bodyInflight[flightKey];
      if (!request || !fresh) return request;
      SUPERSEDED_READS.add(request);
      delete this.bodyInflight[flightKey];
      return undefined;
    },
    duplicateBodyMap(c, fresh = false) {
      const flightKey = "list\u0000" + this.bodyPairKey(c);
      let request = this.replaceBodyRead(flightKey, fresh);
      if (!request) {
        request = api(`/api/skills?scope=${enc(c.scope)}&q=${enc(c.name)}`, { fresh })
          .then((rows) => this.bodiesByPath(c, Array.isArray(rows) ? rows : []));
        this.bodyInflight[flightKey] = request;
        request.then((byPath) => {
          if (this.bodyInflight[flightKey] !== request) return;
          for (const sibling of this.pairCopies(c)) {
            const body = byPath.get(sibling.path);
            if (typeof body === "string") this.applyBody(sibling, body);
          }
        }).catch(() => { /* the caller reports the failure next to its own view */ })
          .finally(() => { if (this.bodyInflight[flightKey] === request) delete this.bodyInflight[flightKey]; });
      }
      return request;
    },
    namedBody(c, fresh = false) {
      const key = this.bodyKey(c);
      let request = this.replaceBodyRead(key, fresh);
      if (!request) {
        request = api(`/api/skills/${enc(c.name)}?scope=${enc(c.scope)}`, { fresh })
          .then((record) => {
            const path = record?.link_followed ? record.linked_to : record?.physical_path || record?.path;
            if (path && c.path && path !== c.path) throw new Error("The copy moved. Refresh files to find its current folder.");
            if (record?.content_hash && c.hash && record.content_hash !== c.hash) throw new Error("The file changed. Refresh files to read the current version.");
            if (record?.decode_error || typeof record?.body !== "string") throw new Error("The document could not be read.");
            return record.body;
          });
        this.bodyInflight[key] = request;
        request.then((body) => {
          if (this.bodyInflight[key] === request) { this.bodies[key] = body; delete this.bodyErrors[key]; }
        })
          .catch(() => { /* the caller reports the failure next to its own view */ })
          .finally(() => { if (this.bodyInflight[key] === request) delete this.bodyInflight[key]; });
      }
      return request;
    },
    async ensureBodies(copies, { fresh = false } = {}) {
      const list = (Array.isArray(copies) ? copies : [copies]).filter((c) => c && !c.bodyLoaded && this.bodyFetchable(c));
      if (!list.length) return;
      const cache = this.bodies;
      const pairs = this.bodyPairs(list);
      /* One fresh read per flight: two copies sharing a duplicate-pair list read
       * must not each replace the other's just-issued request. */
      const renewed = new Set();
      await Promise.all(list.map(async (c) => {
        const key = this.bodyKey(c);
        const duplicated = this.bodyDuplicated(c, pairs);
        const flightKey = duplicated ? "list\u0000" + this.bodyPairKey(c) : key;
        const renew = fresh && !renewed.has(flightKey);
        renewed.add(flightKey);
        const settled = await this.settleBodyRead(duplicated ? this.duplicateBodyMap(c, renew) : this.namedBody(c, renew), flightKey);
        if (!settled || cache !== this.bodies) return;
        try {
          if (settled.error) throw settled.error;
          const body = duplicated ? settled.value.get(c.path) : settled.value;
          if (typeof body !== "string") throw new Error("This copy could not be matched to a single document.");
          this.applyBody(c, body);
        } catch (e) {
          this.bodyErrors[key] = this.friendly(e?.message || "The document could not be read.");
        }
      }));
    },
    /* The outcome of the latest read for a flight. A caller whose read was
     * superseded by a Retry follows it to the replacement; if that replacement
     * already settled, its own caller recorded the result and this one stays quiet. */
    async settleBodyRead(read, flightKey) {
      for (;;) {
        let value, error = null;
        try { value = await read; } catch (e) { error = e || new Error("The document could not be read."); }
        if (!SUPERSEDED_READS.has(read)) return { value, error };
        const next = this.bodyInflight[flightKey];
        if (!next || next === read) return null;
        read = next;
      }
    },
    /* What every Retry control calls: re-read now rather than wait on a read
     * that started before the user asked again. */
    retryBodies(copies) { return this.ensureBodies(copies, { fresh: true }); },
    primeBodies() {
      if (!this.m) return;
      const page = this.route && this.route.page;
      if (page === "skill" && this.skill && this.route.screen !== "why") return this.ensureBodies(this.skill.copies);
      if (this.tableHero && this.tableMode) return this.ensureBodies(this.tableComparisonCopies);
      return undefined;
    },
    /* Skill copies names inventory rows; documents are read through the model's copies. */
    copiesFor(rows) {
      const all = this.modelCopies();
      return rows.map((row) => all.find((c) => c.scope === row.scope && c.name === row.name && c.path === row.physical_path));
    },
    copyRowsEvidence(rows) { const pair = this.copiesFor(rows); return pair.every(Boolean) ? this.comparisonEvidence(pair) : null; },
    readCopyRows(rows, fresh = false) { return this.ensureBodies(this.copiesFor(rows), { fresh }); },
    comparisonEvidence(pair) {
      if (!pair) return null;
      const copies = pair.map((copy) => ({
        scope: this.agentOf(copy.scope).name,
        path: copy.path,
        error: this.bodyErrorOf(copy),
      }));
      const preview = pair.every((copy) => this.bodyReady(copy))
        ? documentPreview(this.bodyOf(pair[0]), this.bodyOf(pair[1])) : null;
      return { copies, preview };
    },
    async retryDocument() {
      if (this.readerKey) {
        await this.refreshReaderView();
        if (this.readerView) this.$refs.readerIdentity?.focus();
        return;
      }
      const copy = this.refCopy;
      await this.retryBodies(copy);
      if (this.refCopy !== copy || !this.bodyReady(copy)) return;
      if (this.route.screen === "edit" && !this.edit) this.showRouteScreen();
      else this.$refs.readerIdentity?.focus();
    },

    /* ----- writes (every one goes through the existing REST routes) ----- */
    async snapshotIds(name, scope) {
      const r = await api(`/api/history?name=${enc(name)}&scope=${enc(scope)}&snapshots=1`);
      if (!r || !Array.isArray(r.snapshots)) throw new Error("Recovery snapshots could not be read. Refresh and try again.");
      return r.snapshots;
    },
    /* Copy `from` over each target. The previous text of each target is
     * snapshotted by the backend, which is what makes Undo possible. */
    async doSync(name, from, tos) {
      const before = {}, prior = {};
      for (const t of tos) {
        before[t] = new Set(await this.snapshotIds(name, t));
        prior[t] = await api(`/api/skills/${enc(name)}?scope=${enc(t)}`).catch(() => null);
      }
      const res = await post("/api/sync", { name, from_scope: from, to_scopes: tos, force: true });
      const synced = res.synced || [];
      const undo = []; let manualRecovery = false;
      for (const t of synced) {
        let after;
        try { after = await this.snapshotIds(name, t); } catch (e) { manualRecovery = true; continue; }
        const fresh = after.filter((id) => !before[t].has(id));
        if (fresh.length === 1 && prior[t] && !prior[t].decode_error) undo.push([t, fresh[0], !!prior[t].disabled]);
        else manualRecovery = true;
      }
      return { synced, skipped: res.skipped || [], undo, manualRecovery,
        replaced_to_trash: res.replaced_to_trash, retained_backup: res.retained_backup };
    },
    async restoreSyncText(name, scope, snapshot, wasDisabled) {
      const target = `/api/skills/${enc(name)}`;
      const query = `?scope=${enc(scope)}`;
      const current = await api(target + query), initiallyDisabled = !!current.disabled;
      let restored = false;
      try {
        if (initiallyDisabled) await post(target + "/enable" + query);
        await post(`/api/trash/${enc(name)}?snapshot=${enc(snapshot)}&scope=${enc(scope)}`);
        restored = true;
      } finally {
        const disabled = restored ? wasDisabled : initiallyDisabled;
        const latest = await api(target + query);
        if (!!latest.disabled !== disabled) await post(target + (disabled ? "/disable" : "/enable") + query);
      }
    },
    undoFor(name, entries) {
      if (entries.some((e) => e.manualRecovery)) return null;
      const list = entries.flatMap((e) => e.undo.map(([scope, snap, off]) => [e.name || name, scope, snap, off]));
      if (!list.length) return null;
      return async () => { for (const [n, scope, snap, off] of list) await this.restoreSyncText(n, scope, snap, off); };
    },
    /* The file a dialog is about: the copy's folder, shortened, with its document. */
    documentPath(path, disabled = false) {
      const text = homePath(path);
      return /\.md(\.disabled)?$/i.test(text) ? text : text.replace(/\/+$/, "") + (disabled ? "/SKILL.md.disabled" : "/SKILL.md");
    },
    skipText(skipped) { return skipped.length ? ` ${skipped.length} could not be changed: ${skipped.map((s) => this.friendly(s.reason)).slice(0, 2).join("; ")}.` : ""; },
    reviewReaderChange(copy) {
      const place = copy && this.tableColumns.find((column) => columnScopes(column).includes(copy.scope));
      if (place) this.tableSelect({ name: this.skill.name, agent: place.id });
      else this.toast("This copy has no square in the Skills table. Choose it using Read copy.", { err: true });
    },
    syncDiffering(event) {
      const target = this.readerComparisonTarget;
      if (!target || this.busy) return;
      const name = this.skill.name, ref = this.bodyKey(this.refCopy), cmp = this.bodyKey(this.cmp);
      this.tableSelect({ name, agent: target.id });
      this.readerReviewOpener = { element: event?.currentTarget, name, ref, cmp, selection: tableKey(name, target.id) };
    },
    async runSync(name, from, tos, label, onUndo) {
      if (this.busy) return null;
      this.busy = true;
      try {
        const r = await this.doSync(name, from, tos);
        const undo = this.undoFor(name, [r]);
        await this.refresh();
        const message = r.synced.length ? `${label} ${join(r.synced.map((id) => this.agentOf(id).name))}.` : "Nothing was changed.";
        this.toast(message + this.skipText(r.skipped) + Domain.syncRecoveryNotice([r]) +
          (r.manualRecovery ? " Text Undo is unavailable. Check Trash & backups or your backup." : ""),
        { err: !r.synced.length, undo: r.synced.length ? undo : null, onUndo,
          undoText: "Undone. Text and on/off state restored. Supporting files are unchanged." });
        return r.synced.length ? r : null;
      } catch (e) { this.toast(e.message, { err: true }); return null; } finally { this.busy = false; }
    },
    /* A followed link (SCOPE-2) is read-only: it belongs to the agent whose
     * folder it lives in, and a write here would land in that other copy. */
    readOnlyWhy(c) { const from = c && c.linkFrom ? this.homeTail(c.linkFrom) : "another folder"; return `This is a link into ${from}; change it in that agent's copy.`; },
    fixSkillBad() {
      const p = this.m.problems.find((x) => x.id === "bad:" + this.skill.name);
      if (p?.fixable) this.reviewReaderChange(this.skill.broken[0]);
      else if (p) this.fixBad(p);
    },
    fixBad(p, undoHook) {
      if (p.fixable) return this.runSync(p.skill, p.source, p.agents, `${p.skill} was replaced in`, undoHook);
      const s = this.m.byName.get(p.skill);
      /* A damaged document is repaired in its file; a refused link or folder name is repaired on the folder. */
      const where = (c) => ["linked", "unaddressable"].includes(c.kind) ? homePath(c.path) : this.documentPath(c.path, c.record?.disabled);
      this.openDialog({ title: p.title, lines: [p.text], how: p.how, paths: s.broken.map(where), cancel: "Close", primaryClose: true });
      return null;
    },
    /* What changes in an agent that reads this copy: found on this computer from the agent's own
     * documentation, so it needs no AI and no connection. An agent with no key list simply has none. */
    async loadShareFacts(d) {
      for (const id of [...d.chosen]) {
        if (d.shareFacts[id]) continue;
        d.shareFacts[id] = { state: "loading" };
        try {
          const r = await post("/api/ai/porting-notes", { scope: d.share.scope, name: d.share.name, target: id, local_only: true });
          if (this.dialog !== d) return;
          d.shareFacts[id] = { state: "ready", facts: Array.isArray(r.facts) ? r.facts : [], label: r.target_label || id, source: r.source || "" };
        } catch (error) {
          if (this.dialog === d) d.shareFacts[id] = { state: "none" };
        }
      }
    },
    /* The same facts before "Make these match": one agent, several skills, read one at a time. */
    async loadBatchFacts(d) {
      const batch = d.batchFacts;
      for (const item of batch.pending) {
        try {
          const r = await post("/api/ai/porting-notes", { scope: item.scope, name: item.name, target: batch.agent, local_only: true });
          if (this.dialog !== d) return;
          batch.checked += 1;
          if (r.facts?.length) batch.rows.push({ name: item.name, record: item.record, facts: r.facts });
        } catch (error) {
          if (this.dialog !== d) return;
          batch.failed += 1;
          // An agent with no key list refuses every skill: stop asking and show no section.
          if (!batch.checked && batch.failed === 3) break;
        }
      }
      batch.done = true;
    },
    openBatchAi(index) {
      const d = this.dialog, row = d?.batchFacts?.rows[index];
      if (!row || !this.aiOn) return;
      d.aiDrawer = { tool: "ai-port", heading: "Explain the changes", target: row.record, seed: d.batchFacts.agent, agent: "", focusId: "batch-explain-" + index };
    },
    /* The AI step opens as a drawer inside this same dialog, so there is still one dialog and its own buttons stay in view. */
    openShareAi(id) {
      const d = this.dialog;
      if (!d?.share || !this.aiOn || !d.chosen.includes(id)) return;
      d.aiDrawer = { tool: "ai-port", heading: "Explain the changes", target: d.share.record, seed: id, agent: id, focusId: "share-explain-" + id };
    },
    openDialogDrawer({ tool, heading, target, focusId }) {
      if (!this.dialog || !this.aiOn) return;
      this.dialog.aiDrawer = { tool, heading, target: markRaw(target), seed: "", agent: "", focusId };
    },
    closeAiDrawer() {
      const open = this.dialog?.aiDrawer;
      if (!open) return;
      this.dialog.aiDrawer = null;
      this.$nextTick(() => document.getElementById(open.focusId)?.focus());
    },
    openShare() {
      if (!this.shareTargets.length) return;
      const s = this.skill, source = this.refCopy, from = source.scope;
      this.openDialog({
        share: { name: s.name, scope: from, record: markRaw(source.record) }, shareFacts: {}, aiDrawer: null,
        title: `Add “${s.name}” to another agent`, lines: ["Choose where to copy it. The copy comes from " + this.agentOf(from).name + ". Whether it is on or off, and its supporting files, are copied too."],
        picks: this.shareTargets.map((a) => ({ id: a.id, label: a.name, path: a.path })), chosen: this.shareTargets.length === 1 ? [this.shareTargets[0].id] : [], confirm: "Add",
        onConfirm: (d) => this.change("copy", { sources: [source], scopes: d.chosen, originals: [],
          keys: d.chosen.map((id) => tableKey(s.name, id)),
          message: s.name + " added to " + join(d.chosen.map((id) => this.agentOf(id).name)) + "." }),
      });
      this.loadShareFacts(this.dialog);
    },
  },
});
})();
