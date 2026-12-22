/* Page chrome: routes, theme and regional format, the command palette, global shortcuts. */
"use strict";

(function () {
const Domain = window.SkillManagerDomain;
const Model = window.SkillsV2Model;
const Jack = window.Jackfield;
const Prefs = window.JackfieldPrefs;
const { api } = Domain;
const { markRaw } = Vue;
const Router = Jack.router;
const { plural, join, words, renderDoc, toolItems } = Model;

Jack.feature({
  data() {
    return { route: Router.current(), routeAction: "", catalog: {tags:{}, profiles:{}}, catalogError: "", catalogGen: 0, toolTarget: null, sourceReviewHandoff: null, newSkillHandoff: null, aiPanel: "", aiPanelKey: "", aiPanelOpener: null, aiSeed: "",
      commandQuery: "", commandActive: 0, advancedQuery: "", theme: Prefs.get("theme"), textSize: Prefs.get("textSize"), formatLocale: Prefs.get("locale") };
  },
  watch: {
    route() {
      this.aiPanel = ""; this.aiPanelOpener = null; this.aiSeed = "";
      if (this.route.screen !== "new") this.newSkillHandoff = null;
    },
    aiOn(on) { if (!on) { this.aiPanel = ""; this.aiPanelOpener = null; this.aiSeed = ""; } },
  },
  computed: {
    activePlace() {
      return { inbox: "#/attention", recovery: "#/trash", tools: "#/advanced", tracking: "#/advanced" }[this.route.page]
        || (["missing", "help"].includes(this.route.page) ? "" : "#/skills");
    },
    missingSuggestion() {
      return this.route.page === "skill" && !this.skill ? Jack.palette.closeName(this.route.name, this.shelfSkills) : null;
    },
    paletteSuggestion() {
      return this.commandGroups.length ? null : Jack.palette.closeName(this.commandQuery, this.shelfSkills);
    },
    metadataFields() { return Model.metadataFields; },
    agentInfos() { return this.m ? this.m.infos.filter((i) => !i.agent.library) : []; },
    shelfSkills() { return this.m?.skills.filter((s) => s.status.key !== "note") || []; },
    shelfTotal() { return this.shelfSkills.length; },
    commandGroups() {
      if (!this.dialog?.commands) return [];
      return Jack.palette.search(this.commandQuery, this.shelfSkills,
        (scope) => this.agentOf(scope).name, toolItems, (id) => Model.toolAvailable(this.toolGroupsOn, id));
    },
    /* The skill page's own panel sits in the reader's side column; every other page uses the dock. */
    aiPanelInColumn() { return this.route.page === "skill" && !this.route.screen && !!this.refCopy; },
    commandChoices() { return this.commandGroups.flatMap((group) => group.items); },
    themeLabel() { return { system: "follows your computer", light: "light", dark: "dark" }[this.theme]; },
    themeIcon() { return Jack.icons[{ system: "auto", light: "sun", dark: "moon" }[this.theme]]; },
  },
  methods: {
    enc: Domain.enc, agentMark: Model.agentMark, plural, join, words, renderDoc,
    fmt(n) { return Domain.formatNumber(Number(n), this.formatLocale); },
    /* The informative end of a long folder path ("…/.claude/skills"); the full
     * path stays in the element's title. A leading ellipsis cut the useful part. */
    homeTail(path) {const text=String(path||"");const parts=text.split(/[\\/]/).filter(Boolean);return text.length<=28||parts.length<=2?text:"…/"+parts.slice(-2).join("/");},
    /* Sizes read in the unit a person would say: "12 KB", "3.9 MB". */
    fmtSize(bytes) {const n=Number(bytes)||0;if(n<1024*1024)return this.fmt(Math.max(1,Math.round(n/1024)))+" KB";return Domain.formatNumber(n/1048576, this.formatLocale, {maximumFractionDigits:1})+" MB";},
    fmtDate(value, timeStyle = "short") {const date=new Date(value);return Number.isNaN(date.getTime())?String(value||"Date unavailable"):Domain.formatDate(date, this.formatLocale, {dateStyle:"medium",timeStyle});},
    preferencesChanged() { this.theme = Prefs.get("theme"); this.textSize = Prefs.get("textSize"); this.formatLocale = Prefs.get("locale"); this.applyTheme(); },
    openSource(record) { this.toolTarget=markRaw(record);Router.go(Router.toolHref("source-update")); },
    openSkillTool(tool) { if (this.refCopy) { this.toolTarget = markRaw(this.refCopy.record); Router.go(Router.toolHref(tool)); } },
    /* AI actions open their tool in a side panel with what the person is looking at
     * already chosen: beside the skill on its page, in a dock on every other page. */
    openAiPanel(tool, { target = null, seed = "" } = {}) {
      const skill = this.refCopy && this.route.page === "skill" ? this.refCopy : null;
      if (!this.aiOn) {
        if (skill) this.openSkillTool(tool); else Router.go(Router.toolHref(tool));
        return;
      }
      if (this.route.selected) this.closeReaderSquare();
      this.aiPanelOpener = document.activeElement;
      const chosen = target || (skill ? skill.record : null);
      this.toolTarget = chosen ? markRaw(chosen) : null;
      this.aiSeed = seed;
      this.aiPanel = tool;
      /* The tool reads its skill once, so another skill or request opens it afresh. */
      this.aiPanelKey = JSON.stringify([tool, chosen && [chosen.scope, chosen.name, chosen.physical_path || chosen.path], seed]);
    },
    closeAiPanel() {
      if (!this.aiPanel) return;
      const opener = this.aiPanelOpener;
      this.aiPanel = ""; this.aiPanelOpener = null; this.aiSeed = "";
      this.$nextTick(() => { if (opener?.isConnected && !opener.closest("[inert]")) opener.focus(); });
    },
    openConciseReview(handoff) { if(!handoff||!handoff.target||!handoff.reviewId)return;this.toolTarget=markRaw(handoff.target);this.sourceReviewHandoff={...handoff,target:this.toolTarget};Router.go(Router.toolHref("source-update")); },
    /* A drafted skill from Rules to skills fills the New skill form. It travels in memory only, never in the address. */
    startNewSkillDraft(draft) {
      const text = (value, limit) => (typeof value === "string" ? value.slice(0, limit) : "");
      if (!draft || typeof draft.name !== "string" || !draft.name) return;
      this.newSkillHandoff = markRaw({ name: text(draft.name, 64), description: text(draft.description, 1024), body: text(draft.body, 70000) });
      Router.go("#/new");
    },
    sourceReviewConsumed(reviewId) { if(this.sourceReviewHandoff&&this.sourceReviewHandoff.reviewId===reviewId)this.sourceReviewHandoff=null; },
    openRecord(record) {
      this.toolTarget = markRaw(record);
      const path = record.physical_path || record.path;
      Router.go(Router.skillHref(record.name, "", path ? { scope: record.scope, copy: path } : undefined));
    },
    goTo(href) { Router.go(href); },
    openCommands() {
      if (this.dialog || this.busy) return;
      this.commandQuery = ""; this.commandActive = 0;
      this.openDialog({ title: "Search skills, actions and pages", commands: true, cancel: "Close" });
    },
    commandInput(value) { this.commandQuery = value; this.commandActive = 0; },
    useCommandSuggestion(name) {
      this.commandInput(name);
      this.$nextTick(() => document.getElementById("command-q")?.focus());
    },
    commandKey(e) {
      const choices = this.commandChoices, length = choices.length;
      if (!length || e.isComposing) return;
      if (e.key === "ArrowDown" || e.key === "ArrowUp") {
        e.preventDefault();
        this.commandActive = (this.commandActive + (e.key === "ArrowDown" ? 1 : -1) + length) % length;
        this.$nextTick(() => document.getElementById("cmd-" + this.commandActive)?.scrollIntoView({ block: "nearest" }));
      } else if (e.key === "Enter") {
        e.preventDefault(); this.commandGo(choices[Math.min(this.commandActive, length - 1)]);
      }
    },
    commandGo(item) {
      if (!item || this.busy) return;
      this.closeDialog();
      if (item.action === "refresh") this.refresh();
      else if (item.action === "backup") this.exportBackup(false);
      else if (item.action === "theme") this.cycleTheme();
      else Router.go(item.path);
    },
    agentOf(id) { return (this.m && this.m.agent(id)) || { id: "", name: id || "Unknown", color: "#55585f", initials: "?", path: "" }; },
    catalogChanged(catalog) { ++this.catalogGen; this.catalog = catalog; this.catalogError = ""; },
    async loadCatalog() {
      const gen = ++this.catalogGen;
      try {
        const catalog = await api("/api/catalog");
        if (gen !== this.catalogGen) return;
        this.catalog = catalog; this.catalogError = "";
      } catch (e) { if (gen === this.catalogGen) this.catalogError = this.friendly(e.message); }
    },

    skipToContent() { const h = document.getElementById("h1") || this.$refs.main; if (h) h.focus(); },
    focusH1() {
      const href = this.route && this.route.href;
      this.$nextTick(() => {
        const focus = () => {
          if (href !== undefined && this.route?.href !== href) return true;
          const h = document.getElementById("h1");
          if (!h) return false;
          h.focus({ preventScroll: true });
          return true;
        };
        if (focus() || typeof MutationObserver !== "function") return;
        // A deferred screen renders its heading after its script arrives.
        const observer = new MutationObserver(() => {
          if (focus()) observer.disconnect();
        });
        const root = document.getElementById("main") || document.body;
        if (!root) return;
        observer.observe(root, { childList: true, subtree: true });
        setTimeout(() => observer.disconnect(), 5000);
      });
    },

    friendly(msg) {
      let s = String(msg || "Something went wrong.");
      if (/invalid archive|not a gzip|ReadError|zipfile/i.test(s)) return "That file is not a backup archive. Choose a .tar.gz, .tar or .zip file made by Sneck.";
      if (/not valid UTF-8/i.test(s)) return "One of the copies is not saved as UTF-8 text. Keep a copy of the original file, then open it in a text editor and save it as UTF-8 before editing it here.";
      if (/traceback|(?:UnicodeDecode|Recursion|Permission|FileNotFound|Operational)Error|\[Errno \d+\]/i.test(s)) return "The operation could not be completed. Refresh and try again; check that the skill files are readable and writable.";
      return s.replace(/(?:\/[^\s'":]+)+\/([^\s'":/]+)/g, "$1").replace(/\s*\(byte 0x[0-9a-f]+ at offset \d+\)/i, "");
    },
    applyTheme() { Prefs.apply(this.theme); },
    cycleTheme() {
      const themes = Prefs.choices.theme;
      this.theme = themes[(themes.indexOf(this.theme) + 1) % themes.length];
      Prefs.set("theme", this.theme); // when storage is blocked the theme still applies for this page
      this.applyTheme(); this.live = "Theme: " + this.themeLabel;
    },
    openHelp() { this.openDialog({ title: "Keyboard shortcuts", keys: Jack.helpKeys }); },

    openInboxFor(skillName) {
      const issue = this.tableProblems.find((item) => item.name === skillName && item.type !== "unreadable");
      Router.go(Router.routeHref("attention", { item: issue?.id }));
    },
    showRouteScreen() {
      const next = this.route;
      this.updatePageTitle();
      if (!this.m || this.routeAction === next.href) return;
      this.routeAction = next.href;
      if (next.screen === "edit" && this.canEdit && !this.edit) {
        this.openRouteEditor(next.href);
      }
    },
    async openRouteEditor(href) {
      try {
        await this.startEdit();
      } finally {
        if (this.route.href === href && this.routeAction === href && !this.edit) this.routeAction = "";
      }
    },
    updatePageTitle() {
      const missing = this.m && this.route.page === "skill" && !this.skill;
      document.title = (missing ? "Page not found" : Router.title(this.route)) + " · Sneck";
    },
    changeRoute(next) {
      if (next.href === this.route.href) { Router.replace(next.href); return; }
      if (this.$refs.newSkill?.writing || (this.busy && this.edit)) { Router.replace(this.route.href); return; }
      if (this.dialog?.form && (this.busy || this.createDraftDirty())) {
        Router.replace(this.route.href);
        if (!this.busy) this.reviewCreateDiscard(next.href);
        return;
      }
      const guard = this.newSkillLeaveGuard(next) || this.editLeaveGuard(next) || this.trackFormLeaveGuard(next);
      if (guard) { Router.replace(this.route.href); this.openDialog(guard); return; }
      Router.replace(next.href);
      this.closeDialog(false);
      if (next.screen !== "edit" || next.name !== this.route.name) this.edit = null;
      this.resetScreenFeedback(next);
      this.tableResetReview();
      const previous = this.route;
      if (next.page === "tracking" && (previous.page !== next.page || previous.name !== next.name)) {
        this.openTrackForm(next.name);
      }
      this.route = next;
      if (!this.busy && ((next.page === "inbox" && previous.page !== "inbox") ||
          (next.screen === "new" && previous.screen !== "new"))) this.refresh();
      this.loadSkillHistory();
      this.primeBodies();
      if (next.page === "recovery") this.loadAgentTrash();
      window.scrollTo(0, 0);
      if (next.screen !== "new") this.focusH1();
      this.showRouteScreen();
    },
    resetScreenFeedback(next) {
      const previous = this.route;
      if (["page", "name", "screen", "tool"].some((key) => next[key] !== previous[key])) {
        this.leaveScreen(next.href);
      }
      if (previous.page === "inbox" && next.page !== "inbox") this.clearAttentionReview();
      if (previous.page === "recovery" && next.page !== "recovery") this.leaveRecovery();
    },
  },
  mounted() {
    this.refresh();
    Router.replace(this.route.href);
    Router.onChange((next) => this.changeRoute(next));
    window.addEventListener("beforeunload", (e) => {
      if (this.editDirty || this.trackFormDirty || this.createDraftDirty() || this.$refs.newSkill?.dirty || this.$refs.newSkill?.writing) {
        e.preventDefault(); e.returnValue = "";
      }
    });
    document.addEventListener("keydown", (e) => {
      const t = e.target, typing = t && (t.tagName === "INPUT" || t.tagName === "TEXTAREA" || t.tagName === "SELECT" || t.isContentEditable);
      const onControl = t && t.closest && t.closest("a, button, input, select, textarea, summary, [role=button], [contenteditable]");
      if (e.defaultPrevented || this.tableSheetOpen || document.querySelector("dialog[open]")) return;
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase()==="k" && !this.dialog && !document.querySelector("dialog[open]")) {e.preventDefault();this.openCommands();}
      if (e.key === "?" && !typing && !onControl && !this.dialog) { e.preventDefault(); this.openHelp(); }
      if (e.key === "/" && !typing && !onControl && !this.dialog && !e.ctrlKey && !e.metaKey) { e.preventDefault(); this.openCommands(); }
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "s" && this.edit) { e.preventDefault(); if (!this.dialog) this.saveEdit(e); }
      if (this.route.page === "inbox" && !typing && !onControl && !this.dialog &&
          !e.ctrlKey && !e.metaKey && !e.altKey && !e.shiftKey && !e.isComposing) {
        const key = e.key.toLowerCase();
        const inScope = !t || t === document.body || t.closest?.("#main");
        if (inScope && ["j", "k", "f"].includes(key)) {
          e.preventDefault();
          if (key !== "f") this.attentionMove(key === "j" ? 1 : -1);
          else if (!e.repeat) this.attentionFix();
        }
      }
    });
    this.updatePageTitle();
    window.addEventListener("storage", (event) => { if (Prefs.isPreferenceKey(event.key)) this.preferencesChanged(); });
    this.loadSkillHistory();
    this.applyTheme();
    /* The filesystem is the source of truth and other tools edit it, so re-read
     * it whenever the tab comes back into view (at most every 15 s, never
     * while an edit is open so a refresh cannot disturb unsaved work). */
    let lastLoad = Date.now();
    document.addEventListener("visibilitychange", () => {
      if (document.visibilityState !== "visible" || this.edit || this.busy || Date.now() - lastLoad < 15000) return;
      lastLoad = Date.now(); this.refresh({ observe: this.route.page === "skills" });
    });
    if (window.matchMedia) {
      const mq = window.matchMedia("(prefers-color-scheme: dark)");
      const on = () => { if (this.theme === "system") this.applyTheme(); };
      if (mq.addEventListener) mq.addEventListener("change", on); else if (mq.addListener) mq.addListener(on);
    }
  },
});
})();
