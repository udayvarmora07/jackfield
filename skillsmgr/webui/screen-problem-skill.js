/* Find the problem skill: turn skills off in one project, step by step, and ask
 * after each step whether the problem went away. Loaded lazily like the other
 * tool pages. The rules and every settings write live on the server; this
 * screen only shows the search and sends the answers. */
"use strict";

window.Jackfield.register((app) => {
  const Domain = window.SkillManagerDomain;
  const Model = window.SkillsV2Model;
  const NAMES_PAGE = 200;
  const PLUGIN_NOTE = "Skills that come from plugins are not affected by this search.";

  function plural(count, one, many) {
    return count === 1 ? one : (many || one + "s");
  }

  function skillHref(name) {
    const router = window.Jackfield && window.Jackfield.router;
    return router && router.skillHref ? router.skillHref(name) : "#/skills/" + encodeURIComponent(name);
  }

  app.component("jf-problem-skill-screen", {
    props: {
      groupsOn: { type: Object, default: () => ({}) },
      trackingReady: { type: Boolean, default: true },
      trackingError: { type: String, default: "" },
      locale: { type: String, default: "en" },
    },
    emits: ["tool-group", "retry-tracking"],
    data() {
      return {
        alive: true, booting: true, bootError: "",
        session: null, damaged: "", salvage: null, outcome: null,
        projects: [], projectsLoaded: false, projectsError: "", project: "",
        detail: null, detailLoading: false, detailError: "", agentId: "",
        startInfo: null, infoGen: 0,
        saving: false, error: "", errorCode: "", live: "",
        nameLimit: NAMES_PAGE, listGen: 0, detailGen: 0,
      };
    },
    computed: {
      offGroup() {
        if (Model.toolAvailable(this.groupsOn || {}, "problem-skill")) return null;
        const group = Model.toolGroups.find((item) => item.items.some((tool) => tool.id === "problem-skill"));
        if (!group) return null;
        const named = Model.advancedDirectory.find((item) => item.key === group.key);
        return {
          key: group.key, name: (named && named.label) || group.label || "",
          others: group.items.filter((item) => item.id !== "problem-skill").map((item) => item.name),
        };
      },
      view() {
        if (!this.session) return "choose";
        return this.session.result ? "result" : "step";
      },
      agents() {
        const list = this.detail && Array.isArray(this.detail.agents) ? this.detail.agents : [];
        return list.filter((agent) => agent.mode !== "unsupported");
      },
      chosenAgent() { return this.agents.find((agent) => agent.id === this.agentId) || null; },
      projectRow() { return this.projects.find((row) => row.path === this.project) || null; },
      startNote() {
        const agent = this.chosenAgent;
        if (!agent) return "";
        if (this.startInfo && this.startInfo.over_limit) return this.startInfo.message || "This project has more skills than a search can cover.";
        if (agent.mode !== "write") return "Sneck can’t do this for " + agent.name + " yet.";
        if (agent.status === "blocked") return agent.reason || "Sneck can’t change this agent’s settings here.";
        if (!this.detail || this.detail.writable === false) return this.detail && this.detail.write_reason || "This project can’t be changed.";
        return "";
      },
      canStart() {
        return !!this.chosenAgent && !this.startNote && !this.saving && !this.detailLoading;
      },
      off() { return this.session && Array.isArray(this.session.off) ? this.session.off : []; },
      shownOff() { return this.off.slice(0, this.nameLimit); },
      moreOff() { return Math.max(0, this.off.length - this.nameLimit); },
      stepTitle() {
        const s = this.session;
        if (!s) return "";
        return "Step " + this.fmt(s.step + 1) + " · at most " + this.fmt(s.questions_left_at_most) + " more";
      },
      offLine() {
        const s = this.session;
        if (!s) return "";
        const count = this.off.length;
        return this.fmt(count) + " " + plural(count, "skill is", "skills are") + " off in " + s.project + " for " + s.agent.name + ".";
      },
      resultTitle() {
        const s = this.session;
        if (!s) return "";
        if (s.result === "found") return "The problem went away when " + s.culprit + " was off";
        if (s.result === "not-skills") return "The problem didn’t go away with every skill off";
        return "Sneck couldn’t narrow it down to one skill";
      },
      canGoBack() { return !!this.session && this.session.step > 0 && !this.session.pending && !this.session.busy && !this.session.interrupted && !this.saving; },
      canKeepOff() {
        const s = this.session;
        if (!s || this.saving || s.pending || s.busy) return false;
        return !s.interrupted || (s.can_carry_on && s.interrupted_code !== "undone");
      },
      showCount() { return !!this.session && !this.session.pending && !this.session.busy; },
      uncontrolled() {
        const u = this.session && this.session.uncontrolled;
        return u && u.count ? u : null;
      },
      addedLine() {
        const n = this.session && this.session.added || 0;
        if (!n) return "";
        return n === 1
          ? "1 skill was added since the search began. It stays on and is not part of the search."
          : this.fmt(n) + " skills were added since the search began. They stay on and are not part of the search.";
      },
      interruptedHelp() {
        const s = this.session;
        if (!s || !s.can_carry_on) return "";
        return s.interrupted_code === "undone"
          ? "Carry on turns this step off again. Put everything back leaves your skills on."
          : "Carry on sets up this step again and keeps the other change. Put everything back turns your skills on and keeps it too.";
      },
      culpritHref() { return this.session && this.session.culprit ? skillHref(this.session.culprit) : ""; },
      pluginNote() { return PLUGIN_NOTE; },
    },
    watch: {
      trackingReady(ready) {
        if (ready && this.alive && !this.session) this.loadProjects();
      },
    },
    mounted() { this.boot(); },
    beforeUnmount() {
      this.alive = false;
      this.saving = false; this.detailLoading = false;
      this.listGen++; this.detailGen++;
      this.live = "";
    },
    methods: {
      fmt(value) { return Domain.formatNumber(Number(value) || 0, this.locale); },
      friendly(message) {
        const text = String(message || "Something went wrong.");
        return text.replace(/(?<![~\w.])(?:\/[^\s'":]+)+\/([^\s'":/]+)/g, "$1")
          .replace(/traceback|(?:UnicodeDecode|Recursion|Permission|FileNotFound|Operational)Error|\[Errno \d+\]/gi,
            "The operation could not be completed. Try again.");
      },
      applyState(payload) {
        const next = payload && payload.session ? payload.session : null;
        this.session = next;
        this.damaged = payload && typeof payload.damaged === "string" ? payload.damaged : "";
        this.salvage = this.damaged && payload.salvage ? payload.salvage : null;
        if (next) { this.nameLimit = NAMES_PAGE; this.outcome = null; }
      },
      async boot() {
        this.booting = true; this.bootError = "";
        try {
          this.applyState(await Domain.api("/api/problem-skill", { fresh: true }));
        } catch (error) {
          if (!this.alive) return;
          this.bootError = this.friendly(error && error.message || "Sneck could not read the search.");
          this.booting = false;
          return;
        }
        if (!this.alive) return;
        this.booting = false;
        if (this.session) this.announceStep(false);
        else if (this.trackingReady) await this.loadProjects();
      },
      async loadProjects() {
        if (this.projectsLoaded && !this.projectsError) return;
        const gen = ++this.listGen;
        this.projectsError = "";
        try {
          const payload = await Domain.api("/api/project-skills");
          if (!this.alive || gen !== this.listGen) return;
          this.projects = Array.isArray(payload && payload.projects) ? payload.projects : [];
          this.projectsLoaded = true;
          const usable = this.projects.find((row) => row.showing && row.status === "ok") || this.projects.find((row) => row.status === "ok");
          if (usable && !this.project) await this.chooseProject(usable.path);
        } catch (error) {
          if (!this.alive || gen !== this.listGen) return;
          this.projectsLoaded = true;
          this.projectsError = this.friendly(error && error.message || "Sneck could not read project folders.");
        }
      },
      async chooseProject(path) {
        if (!path || !this.alive) return;
        this.project = path; this.detail = null; this.detailError = ""; this.agentId = "";
        const gen = ++this.detailGen;
        this.detailLoading = true;
        try {
          const payload = await Domain.api("/api/project-skills?project=" + encodeURIComponent(path));
          if (!this.alive || gen !== this.detailGen || this.project !== path) return;
          this.detail = payload;
          const list = this.agents;
          const first = list.find((agent) => agent.mode === "write" && agent.status !== "blocked" && agent.selected)
            || list.find((agent) => agent.mode === "write" && agent.status !== "blocked") || list[0];
          this.agentId = first ? first.id : "";
          this.loadStartInfo();
        } catch (error) {
          if (!this.alive || gen !== this.detailGen) return;
          this.detailError = this.friendly(error && error.message || "Sneck could not read this project.");
        } finally {
          if (this.alive && gen === this.detailGen) this.detailLoading = false;
        }
      },
      onProject(event) { this.chooseProject(event.target.value); },
      onAgent(event) { this.agentId = event.target.value; this.loadStartInfo(); },
      async loadStartInfo() {
        const agent = this.chosenAgent;
        const gen = ++this.infoGen;
        this.startInfo = null;
        if (!agent || agent.mode !== "write" || !this.project) return;
        try {
          const payload = await Domain.api("/api/problem-skill?project=" + encodeURIComponent(this.project)
            + "&agent=" + encodeURIComponent(agent.id), { fresh: true });
          if (this.alive && gen === this.infoGen && payload && payload.start) this.startInfo = payload.start;
        } catch (_) { /* the start button still explains a refusal */ }
      },
      uncontrolledLine(u) {
        const names = (u.names || []).join(", ");
        const more = u.count > (u.names || []).length ? " and " + this.fmt(u.count - u.names.length) + " more" : "";
        const one = u.count === 1;
        return "Sneck can’t control " + this.fmt(u.count) + " " + plural(u.count, "skill", "skills") + " here: " + names + more
          + ". " + (one ? "It stays on, so this search can’t test it." : "They stay on, so this search can’t test them.");
      },
      async send(body, say) {
        if (this.saving) return null;
        this.saving = true; this.error = ""; this.errorCode = "";
        try {
          const payload = await Domain.post("/api/problem-skill", body);
          if (!this.alive) return null;
          this.applyState(payload);
          if (payload && payload.message) this.outcome = { status: payload.status, message: payload.message, left_off: payload.left_off || [], may_be_off: payload.may_be_off || null };
          this.live = say || "";
          return payload || {};
        } catch (error) {
          if (!this.alive) return null;
          this.error = this.friendly(error && error.message || "Sneck could not do that.");
          this.errorCode = error && error.code || "";
          this.live = "";
          await this.resync();
          this.$nextTick(() => { this.focusError(); });
          return null;
        } finally {
          if (this.alive) this.saving = false;
        }
      },
      async resync() {
        try {
          this.applyState(await Domain.api("/api/problem-skill", { fresh: true }));
        } catch (_) { /* the message above already says what failed */ }
      },
      announceStep(moveFocus) {
        const s = this.session;
        if (!s) return;
        this.live = s.result ? this.resultTitle : this.stepTitle + ". " + this.offLine;
        if (moveFocus) this.$nextTick(() => { this.focusHeading(); });
      },
      focusError() {
        const el = this.$refs.errorBlock || this.$refs.heading;
        if (el && el.focus) el.focus({ preventScroll: true });
        if (el && typeof el.scrollIntoView === "function") el.scrollIntoView({ block: "nearest" });
      },
      focusHeading() {
        const el = this.$refs.stepHeading || this.$refs.outcomeBlock || this.$refs.heading;
        if (el && el.focus) el.focus({ preventScroll: true });
        if (el && typeof el.scrollIntoView === "function") el.scrollIntoView({ block: "start" });
      },
      async start() {
        if (!this.canStart) return;
        const payload = await this.send({ action: "start", project: this.project, agent: this.agentId }, "");
        if (payload && this.session) this.announceStep(true);
      },
      async answer(answer) {
        const s = this.session;
        if (!s || this.saving) return;
        const payload = await this.send({ action: "answer", session_id: s.id, rev: s.rev, answer }, "");
        if (payload && this.session) this.announceStep(true);
      },
      async back() {
        const s = this.session;
        if (!s || !this.canGoBack) return;
        const payload = await this.send({ action: "back", session_id: s.id, rev: s.rev }, "");
        if (payload && this.session) this.announceStep(true);
      },
      async resume() {
        const s = this.session;
        if (!s || this.saving) return;
        const payload = await this.send({ action: "resume", session_id: s.id, rev: s.rev }, "");
        if (payload && this.session) this.announceStep(true);
      },
      async finish(keepOff) {
        const s = this.session;
        if (!s || this.saving) return;
        const payload = await this.send({ action: "finish", session_id: s.id, rev: s.rev, keep_off: !!keepOff }, "");
        if (payload && !this.session) {
          this.live = this.outcome ? this.outcome.message : "The search is over.";
          this.$nextTick(() => { this.focusHeading(); });
          if (this.trackingReady) await this.refreshChoices();
        }
      },
      async discard() {
        const body = { action: "discard" };
        if (this.session) body.session_id = this.session.id;
        const payload = await this.send(body, "The saved search was discarded.");
        if (payload && !this.session) {
          if (!this.outcome) this.outcome = { status: "discarded", message: "The saved search was removed.", left_off: [], may_be_off: null };
          this.$nextTick(() => { this.focusHeading(); });
          if (this.trackingReady) await this.refreshChoices();
        }
      },
      async refreshChoices() {
        this.projectsLoaded = false; this.project = ""; this.detail = null;
        await this.loadProjects();
      },
      showMoreNames() { this.nameLimit += NAMES_PAGE; },
      joinNames(names) { return (Array.isArray(names) ? names : []).join(", "); },
      agentLabel(agent) {
        if (agent.mode === "write") return agent.name;
        return agent.name + " (not yet)";
      },
    },
    template: `
    <section class="page jf-problem-skill" :aria-busy="saving ? 'true' : null">
      <div class="ps-wrap pk-wrap">
        <h1 id="h1" ref="heading" tabindex="-1" class="h1">Find the problem skill</h1>
        <p class="lede">Sneck turns skills off in this project only, asks after each step whether the problem went away, and puts everything back when you stop, which you can do at any time.</p>
        <p class="sr-only" role="status" aria-live="polite">{{ live }}</p>

        <template v-if="!trackingReady && !trackingError">
          <p class="ps-loading-note" role="status">Reading tool group settings…</p>
        </template>
        <template v-else-if="trackingError">
          <div class="state-note err" role="alert">
            {{ trackingError }}
            <button type="button" class="sm-btn" @click="$emit('retry-tracking')">Try again</button>
          </div>
        </template>
        <template v-else-if="offGroup">
          <h2 class="ps-off-title">{{ offGroup.name }} is switched off</h2>
          <p class="ps-hint">This tool belongs to {{ offGroup.name }}, which is switched off in What to track. Turning it on brings back the other tools in the group and their settings, which are kept.</p>
          <div class="ps-actions">
            <button type="button" class="sm-btn sm-btn--accent" @click="$emit('tool-group', offGroup.key, true)">Turn it on</button>
            <a class="sm-btn" href="#/settings/tracking">Open What to track</a>
          </div>
        </template>
        <template v-else-if="booting">
          <div class="ps-skeleton" aria-busy="true">
            <p class="sr-only" role="status">Reading the search…</p>
            <div class="skeleton ps-sk-line"></div>
            <div class="skeleton ps-sk-block"></div>
          </div>
        </template>
        <template v-else-if="bootError">
          <div class="state-note err" role="alert">
            {{ bootError }}
            <button type="button" class="sm-btn" @click="boot">Try again</button>
          </div>
        </template>
        <template v-else>
          <div v-if="damaged" class="state-note err pk-damaged" role="alert">
            <p>{{ damaged }}</p>
            <p v-if="salvage" class="pk-salvage">It points to {{ salvage.name }} for {{ salvage.agent.name }}, where {{ salvage.count === null ? 'some skills' : fmt(salvage.count) + ' ' + (salvage.count === 1 ? 'skill' : 'skills') }} may be off.</p>
            <button type="button" class="sm-btn" :disabled="saving" @click="discard">Discard the saved search</button>
          </div>

          <p v-if="error" ref="errorBlock" tabindex="-1" class="state-note err pk-error">{{ error }}</p>
          <div v-if="error && errorCode === 'project_unavailable' && session" class="ps-actions pk-actions">
            <button type="button" class="sm-btn" :disabled="saving" @click="discard">Discard the search without changing settings</button>
          </div>

          <div v-if="outcome && !session" ref="outcomeBlock" tabindex="-1" class="ps-notice pk-outcome" role="status">
            <p>{{ outcome.message }}</p>
            <p v-if="outcome.left_off && outcome.left_off.length" class="ps-hint">Still off: {{ joinNames(outcome.left_off) }}.</p>
            <p v-if="outcome.status === 'kept' || outcome.may_be_off || (outcome.left_off && outcome.left_off.length)" class="ps-hint"><a href="#/advanced/project-skills">Open Project skills</a> to see or change that.</p>
          </div>

          <template v-if="view === 'choose' && !damaged">
            <template v-if="projectsError">
              <div class="state-note err" role="alert">
                {{ projectsError }}
                <button type="button" class="sm-btn" @click="loadProjects">Try again</button>
              </div>
            </template>
            <template v-else-if="!projectsLoaded">
              <div class="ps-skeleton" aria-busy="true">
                <div class="skeleton ps-sk-line"></div>
              </div>
            </template>
            <template v-else-if="!projects.length">
              <div class="ps-empty">
                <h2 class="ps-h2">No project folders yet</h2>
                <p class="ps-hint">Add the project folder where the problem shows up.</p>
                <a class="sm-btn sm-btn--accent" href="#/settings/tracking/add-project">Add a project folder</a>
              </div>
            </template>
            <template v-else>
              <h2 class="ps-h2 pk-h2">Choose a project and an agent</h2>
              <div class="pk-choose">
                <div class="pk-field">
                  <label class="ps-label" for="pk-project">Project</label>
                  <select id="pk-project" class="field ps-project-select" :value="project" :disabled="saving || detailLoading" @change="onProject($event)">
                    <option v-for="row in projects" :key="row.path" :value="row.path" :disabled="row.status !== 'ok'">{{ row.name }} · {{ row.path }}{{ row.status !== 'ok' && row.reason ? ' (' + row.reason + ')' : '' }}</option>
                  </select>
                </div>
                <div class="pk-field">
                  <label class="ps-label" for="pk-agent">Agent</label>
                  <select id="pk-agent" class="field ps-project-select" :value="agentId" :disabled="saving || detailLoading || !agents.length" @change="onAgent($event)">
                    <option v-for="agent in agents" :key="agent.id" :value="agent.id">{{ agentLabel(agent) }}</option>
                  </select>
                </div>
              </div>
              <jf-pause-banner v-if="project" :project="project" :locale="locale"></jf-pause-banner>
              <p v-if="detailLoading" class="ps-hint" role="status">Reading skills for this project…</p>
              <p v-else-if="detailError" class="state-note err" role="alert">{{ detailError }} <button type="button" class="sm-btn" @click="chooseProject(project)">Try again</button></p>
              <p v-else-if="startNote" class="ps-notice ps-notice--warn pk-note" role="status">{{ startNote }}</p>
              <p v-if="!detailLoading && startInfo && startInfo.uncontrolled && startInfo.uncontrolled.count" class="ps-hint pk-uncontrolled">{{ uncontrolledLine(startInfo.uncontrolled) }}</p>
              <div class="ps-actions pk-actions">
                <button type="button" class="sm-btn sm-btn--accent pk-start" :disabled="!canStart" @click="start">{{ saving ? 'Starting…' : 'Start the search' }}</button>
              </div>
              <p class="ps-hint pk-fine">Most searches take 5 to 8 tries. Skills that were already off stay off. Your skill files are never changed.</p>
            </template>
          </template>

          <template v-else-if="view === 'step'">
            <h2 id="pk-step" ref="stepHeading" tabindex="-1" class="ps-step-title pk-step-title">{{ stepTitle }}</h2>
            <p v-if="showCount" class="ps-answer pk-off-line">{{ offLine }}</p>
            <p v-if="addedLine" class="ps-hint pk-added" role="status">{{ addedLine }}</p>
            <template v-if="session.busy">
              <div class="ps-notice ps-notice--warn pk-busy" role="status">
                <p>Sneck is setting up a step. Check again in a moment.</p>
              </div>
              <div class="ps-actions pk-actions">
                <button type="button" class="sm-btn sm-btn--accent pk-refresh" :disabled="saving" @click="resync">Check again</button>
              </div>
            </template>
            <template v-else-if="session.interrupted">
              <div class="ps-notice ps-notice--warn pk-interrupted" role="status">
                <p>{{ session.interrupted_reason }}</p>
                <p v-if="interruptedHelp">{{ interruptedHelp }}</p>
              </div>
              <div class="ps-actions pk-actions">
                <button v-if="session.can_carry_on" type="button" class="sm-btn sm-btn--accent pk-carry" :disabled="saving" @click="resume">{{ saving ? 'Working…' : 'Carry on' }}</button>
                <button type="button" class="sm-btn pk-stop" :disabled="saving" @click="finish(false)">Put everything back</button>
                <button v-if="errorCode === 'project_unavailable'" type="button" class="sm-btn" :disabled="saving" @click="discard">Remove the search without changing settings</button>
              </div>
            </template>
            <template v-else-if="session.pending">
              <div class="ps-notice ps-notice--warn pk-pending" role="status">
                <p>Sneck did not finish setting up this step.</p>
              </div>
              <div class="ps-actions pk-actions">
                <button type="button" class="sm-btn sm-btn--accent" :disabled="saving" @click="resume">{{ saving ? 'Trying…' : 'Try again' }}</button>
                <button type="button" class="sm-btn" :disabled="saving" @click="finish(false)">Stop and put everything back</button>
              </div>
            </template>
            <template v-else>
              <p class="ps-after-line pk-try">Start a new session in {{ session.agent.name }}, try the same request, then answer.</p>
              <fieldset class="pk-question" :disabled="saving">
                <legend class="ps-h3 pk-legend">Did the problem go away?</legend>
                <div class="ps-actions pk-answers">
                  <button type="button" class="sm-btn pk-yes" :disabled="saving" @click="answer('gone')">Yes, it’s gone</button>
                  <button type="button" class="sm-btn pk-no" :disabled="saving" @click="answer('still')">No, still there</button>
                  <button type="button" class="sm-btn pk-unsure" :disabled="saving" @click="answer('unsure')">Not sure</button>
                </div>
              </fieldset>
              <p v-if="session.hint" class="ps-hint pk-hint"><ic name="info" cls="i-s"></ic> {{ session.hint }}</p>
              <div class="ps-actions pk-actions">
                <button type="button" class="sm-btn pk-back" :disabled="!canGoBack" @click="back"><ic name="undo" cls="i-s"></ic> Go back one step</button>
                <button type="button" class="sm-btn pk-stop" :disabled="saving" @click="finish(false)">Stop and put everything back</button>
              </div>
            </template>
            <details v-if="showCount" class="ps-more pk-names">
              <summary>Skills that are off ({{ fmt(off.length) }})</summary>
              <div class="ps-more-body">
                <p class="ps-names">{{ joinNames(shownOff) }}</p>
                <button v-if="moreOff" type="button" class="sm-btn ps-names-more" @click="showMoreNames">Show {{ fmt(moreOff) }} more names</button>
              </div>
            </details>
          </template>

          <template v-else-if="view === 'result'">
            <h2 id="pk-result" ref="stepHeading" tabindex="-1" class="ps-step-title pk-step-title">{{ resultTitle }}</h2>
            <template v-if="session.result === 'found'">
              <p class="ps-after-line">This doesn’t say why it happens, only which skill to look at. <a :href="culpritHref">Open {{ session.culprit }}</a>.</p>
              <div class="ps-actions pk-actions">
                <button type="button" class="sm-btn sm-btn--accent pk-keep" :disabled="!canKeepOff" @click="finish(true)">Keep it off in this project</button>
                <button type="button" class="sm-btn pk-restore" :disabled="saving" @click="finish(false)">Put everything back</button>
              </div>
            </template>
            <template v-else-if="session.result === 'not-skills'">
              <p v-if="!uncontrolled" class="ps-after-line">So the skills in this project are probably not the cause. Look at other things, such as the request, the model or other settings.</p>
              <p v-else class="ps-after-line">Sneck turned off every skill it can control, and the problem stayed. {{ uncontrolledLine(uncontrolled) }} So the skills in this project may still be the cause.</p>
              <p class="ps-hint pk-plugin">{{ pluginNote }}</p>
              <div class="ps-actions pk-actions">
                <button type="button" class="sm-btn sm-btn--accent pk-restore" :disabled="saving" @click="finish(false)">Put everything back</button>
              </div>
            </template>
            <template v-else>
              <p class="ps-after-line">More than one skill may be involved, or the agent behaves differently from one run to the next. Try the same request a few times, then search again.</p>
              <div class="ps-actions pk-actions">
                <button type="button" class="sm-btn sm-btn--accent pk-restore" :disabled="saving" @click="finish(false)">Put everything back</button>
              </div>
            </template>
            <p v-if="addedLine" class="ps-hint pk-added" role="status">{{ addedLine }}</p>
            <p v-if="session.interrupted" class="ps-notice ps-notice--warn pk-interrupted" role="status">{{ session.interrupted_reason }}</p>
            <div class="ps-actions pk-actions">
              <button type="button" class="sm-btn pk-back" :disabled="!canGoBack" @click="back"><ic name="undo" cls="i-s"></ic> Go back one step</button>
            </div>
            <details v-if="showCount" class="ps-more pk-names">
              <summary>Skills that are off ({{ fmt(off.length) }})</summary>
              <div class="ps-more-body">
                <p class="ps-names">{{ joinNames(shownOff) }}</p>
                <button v-if="moreOff" type="button" class="sm-btn ps-names-more" @click="showMoreNames">Show {{ fmt(moreOff) }} more names</button>
              </div>
            </details>
          </template>
        </template>
      </div>
    </section>`,
  });
});
