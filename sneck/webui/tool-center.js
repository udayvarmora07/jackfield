/* The tool pages. All server-provided content is rendered as text. */
(function () {
  const { api, post, enc, formatNumber, formatDate, discardReview, batchPlan } = window.SkillManagerDomain;

  const Prefs=window.SneckPrefs;
  const stored=(name,fallback)=>Prefs.read(name)||fallback;
  const PREFERENCE_LABELS={system:'System',light:'Light',dark:'Dark',standard:'Standard',large:'Large','en-US':'English (US)','en-GB':'English (UK)','en-IN':'English (India)'};
  const SCAN_MODES=['off','static','llm'];
  const BASELINE_KEY=Prefs.keys.documentBaseline;
  const BASELINES=window.SkillsV2Model.documentBaseline;
  const DOCTOR_INDEX_CHECKS = [
    ['orphan_dirs', 'Skills missing from the index'],
    ['stale_rows', 'Index entries without skill folders'],
    ['filesystem_index_drift', 'Skill files that differ from the index'],
    ['undecodable_documents', 'Skill documents that could not be read as UTF-8'],
    ['conflicting_documents', 'Folders with both enabled and disabled documents'],
    ['transaction_artifacts', 'Unfinished transaction files'],
    ['temporary_files', 'Leftover temporary files'],
    ['stale_snapshots', 'Leftover recovery snapshots'],
    ['incomplete_transactions', 'Unfinished transactions'],
  ];
  const reportedCount = (value) => Number.isInteger(value) && value >= 0 ? value : null;
  /* Findings are replaced wholesale on every data refresh. One lowercase text
   * per finding is cached on that array, so typing in Quality search does not
   * re-stringify thousands of findings on every keystroke (palette.js uses the
   * same WeakMap-on-rows pattern). */
  const FINDING_HAYSTACKS = new WeakMap();
  const findingHaystacks = (findings) => {
    let texts = FINDING_HAYSTACKS.get(findings);
    if (!texts) {
      texts = findings.map((finding) => JSON.stringify(finding).toLowerCase());
      FINDING_HAYSTACKS.set(findings, texts);
    }
    return texts;
  };
  const projectPicker=(action)=>`
        <form class="tp-project card tp-panel" @submit.prevent="${action}">
          <label class="tp-field" for="tp-proj">Project path
            <input id="tp-proj" class="field tp-mono" :value="project" @input="changeProject($event.target.value)" list="tp-project-roots" placeholder="Enter a folder path" autocomplete="off" spellcheck="false" aria-describedby="tp-project-help">
          </label>
          <datalist id="tp-project-roots"><option v-for="root in projectRoots" :key="root" :value="root"></option></datalist>
          <p id="tp-project-help" class="tp-fine">Use an allowed folder or a project inside it. Leave blank for the default report.</p>
          <details class="tp-more"><summary>Allowed folders</summary><ul v-if="projectRoots.length" class="tp-rows"><li v-for="root in projectRoots" :key="root" class="tp-mono">{{ root }}</li></ul><p v-else class="tp-fine">Allowed folders could not be loaded. <button type="button" class="btn btn-soft btn-sm" @click="loadProjectRoots">Retry folders</button></p><p class="tp-fine">This picker cannot add folders to the server's allowed list.</p></details>
          <div class="tp-acts"><button class="btn btn-ink" :disabled="loading.qualityEnvelope||loading.workspace">Inspect project</button><button v-if="project" type="button" class="btn btn-soft" @click="clearProject">Clear project</button></div>
        </form>`;
  // Advisory SkillSpector evidence for one review; every value is rendered as text.
  const scanPanel=(ev)=>`
            <section v-if="${ev}" class="tp-scan" aria-label="SkillSpector scan">
              <div class="tp-sec-h"><h3>SkillSpector scan <small class="tp-count">external · advisory</small></h3><span :class="['pill', scanTone(${ev})]">{{scanStatus(${ev})}}</span></div>
              <p class="tp-fine">Findings from a separate tool. They do not block or allow anything here; you decide.</p>
              <p v-if="${ev}.reason" class="tp-fine">{{${ev}.reason}}</p>
              <p v-if="${ev}.reported" class="tp-fine">SkillSpector's own rating: {{${ev}.reported.recommendation ? human(${ev}.reported.recommendation) : 'none'}}<span v-if="${ev}.reported.score!=null"> (score {{${ev}.reported.score}} of 100)</span>.</p>
              <p v-if="${ev}.status==='completed' && !(${ev}.findings||[]).length" class="tp-empty">No findings reported.</p>
              <p v-for="(f,i) in (${ev}.findings||[])" :key="i" :class="['tp-issue', scanSeverity(f.severity)]"><b>{{human(f.severity||'')}} · {{f.id}}</b> {{f.pattern}} <span class="tp-mono">{{f.file||'-'}}:{{f.line||'-'}}</span><span v-if="f.explanation" class="tp-scan-line">{{f.explanation}}</span><span v-if="f.finding" class="tp-scan-line">Matched: <q class="tp-mono">{{f.finding}}</q></span><span v-if="f.remediation" class="tp-scan-line">Fix: {{f.remediation}}</span><span v-if="f.llm_review" class="tp-scan-line">LLM review: {{human(f.llm_review)}}</span></p>
              <p v-if="${ev}.omitted" class="tp-fine">{{${ev}.omitted}} more findings not shown.</p>
              <p v-for="(n,i) in (${ev}.egress||[])" :key="'g'+i" class="tp-fine">Data sent: {{n}}.</p>
            </section>`;

  const { toolGroups: TOOL_GROUPS, toolItem: toolById, advancedGroups: ADVANCED_GROUPS } = window.SkillsV2Model;
  const { join, plural } = window.SkillsV2Model;
  /* The text most copies share; empty on a tie, so that every copy then reads as different. */
  const majorityHash = (copies) => {
    const counts = {};
    for (const copy of copies) counts[copy.content_hash] = (counts[copy.content_hash] || 0) + 1;
    const [first, second] = Object.entries(counts).sort((a, b) => b[1] - a[1]);
    return first && (!second || second[1] < first[1]) ? first[0] : '';
  };
  const copyState = (copy, reference) => {
    if (!copy) return ['unknown', 'Unknown'];
    if (copy.malformed) return ['unreadable', 'Can’t read'];
    if (copy.disabled) return ['off', 'Off'];
    return reference !== undefined && copy.content_hash !== reference ? ['different', 'Different'] : ['on', 'On'];
  };
  /* A profile's copies as a skill-by-agent grid, from the preview and the inventory already loaded. */
  const profileGrid = (preview, targets, records, scopes) => {
    const members = preview?.members || [];
    const used = new Set(members.flatMap((m) => (m.instances || []).map((i) => i.scope)));
    const columns = scopes.filter((s) => targets.length ? targets.includes(s.id) || targets.includes(s.consumer) : used.has(s.id)).map((s) => s.id);
    for (const id of used) if (!columns.includes(id)) columns.push(id);
    const copies = new Map(records.map((r) => [JSON.stringify([r.name, r.scope, r.path]), r]));
    const rows = members.map((member) => {
      const found = (member.instances || []).map((i) => ({ scope: i.scope, copy: copies.get(JSON.stringify([member.name, i.scope, i.path])) }));
      const reference = member.state === 'divergent' ? majorityHash(found.map((f) => f.copy).filter(Boolean)) : undefined;
      const cell = (id) => {
        const here = found.find((f) => f.scope === id);
        const [status, label] = here ? copyState(here.copy, reference) : ['missing', 'Not installed'];
        return { id, status, label };
      };
      return { name: member.name, cells: (columns.length ? columns : ['']).map(cell) };
    });
    return { columns: columns.length ? columns : [''], rows };
  };
  /* One row of a source-update review, in plain words. Added and removed files carry no diff. */
  const changeRow = (change) => {
    if (change.status === 'added') return { ...change, label: 'New', tone: 'ok', note: Number.isFinite(change.bytes) ? plural(change.bytes, 'byte') : '', said: change.path + ' is new' };
    if (change.status === 'removed') return { ...change, label: 'Goes away', tone: 'warn', note: 'kept in the snapshot', said: change.path + ' goes away' };
    const marks = (change.diff || []).slice(2).map((line) => line[0]);
    const added = marks.filter((mark) => mark === '+').length, removed = marks.filter((mark) => mark === '-').length;
    const counted = !change.line_ending_only && !change.diff_truncated && marks.length > 0;
    return { ...change, label: 'Changed', tone: 'ok', note: counted ? `+${added} −${removed}` : (change.explanation || ''),
      said: change.path + ' changes' + (counted ? ` (${plural(added, 'line')} added, ${removed} removed)` : '') };
  };
  /* Plain words for the common findings: label, sentence, action. Anything else shows its own title. */
  const FINDING_WORDS = {
    'installed-hidden-code': ['Hidden code', 'It may run code you can’t see. Read the lines in Details first.'],
    'installed-code-unread': ['Not checked', 'Some of its scripts were not read.'],
    'unreadable-document': ['Can’t read', 'Sneck can’t read this file cleanly, so agents may skip it.', 'Fix it'],
    validation: ['Invalid', 'It has errors against the skill format.', 'Fix it'],
    'activation-description': ['Description', 'Its description is short, vague or says nothing about when to use it, so agents may pick it less often.', 'Improve it'],
    'divergent-name': ['Different', 'Its copies don’t match each other.', 'Compare copies'],
    'same-name-identical': ['Same', 'Its copies are identical.'],
    'near-duplicate': ['Overlap'], 'exact-document-duplicate': ['Duplicate'], 'exact-instruction-duplicate': ['Duplicate'],
    'broken-reference': ['Missing file', 'It points to a file that isn’t in the folder.'],
    'context-over-limit': ['Large', 'It is over a documented length limit, so it costs more each time it loads.', 'Shorten it'],
  };
  const SEVERITY_WORDS = { error: ['Problem', 'bad'], warning: ['Warning', 'warn'], info: ['Tip', 'ok'] };
  const findingRow = (finding) => {
    const copies = finding.instances || [];
    const names = [...new Set(copies.map((copy) => copy.name))];
    const [fallback, tone] = SEVERITY_WORDS[finding.severity] || ['Note', 'off'];
    const [label, say, action] = FINDING_WORDS[finding.category] || [];
    return { finding, tone, copies, label: label || fallback, say: (names.length && say) || finding.title,
      action: action || 'Open the skill', who: names.slice(0, 2).join(', ') + (names.length > 2 ? ' and more' : '') };
  };
  /* One folder an agent reads, from its recorded rules and what is already loaded. */
  const onDisk = (exists) => exists === true ? ['ok', 'Exists'] : exists === false ? ['off', 'Not there'] : ['off', 'Not checked'];
  const scopeFolder = (root, scopes) => {
    const found = scopes.find((s) => s.id === root.scope);
    return { key: root.scope, path: found ? window.SkillsV2Model.homePath(found.path) : root.scope, kind: 'Your folder',
      disk: onDisk(found?.exists), skills: found?.exists ? found.count : undefined };
  };
  const projectFolder = (relative, project) => {
    const roots = project?.skills_roots || [];
    if (!relative || !roots.length) return null;
    const found = roots.find((r) => String(r.path).replace(/\\/g, '/').endsWith('/' + relative));
    return { key: relative, path: project.name + '/' + relative, kind: 'Project ' + project.name, disk: onDisk(found?.exists) };
  };
  const agentFolder = (root, scopes, project) => {
    if (root.scope) return scopeFolder(root, scopes);
    if (root.absolute_path) return { key: root.absolute_path, path: root.absolute_path, kind: 'System folder', disk: onDisk() };
    return projectFolder(root.relative_path, project);
  };
  const agentFolders = (adapters, scopes, project) => adapters.flatMap((adapter) => {
    const rows = new Map();
    for (const root of adapter.candidate_roots || []) {
      const row = agentFolder(root, scopes, project);
      if (row) rows.set(row.key, { ...row, agent: adapter.id, label: adapter.label });
    }
    return [...rows.values()];
  });
  /* Doctor's named checks. Each reads only what the report returned. */
  const notChecked = (title) => ({ title, pill: 'Not checked', tone: 'off', text: 'This check was not in the report.' });
  const fine = (title, text) => ({ title, pill: 'Fine', tone: 'ok', text });
  const listCheck = (report, [title, keys, okText, kind]) => {
    if (!keys.some((key) => Array.isArray(report[key]))) return notChecked(title);
    const found = DOCTOR_INDEX_CHECKS.filter(([key]) => keys.includes(key) && report[key]?.length);
    const count = found.reduce((sum, [key]) => sum + report[key].length, 0);
    if (!count) return fine(title, okText);
    const text = found.map(([key, label]) => `${label}: ${report[key].length}`).join('. ') + '.';
    if (kind === 'problem') return { title, text, tone: 'bad', pill: plural(count, 'problem'), link: ['#/advanced/quality', 'Open Quality'] };
    return { title, text, tone: 'warn', kind, pill: count + ' to tidy', link: ['#/settings', 'Index maintenance in Settings'] };
  };
  const DOCTOR_LISTS = [
    ['Library index matches the skill folders', ['orphan_dirs', 'stale_rows', 'filesystem_index_drift'], 'The library index agrees with the skill folders.', 'tidy'],
    ['No unfinished changes', ['transaction_artifacts', 'incomplete_transactions', 'temporary_files', 'stale_snapshots'], 'Nothing was left half-done by an earlier change.', 'tidy'],
    ['Library documents can be read', ['undecodable_documents', 'conflicting_documents'], 'No unreadable or doubled library document was reported.', 'problem'],
  ];
  const databaseCheck = (report) => typeof report.db_integrity !== 'string' || report.db_integrity === 'ok' ? []
    : [{ title: 'Index database is intact', text: 'The index database reported: ' + report.db_integrity, tone: 'bad', pill: '1 problem', link: ['#/settings', 'Index maintenance in Settings'] }];
  const folderCheck = (summary) => {
    const title = 'Skill folders were listed';
    if (summary.locations === null) return notChecked(title);
    const repeated = summary.duplicates ? ` ${plural(summary.duplicates, 'name')} found in more than one folder.` : '';
    return fine(title, plural(summary.locations, 'location') + ' reported.' + repeated);
  };
  const skillCheck = (summary) => {
    const title = 'Skill documents and settings';
    if (summary.findings === null) return notChecked(title);
    if (!summary.findings) return fine(title, 'No findings in the evidence checked.');
    const text = [plural(summary.findings, 'finding'), summary.errors && plural(summary.errors, 'error'), summary.warnings && plural(summary.warnings, 'warning')].filter(Boolean).join(' · ');
    const flagged = (summary.errors || 0) + (summary.warnings || 0);
    return { title, text, tone: flagged ? 'warn' : 'ok', pill: flagged ? flagged + ' to review' : 'Tips only', link: ['#/advanced/quality', 'Open Quality'] };
  };
  const copiesCheck = (report, attention) => {
    const title = 'Each skill’s copies match';
    const link = attention ? ['#/attention', 'Review Needs attention'] : null;
    const counts = report.hygiene?.category_counts;
    if (!counts) return { ...notChecked(title), link };
    const split = counts['divergent-name'] || 0;
    if (!split) return { ...fine(title, 'No skill with differing copies was reported.'), link };
    return { title, link, tone: 'warn', pill: split + ' to review', text: plural(split, 'skill') + (split === 1 ? ' has' : ' have') + ' copies with different text.' };
  };
  const unavailableCheck = (summary) => !summary.unavailable ? []
    : [{ title: 'Information not available', tone: 'off', pill: 'Unknown', text: plural(summary.unavailable, 'item') + ' could not be checked, including information about usage and loading.' }];
  const doctorChecks = (report, summary, attention) => [
    ...databaseCheck(report), ...DOCTOR_LISTS.map((check) => listCheck(report, check)),
    folderCheck(summary), skillCheck(summary), copiesCheck(report, attention), ...unavailableCheck(summary)];
  const doctorHeadline = (checks, partial) => {
    const count = (test) => checks.filter(test).length;
    const problems = count((c) => c.tone === 'bad'), tidy = count((c) => c.kind === 'tidy' && c.tone === 'warn');
    const review = count((c) => c.kind !== 'tidy' && c.tone === 'warn');
    const parts = [problems && plural(problems, 'problem'), tidy && tidy + ' to tidy', review && review + ' to review'].filter(Boolean);
    if (parts.length) return parts.join(', ');
    return partial ? 'No problems found in what could be checked' : 'No problems found';
  };
  /* Settings holds the switches that turn a group back on, and recovery must stay reachable. */
  const SEVERITY = {error:'bad',warning:'warn',info:'info',unavailable:'off'};
  const alwaysAvailable = window.SkillsV2Model.toolAlwaysAvailable;
  /* The Quality findings an AI tool can act on. */
  const FINDING_AI = {'context-over-limit':{tool:'ai-concise',label:'Shorten with AI'},
    'activation-description':{tool:'ai-improve',label:'Improve with AI'}};

  const ToolCenter = {
    props: {theme:String, size:String, locale:String, page:String, records:{type:Array,default:()=>[]}, scopes:{type:Array,default:()=>[]}, target:Object, sourceReviewHandoff:Object, attentionCount:{type:Number,default:0}, groupsOn:{type:Object,default:()=>({})}, trackingLine:{type:String,default:''}, trackingReady:{type:Boolean,default:true}, trackingError:String},
    emits:['tool-group','open-ai','changed','inspect','preference','use-draft','open-source-review','source-review-consumed','open-record','retry-tracking'],
    data() { return {
      busy:false,error:'',result:null,found:null,foundOp:'',templateSaved:'',createdName:'',sequence:0,readTokens:{},loading:{},qualityEnvelope:null, tab:'registry', source:'',op:'browse',view:'all-time',stale:false, pageNo:0,review:null,trust:false,registryGeneration:0,
      runnerPreview:'',runnerPlan:null,runnerPlanError:'',runnerGeneration:0,runner:'npx',runnerScope:'global',agents:'',filter:'',copy:false,listOnly:false,files:[],reviewedFiles:[],folderReviewed:false,folderTrust:false,folderDocuments:[],
      catalog:null,profileName:'',profileEditing:false,profileSaved:'',profile:{name:'',description:'',skills:'',targets:'',nativeOff:''},profileBase:null,profilePreview:null,plan:null,reviewedPlan:null,planTargets:[],
      templates:null,templateName:'',templateBody:'',templatePreview:null,templateSizes:{},templateNew:false,creating:false,skill:{name:'',description:'',category:'',version:'',license:'',compatibility:'',allowed_tools:'',body:'',scope:'global'},
      quality:null,severity:'all',search:'',report:null,reportKind:'',validateTarget:'',validationName:'',validationScope:'global',windowSize:'claude',project:'',projectRoots:[],projectCatalog:null,workspace:null,consumer:'',
      doctorReport:null,doctorDetailsOpen:false,
      documentBaseline:null,baselineRaw:null,baselineError:'',baselineMessage:'',baselineSaving:false,discoveryName:'',
      systemDark:matchMedia('(prefers-color-scheme: dark)').matches,reducedMotion:matchMedia('(prefers-reduced-motion: reduce)').matches, prefs:Prefs.choices,preferenceLabels:PREFERENCE_LABELS,
      profileFilter:'',profileExtra:'',chosen:'',copiedPath:'',sourceName:'',checkName:'',findingsShown:50,copyFilter:'',sourceReview:null,sourceTarget:null,sourceSuccess:null,snapshots:null,historyName:stored('historyName',''),externalScan:SCAN_MODES.includes(stored('externalScan','off'))?stored('externalScan','off'):'off',historyScope:stored('historyScope','global'),history:null,textSnapshots:null,textSnapshotTarget:null,
    };
       },
    computed:{
      /* History collapses runs of one action in one minute ("12 skills · Created")
       * so a bulk import is one row, not a screen of identical lines. A single
       * event stays a plain row; the names stay reachable in a native <details>. */
      historyGroups(){const out=[];for(const row of (this.history||[])){const minute=String(row.at||'').slice(0,16);const last=out[out.length-1];if(last&&last.action===row.action&&last.minute===minute&&row.action){last.rows.push(row);}else{out.push({action:row.action,minute,at:row.at,rows:[row]});}}return out;},
      /* The sidebar follows the Advanced page's groups. The AI tools sit next to what they help, so their group
       * shows only while one of its pages is open. */
      navGroups(){return ADVANCED_GROUPS.filter(g=>g.key!=='ai'||this.page.startsWith('ai-')).map(g=>({key:g.key,label:g.label,
        items:g.sections.flatMap(s=>s.items).filter(i=>window.SkillsV2Model.toolAvailable(this.groupsOn,i.id))})).filter(g=>g.items.length);},
      /* "Advanced / <group>" above a tool's heading. */
      crumb(){return ADVANCED_GROUPS.find(g=>g.sections.some(s=>s.items.some(i=>i.id===this.page)))?.label||'';},
      /* A result already shown in place (registry lists and installs, a command preview) is not repeated below. */
      showResult(){
        if(!this.result)return false;
        if(this.page!=='install')return true;
        if(this.tab==='registry')return false;
        return !(this.tab==='runner'&&this.runnerPreview&&this.runnerPreview===this.runnerSignature);
      },
      toolGroups(){return TOOL_GROUPS.map(g=>!window.SkillsV2Model.toolGroupAvailable(this.groupsOn,g.key)?{...g,items:g.items.filter(i=>window.SkillsV2Model.toolAvailable(this.groupsOn,i.id))}:g).filter(g=>g.items.length);},
      offGroup(){if(window.SkillsV2Model.toolAvailable(this.groupsOn,this.page))return null;return TOOL_GROUPS.find(x=>x.items.some(i=>i.id===this.page))||null;},
      offGroupOthers(){const g=this.offGroup;return g?g.items.filter(i=>i.id!==this.page).map(i=>i.name):[];},
      offGroupName(){const g=this.offGroup;return g?ADVANCED_GROUPS.find(x=>x.key===g.key).label:'';},
      availableToolPage() {
        if (alwaysAvailable(this.page)) return this.page;
        return this.trackingReady !== false && !this.trackingError && !this.offGroup ? this.page : null;
      },
      toolLede() { return toolById(this.page)?.text || ''; },
      toolName() {
        return toolById(this.page)?.name || 'Advanced';
      },
      doctorSummary() {
        const r = this.doctorReport;
        if (!r) return null;
        const h = r.hygiene?.summary;
        const locations = !r.degraded?.length && Array.isArray(r.scopes) ? r.scopes.length : null;
        const findings = reportedCount(h?.finding_count);
        return {
          index: r.ok === true ? {text:'No index issues reported', tone:'ok'} :
            r.ok === false ? {text:'Index needs attention', tone:'warn'} : {text:'Index check unavailable', tone:'off'},
          partial: typeof r.ok !== 'boolean' || locations === null || findings === null ||
            h?.partial === true || Boolean(r.hygiene?.degraded?.length),
          locations,
          duplicates: locations !== null && Array.isArray(r.duplicates) ? r.duplicates.length : null,
          findings,
          errors: reportedCount(h?.errors),
          warnings: reportedCount(h?.warnings),
          unavailable: reportedCount(h?.unavailable),
        };
      },
      checks() {
        return this.doctorSummary ? doctorChecks(this.doctorReport, this.doctorSummary, this.attentionCount) : [];
      },
      doctorTitle() {
        if (this.doctorSummary) return doctorHeadline(this.checks, this.doctorSummary.partial);
        return this.loading.doctorReport ? 'Checking local setup…' : 'Not run yet';
      },
      qualitySections() {
        const sections = [];
        if (this.quality) {
          sections.push(['tp-findings', 'Findings']);
          if (this.claudeListing) sections.push(['tp-cl-h', 'Claude Code listing']);
          sections.push(['tp-document-changes', 'Document changes']);
        }
        return [...sections, ['tp-diagnostics', 'Diagnostics']];
      },
      folderRows(){
        const w=this.workspace;if(!w)return [];
        const name=String(this.project||w.project?.path||'').split(/[\\/]/).filter(Boolean).pop()||'folder';
        return agentFolders(w.adapters||[],this.scopes||[],{...w.project,name});
      },
      projectChoices(){const current=this.project.trim();return [...new Set([...this.projectRoots,...(current?[current]:[])])];},
      findingRows(){return this.shownFindings.map(findingRow);},
      largestSkills(){return (this.quality?.largest_instances||[]).slice(0,3);},
      nameVerdict(){const n=this.checkName.trim();if(!n)return null;
        return window.SkillsV2Model.validName(n)?{ok:true,text:'That name works.'}:{ok:false,text:'Use up to 64 lowercase letters, numbers and single dashes, like release-notes.'};},
      fieldLabels(){return {name:'Name',description:'Description',...window.SkillsV2Model.metadataFields};},
      severityNames(){return {all:'All',error:'Problems',warning:'Warnings',info:'Tips'};},
      severityCounts(){const c={all:0};for(const f of (this.quality&&this.quality.findings)||[]){c.all++;c[f.severity]=(c[f.severity]||0)+1;}return c;},
      skillNames(){return [...new Set(this.records.map(r=>r.name).filter(Boolean))].sort();},
      discoveryOptions(){const q=this.discoveryName.toLowerCase();return this.skillNames.filter(name=>name.toLowerCase().includes(q)).slice(0,200);},
      discoveryEvidence(){return window.SkillsV2Model.consumerDiscovery(this.discoveryName,this.records,this.scopes,(this.workspace||{}).adapters);},
      profileNames(){return this.profile.skills.split(',').map(x=>x.trim()).filter(Boolean);},
      pickableNames(){const q=this.profileFilter.trim().toLowerCase();return this.skillNames.filter(n=>!q||n.includes(q));},
      missingProfileNames(){return this.profileNames.filter(n=>!this.skillNames.includes(n));},
      profileList(){return Object.entries(this.catalog?.profiles||{}).map(([name,p])=>({name,count:(p.skills||[]).length,places:this.placesText(p.targets)}));},
      chosenProfile(){return this.catalog?.profiles?.[this.profileName]||null;},
      grid(){return profileGrid(this.profilePreview,this.chosenProfile?.targets||[],this.records,this.scopes);},
      /* The server's plan says which copies are off now; only those change. */
      planCounts(){const targets=this.plan?.targets||[];const off=targets.filter(t=>t.disabled);return {off,on:targets.length-off.length};},
      planWhere(){const places=new Map();for(const t of this.planCounts.off)places.set(t.name,[...(places.get(t.name)||[]),this.scopeLabel(t.scope)]);
        const named=[...places].slice(0,8).map(([name,list])=>name+' in '+join(list)).join('; ');
        return places.size>8?named+'; and '+plural(places.size-8,'more skill'):named;},
      planBlockers(){const named=state=>(this.profilePreview?.members||[]).filter(m=>m.state===state).map(m=>m.name);return {missing:named('missing'),different:named('divergent')};},
      sourceNames(){const q=this.copyFilter.trim().toLowerCase();const names=this.skillNames.filter(n=>!q||n.toLowerCase().includes(q)).slice(0,200);
        return this.sourceName&&!names.includes(this.sourceName)?[this.sourceName,...names]:names;},
      sourceCopies(){return this.records.map((r,i)=>({r,i})).filter(c=>c.r.name===this.sourceName);},
      folderLabel(){if(!this.files.length)return 'No folder chosen';const folder=String(this.files[0].webkitRelativePath||'').split('/')[0];
        return (folder?folder+'/ · ':'')+plural(this.files.length,'file');},
      changeRows(){return (this.sourceReview?.comparison?.changed_files||[]).map(changeRow);},
      changeSaid(){const said=this.changeRows.slice(0,6).map(row=>row.said);if(this.changeRows.length>6)said.push(plural(this.changeRows.length-6,'more file')+' below');return said.length?said.join(', ')+'.':'';},
      localEdits(){return this.sourceReview?.local_edits||null;},
      localEditNewText(){const s=(this.localEdits && this.localEdits.sentence) || "";return String(s).replace(/ This update [^.]*\.?/, "").trim();},
      localEditSnapshotPath(){const where=(this.localEdits && this.localEdits.snapshot && this.localEdits.snapshot.where) || "";return window.SkillsV2Model && window.SkillsV2Model.homePath ? window.SkillsV2Model.homePath(where) : where;},
      localEditTitle(){const edits=this.localEdits;if(!edits)return 'Your edits';
        const total=typeof edits.files_total==='number'?edits.files_total:(edits.files||[]).length;
        const replaced=typeof edits.replaced_total==='number'?edits.replaced_total:(edits.replaced||[]).length;
        const removed=typeof edits.removed_total==='number'?edits.removed_total:(Array.isArray(edits.removed)?edits.removed.length:null);
        if(!replaced||!total)return 'Your edits';
        const verb=removed===null?'will be replaced or removed':removed===0?'will be replaced':removed===replaced?'will be removed':'will be replaced or removed';
        if(replaced===total)return total===1?'Your edit to 1 file '+verb:'Your edits to all '+total+' files '+verb;
        return replaced===1?'Your edit to 1 of '+total+' files '+verb:'Your edits to '+replaced+' of '+total+' files '+verb;},
      localEditFiles(){return this.localEdits?.files||[];},
      localEditReplaced(){return this.localEdits?.replaced||[];},
      sourceStateText(){const review=this.sourceReview||{};
        if(!review.activation_preserved)return 'Sneck couldn’t confirm whether the skill stays on.';
        return review.resulting_disabled?'The skill stays off.':'The skill stays on.';},
      replaceSourceText(){const edits=this.localEdits;
        if(edits&&edits.state==='edited'&&edits.replaced_total>0)return 'Replace my edits and update';
        const t=this.sourceTarget||this.selected||{};
        return 'Replace the '+this.scopeLabel(t.scope)+' copy';},
      sourceRisks(){return this.sourceReview?.risk?(this.sourceReview.risk.findings||[]):null;},
      snapshotRows(){const s=this.snapshots;return !s?null:Array.isArray(s)?s:s.snapshots||[];},
      templateLines(){return String(this.templatePreview?.body||'').replace(/\r?\n$/,'').split(/\r?\n/);},
      reviewName(){const r=this.review?.registry||{};return r.slug||String(r.id||'').split('/').pop()||'skill';},
      riskCount(){const risk=this.review?.inspection?.risk;return risk?(risk.findings||[]).length:null;},
      riskLabel(){const n=this.riskCount;return n===null?'Risk not checked':n?this.plural(n,'risk finding'):'Nothing risky found';},
      hasInstalls(){return (this.found?.data||[]).some(entry=>typeof entry.installs==='number');},
      reviewValid(){const r=this.review;return !!(r&&r.inspection&&r.inspection.validation&&r.inspection.validation.valid);},
      reportTitle(){return {stats:'Context use',validate:'Validation',consumer:'Consumer explanation',doctor:'Doctor report'}[this.reportKind]||'Report';},
      projectTone(){const s=((this.workspace||{}).project||{}).status||'';return /^(accepted|ok|observed|contained|inside)/.test(s)?'ok':s==='not-requested'?'off':'warn';},
      selected(){return this.target || (this.chosen !== '' ? this.records[Number(this.chosen)] : null) || null;
      },
      selectedWritable(){const t=this.selected;
      return !!(t&&t.addressable!==false&&(t.physical_path||t.path)&&this.scopes.some(s=>s.id===t.scope&&s.writable));
      },
      registryInventory(){const query=this.search.toLowerCase();return this.records.filter(r=>r.registry_provenance&&JSON.stringify([r.name,r.registry_provenance]).toLowerCase().includes(query));},
      folderConflicts(){const names=this.files.filter(f=>/(?:^|\/)SKILL\.md(?:\.disabled)?$/.test(f.webkitRelativePath||f.name)).map(f=>(f.webkitRelativePath||f.name).split('/').slice(-2,-1)[0]);return this.records.filter(r=>r.scope==='global'&&names.includes(r.name));},
      /* A real library produces thousands of findings; render them 50 at a time
       * so the page stays a page. */
      shownFindings(){return this.findings.slice(0,this.findingsShown);},
      /* Copy pickers: a library of 2,000+ copies is unusable as one <select>.
       * A name filter narrows it; at most 200 options render, and the copy
       * already chosen always stays listed so the selection never vanishes. */
      copyChoices(){const q=this.copyFilter.trim().toLowerCase();const out=[];this.records.forEach((r,i)=>{const keep=String(i)===this.validateTarget||String(i)===this.chosen;if(keep||!q||String(r.name).toLowerCase().includes(q)||this.scopeLabel(r.scope).toLowerCase().includes(q))out.push({i,r});});return out.slice(0,200);},
      findings(){const all=(this.quality && this.quality.findings)||[],q=this.search.toLowerCase(),texts=findingHaystacks(all);
      return all.filter((f,i)=>(this.severity==='all'||f.severity===this.severity)&&texts[i].includes(q));},
      unavailableSignals(){
        const groups=new Map();
        /* A compact report carries grouped top-level rows; older/full responses
         * still carry the per-row list. Lockfiles rows are few and stay as-is. */
        const grouped=this.quality?.unavailable_signal_groups;
        const signals=[...(Array.isArray(grouped)?grouped:(this.quality?.unavailable_signals||[])), ...(this.quality?.lockfiles?.unavailable_signals||[])];
        for(const signal of signals){
          const key=signal.signal+'\0'+signal.explanation;
          const count=Number.isInteger(signal.count)&&signal.count>0?signal.count:1;
          if(!groups.has(key))groups.set(key,{...signal,count:0});
          groups.get(key).count+=count;
        }
        return [...groups.values()];
      },
      hasApmSignals(){
        return (this.quality?.lockfiles?.unavailable_signals||[]).some(({signal}) => signal === 'apm-manifest' || signal === 'apm-lock');
      },
      aiOn(){return this.trackingReady!==false&&!this.trackingError&&window.SkillsV2Model.toolGroupAvailable(this.groupsOn,'ai');},
      claudeListing(){const l=this.quality&&this.quality.claude_listing;return l&&Number(l.instances_observed)>0?l:null;},
      documentScan(){try{return BASELINES.snapshot(this.qualityEnvelope)}catch(e){return null;}},
      documentComparison(){if(!this.documentScan)return {status:'unavailable',changed:[],partial:true};return BASELINES.compare(this.documentScan,this.documentBaseline);},
      baselineLocksAvailable(){return !!(navigator.locks&&typeof navigator.locks.request==='function');},
      canSaveDocumentBaseline(){return !!this.documentScan&&!this.documentScan.partial&&!this.loading.qualityEnvelope&&!this.baselineError&&!this.baselineSaving&&this.baselineLocksAvailable;},
      registryInput() { return JSON.stringify([this.source.trim(), this.stale]); },
      runnerSignature(){return JSON.stringify([this.source.trim(),this.runner,this.runnerScope,this.agents,this.filter,this.copy,this.listOnly]);
      },
      localePreview(){return formatNumber(1234567.89,this.locale)},
    },
    watch:{registryInput:{flush:'sync',handler(){this.invalidateRegistryReview();}},runnerSignature(){this.runnerGeneration++;this.runnerPreview='';this.runnerPlan=null;this.runnerPlanError='';if(this.page==='install'&&this.tab==='runner')this.result=null;},severity(){this.findingsShown=50;},search(){this.findingsShown=50;},availableToolPage:{immediate:true,handler(page, previous) {
        this.sequence++;
        this.runnerGeneration++;
        this.runnerPreview = '';
        this.runnerPlan = null;
        this.runnerPlanError = '';
        this.loading = {};
        if (previous === 'install') this.invalidateRegistryReview();
        if (previous === 'source-update') this.retireSource();
        this.error = '';
        this.result = null;
        this.found = null;
        this.templateSaved = '';
        this.createdName = '';
        this.report = null;
        this.doctorReport = null;
        this.doctorDetailsOpen = false;
        this.$nextTick(this.revealActiveTool);
        if (page) this.loadPageEvidence(page);
      }}, target(){this.sequence++;this.retireSource();
      this.snapshots=null;this.readEarlierVersions();
      }, chosen(){this.sequence++;this.retireSource();
      this.snapshots=null;this.readEarlierVersions();
      }, historyName(v){Prefs.write('historyName',v)}, historyScope(v){Prefs.write('historyScope',v)}},
    methods:{
      ...window.SkillsV2Model.scopeMethods,
      loadPageEvidence(page) {
        if (page === 'source-update' && this.sourceReviewHandoff) {
          this.$nextTick(() => {
            if (this.alive && this.availableToolPage === page && this.sourceReviewHandoff) {
              this.loadSourceHandoff(this.sourceReviewHandoff);
            }
          });
        }
        if (page === 'profiles') this.loadCatalog();
        if (page === 'templates') { this.loadTemplates(); this.pickTemplate(''); }
        if (page === 'profiles') this.openProfiles();
        if (page === 'source-update') this.readEarlierVersions();
        if (page === 'quality') {
          this.loadProjectRoots();
          this.loadQuality();
        }
        if (page === 'workspaces') this.loadWorkspace();
        if (page === 'recovery-extra') this.loadHistory();
      },
      revealActiveTool() {
        /* Only the groups scroll; the "All tools" link above them stays put. */
        const nav = this.$refs.toolNav?.querySelector('.v2-tool-nav-scroll');
        const active = nav?.querySelector('[aria-current="page"]');
        if (!active || !active.getClientRects().length || nav.scrollHeight <= nav.clientHeight) return;
        const viewport = nav.getBoundingClientRect(), link = active.getBoundingClientRect();
        if (link.top < viewport.top + 6) nav.scrollTop += link.top - viewport.top - 6;
        else if (link.bottom > viewport.bottom - 6) nav.scrollTop += link.bottom - viewport.bottom + 6;
      },
      safeAuditLink(link){return !!(link && typeof link.url==='string' && /^https:\/\/(?:www\.)?skills\.sh\/[A-Za-z0-9._-]+\/[A-Za-z0-9._-]+\/[A-Za-z0-9._-]+\/security\/(?:agent-trust-hub|socket|snyk)$/.test(link.url));},
      human(v){const t=String(v==null?'':v).replace(/[-_]+/g,' ').trim();return t?t.charAt(0).toUpperCase()+t.slice(1):'Unknown';},
      when(iso){if(!iso)return 'Not returned';const d=new Date(iso);return isNaN(d)?String(iso):formatDate(d,this.locale,{dateStyle:'medium',timeStyle:'short'})},
      fmtN(n){return n==null||n===''?'—':formatNumber(n,this.locale)},
      sevTone(s){return SEVERITY[s]||'off';},
      sevIcon(s){return SEVERITY[s]||'info';},
      precedenceLabel(a){const s=String((a.precedence||{}).status||'');return !s||/unknown|undocumented/.test(s)?'Load order not documented':'Load order documented';},
      precedenceTone(a){const s=String((a.precedence||{}).status||'');return !s||/unknown|undocumented/.test(s)?'off':'ok';},
      toggleProfileSkill(name,checked){const set=new Set(this.profileNames);if(checked)set.add(name);else set.delete(name);this.profile.skills=[...set].join(', ');},
      addProfileName(){const n=this.profileExtra.trim();if(!n)return;this.toggleProfileSkill(n,true);this.profileExtra='';},
      newProfile(){this.profileEditing=true;this.profileName='';this.profileSaved='';this.sequence++;this.profile={name:'',description:'',skills:'',targets:'',nativeOff:''};this.profileBase=null;this.profilePreview=null;this.plan=null;},
      pretty(v){return JSON.stringify(v,null,2)},
      listingVerdict(l){const s=String((l||{}).status||'');
        if(s==='over_budget_estimate')return{text:'Over the listing budget (estimate)',tone:'warn'};
        if(s==='unknown')return{text:"Can't tell — a settings file couldn't be read",tone:'off'};
        if(s==='incomplete'||s==='within_budget')return{text:'Incomplete: bundled skills are not counted',tone:'off'};
        return{text:'Budget status not recognised',tone:'off'};},
      listingSources(l){const s=((l||{}).sources||{});const parts=[];
        for(const [k,label] of [['personal','personal'],['plugins','plugins'],['synced_plugins','synced plugins'],['synced_skills','synced skills'],['project','project']]){const i=s[k];if(!i)continue;
          parts.push(i.state==='unavailable'?`${label} not observed`:`${label} ${this.fmtN(i.listed)} listed (${this.fmtN(i.observed)} observed)`);}
        if(s.bundled&&s.bundled.counted===false)parts.push('bundled not counted (real listing is larger)');
        return parts.join('; ');},
      listingPct(l){const b=Number(((l||{}).budget||{}).budget_chars_estimate)||0;const c=Number((l||{}).listing_chars)||0;return b>0?Math.round(1000*c/b)/10:0;},
      listingFill(l){return Math.min(Math.max(this.listingPct(l),1.5),100)+'%';},
      listingOver(l){return String((l||{}).status||'')==='over_budget_estimate';},
      listingAria(l){return this.fmtN((l||{}).listing_chars)+' of about '+this.fmtN(((l||{}).budget||{}).budget_chars_estimate)+" characters in Claude Code's skill listing";},
      listingSnippet(name){return '"skillOverrides": { '+JSON.stringify(String(name))+': "name-only" }';},
      async copyListingSnippet(name){try{if(navigator.clipboard)await navigator.clipboard.writeText(this.listingSnippet(name))}catch(e){}},
      listingExcludedLabel(key){return {disabled:'Turned off on disk',skillOverrides_off:'Off in settings',unreadable:'Could not be read',name_only:'Name only',skillOverrides_user_invocable_only:'User-invocable only',disable_model_invocation:'Model invocation disabled',duplicate_name:'Duplicate name',refused_name:'Refused name'}[key]||this.human(key);},
      toggleProfileTarget(id,checked){const targets=new Set(this.profile.targets.split(',').map(s=>s.trim()).filter(Boolean));if(checked)targets.add(id);else targets.delete(id);this.profile.targets=[...targets].join(', ');},
      retireSource(){const r=this.sourceReview;
      this.sourceReview=null;
      this.sourceTarget=null;
      this.trust=false;
      if(r&&r.review_state==='pending')discardReview(r.review_id).catch(e=>{this.error='Could not cancel previous review: '+e.message})},
      async loadSourceHandoff(handoff){const generation=this.sequence;const id=handoff&&handoff.reviewId;const target=handoff&&handoff.target;if(!id||!target)return;this.$emit('source-review-consumed',id);
        try{const review=await api('/api/source-updates/reviews/'+enc(id));
          if(!this.alive||this.page!=='source-update'||generation!==this.sequence||this.target!==target){if(review.review_state==='pending')await discardReview(id);return;}
          const expectedPath=target.physical_path||target.path;const path=review.target&&review.target.physical_path;
          if(review.review_id!==id||!expectedPath||path!==expectedPath||target.name!==review.target.name||target.scope!==review.target.scope){if(review.review_state==='pending')await discardReview(id);this.error='The prepared review does not match the selected skill copy.';return;}
          this.chosen='';this.sourceTarget={name:target.name,scope:target.scope,path};this.sourceReview=review;this.sourceSuccess=null;this.trust=false;
        }catch(e){try{await discardReview(id);}catch(_e){}if(generation===this.sequence)this.error='Could not open the prepared source-update review: '+(e.message||String(e));}
      },
      async task(fn){if(this.busy)return;
       this.busy=true;
      this.error='';
      try{return await fn()}catch(e){this.error=e.message||String(e)}finally{this.busy=false}},
      async read(url,field,body){const generation=this.sequence;const token=(this.readTokens[field]||0)+1;this.readTokens[field]=token;this.loading[field]=true;this.error='';try{const data=await (body?post(url,body):api(url));if(generation===this.sequence&&token===this.readTokens[field]){this[field]=data;return data;}}catch(e){if(generation===this.sequence&&token===this.readTokens[field])this.error=e.message;}finally{if(generation===this.sequence&&token===this.readTokens[field])this.loading[field]=false;}},
      invalidateRegistryReview() {
        this.registryGeneration++;
        if (this.review) this.result = null;
        this.review = null;
        this.trust = false;
      },
      async registry() {
        if (this.busy) return;
        this.invalidateRegistryReview();
        this.result = null;
        const generation = this.registryGeneration, operation = this.op, source = this.source.trim();
        if (operation !== 'fetch') this.found = null;
        const current = () => this.alive && this.availableToolPage === 'install' && this.tab === 'registry' && generation === this.registryGeneration;
        const payload = { browse: operation === 'browse' || undefined, search: operation === 'search' ? source : undefined,
          curated: operation === 'curated' || undefined, fetch: operation === 'fetch' || undefined,
          source: operation === 'fetch' ? source : undefined, external_scan: operation === 'fetch' ? this.scanOption() : undefined,
          page: Number(this.pageNo) || 0, per_page: 25, view: this.view, allow_stale: this.stale };
        await this.task(async () => {
          let result;
          try { result = await post('/api/install', payload); }
          catch (e) { if (current()) throw e; return; }
          if (!current()) return;
          this.keepRegistryResponse(operation, result);
        });
      },
      /* A lookup keeps its list on screen while one of its entries is reviewed below it. */
      keepRegistryResponse(operation, result) {
        if (operation !== 'fetch') { this.found = result; this.foundOp = operation; }
        else if (result.review_id) this.review = result;
        else this.error = 'The server returned no review.';
      },
      isReviewing(entry){const id=(this.review?.registry||{}).id;return !!id&&(id===entry.id||id===entry.slug);},
      shortHash(value){const hash=String(value||'');return !hash?'Not returned':hash.length>24?hash.slice(0,14)+'…'+hash.slice(-4):hash;},
      async commitRegistry(){if(this.availableToolPage!=='install'||this.tab!=='registry'||!this.review||!this.trust)return;
      await this.task(async()=>{this.result=await post('/api/install',{fetch:true,review_id:this.review.review_id,trust_confirmed:true});
      this.review=null;
      this.trust=false;
      this.$emit('changed')})},
      switchInstallTab(tab){this.invalidateRegistryReview();this.runnerGeneration++;this.runnerPreview='';this.runnerPlan=null;this.runnerPlanError='';this.tab=tab;this.result=null;this.found=null;this.error='';},
      async runRunner(run){if(this.busy||(run&&this.runnerPreview!==this.runnerSignature))return;
        const signature=this.runnerSignature, generation=++this.runnerGeneration, page=this.page, tab=this.tab;
        const current=()=>generation===this.runnerGeneration&&page===this.page&&tab===this.tab&&signature===this.runnerSignature;
        const payload={source:this.source.trim(),runner:this.runner,scope:this.runnerScope,agents:this.agents.split(',').map(x=>x.trim()).filter(Boolean),skills:this.filter.trim()?[this.filter.trim()]:undefined,copy:this.copy,list_only:this.listOnly,run};
        this.runnerPreview='';this.runnerPlan=null;this.runnerPlanError='';this.result=null;
        await this.task(async()=>{let result;try{result=await post('/api/install',payload);}catch(e){if(current())throw e;return;}
          if(run){if(current())this.result=result;return;}
          let plan=null, planError='';try{plan=await post('/api/install',{...payload,preview:true});}catch(e){planError=e.message||String(e);}
          if(current()){this.result=result;this.runnerPlan=plan&&plan.registry;this.runnerPlanError=planError;this.runnerPreview=signature;}
        });
        if(run){this.$emit('changed');if(this.error)this.error+=' The command may have changed files before stopping. An inventory refresh was requested; inspect resulting files before retrying.';}
      },
      async copyCommand(){if(this.runnerPreview===this.runnerSignature&&this.result&&this.result.command)await navigator.clipboard.writeText(this.result.command)},
      folderSelectionMatches(files){return files.length===this.files.length&&files.every((file,index)=>file===this.files[index]);},
      resetFolder(files){this.files=files;this.reviewedFiles=[];this.folderReviewed=false;this.folderTrust=false;this.folderDocuments=[];},
      async reviewFolder(){if(!this.files.length||this.busy)return;
        const files=[...this.files];this.reviewedFiles=[];this.folderReviewed=false;this.folderTrust=false;
        await this.task(async()=>{const documents=[];
          for(const file of files.filter(f=>/(?:^|\/)SKILL\.md(?:\.disabled)?$/.test(f.webkitRelativePath||f.name)).slice(0,20))documents.push({path:file.webkitRelativePath||file.name,previewed:file.size<=524288,body:file.size<=524288?await file.text():'This document exceeds the 512 KiB preview limit. Inspect it locally.'});
          if(!this.folderSelectionMatches(files))return;
          this.folderDocuments=documents;this.reviewedFiles=files;this.folderReviewed=true;
        });
      },
      async uploadFolder(){if(!this.files.length||!this.folderReviewed||!this.folderTrust||this.folderConflicts.length||!this.folderSelectionMatches(this.reviewedFiles))return;
      const files=[...this.reviewedFiles];
      await this.task(async()=>{const f=new FormData();
      for(const file of files)f.append('files',file,file.webkitRelativePath||file.name);
      this.result=await api('/api/import',{method:'PUT',body:f});
      this.$emit('changed')})},
      loadCatalog(){return this.read('/api/catalog','catalog')},
      placesText(targets){return targets?.length?join(targets.map(id=>this.scopeLabel(id))):'all agents';},
      pickProfile(name){this.profileEditing=false;this.profileName=name;return this.previewProfile(name);},
      pickFirstProfile(){const first=Object.keys(this.catalog?.profiles||{})[0];this.profileName='';this.profilePreview=null;
        return first?this.pickProfile(first):undefined;},
      async openProfiles(){this.profileEditing=false;this.profileName='';this.profileSaved='';this.profilePreview=null;this.plan=null;
        await this.loadCatalog();
        if(this.page==='profiles'&&!this.profileEditing&&!this.profileName)await this.pickFirstProfile();},
      cancelProfile(){this.profileEditing=false;return this.profileName?this.previewProfile(this.profileName):this.pickFirstProfile();},
      async saveProfile() {
        const split = value => value.split(',').map(x => x.trim()).filter(Boolean);
        const form = this.profile;
        const name = form.name.trim();
        const previous = this.profileBase?.name === name ? this.profileBase.value : null;
        if (Object.hasOwn(this.catalog?.profiles || {}, name) && previous === null) {
          this.error = 'A saved profile has this name. Open it with Edit to make changes.';
          return;
        }
        const data = {
          name, description: form.description.trim(), expected_profile: previous,
          skills: split(form.skills), targets: split(form.targets), native: {off: split(form.nativeOff)},
        };
        await this.task(async () => {
          this.catalog = await post('/api/catalog/profiles', data);
          this.profileBase = {name, value: this.catalog.profiles[name]};
          this.$emit('changed');
          await this.pickProfile(name);
          this.profileSaved = name;
        });
      },
      editProfile(name,p){this.sequence++;this.profile={name,description:p.description||'',skills:(p.skills||[]).join(', '),targets:(p.targets||[]).join(', '),nativeOff:(p.native?.off||[]).join(', ')};
      this.profileBase={name,value:p};
      this.profileEditing=true;this.profileSaved='';
      this.profilePreview=null;
      this.plan=null},
      async previewProfile(name){this.plan=null;
      this.profilePreview=null;
      await this.read('/api/catalog/profiles/'+enc(name)+'/preview','profilePreview')},
      async deleteProfile(name){if(!confirm('Delete profile metadata for '+name+'? Skill files remain.'))return;
      await this.task(async()=>{this.catalog=await api('/api/catalog/profiles/'+enc(name),{method:'DELETE'});
      this.plan=null;
      this.$emit('changed');
      await this.pickFirstProfile()})},
      async previewPlan(){const seen=new Set();
      const targets=[];
      for(const m of this.profilePreview.members||[])for(const i of m.instances||[]){const t={name:m.name,scope:i.scope,path:i.path||i.physical_path||''};
      const k=JSON.stringify(t);
      if(t.name&&t.scope&&t.path&&!seen.has(k)){seen.add(k);
      targets.push(t)}}if(!targets.length){this.error='No observed instances are available to enable.';
      return}this.plan=null;this.planTargets=targets;
      await this.task(async()=>{this.reviewedPlan=await batchPlan({operation:'enable',targets,to_scopes:[],force:false});
      this.plan=this.reviewedPlan.plan})},
      async executePlan(){if(!this.plan||!this.plan.plan_id)return;
      await this.task(async()=>{this.result=await this.reviewedPlan.execute();
      this.plan=null;
      this.$emit('changed')})},
      loadTemplates(){this.read('/api/templates','templates')},
      async readTemplate(name){this.templatePreview=null;
      const read=await this.read('/api/templates/'+enc(name),'templatePreview');
      if(read)this.templateSizes={...this.templateSizes,[name]:this.templateLines.length};},
      /* An empty name picks the built-in default, which exists only in the app. */
      pickTemplate(name){this.templateNew=false;this.creating=false;this.templateSaved='';this.createdName='';
      return name?this.readTemplate(name):this.builtInTemplate();},
      startTemplate(body){this.templateNew=true;this.creating=false;this.templateSaved='';if(body!==undefined)this.templateBody=body;},
      async saveTemplate(){const name=this.templateName.trim();this.templateSaved='';
      await this.task(async()=>{await post('/api/templates',{name,body:this.templateBody||null});
      this.templateName='';this.templateBody='';this.loadTemplates();await this.pickTemplate(name);this.templateSaved=name;})},
      /* Retire any read still in flight, so it cannot replace the built-in text. */
      builtInTemplate(){this.readTokens.templatePreview=(this.readTokens.templatePreview||0)+1;this.loading.templatePreview=false;
      this.templatePreview={name:'Default',builtin:true,body:'---\nname: {name}\ndescription: A concise one-line summary of what this skill does.\nmetadata:\n  category: uncategorized\n---\n\n# {name}\n\nExplain what the skill does, when it should be invoked, and how it behaves.\n'}},
      useTemplate(){if(!this.templatePreview)return;
      this.skill.body=this.templatePreview.body.replace(/^---\s*\r?\n[\s\S]*?\r?\n---\s*(?:\r?\n|$)/,'');
      this.creating=true},
      async createSkill(){await this.task(async()=>{const p={...this.skill};
      delete p.scope;
      for(const k of Object.keys(p))if(!p[k])delete p[k];
      await post('/api/skills?scope='+enc(this.skill.scope),p);
      this.createdName=p.name;this.creating=false;
      this.$emit('changed')})},
      projectQuery(){return this.project.trim()?'&project='+enc(this.project.trim()):'';},
      changeProject(value){this.project=value;this.sequence++;this.loading={};this.error='';this.quality=null;this.qualityEnvelope=null;this.workspace=null;this.report=null;this.baselineMessage='';},
      clearProject(){this.changeProject('');return this.page==='quality'?this.loadQuality():this.loadWorkspace();},
      async loadProjectRoots(){const catalog=await this.read('/api/workspaces','projectCatalog');if(catalog)this.projectRoots=catalog.managed_roots||[];},
      async loadQuality(){this.quality=null;this.qualityEnvelope=null;this.baselineMessage='';const envelope=await this.read('/api/doctor?scope=all&hygiene=1&signals_grouped=1'+this.projectQuery(),'qualityEnvelope');if(envelope){this.quality=envelope.hygiene||null;if(!this.quality)this.error='The server returned no hygiene report.';this.loadDocumentBaseline();}},
      loadDocumentBaseline(){try{const raw=localStorage.getItem(BASELINE_KEY);this.baselineRaw=raw;this.documentBaseline=BASELINES.read(raw);this.baselineError='';}catch(e){this.documentBaseline=null;this.baselineError='The saved browser baseline is unavailable. '+(e.message||'Browser storage could not be read.');}},
      baselineStorageCurrent(expected){let raw;try{raw=localStorage.getItem(BASELINE_KEY)}catch(e){this.baselineError='Browser storage could not be read; the saved baseline was kept.';return false;}
        if(raw!==expected){this.loadDocumentBaseline();this.baselineError='The browser baseline changed in another tab. Reload the saved baseline before saving again.';return false;}return true;},
      async baselineTransaction(fn){if(this.baselineSaving)return;if(!this.baselineLocksAvailable){this.baselineError='This browser cannot coordinate baseline writes. Saving and forgetting are unavailable.';return;}
        const generation=this.sequence,expected=this.baselineRaw;this.baselineSaving=true;
        try{await navigator.locks.request(BASELINE_KEY,{mode:'exclusive'},()=>{if(!this.alive||generation!==this.sequence||!this.baselineStorageCurrent(expected))return;fn();});}
        catch(e){if(this.alive&&generation===this.sequence)this.baselineError='The saved browser baseline was kept. '+(e.message||'Browser storage could not be changed.');}
        finally{this.baselineSaving=false;}},
      async saveDocumentBaseline(replace=false){if(!this.baselineLocksAvailable)return this.baselineTransaction(()=>{});if(!this.canSaveDocumentBaseline)return;
        const scan=this.documentScan,envelope=this.qualityEnvelope;
        await this.baselineTransaction(()=>{if(envelope!==this.qualityEnvelope||this.loading.qualityEnvelope)return;
          const previous=BASELINES.read(this.baselineRaw);
          if(previous&&previous.context_id!==scan.context_id&&replace!==true){this.baselineError='A baseline from another context is saved. Choose Replace baseline to use this context.';return;}
          const baseline=BASELINES.merge(scan,previous&&previous.context_id===scan.context_id?previous:null,new Date().toISOString());
          const raw=JSON.stringify(baseline);localStorage.setItem(BASELINE_KEY,raw);
          this.baselineRaw=raw;this.documentBaseline=baseline;this.baselineError='';this.baselineMessage='Browser baseline saved. Unobserved entries from this context were retained.';
        });},
      async forgetDocumentBaseline(){await this.baselineTransaction(()=>{localStorage.removeItem(BASELINE_KEY);this.documentBaseline=null;this.baselineRaw=null;this.baselineError='';this.baselineMessage='Browser baseline forgotten.';});},
      recordFor(i){const found=this.records.filter(r=>r.name===i.name&&r.scope===i.scope&&(!(i.physical_path||i.path)||(r.physical_path||r.path)===(i.physical_path||i.path)));
      return found.length===1?found[0]:null},
      /* The AI step for one copy a finding names: none with AI off or for a copy that can't be changed. */
      copyPlace(row){return row.copies.length===1?this.scopeLabel(row.copies[0].scope):this.plural(row.copies.length,'copy','copies');},
      findingAi(finding,instance){const fix=this.aiOn&&FINDING_AI[finding.category];
      const r=fix?this.recordFor(instance):null;
      if(!r||!this.scopes.some(s=>s.id===r.scope&&s.writable))return null;
      const seen=window.SkillManagerDomain.observeRecord(r);
      return seen.readOnly||seen.linkEscape||seen.notAddressable||seen.malformedDocument?null:{...fix,record:r}},
      inspectInstance(i){const r=this.recordFor(i);
      if(r)this.$emit('inspect',r);
      else this.error='This exact instance is not in the current inventory. Refresh and try again.'},
      async showReport(kind){this.reportKind=kind;
      this.report=null;
      const url=kind==='doctor'?'/api/doctor?scope=all':'/api/stats?window='+enc(this.windowSize);
      await this.read(url,'report')},
      async loadDoctor() {
        if (this.availableToolPage !== 'doctor' || this.loading.doctorReport) return;
        this.doctorReport = null;
        this.doctorDetailsOpen = false;
        const generation = this.sequence;
        const pending = this.read('/api/doctor?scope=all&hygiene=1', 'doctorReport');
        const token = this.readTokens.doctorReport;
        await pending;
        if (generation === this.sequence && token === this.readTokens.doctorReport && !this.doctorReport && !this.error) {
          this.error = 'The server returned no report.';
        }
      },
      async validate(){const r=this.records[Number(this.validateTarget)];
      if(!r)return;
      await this.task(async()=>{this.reportKind='validate';this.report=null;
      await this.read('/api/validate','report',{name:r.name,scope:r.scope})})},
      async validateNamed(){if(!this.validationName.trim())return;await this.task(async()=>{this.reportKind='validate';this.report=null;await this.read('/api/validate','report',{name:this.validationName.trim(),scope:this.validationScope});});},
      pickProject(path){this.changeProject(path);return this.loadWorkspace();},
      markFor(id,label){return window.SkillsV2Model.agentMark(id,label).mark;},
      async loadWorkspace(){if(this.loading.workspace)return;this.workspace=null;this.report=null;const workspace=await this.read('/api/workspaces'+(this.project.trim()?'?project='+enc(this.project.trim()):''),'workspace');if(workspace)this.projectRoots=workspace.managed_roots||[];},
      async explain(){this.reportKind='consumer';
      this.report=null;
      await this.read('/api/doctor?explain='+enc(this.consumer)+(this.project.trim()?'&project='+enc(this.project.trim()):''),'report')},
      scanOption(){return this.externalScan==='off'?undefined:this.externalScan},
      scanStatus(e){return {completed:'Scanned',incomplete:'Partial scan',unavailable:'Not available',timeout:'Timed out',error:'Scan failed'}[e.status]||'Unknown'},
      scanTone(e){if(e.status==='completed')return (e.findings||[]).length?'warn':'ok';return e.status==='incomplete'?'warn':'off'},
      scanSeverity(s){return ['CRITICAL','HIGH'].includes(String(s).toUpperCase())?'bad':'warn'},
      // The first two lines of a unified diff name the files; later "---" lines are removed text.
      diffTone(line,i){if(i<2||line.startsWith('@@'))return 'meta';return line[0]==='+'?'add':line[0]==='-'?'del':''},
      preference(name,event){const value=event.target.value;if(!Prefs.set(name,value)){event.target.value=this[name==='textSize'?'size':name];this.error='Browser storage is unavailable; preferences could not be saved.';return;}
      this.$emit('preference')},
      async maintain(which){if(!confirm((which==='rebuild'?'Rebuild':'Resync')+' the index from the filesystem?'))return;
      await this.task(async()=>{this.result=await api('/api/'+which,{method:'POST'});
      this.$emit('changed')})},
      async prepareSource(){const t=this.selected;
      if(!t||!this.files.length)return;
      await this.task(async()=>{const f=new FormData();
      f.append('name',t.name);
      f.append('scope',t.scope);
      f.append('target_path',t.physical_path||t.path);
      if(this.scanOption())f.append('external_scan',this.scanOption());
      for(const file of this.files)f.append('files',file,file.webkitRelativePath||file.name);
      const r=await api('/api/source-updates/reviews',{method:'POST',body:f});
      await this.keepPreparedReview(r,t)})},
      /* A review prepared for a target that has since been left is discarded. */
      async keepPreparedReview(r,t){
      if(!this.alive||this.page!=='source-update'||this.selected!==t){if(r.review_id)await discardReview(r.review_id);
      throw Error('Target changed while the review was prepared. Review again.')}
      this.sourceTarget={name:t.name,scope:t.scope,path:t.physical_path||t.path};
      this.sourceReview=r;
      this.sourceSuccess=null},
      readEarlierVersions(){if(this.page==='source-update'&&this.selectedWritable)this.loadSnapshots();},
      pickSourceSkill(name){this.sourceName=name;const copies=this.sourceCopies;this.chosen=copies.length===1?String(copies[0].i):'';},
      markOf(scope){return window.SkillsV2Model.agentMark(scope,this.scopeLabel(scope)).mark;},
      homePath(path){return window.SkillsV2Model.homePath(path);},
      async loadSnapshots(){const t=this.selected;
      if(!t)return;
      await this.read('/api/source-updates/snapshots?name='+enc(t.name)+'&scope='+enc(t.scope)+'&target_path='+enc(t.physical_path||t.path),'snapshots')},
    /* Snapshot taken just before an applied AI proposal: restoring it undoes that change. */
    provenanceLabel(p){const what={'edit-skill':'AI edit','concise':'AI shortening','ablate':'removal test'}[p.feature]||'AI change';
      const kept=Number.isInteger(p.accepted_hunks)&&Number.isInteger(p.total_hunks)?' · kept '+p.accepted_hunks+' of '+p.total_hunks+' changes':'';
      return 'Before '+what+(p.model?' by '+p.model+(p.local?' (local)':''):'')+(p.request?': “'+p.request+'”':'')+kept;},
      async snapshotReview(s){const t=this.selected;
      if(!t||!s.snapshot_id)return;
      await this.task(async()=>{const r=await post('/api/source-updates/reviews/from-snapshot',{name:t.name,scope:t.scope,target_path:t.physical_path||t.path,snapshot_id:s.snapshot_id,external_scan:this.scanOption()});
      await this.keepPreparedReview(r,t)})},
      localEditWord(change){return {edited:'Edited',added:'Added',deleted:'Deleted'}[change]||'Changed';},
      localEditCutOff(edits){
        const listed=(list)=>Array.isArray(list)?list.length:0;
        return (typeof edits.replaced_total==='number'&&edits.replaced_total>listed(edits.replaced))||
          (typeof edits.removed_total==='number'&&edits.removed_total>listed(edits.removed));},
      localEditFate(path,change){const edits=this.localEdits;if(!edits)return '';
        const replaced=Array.isArray(edits.replaced)?edits.replaced:[];
        const removed=Array.isArray(edits.removed)?edits.removed:null;
        if(replaced.includes(path)){
          if(edits.state==='unknown'){
            if(!removed||this.localEditCutOff(edits))return 'will be replaced or removed';
            return removed.includes(path)?'will be removed':'will be replaced';}
          return removed&&removed.includes(path)?'will be removed':'will be replaced';}
        if(change==='deleted')return 'stays deleted';
        if((edits.kept||[]).includes(path))return 'kept';
        return 'not sure';},
      async copySnapshotPath(){const where=this.localEdits&&this.localEdits.snapshot&&this.localEdits.snapshot.where;if(!where)return;try{await navigator.clipboard.writeText(where);this.copiedPath=where}catch(_){this.copiedPath='failed'}},
      async cancelSource(){if(!this.sourceReview)return;
      await this.task(async()=>{await discardReview(this.sourceReview.review_id);
      this.sourceReview=null;
      this.sourceTarget=null;
      this.trust=false})},
      async restorePrevious(){const id=this.sourceSuccess&&this.sourceSuccess.snapshot_id;if(!id||this.busy)return;
      await this.snapshotReview({snapshot_id:id});},
      async applySource(){const t=this.sourceTarget;
      if(!t||!this.sourceReview||this.sourceReview.review_state!=='pending'||!this.sourceReview.validation||this.sourceReview.validation.valid!==true||!((this.sourceReview.comparison||{}).changed_files||[]).length||!this.trust)return;
      await this.task(async()=>{this.sourceSuccess=await post('/api/source-updates/reviews/'+enc(this.sourceReview.review_id)+'/commit',{name:t.name,scope:t.scope,target_path:t.path,approve:true});
      this.sourceReview=null;
      this.trust=false;
      this.snapshots=null;this.readEarlierVersions();
      this.$emit('changed')})},
      async loadHistory(){const n=++this.sequence;
      const name=this.historyName;
      const scope=this.historyScope;
      this.error='';
      try{const rows=await api('/api/history?limit=200'+(name?'&name='+enc(name):''));
      let snaps=null;
      if(name)snaps=await api('/api/history?name='+enc(name)+'&scope='+enc(scope)+'&snapshots=1');
      if(n===this.sequence&&name===this.historyName&&scope===this.historyScope){this.history=rows;
      this.textSnapshots=snaps;
      this.textSnapshotTarget={name,scope}}}catch(e){if(n===this.sequence)this.error=e.message}},
      async rollbackText(s){const t=this.textSnapshotTarget;
      if(!t||t.name!==this.historyName||t.scope!==this.historyScope||!s)return;
      if(!confirm('Restore this text snapshot for '+t.name+' in '+t.scope+'? Companion files and activation state are not restored.'))return;
      await this.task(async()=>{this.result=await api('/api/trash/'+enc(t.name)+'?snapshot='+enc(s)+'&scope='+enc(t.scope),{method:'POST'});
      this.$emit('changed');
      this.loadHistory()})},
    },
    mounted(){this.alive=true;
      this.baselineStorageListener=e=>{if(e.key===BASELINE_KEY||e.key===null){this.loadDocumentBaseline();this.baselineMessage='The saved browser baseline changed in another tab.';}};
      window.addEventListener('storage',this.baselineStorageListener);
      this.darkMedia=matchMedia('(prefers-color-scheme: dark)');
      this.motionMedia=matchMedia('(prefers-reduced-motion: reduce)');
      this.darkListener=e=>{this.systemDark=e.matches};
      this.motionListener=e=>{this.reducedMotion=e.matches};
      this.darkMedia.addEventListener('change',this.darkListener);
      this.motionMedia.addEventListener('change',this.motionListener);
      window.addEventListener('resize', this.revealActiveTool)},
    beforeUnmount(){this.alive=false;
      this.sequence++;
      window.removeEventListener('storage',this.baselineStorageListener);
      window.removeEventListener('resize', this.revealActiveTool);
      this.darkMedia.removeEventListener('change',this.darkListener);
      this.motionMedia.removeEventListener('change',this.motionListener);
      if(this.sourceReview && this.sourceReview.review_state==='pending'&&!this.sourceSuccess) discardReview(this.sourceReview.review_id).catch(()=>{});
      },
    template:`
    <section :class="['v2-tools', page==='recovery-extra'?'':'page', {'v2-tools-wide': page==='instances'||page==='workspaces'}]" :aria-busy="busy">
      <div :class="['v2-tool-layout', {'v2-tool-layout-solo': page==='recovery-extra'}]">
        <nav v-if="page!=='recovery-extra'" ref="toolNav" class="v2-tool-nav" aria-label="Tools navigation">
          <a class="v2-tool-nav-home" href="#/advanced"><span aria-hidden="true">‹</span> All tools</a>
          <div class="v2-tool-nav-scroll">
          <div v-for="g in (trackingReady && !trackingError ? navGroups : [])" :key="g.key" class="v2-tool-nav-group" role="group" :aria-labelledby="'tp-nav-' + g.key">
            <p class="v2-tool-nav-label" :id="'tp-nav-' + g.key">{{g.label}}</p>
            <a v-for="item in g.items" :key="item.id" :href="item.id === 'settings' ? '#/settings' : item.id === 'tracking' ? '#/settings/tracking' : '#/advanced/' + item.id" :aria-current="page===item.id?'page':null">{{item.name}}</a>
          </div>
          </div>
        </nav>
        <div class="v2-tool-content" :data-tool-page="page">
      <nav v-if="crumb && page!=='settings'" class="tp-crumb" aria-label="Breadcrumb"><a href="#/advanced">Advanced</a><span aria-hidden="true">/</span><span>{{crumb}}</span></nav>
      <p v-if="availableToolPage && error && page!=='doctor'" class="v2-tool-error" role="alert">{{ error }}</p>
      <p v-if="availableToolPage && busy" class="v2-tool-status" role="status"><span class="v2-dot" aria-hidden="true"></span>Working…</p><p v-else-if="availableToolPage && page!=='quality' && page!=='doctor' && Object.values(loading).some(Boolean)" class="v2-tool-status" role="status"><span class="v2-dot" aria-hidden="true"></span>Reading current evidence…</p>

      <template v-if="offGroup && !trackingError">
        <h1 class="h1" id="h1" tabindex="-1">{{offGroupName}} is switched off</h1>
        <p class="lede"><strong>{{toolName}}</strong><template v-if="toolLede"> · {{toolLede}}</template></p>
        <p class="tp-fine">{{toolName}} belongs to {{offGroupName}}, which is switched off in What to track. Turning it on brings back {{offGroupOthers.length ? 'the other tools in the group (' + offGroupOthers.join(', ') + ') and ' : ''}}their settings, which are kept.</p>
        <div class="tp-acts"><button type="button" class="btn btn-ink" @click="$emit('tool-group',offGroup.key,true)">Turn it on</button><a class="btn btn-line" href="#/settings/tracking">Open What to track</a></div>
      </template>
      <template v-else-if="!availableToolPage">
        <h1 class="h1" id="h1" tabindex="-1">{{toolName}}</h1>
        <p v-if="!trackingError" class="tp-fine" role="status">Reading tool group settings…</p>
        <div v-else class="tp-acts"><p class="tp-fine" role="alert">Could not read tool group settings.</p><button type="button" class="btn btn-line" @click="$emit('retry-tracking')">Retry settings</button></div>
      </template>
      <template v-else-if="page==='instances'">
        <h1 class="h1" id="h1" tabindex="-1">{{toolName}}</h1>
        <p class="lede">Every copy of every skill, one row per folder on disk. Select several to turn them on or off, copy them, tag them or move them to Trash in one go, after one preview. Moving to Trash can be undone.</p>
        <slot name="instances"></slot>
      </template>
      <template v-else-if="page==='doctor'">
        <h1 class="h1" id="h1" tabindex="-1">{{toolName}}</h1>
        <p class="lede">Check the library index and skill folders for problems: its index, its own data, and the skill documents and settings Sneck can read. It changes nothing.</p>
        <p class="sr-only" role="status"><template v-if="doctorSummary">Doctor results ready. {{doctorSummary.index.text}}.<template v-if="doctorSummary.partial"> Some checks could not be completed.</template></template></p>
        <section class="card tp-panel tp-doctor-card" :aria-label="doctorSummary ? 'Doctor results' : 'Doctor'">
          <header class="tp-panel-h">
            <h2>{{doctorTitle}}</h2>
            <button type="button" :class="['sm-btn', {'sm-btn--accent': !doctorReport}]" :aria-disabled="loading.doctorReport || null" @click="loadDoctor">{{error ? 'Try again' : doctorReport ? 'Run again' : 'Run Doctor'}}</button>
          </header>
          <p class="tp-fine">Nothing is changed: Doctor only reports. To rebuild the index, use <a href="#/settings">Settings → Index maintenance</a>.</p>
          <p v-if="error" class="v2-tool-error" role="alert">Could not run Doctor. {{error}}</p>
          <template v-if="doctorSummary">
            <p v-if="doctorSummary.partial" class="tp-fine">Some checks could not be completed. The report shows the evidence that was available.</p>
            <ul class="tp-findings tp-doctor-list">
              <li v-for="check in checks" :key="check.title">
                <span :class="['pill', check.tone]">{{check.pill}}</span>
                <div class="tp-f-main"><p><strong>{{check.title}}</strong></p><p>{{check.text}}</p><p v-if="check.link"><a class="tp-link" :href="check.link[0]">{{check.link[1]}}</a></p></div>
              </li>
            </ul>
            <p class="tp-fine">The index result covers the library index only. Skill checks count findings across copies and settings; the Skills table counts affected skill names, while Needs attention counts specific copy problems and split versions.</p>
            <details class="tp-more" @toggle="doctorDetailsOpen = $event.target.open">
              <summary>Details: the full report</summary>
              <pre v-if="doctorDetailsOpen" role="region" tabindex="0" aria-label="Raw Doctor evidence">{{pretty(doctorReport)}}</pre>
            </details>
          </template>
        </section>
      </template>

      <template v-else-if="page.startsWith('ai-')">
        <ai-center :page="page" :tool-name="toolName" :tool-lede="toolLede" :records="records" :scopes="scopes" :target="target" @changed="$emit('changed')" @use-draft="$emit('use-draft',$event)" @open-source-review="$emit('open-source-review',$event)" @open-record="$emit('open-record',$event)"></ai-center>
      </template>

      <template v-else-if="page==='install'">
        <h1 class="h1" id="h1" tabindex="-1">{{toolName}}</h1>
        <p class="lede">Bring a skill in from the skills.sh registry, a package command or a folder. You read it and its checks before anything is added.</p>
        <ol class="tp-steps">
          <li>
            <h2 class="tp-step-h">Where from</h2>
            <div class="seg tp-seg tp-tabs" role="group" aria-label="Install source">
              <button v-for="t in [['registry','skills.sh registry'],['runner','Package command'],['folder','Folder on this computer']]" :key="t[0]" type="button" :aria-pressed="tab===t[0]" @click="switchInstallTab(t[0])">{{t[1]}}</button>
            </div>

            <template v-if="tab==='registry'">
              <form role="search" @submit.prevent="op='search';pageNo=0;registry()">
                <label class="sm-label tp-label" for="tp-reg-q">Search skills.sh</label>
                <div class="tp-search">
                  <input id="tp-reg-q" class="field" type="search" v-model="source" required>
                  <button class="sm-btn" :disabled="busy||!source.trim()"><ic name="search"></ic> Search</button>
                </div>
              </form>
              <div class="tp-quick">
                <span>Or browse</span>
                <button v-for="v in [['all-time','Most installed'],['trending','Trending'],['hot','Hot']]" :key="v[0]" type="button" class="tp-link" :disabled="busy" @click="op='browse';view=v[0];pageNo=0;registry()">{{v[1]}}</button>
                <button type="button" class="tp-link" :disabled="busy" @click="op='curated';pageNo=0;registry()">Curated sources</button>
                <label class="tp-check"><input type="checkbox" v-model="stale"> Use cached results if offline</label>
              </div>
              <details class="tp-more">
                <summary>Have an exact skill ID?</summary>
                <form class="tp-inline" @submit.prevent="op='fetch';registry()">
                  <label class="sr-only" for="tp-reg-id">Skill ID</label>
                  <input id="tp-reg-id" class="field" v-model="source" placeholder="owner/repository/skill" required>
                  <button class="sm-btn" :disabled="busy">Fetch for review</button>
                </form>
              </details>
              <div v-if="found && Array.isArray(found.data)">
                <div class="tp-sec-h"><h3 id="tp-res-h">Registry results</h3><span class="tp-count">{{found.data.length}} shown</span></div>
                <p v-if="!found.data.length" class="tp-empty">Nothing matched. Try a broader word, or browse the most installed skills.</p>
                <table v-else class="tp-table tp-table-act tp-rowcards" role="table" aria-labelledby="tp-res-h">
                  <thead role="rowgroup"><tr role="row"><th role="columnheader" scope="col">Skill</th><th role="columnheader" scope="col">From</th><th v-if="hasInstalls" role="columnheader" scope="col">Installs</th><th role="columnheader" scope="col"><span class="sr-only">Review</span></th></tr></thead>
                  <tbody role="rowgroup">
                    <tr v-for="(entry,index) in found.data" :key="index" role="row" :class="{on:isReviewing(entry)}">
                      <td role="cell"><strong class="tp-mono">{{entry.name||entry.id||entry.slug||'Registry source'}}</strong></td>
                      <td role="cell">{{entry.source||entry.id||entry.slug||'Source not returned'}}</td>
                      <td v-if="hasInstalls" role="cell" data-label="Installs">{{fmtN(entry.installs)}}</td>
                      <td role="cell"><button class="sm-btn" type="button" :disabled="busy||!(entry.id||entry.slug)" :aria-label="'Review '+(entry.name||entry.id||entry.slug||'this entry')" @click="source=entry.id||entry.slug;op='fetch';registry()">Review</button></td>
                    </tr>
                  </tbody>
                </table>
                <div v-if="foundOp==='browse'" class="tp-pager">
                  <button type="button" class="sm-btn" :disabled="busy||Number(pageNo)<=0" @click="op='browse';pageNo=Number(pageNo)-1;registry()">Previous</button>
                  <span class="tp-count">Page {{Number(pageNo)+1}}</span>
                  <button type="button" class="sm-btn" :disabled="busy||found.data.length<25" @click="op='browse';pageNo=Number(pageNo)+1;registry()">Next</button>
                </div>
                <details class="tp-more"><summary>Raw registry response</summary><pre>{{pretty(found)}}</pre></details>
              </div>
            </template>

            <form v-if="tab==='runner'" @submit.prevent="runRunner(false)">
              <div class="tp-set">
                <label class="tp-set-row"><span><b>Source</b><small>A GitHub repository holding skills.</small></span><input class="field" v-model="source" required placeholder="owner/repository" aria-label="Source"></label>
                <label class="tp-set-row"><span><b>Runner</b><small>Package tool used to run the skills CLI.</small></span><select class="field" aria-label="Runner" v-model="runner"><option>npx</option><option>pnpm</option><option>yarn</option><option>bunx</option></select></label>
                <label class="tp-set-row"><span><b>Destination</b><small>Your user folders, or the current project.</small></span><select class="field" aria-label="Destination" v-model="runnerScope"><option value="global">Global</option><option value="project">Project</option></select></label>
                <label class="tp-set-row"><span><b>Agents</b><small>Optional, comma separated, e.g. claude-code, codex.</small></span><input class="field" v-model="agents" aria-label="Agents (comma separated)"></label>
                <label class="tp-set-row"><span><b>Only this skill</b><small>Optional skill name filter.</small></span><input class="field" v-model="filter" aria-label="Skill filter"></label>
                <div class="tp-set-row"><span><b>Options</b></span><span class="tp-checks"><label class="tp-check"><input type="checkbox" v-model="copy"> Copy instead of link</label><label class="tp-check"><input type="checkbox" v-model="listOnly"> List only</label></span></div>
              </div>
              <div class="tp-acts"><button class="sm-btn" :disabled="busy">Preview command</button></div>
            </form>

            <template v-if="tab==='folder'">
              <label class="tp-drop">
                <input type="file" class="sr-only" webkitdirectory directory multiple :disabled="busy" aria-label="Choose local skill folder" @change="resetFolder(Array.from($event.target.files))">
                <svg class="i" viewBox="0 0 24 24" aria-hidden="true"><path d="M20 20a2 2 0 0 0 2-2V8a2 2 0 0 0-2-2h-7.9a2 2 0 0 1-1.69-.9L9.6 3.9A2 2 0 0 0 7.93 3H4a2 2 0 0 0-2 2v13a2 2 0 0 0 2 2Z"/></svg>
                <b>{{ files.length ? plural(files.length,'file')+' selected' : 'Choose a skill folder' }}</b>
                <small>Imported into your library (global store). Existing skills are never overwritten here.</small>
              </label>
              <div class="tp-acts"><button type="button" class="sm-btn" :disabled="busy||!files.length" @click="reviewFolder">Review selected folder</button></div>
            </template>
          </li>

          <li>
            <h2 class="tp-step-h">Review what you’d add</h2>
            <template v-if="tab==='registry'">
              <p v-if="!review" class="tp-fine">Pick a skill above. You’ll see its checks and where it came from before anything is added.</p>
              <section v-else class="tp-review" aria-label="Review before installing">
                <h3 class="tp-mono">{{reviewName}}</h3>
                <dl class="tp-dl">
                  <dt>Comes from</dt><dd><code>{{(review.registry||{}).id||(review.registry||{}).source||'Not returned'}}</code></dd>
                  <dt>Listed on</dt><dd>skills.sh</dd>
                  <dt>Content hash</dt><dd><code>{{shortHash((review.registry||{}).registry_hash||(review.registry||{}).remote_registry_hash)}}</code></dd>
                  <dt>Review expires</dt><dd>{{when(review.review_expires_at)}}</dd>
                  <dt>Goes to</dt><dd>Your library. Trust applies to this exact artifact only.</dd>
                </dl>
                <p class="tp-checks-row"><b>Checks</b>
                  <span :class="['pill', reviewValid ? 'ok' : 'warn']">{{ reviewValid ? 'Valid' : 'Has warnings or blockers' }}</span>
                  <span :class="['pill', riskCount===0 ? 'ok' : riskCount ? 'warn' : 'off']">{{riskLabel}}</span>
                  <span v-if="!(review.inspection||{}).external_scan" class="pill off">Scanner not run</span>
                </p>
                <section v-if="(review.inspection||{}).risk" class="tp-scan" aria-label="Risk findings">
                  <div class="tp-sec-h"><h3>Risk findings <small class="tp-count">advisory</small></h3></div>
                  <p class="tp-fine">Pattern checks, not a safety verdict. Read what they point at before you trust the skill.</p>
                  <p v-if="!(review.inspection.risk.findings||[]).length" class="tp-empty">No risky patterns found.</p>
                  <p v-for="(f,i) in (review.inspection.risk.findings||[]).slice(0,50)" :key="i" :class="['tp-issue', scanSeverity(f.severity)]"><b>{{human(f.severity||'')}} · {{human(f.kind||'')}}</b> {{f.why}} <span class="tp-mono">{{f.evidence}}</span></p>
                  <p v-if="(review.inspection.risk.findings||[]).length>50" class="tp-fine">{{review.inspection.risk.findings.length-50}} more findings are in the details below.</p>
                </section>
                <p v-for="(w,i) in (((review.inspection||{}).validation||{}).warnings||[])" :key="'w'+i" class="tp-issue warn"><b>Warning</b> {{w.message}}</p>
${scanPanel('(review.inspection||{}).external_scan')}
                <ai-briefing v-if="aiOn" kind="registry" :review-id="review.review_id"></ai-briefing>
                <details class="tp-more"><summary>Review ID, full hash and check evidence</summary>
                  <dl class="tp-dl"><dt>Review ID</dt><dd><code>{{review.review_id}}</code></dd><dt>Content hash</dt><dd><code>{{(review.registry||{}).registry_hash||(review.registry||{}).remote_registry_hash||'Not returned'}}</code></dd></dl>
                  <p class="tp-fine">Risk findings are heuristics, not a safety verdict.</p><pre>{{pretty(review.inspection||{})}}</pre>
                </details>
                <label class="tp-check tp-trust"><input type="checkbox" v-model="trust"> I read the review and trust this source</label>
              </section>
            </template>

            <template v-else-if="tab==='runner'">
              <div class="tp-cmd" v-if="result && result.command && runnerPreview===runnerSignature"><code>{{result.command}}</code><button type="button" class="sm-btn" @click="copyCommand">Copy command</button></div>
              <p v-else class="tp-fine">Preview the command first. Run stays disabled until the preview matches these settings.</p>
              <div v-if="runnerPreview===runnerSignature && runnerPlan" class="tp-bridge" aria-live="polite">
                <strong>Offline registry bridge: {{runnerPlan.may_install ? 'eligible' : 'not eligible'}}</strong>
                <p class="tp-fine">This offline evidence does not verify the source or authorize a registry artifact. Running the package command can execute third-party code and change files; review the source and command first.</p>
                <p>Eligibility: {{runnerPlan.eligibility_status}}</p>
                <ul><li v-for="(blocker,i) in (runnerPlan.blockers||[])" :key="i">{{blocker}}</li></ul>
                <a v-for="link in (runnerPlan.audit_links||[]).filter(safeAuditLink)" :key="link.url" :href="link.url" target="_blank" rel="noopener noreferrer">{{link.provider}}</a>
              </div>
              <p v-if="runnerPreview===runnerSignature && runnerPlanError" class="tp-fine">Offline registry evidence unavailable: {{runnerPlanError}}. Running the command can execute third-party code and change files.</p>
            </template>

            <template v-else>
              <p v-if="!folderReviewed" class="tp-fine">Choose a folder above and review it. You’ll see its files and skill documents before anything is added.</p>
              <section v-else class="tp-review" aria-labelledby="tp-fold-h">
                <h3 id="tp-fold-h">Review folder import</h3>
                <p class="tp-fine">{{plural(folderDocuments.filter(d=>d.previewed).length,'skill document')}} previewed of {{plural(files.length,'file')}}. At most 20 documents up to 512 KiB each are shown; companion file contents are not. Server validation runs during import.</p>
                <details class="tp-more"><summary>Selected files (first {{Math.min(200,files.length)}} of {{files.length}})</summary><p v-for="file in files.slice(0,200)" :key="file.webkitRelativePath||file.name" class="tp-mono tp-fine">{{file.webkitRelativePath||file.name}}</p></details>
                <details v-for="doc in folderDocuments" :key="doc.path" class="tp-more"><summary class="tp-mono">{{doc.path}}</summary><pre>{{doc.body}}</pre></details>
                <div v-if="folderConflicts.length" class="v2-tool-error"><p>These names already exist in your library. Update the existing copy instead.</p><p class="tp-acts"><button type="button" v-for="r in folderConflicts" class="sm-btn" :key="r.name" @click="$emit('inspect',r)">Open {{r.name}}</button></p></div>
                <label class="tp-check tp-trust"><input type="checkbox" v-model="folderTrust"> I inspected the selected files, including files not previewed here, and approve the global destination</label>
              </section>
            </template>
          </li>

          <li>
            <h2 class="tp-step-h">Add it</h2>
            <template v-if="tab==='registry'">
              <div class="tp-acts">
                <button class="sm-btn sm-btn--accent" type="button" :disabled="busy||!review||!trust" @click="commitRegistry">{{review ? 'Add ' + reviewName + ' to my library' : 'Add to my library'}}</button>
                <span class="tp-fine">{{review ? 'Tick the box above first. You decide what to trust.' : 'Review a skill first.'}}</span>
              </div>
              <p v-if="result && result.name" class="tp-done" role="status">Added <b>{{result.name}}</b> to your library. <a :href="'#/skills/' + encodeURIComponent(result.name)">Open it</a></p>
            </template>
            <template v-else-if="tab==='runner'">
              <p class="tp-fine">Running this package command can execute third-party code and change files. Review the source and command before running it.</p>
              <div class="tp-acts"><button type="button" class="sm-btn sm-btn--accent" :disabled="busy||!source.trim()||runnerPreview!==runnerSignature" @click="runRunner(true)">Run command</button></div>
            </template>
            <div v-else class="tp-acts"><button type="button" class="sm-btn sm-btn--accent" :disabled="busy||!folderReviewed||!folderTrust||folderConflicts.length>0" @click="uploadFolder">Import reviewed folder</button></div>
          </li>
        </ol>

        <details v-if="tab==='registry'" class="tp-more">
          <summary>Installed from the registry ({{registryInventory.length}})</summary>
          <p class="tp-fine">Copies that carry registry provenance. This does not mean an update is available.</p>
          <template v-if="records.some(r=>r.registry_provenance)">
            <label class="sr-only" for="tp-inv-q">Search inventory</label>
            <input id="tp-inv-q" class="field tp-filter" type="search" v-model="search" placeholder="Filter installed">
            <ul class="tp-rows"><li v-for="r in registryInventory.slice(0,200)" :key="r.name+':'+r.scope+':'+(r.physical_path||r.path)" class="v2-tool-row">
              <span class="tp-row-main"><strong class="tp-mono">{{r.name}}</strong><small>{{scopeLabel(r.scope)}} · {{r.registry_provenance.id||r.registry_provenance.source||'source known'}}<template v-if="r.registry_provenance.trusted===false"> · not recorded by this app for this copy, so unverified</template></small></span>
              <button type="button" class="sm-btn" @click="$emit('inspect',r)">Open</button>
            </li></ul>
          </template>
          <p v-else class="tp-empty">None yet. Skills you install from the registry will be listed here.</p>
        </details>
      </template>

      <template v-else-if="page==='profiles'">
        <h1 class="h1" id="h1" tabindex="-1">{{toolName}}</h1>
        <p class="lede">Named sets of skills you turn on together, such as everything you use for frontend work. A profile only turns skills on. It never installs, deletes or changes their text.</p>
        <div class="tp-split tp-split-narrow">
          <div class="tp-side">
            <section class="card tp-picklist" aria-labelledby="tp-prof-h">
              <h2 id="tp-prof-h" class="sr-only">Saved profiles</h2>
              <template v-if="catalog">
                <p v-if="!profileList.length" class="tp-fine">No profiles yet.</p>
                <button v-for="p in profileList" :key="p.name" type="button" :aria-pressed="!profileEditing && profileName===p.name" @click="pickProfile(p.name)"><b>{{p.name}}</b><small>{{plural(p.count,'skill')}} · {{p.places}}</small></button>
              </template>
              <p v-else class="tp-acts"><button type="button" class="sm-btn" @click="openProfiles"><ic name="refresh"></ic> Retry profiles</button></p>
            </section>
            <button type="button" class="sm-btn tp-block-btn" :disabled="busy" @click="newProfile">New profile</button>
            <button v-if="aiOn" type="button" class="sm-btn tp-block-btn" :disabled="busy" @click="$emit('open-ai','ai-profile')">Suggest from a project</button>
          </div>
          <div class="tp-main">
            <form v-if="profileEditing" class="card tp-panel" @submit.prevent="saveProfile" aria-labelledby="tp-pform-h">
              <h2 id="tp-pform-h">{{ profileBase?.name === profile.name.trim() ? 'Edit profile' : 'Profile details' }}</h2>
              <div class="tp-grid2">
                <label class="tp-field">Name <input class="field" v-model="profile.name" required></label>
                <label class="tp-field">Description <input class="field" v-model="profile.description" placeholder="Optional"></label>
              </div>
              <fieldset class="tp-pick">
                <legend>Skills <span class="tp-count">{{profileNames.length}} chosen</span></legend>
                <input class="field tp-filter" type="search" v-model="profileFilter" placeholder="Filter skills" aria-label="Filter skills">
                <div class="tp-pick-list">
                  <label v-for="n in pickableNames" :key="n" class="tp-check"><input type="checkbox" :checked="profileNames.includes(n)" @change="toggleProfileSkill(n,$event.target.checked)"> <span class="tp-mono">{{n}}</span></label>
                  <p v-if="!pickableNames.length" class="tp-fine">No observed skills match.</p>
                </div>
                <div class="tp-inline">
                  <label class="sr-only" for="tp-extra">Add a name that is not installed</label>
                  <input id="tp-extra" class="field" v-model="profileExtra" placeholder="Add a name not installed yet" @keydown.enter.prevent="addProfileName">
                  <button type="button" class="sm-btn" :disabled="!profileExtra.trim()" @click="addProfileName">Add</button>
                </div>
                <p v-if="missingProfileNames.length" class="tp-fine">Not installed anywhere: <span v-for="n in missingProfileNames" :key="n" class="tp-tag">{{n}} <button type="button" :aria-label="'Remove '+n" @click="toggleProfileSkill(n,false)">×</button></span></p>
              </fieldset>
              <fieldset class="tp-pick"><legend>Where to apply</legend>
                <div class="tp-checks"><label v-for="s in scopes" :key="s.id" class="tp-check"><input type="checkbox" :checked="profile.targets.split(',').map(t=>t.trim()).includes(s.id)" @change="toggleProfileTarget(s.id,$event.target.checked)">{{scopeLabel(s.id)}}</label></div>
                <p class="tp-fine">None ticked means every agent. You see the exact copies before anything changes.</p>
              </fieldset>
              <label class="tp-field">Native off list
                <input class="field" v-model="profile.nativeOff" aria-describedby="tp-native-off">
              </label>
              <p id="tp-native-off" class="tp-fine">Optional. Skills to list as turned off in each agent's own settings, separated by commas (for example <code>agent-a, agent-b</code>). Used when the profile is previewed from the command line.</p>
              <div class="tp-acts"><button class="sm-btn sm-btn--accent" :disabled="busy||!profile.name.trim()">Save profile</button><button type="button" class="sm-btn" @click="cancelProfile">Cancel</button></div>
            </form>
            <section v-else-if="chosenProfile" class="card tp-panel" aria-labelledby="tp-pp-h">
              <header class="tp-panel-h">
                <div><h2 id="tp-pp-h">{{profileName}}</h2><p>{{chosenProfile.description}} {{plural((chosenProfile.skills||[]).length,'skill')}}, for {{placesText(chosenProfile.targets)}}.</p></div>
                <span class="tp-acts"><button type="button" class="sm-btn" :disabled="busy" @click="editProfile(profileName,chosenProfile)">Edit</button><button type="button" class="sm-btn tp-danger" :disabled="busy" :aria-label="'Delete '+profileName" @click="deleteProfile(profileName)">Delete…</button></span>
              </header>
              <p v-if="profileSaved===profileName" class="tp-done" role="status">Profile metadata saved.</p>
              <table v-if="profilePreview" class="tp-table tp-rowcards tp-boxed" role="table" :aria-label="'Copies in ' + profileName">
                <thead role="rowgroup"><tr role="row"><th role="columnheader" scope="col">Skill</th><th v-for="id in grid.columns" :key="id" role="columnheader" scope="col">{{id ? scopeLabel(id) : 'Any agent'}}</th></tr></thead>
                <tbody role="rowgroup">
                  <tr v-for="row in grid.rows" :key="row.name" role="row">
                    <td role="cell"><strong class="tp-mono">{{row.name}}</strong></td>
                    <td v-for="cell in row.cells" :key="cell.id" role="cell" :data-label="cell.id ? scopeLabel(cell.id) : 'Any agent'"><jf-status :status="cell.status" :label="cell.label"></jf-status></td>
                  </tr>
                </tbody>
              </table>
              <p v-else-if="!loading.profilePreview" class="tp-acts"><button type="button" class="sm-btn" @click="previewProfile(profileName)">Retry preview</button></p>
              <div v-if="profilePreview" class="tp-acts"><button type="button" class="sm-btn sm-btn--accent" :disabled="busy" @click="previewPlan">Turn on {{profileName}}…</button><span class="tp-fine">Shows exactly what changes first.</span></div>
            </section>
            <p v-else-if="catalog" class="tp-empty">{{profileList.length ? 'Choose a profile to see its skills.' : 'A profile is a named set of skills. Make one with New profile.'}}</p>
            <section v-if="plan && !profileEditing" class="card tp-panel tp-plan" aria-labelledby="tp-plan-h">
              <h2 id="tp-plan-h">Turn on {{profileName}}</h2>
              <ul class="tp-bullets">
                <li v-if="planCounts.off.length"><b>Turns on {{plural(planCounts.off.length,'copy','copies')}}:</b> {{planWhere}}.</li>
                <li v-else>Nothing to turn on: every copy found is already on.</li>
                <li v-if="planCounts.on">Already on: {{plural(planCounts.on,'copy','copies')}}. Nothing else changes.</li>
                <li v-if="planBlockers.missing.length"><b>Can’t turn on</b> {{planBlockers.missing.join(', ')}}: not installed where this profile applies. Profiles never install. <a href="#/advanced/install">Install it</a></li>
                <li v-if="planBlockers.different.length">The copies of {{planBlockers.different.join(', ')}} differ. Turning on keeps each text as it is; <a href="#/attention">fix it in Needs attention</a>.</li>
              </ul>
              <details class="tp-more"><summary>Exact copies and plan details</summary>
                <ul class="tp-rows"><li v-for="t in planTargets" :key="t.name+t.scope+t.path" class="v2-tool-row"><span class="tp-row-main"><strong class="tp-mono">{{t.name}}</strong><small>{{scopeLabel(t.scope)}} · <span class="tp-mono">{{t.path}}</span></small></span></li></ul>
                <pre>{{pretty(plan)}}</pre>
              </details>
              <div class="tp-acts"><button v-if="planCounts.off.length" type="button" class="sm-btn sm-btn--dark" :disabled="busy||!plan.plan_id" @click="executePlan">Turn on {{plural(planCounts.off.length,'copy','copies')}}</button><button type="button" class="sm-btn" @click="plan=null">Cancel</button></div>
            </section>
          </div>
        </div>
      </template>

      <template v-else-if="page==='templates'">
        <h1 class="h1" id="h1" tabindex="-1">{{toolName}}</h1>
        <p class="lede">Starting layouts for new skills. New skill offers your templates plus the built-in default, which can’t be changed.</p>
        <div class="tp-split tp-split-narrow">
          <div class="tp-side">
            <section class="card tp-picklist" aria-labelledby="tp-tl-h">
              <h2 id="tp-tl-h" class="sr-only">Available templates</h2>
              <h3>Built in</h3>
              <button type="button" :aria-pressed="!templateNew && !!templatePreview?.builtin" @click="pickTemplate('')"><b>Default</b><small>Header and one paragraph</small></button>
              <h3>Yours</h3>
              <template v-if="templates">
                <p v-if="!(templates.templates||[]).length" class="tp-fine">None yet.</p>
                <button v-for="n in templates.templates" :key="n" type="button" :aria-pressed="!templateNew && !templatePreview?.builtin && templatePreview?.name===n" @click="pickTemplate(n)"><b>{{n}}</b><small>Yours<template v-if="templateSizes[n]"> · {{plural(templateSizes[n],'line')}}</template></small></button>
              </template>
              <p v-else class="tp-acts"><button type="button" class="sm-btn" @click="loadTemplates"><ic name="refresh"></ic> Retry templates</button></p>
            </section>
            <button type="button" class="sm-btn tp-block-btn" @click="startTemplate()">New template</button>
          </div>
          <div class="tp-main">
            <form v-if="templateNew" class="card tp-panel" @submit.prevent="saveTemplate" aria-labelledby="tp-nt-h">
              <h2 id="tp-nt-h">New template</h2>
              <div class="tp-field"><label for="tp-nt-name">Name</label><input id="tp-nt-name" class="field" v-model="templateName" required aria-describedby="tp-nt-name-hint"><span id="tp-nt-name-hint" class="sm-hint">Lowercase letters, numbers and dashes.</span></div>
              <div class="tp-field"><label for="tp-nt-body">Text</label><textarea id="tp-nt-body" class="field tp-area" v-model="templateBody" rows="10" aria-describedby="tp-nt-body-hint"></textarea><span id="tp-nt-body-hint" class="sm-hint">Leave it empty to start from the default layout.</span></div>
              <div class="tp-acts"><button class="sm-btn sm-btn--accent" :disabled="busy">Save template</button><button type="button" class="sm-btn" @click="templateNew=false">Cancel</button></div>
            </form>
            <section v-else-if="templatePreview" class="card tp-panel" aria-labelledby="tp-tp-h">
              <div><h2 id="tp-tp-h">{{templatePreview.name}}</h2><p class="sm-hint">{{templatePreview.builtin ? 'Built in. It can’t be changed.' : 'Yours.'}}</p></div>
              <p v-if="templateSaved" class="tp-done" role="status">Saved <b>{{templateSaved}}</b>. New skill now offers it.</p>
              <p v-if="createdName" class="tp-done" role="status">Created <b>{{createdName}}</b>. <a :href="'#/skills/' + encodeURIComponent(createdName)">Open it</a></p>
              <pre class="tp-doc tp-numbered" tabindex="0" aria-label="Template text"><span v-for="(line,i) in templateLines" :key="i">{{line}}</span></pre>
              <div class="tp-acts"><button type="button" class="sm-btn sm-btn--accent" @click="useTemplate">Use for a new skill</button><button type="button" class="sm-btn" @click="startTemplate(templatePreview.body)">Copy into a new template</button></div>
            </section>
            <p v-else class="tp-empty">Choose a template to read it, then start a skill from it.</p>
            <form v-if="creating" class="card tp-panel" @submit.prevent="createSkill" aria-labelledby="tp-cs-h">
              <h2 id="tp-cs-h">Create skill from template</h2>
              <p class="tp-fine">Template frontmatter is dropped from the body; fill in the details below and replace any placeholders.</p>
              <div class="tp-grid2">
                <label v-for="(label, field) in fieldLabels" :key="field" :class="['tp-field',{'tp-wide':field==='description'}]">{{label}} <input class="field" v-model="skill[field]" :required="field==='name'||field==='description'"></label>
                <label class="tp-field">Save to <select class="field" aria-label="Target scope" v-model="skill.scope"><option value="global">{{scopeLabel('global')}}</option><option v-for="s in scopes.filter(s=>s.writable && s.id!=='global')" :key="s.id" :value="s.id">{{scopeLabel(s.id)}}</option></select></label>
              </div>
              <label class="tp-field">Instructions <textarea class="field tp-area" v-model="skill.body" rows="12"></textarea></label>
              <div class="tp-acts"><button class="sm-btn sm-btn--accent" :disabled="busy">Create skill</button><button type="button" class="sm-btn" @click="creating=false">Cancel</button></div>
            </form>
          </div>
        </div>
      </template>

      <template v-else-if="page==='quality'">
        <h1 class="h1" id="h1" tabindex="-1">{{toolName}}</h1>
        <p class="lede">Everything that could stop a skill from working well, in one list: broken documents, weak descriptions, copies that drifted apart and skills that don’t fit in an agent’s list. It does not certify safety or which copy an agent loads.</p>
        <template v-if="quality">
          <p v-if="qualityEnvelope&&qualityEnvelope.project" class="tp-fine" role="status">Project checked: <span class="tp-mono">{{ qualityEnvelope.project.path }}</span></p>
          <section class="card tp-panel tp-findings-card" aria-labelledby="tp-findings">
            <h2 id="tp-findings" class="tp-findings-title" tabindex="-1">Findings</h2>
            <div class="tp-toolbar">
              <div class="tp-chips" role="group" aria-label="Severity">
                <button v-for="s in ['all','error','warning','info']" :key="s" type="button" :aria-pressed="severity===s ? 'true' : 'false'" @click="severity=s">{{severityNames[s]}} <b>{{severityCounts[s]||0}}</b></button>
              </div>
              <input id="tp-q" class="field tp-filter" v-model="search" type="search" autocomplete="off" aria-label="Filter by skill or words" placeholder="Filter by skill or words">
            </div>
          <div v-if="(quality.degraded||[]).length" class="tp-partial" role="note"><ic name="info"></ic><b>Partial evidence.</b> <span v-for="(item,i) in quality.degraded" :key="i">{{human(item.section||item)}}: {{item.reason||'unavailable'}}. </span></div>
            <p class="tp-count" role="status">{{ fmtN(findings.length) }} matching {{ findings.length === 1 ? "finding" : "findings" }}<template v-if="findings.length > shownFindings.length">, showing the first {{ fmtN(shownFindings.length) }}</template></p>
            <ul class="tp-findings">
              <li v-for="(row,idx) in findingRows" :key="row.finding.id ? row.finding.id+'|'+row.finding.title : idx">
                <span :class="['pill', row.tone]"><span class="sr-only">{{human(row.finding.severity)}}: </span>{{row.label}}</span>
                <div class="tp-f-main">
                  <p v-if="row.copies.length"><strong>{{row.who}}</strong> <span class="tp-count">· {{copyPlace(row)}}</span></p>
                  <p>{{row.say}}</p>
                </div>
                <span v-if="row.copies.length" class="tp-f-acts">
                  <template v-if="row.copies.length===1"><button v-for="ai in [findingAi(row.finding,row.copies[0])].filter(Boolean)" :key="ai.tool" type="button" class="sm-btn" @click="$emit('open-ai',ai.tool,ai.record)">{{ai.label}}</button></template>
                  <button type="button" class="tp-link" @click="inspectInstance(row.copies[0])">{{row.action}}</button>
                </span>
                <details class="tp-more">
                  <summary>Details<span class="sr-only"> of {{row.finding.title}}</span></summary>
                  <div class="tp-f-b">
                    <p><b>{{row.finding.title}}</b></p>
                    <p v-if="row.finding.explanation">{{row.finding.explanation}}</p>
                    <p v-if="row.finding.recommendation" class="tp-rec"><b>Suggested:</b> {{row.finding.recommendation}}</p>
                    <p v-if="row.finding.confidence" class="tp-fine">Confidence: {{human(row.finding.confidence)}}</p>
                    <ul class="tp-rows"><li v-for="i in row.finding.instances" :key="i.scope+':'+(i.path||i.physical_path)" class="v2-tool-row"><span class="tp-row-main"><strong class="tp-mono">{{i.name}}</strong><small>{{scopeLabel(i.scope)}} · <span class="tp-mono">{{i.path||i.physical_path}}</span></small></span><span class="tp-acts"><template v-if="row.copies.length>1"><button v-for="ai in [findingAi(row.finding,i)].filter(Boolean)" :key="ai.tool" type="button" class="sm-btn" @click="$emit('open-ai',ai.tool,ai.record)">{{ai.label}}</button></template><button type="button" class="sm-btn" @click="inspectInstance(i)">Open</button></span></li></ul>
                    <ul class="tp-rows" v-if="row.finding.category==='codex-config-dead-entry'"><li v-for="e in (row.finding.evidence&&row.finding.evidence.entries)||[]" :key="e.index" class="v2-tool-row"><span class="tp-row-main"><strong class="tp-mono">{{e.path}}</strong><small>{{human(e.problem)}}<template v-if="e.suggested_path"> · use <span class="tp-mono">{{e.suggested_path}}</span></template></small></span></li></ul>
                    <details class="tp-more"><summary>Finding evidence</summary><pre role="region" tabindex="0" :aria-label="'Evidence for '+row.finding.title">{{pretty(row.finding.evidence)}}</pre></details>
                  </div>
                </details>
              </li>
            </ul>
            <div class="more-row" v-if="findings.length > findingsShown"><button type="button" class="sm-btn" @click="findingsShown += 50">Show {{ Math.min(50, findings.length - findingsShown) }} more of {{ fmtN(findings.length - findingsShown) }} remaining</button></div>
            <p v-if="!findings.length" class="tp-empty">{{severityCounts.all ? 'No findings match these filters.' : 'No findings in this report.'}}</p>
          <details v-if="unavailableSignals.length" class="tp-more evidence-limits">
            <summary>{{unavailableSignals.length}} kinds of evidence are unavailable</summary>
            <p v-for="(signal,i) in unavailableSignals" :key="i">{{human(signal.signal)}} — {{signal.explanation}} <span v-if="signal.count>1">({{signal.count}} instances)</span></p>
            <p v-if="hasApmSignals"><a class="link" href="https://microsoft.github.io/apm/reference/cli/audit/" target="_blank" rel="noopener noreferrer">Audit the project with Microsoft APM</a></p>
          </details>
          </section>
          <section v-if="claudeListing" class="card tp-panel claude-listing" aria-labelledby="tp-cl-h">
            <header class="tp-panel-h">
              <div><h2 id="tp-cl-h" tabindex="-1">What Claude Code sees</h2><p>The skill listing Claude Code builds from the copies this report observed. Bundled skills are not counted, so the real listing is larger.</p></div>
              <span class="tp-acts"><span :class="['pill', listingVerdict(claudeListing).tone]">{{ listingVerdict(claudeListing).text }}</span><span v-if="claudeListing.confidence==='partial'" class="pill off">Partial</span></span>
            </header>
            <p v-if="(claudeListing.partial_reasons||[]).length" class="claude-flags"><span v-for="(reason,i) in claudeListing.partial_reasons" :key="i" class="claude-reason">{{ reason }}</span></p>
            <div class="meter">
              <div class="ml"><span>{{ fmtN(claudeListing.listing_chars) }} of ~{{ fmtN(claudeListing.budget.budget_chars_estimate) }} characters</span><b class="num">{{ listingPct(claudeListing) }}%</b></div>
              <div class="track" role="img" :aria-label="listingAria(claudeListing)"><i :class="{warn: listingOver(claudeListing)}" :style="{width: listingFill(claudeListing)}"></i></div>
            </div>
            <p v-if="listingSources(claudeListing)" class="tp-fine">{{ listingSources(claudeListing) }}</p>
            <p class="tp-fine">{{ claudeListing.budget.assumption }}</p>
            <p v-if="aiOn && listingOver(claudeListing)"><button type="button" class="btn btn-line btn-sm" @click="$emit('open-ai','ai-budget')">Fit with AI</button></p>
            <p v-if="Number(claudeListing.chars_to_free)>0" class="claude-free"><b>Free about {{ fmtN(claudeListing.chars_to_free) }} characters.</b> Switching descriptions to name-only removes their text from the listing.</p>
            <details v-if="((claudeListing.name_only_candidates||{}).candidates||[]).length || ((claudeListing.over_cap||{}).count||0) > 0" class="tp-more claude-lists">
              <summary>Skills to shorten or show by name only</summary>
            <div v-if="((claudeListing.name_only_candidates||{}).candidates||[]).length">
              <div class="tp-sec-h"><h3>Name-only candidates</h3><span class="tp-count num">{{ fmtN(claudeListing.name_only_candidates.total) }} total</span></div>
              <p class="tp-fine">Ranked by description size only. Claude Code drops descriptions starting with the skills you use least, which this tool can't see.</p>
              <ul class="tp-rows">
                <li v-for="c in claudeListing.name_only_candidates.candidates" :key="(c.path||'')+c.name" class="v2-tool-row claude-cand">
                  <span class="tp-row-main"><strong class="tp-mono">{{ c.name }}</strong><small>{{ fmtN(c.description_chars) }} description characters · frees {{ fmtN(c.freed_chars) }} characters</small></span>
                  <span class="claude-snippet"><code>{{ listingSnippet(c.name) }}</code><button type="button" class="btn btn-soft btn-sm" @click="copyListingSnippet(c.name)">Copy</button></span>
                </li>
              </ul>
              <p v-if="claudeListing.name_only_candidates.omitted" class="tp-fine">{{ fmtN(claudeListing.name_only_candidates.omitted) }} more candidates not shown.</p>
            </div>
            <div v-if="((claudeListing.over_cap||{}).count||0) > 0">
              <div class="tp-sec-h"><h3>Descriptions cut per skill</h3><span class="tp-count num">{{ fmtN(claudeListing.over_cap.count) }}</span></div>
              <p class="tp-fine">Descriptions longer than {{ fmtN(claudeListing.over_cap.max_description_chars || claudeListing.max_description_chars) }} characters are cut even within budget.</p>
              <p class="tp-mono tp-fine">{{ (claudeListing.over_cap.names||[]).join(', ') }}<span v-if="claudeListing.over_cap.omitted"> and {{ fmtN(claudeListing.over_cap.omitted) }} more</span></p>
            </div>
            </details>
            <details class="tp-more claude-excluded">
              <summary>What this estimate leaves out</summary>
              <ul class="tp-rows"><li v-for="(count,key) in (claudeListing.excluded||{})" :key="key" class="v2-tool-row"><span>{{ listingExcludedLabel(key) }}</span><span class="tp-count num">{{ fmtN(count) }}</span></li></ul>
              <p class="tp-fine">{{ fmtN(claudeListing.instances_observed) }} instances observed, {{ fmtN(claudeListing.listed_skills) }} entries listed.</p>
            </details>
          </section>
          <p v-else class="tp-empty">No Claude Code skills were observed in this report, so the listing budget is not estimated.</p>
          <div class="tp-cards">
            <section class="card tp-mini" aria-labelledby="tp-s1">
              <h2 id="tp-s1" class="tp-eyebrow">Doctor</h2>
              <p class="tp-big">{{qualityEnvelope && qualityEnvelope.ok===true ? 'The library index matches the files.' : qualityEnvelope && qualityEnvelope.ok===false ? 'The library index needs attention.' : 'Open Doctor for the index checks.'}}</p>
              <a class="tp-link" href="#/advanced/doctor">Open Doctor</a>
            </section>
            <section class="card tp-mini" aria-labelledby="tp-s2">
              <h2 id="tp-s2" class="tp-eyebrow">Check a name</h2>
              <input class="field" v-model="checkName" aria-label="Skill name to check" autocomplete="off" spellcheck="false" placeholder="release-notes">
              <p v-if="nameVerdict" :class="['tp-verdict', {bad: !nameVerdict.ok}]" role="status">{{nameVerdict.text}}</p>
            </section>
            <section class="card tp-mini" aria-labelledby="tp-s3">
              <h2 id="tp-s3" class="tp-eyebrow">Largest skills</h2>
              <ol v-if="largestSkills.length" class="tp-largest"><li v-for="(s,i) in largestSkills" :key="i"><button type="button" class="tp-link" @click="inspectInstance(s)">{{s.name}}</button> · {{scopeLabel(s.scope)}} · about {{fmtN(s.tokens)}} tokens</li></ol>
              <p v-else>No sizes in this report.</p>
              <p>Counted only when a skill loads.</p>
            </section>
          </div>
        </template>
        <p v-else-if="loading.qualityEnvelope" class="tp-empty" role="status">Reading hygiene evidence…</p>
        <p v-else-if="project && !error" class="tp-empty">This folder has not been read yet. Choose Inspect project below.</p>
        <p v-else class="tp-empty">Hygiene evidence is unavailable. <button type="button" class="sm-btn" @click="loadQuality">Retry</button></p>
        <details class="tp-more tp-options">
          <summary>Project, document changes and more checks<span v-if="documentComparison.changed_count" class="tp-count"> · {{fmtN(documentComparison.changed_count)}} changed</span></summary>
          <div class="tp-options-body">
            <section-jumps v-if="quality" :sections="qualitySections"></section-jumps>
            ${projectPicker('loadQuality')}
            <p><button type="button" class="sm-btn" @click="loadQuality">Refresh</button></p>
            <template v-if="quality">
          <section class="card tp-panel document-changes" aria-labelledby="tp-document-changes">
            <header class="tp-panel-h"><div><h2 id="tp-document-changes" tabindex="-1">Skill document changes</h2><p>Compare observed primary documents with a baseline you save in this browser.</p></div><span v-if="documentComparison.changed_count" class="pill warn">{{fmtN(documentComparison.changed_count)}} changed</span></header>
            <p class="tp-fine">Covers primary SKILL.md text only. Scripts, references, settings, activation changes and selected-project-only listing entries are outside this comparison. A match does not certify safety.</p>
            <p v-if="baselineError" class="v2-tool-error" role="alert">{{baselineError}}</p>
            <p v-if="baselineMessage" class="tp-fine" role="status">{{baselineMessage}}</p>
            <p v-if="!baselineLocksAvailable" class="tp-fine">This browser cannot coordinate baseline writes. Comparisons remain available; saving and forgetting are unavailable.</p>
            <p v-if="documentComparison.status==='unavailable'" class="tp-empty">Document fingerprints are unavailable for this scan.</p>
            <p v-else-if="documentComparison.status==='missing'" class="tp-fine">No baseline is saved in this browser.</p>
            <p v-else-if="documentComparison.status==='other-context'" class="tp-fine">The saved baseline belongs to another library or project context. It has not been replaced.</p>
            <template v-else>
              <p class="tp-fine">Compared {{fmtN(documentComparison.compared_count)}} currently observed {{documentComparison.compared_count===1?'document':'documents'}}. <template v-if="!documentComparison.changed_count">No text changes among these matching observations.</template></p>
              <p class="tp-fine" v-if="documentBaseline">Last saved {{when(documentBaseline.captured_at)}}.</p>
              <ul v-if="documentComparison.changed.length" class="tp-rows"><li v-for="item in documentComparison.changed" :key="item.id" class="v2-tool-row"><span class="tp-row-main"><strong class="tp-mono">{{item.name}}</strong><small>{{scopeLabel(item.scope)}} · instance {{item.id.slice(0,12)}}</small></span><span class="pill warn">Document changed</span></li></ul>
              <p v-if="documentComparison.changed_count>documentComparison.changed.length" class="tp-fine">Only the first {{documentComparison.changed.length}} of {{documentComparison.changed_count}} changed documents are shown.</p>
              <p v-if="documentComparison.unobserved_count" class="tp-fine">{{fmtN(documentComparison.unobserved_count)}} saved entries were not observed in this scan. Their current state is unknown.</p>
            </template>
            <p v-if="documentScan&&documentScan.partial" class="tp-fine">Sneck could not finish all checks. The saved baseline cannot be updated.</p>
            <div class="tp-acts">
              <button v-if="documentComparison.status==='other-context'" type="button" class="btn btn-line" :disabled="!canSaveDocumentBaseline" @click="saveDocumentBaseline(true)">Replace baseline for this context</button>
              <button v-else type="button" class="btn btn-line" :disabled="!canSaveDocumentBaseline" @click="saveDocumentBaseline()">{{documentBaseline?'Update baseline with this scan':'Save browser baseline'}}</button>
              <button type="button" class="btn btn-soft" @click="loadDocumentBaseline">Reload saved baseline</button>
              <button v-if="baselineRaw!==null" type="button" class="btn btn-soft" :disabled="baselineSaving||!baselineLocksAvailable" @click="forgetDocumentBaseline">Forget browser baseline</button>
            </div>
            <p class="tp-fine">Saving keeps only opaque context and instance identifiers, document hashes and a timestamp in this browser's storage for this server address. It retains unobserved entries, sends nothing and changes no skill files. The browser baseline can be edited or cleared and is advisory; scans are not atomic or guaranteed exhaustive.</p>
          </section>
            </template>
            <h2 id="tp-diagnostics" class="tp-diagnostics-title" tabindex="-1">Diagnostics</h2>
            <div class="tp-cards">
            <section class="card tp-mini" aria-labelledby="tp-d1">
              <h3 id="tp-d1">Validate a copy</h3><p>Check one document against the skill format.</p>
              <label class="sr-only" for="tp-validate-filter">Filter copies</label><input id="tp-validate-filter" class="field" type="search" v-model="copyFilter" placeholder="Filter by skill or agent" autocomplete="off">
              <select class="field" aria-label="Instance to validate" v-model="validateTarget"><option value="">{{ copyFilter ? 'Choose one of ' + fmtN(copyChoices.length) + (copyChoices.length === 200 ? '+' : '') + ' matches' : 'Choose a copy' }}</option><option v-for="c in copyChoices" :key="c.i" :value="String(c.i)">{{c.r.name}} ({{scopeLabel(c.r.scope)}})</option></select>
              <button class="btn btn-line btn-sm" :disabled="validateTarget===''||busy" @click="validate">Validate</button>
              <details class="tp-more"><summary>By name and scope</summary><form class="tp-stack" @submit.prevent="validateNamed"><label class="tp-field">Skill name<input class="field" v-model="validationName" required></label><label class="tp-field">Validation scope<select class="field" aria-label="Validation scope" v-model="validationScope"><option v-for="s in scopes" :key="s.id" :value="s.id">{{scopeLabel(s.id)}}</option></select></label><button class="btn btn-soft btn-sm" :disabled="busy">Validate named skill</button></form></details>
            </section>
            <section class="card tp-mini" aria-labelledby="tp-d2">
              <h3 id="tp-d2">Doctor</h3><p>Compare the index with the files on disk and list anything out of step.</p>
              <button class="btn btn-line btn-sm" @click="showReport('doctor')">Run doctor</button>
            </section>
            <section class="card tp-mini" aria-labelledby="tp-d3">
              <h3 id="tp-d3">Context use</h3><p>Estimate how much of a model's window your skills would take if read in full.</p>
              <select class="field" aria-label="Context window" v-model="windowSize"><option value="claude">Claude</option><option value="claude-haiku">Claude Haiku</option><option value="gpt-5.6">GPT-5.6</option><option value="gpt-5">GPT-5</option><option value="gpt-4o">GPT-4o</option><option value="gemini">Gemini</option><option value="gemini-2m">Gemini 2M</option></select>
              <button class="btn btn-line btn-sm" @click="showReport('stats')">Statistics</button>
            </section>
            </div>
          <section v-if="report" class="card tp-panel" aria-live="polite" aria-labelledby="tp-rep-h">
            <header class="tp-panel-h"><div><h2 id="tp-rep-h">{{reportTitle}}</h2></div>
              <span v-if="reportKind==='validate'" :class="['pill', report.valid?'ok':'bad']">{{report.valid?'Valid':'Validation issues found'}}</span>
              <span v-if="reportKind==='doctor'" :class="['pill', report.ok===true?'ok':report.ok===false?'warn':'off']">Index consistency: {{report.ok===true?'No issues reported':report.ok===false?'Attention needed':'See details'}}</span></header>
            <template v-if="reportKind==='stats'">
              <div class="tp-stats"><div><b class="num">{{fmtN(report.all_total)}}</b><small>copies observed</small></div><div><b class="num">{{fmtN(report.all_tokens)}}</b><small>estimated tokens</small></div><div><b class="num">{{report.window_tokens ? (Math.round(1000*report.all_tokens/report.window_tokens)/10)+'%' : '—'}}</b><small>of the {{report.window}} window</small></div></div>
              <p class="tp-fine">{{report.has_tiktoken?'Counted from the text.':'Estimated from text length.'}} The available space can vary.</p>
              <ul class="tp-rows"><li v-for="s in report.scopes||[]" :key="s.id" class="v2-tool-row"><span>{{scopeLabel(s.id)}}</span><span class="tp-count num">{{fmtN(s.count)}} {{s.count===1?'skill':'skills'}} · {{fmtN(s.tokens)}} tokens</span></li></ul>
              <h3 v-if="(report.largest||[]).length" class="tp-eyebrow tp-gap">Largest</h3>
              <ul class="tp-rows"><li v-for="(r,i) in report.largest||[]" :key="i" class="v2-tool-row"><span class="tp-row-main"><strong class="tp-mono">{{r.name}}</strong><small>{{scopeLabel(r.scope)}} · {{fmtN(r.tokens)}} tokens</small></span><button class="btn btn-line btn-sm" @click="inspectInstance(r)">Open</button></li></ul>
            </template>
            <p v-if="report.degraded && report.degraded.length" class="tp-fine">Incomplete evidence: {{report.degraded.map(d=>human(d.section||d)).join(', ')}}.</p>
            <ul v-if="(report.issues||[]).length" class="tp-rows"><li v-for="(issue,i) in report.issues" :key="i" class="v2-tool-row"><span><span :class="['tp-sev', sevTone(issue.level||issue.severity)]"><ic :name="sevIcon(issue.level||issue.severity)"></ic></span> {{human(issue.level||issue.severity)}} · {{issue.message||issue}}</span></li></ul>
            <div v-if="reportKind==='doctor'">
              <div v-for="(value,key) in report" :key="key" v-show="Array.isArray(value) && value.length" class="tp-doctor">
                <h3>{{human(key)}} <span class="tp-count">{{Array.isArray(value)?value.length:''}}</span></h3>
                <p v-for="(row,i) in value" :key="i" class="tp-mono tp-fine">{{typeof row==='object'?pretty(row):row}}</p>
              </div>
              <p class="tp-fine"><a href="#/settings">Index maintenance</a> rebuilds the index from the files.</p>
            </div>
            <details class="tp-more"><summary>Report details</summary><pre>{{pretty(report)}}</pre></details>
          </section>
          </div>
        </details>
      </template>

      <template v-else-if="page==='workspaces'">
        <h1 class="h1" id="h1" tabindex="-1">{{toolName}}</h1>
        <p class="lede">Every folder each agent reads skills from, for you and for one project at a time, and whether that folder is really there. This page only reads.</p>
        <div class="tp-acts tp-where-head">
          <label for="tp-where-project"><b>Project folder</b></label>
          <select id="tp-where-project" class="field" :value="project.trim()" :disabled="loading.workspace" @change="pickProject($event.target.value)"><option value="">No project</option><option v-for="path in projectChoices" :key="path" :value="path">{{homePath(path)}}</option></select>
          <button v-if="aiOn" type="button" class="sm-btn" @click="$emit('open-ai','ai-conflicts')">Check for contradictions</button>
        </div>
        <details class="tp-more"><summary>Enter a folder path</summary>
          ${projectPicker('loadWorkspace')}
        </details>
        <template v-if="workspace">
          <section v-if="(workspace.project||{}).path || (workspace.project||{}).status!=='not-requested'" class="card tp-panel" aria-labelledby="tp-po-h">
            <header class="tp-panel-h"><div><h2 id="tp-po-h">Project</h2><p class="tp-mono">{{(workspace.project||{}).path||'No path requested'}}</p></div><span :class="['pill', projectTone]">Status: {{human((workspace.project||{}).status)}}</span></header>
            <ul class="tp-rows"><li v-for="root in ((workspace.project||{}).skills_roots||[])" :key="root.path" class="v2-tool-row"><span class="tp-mono">{{root.path}}</span><span :class="['pill', root.exists?'ok':'off']">{{root.exists?'Found':'Not present'}}</span></li></ul>
          </section>
          <table v-if="folderRows.length" class="tp-table tp-boxed tp-rowcards tp-where" role="table" aria-label="Folders each agent reads">
            <thead role="rowgroup"><tr role="row"><th role="columnheader" scope="col">Agent</th><th role="columnheader" scope="col">Looks in</th><th role="columnheader" scope="col">Kind</th><th role="columnheader" scope="col">On disk</th><th role="columnheader" scope="col">Skills</th><th role="columnheader" scope="col">Actually loaded</th></tr></thead>
            <tbody role="rowgroup"><tr role="row" v-for="row in folderRows" :key="row.agent+'|'+row.key">
              <td role="cell"><span class="agm" :data-a="markFor(row.agent,row.label)" aria-hidden="true"></span> <b>{{row.label}}</b></td>
              <td role="cell"><code class="tp-mono">{{row.path}}</code></td>
              <td role="cell">{{row.kind}}</td>
              <td role="cell"><span :class="['pill', row.disk[0]]">{{row.disk[1]}}</span></td>
              <td role="cell" class="num"><span class="tp-cell-label">Skills: </span>{{row.skills ?? '—'}}</td>
              <td role="cell"><span class="tp-cell-label">Actually loaded: </span><span class="pill off">Unknown</span></td>
            </tr></tbody>
          </table>
          <div class="card tp-mini"><h2 class="tp-eyebrow">Why “Unknown”?</h2><p class="tp-big">Only the agent itself knows which skills it loaded in a session. Sneck reads folders and settings, so it says what it saw and never guesses the rest.</p></div>
        </template>
        <p v-else-if="!loading.workspace" class="tp-acts"><button type="button" class="sm-btn" @click="loadWorkspace">Retry workspaces</button></p>
        <details class="tp-more tp-options">
          <summary>Details: the rules Sneck follows for each agent</summary>
          <div class="tp-options-body">
            <template v-if="workspace">
          <section class="card tp-panel discovery-evidence" aria-labelledby="tp-discovery-h">
            <header><h2 id="tp-discovery-h">Skill discovery evidence</h2><p class="tp-fine">Compare an inventoried skill with each consumer's recorded folder rules. Matching a root does not prove the consumer loads it.</p></header>
            <label class="tp-field" for="tp-discovery-name">Skill name<input id="tp-discovery-name" class="field tp-mono" v-model.trim="discoveryName" list="tp-discovery-names" autocomplete="off" spellcheck="false" placeholder="Choose an inventoried skill"></label>
            <datalist id="tp-discovery-names"><option v-for="name in discoveryOptions" :key="name" :value="name"></option></datalist>
            <p class="tp-fine">Uses the current inventory. Selecting a project above does not add that project's skills to this table. Settings not observed for a consumer remain unknown; no precedence winner is chosen.</p>
            <p v-if="discoveryName&&discoveryEvidence.partial" class="tp-fine">Some root mappings are absent from this inventory, or an evidence limit was reached. Root aliases may share an inventory scope.</p>
            <p v-if="discoveryName&&!discoveryEvidence.instances_observed" class="tp-empty">No copy of this skill was observed in the inspected inventory rows.</p>
            <template v-else-if="discoveryName">
              <ul class="tp-rows"><li v-for="consumer in discoveryEvidence.rows" :key="consumer.id" class="v2-tool-row">
                <span class="tp-row-main"><strong>{{consumer.label}}</strong><small>{{consumer.observed?consumer.observed+' observed '+(consumer.observed===1?'copy':'copies')+' in matching roots':consumer.scope_mapping_unknown?'Root match unverified; scope not represented':'No matching copy observed'}}<template v-if="consumer.disabled"> · {{consumer.disabled}} disabled on disk</template><template v-if="consumer.unreadable"> · {{consumer.unreadable}} unreadable</template></small><small>Native declarations: {{consumer.declarations.length?consumer.declarations.join(', '):'unknown'}} · {{consumer.order==='documented'?'Load order documented':'No documented winner'}}</small></span>
                <a v-if="consumer.source" class="btn btn-line btn-sm" :href="consumer.source" target="_blank" rel="noopener noreferrer" :aria-label="consumer.label+' discovery source'">Source</a>
              </li></ul>
            </template>
          </section>
          <section class="tp-sec" aria-labelledby="tp-ad-h">
            <div class="tp-sec-h"><h2 id="tp-ad-h">Agents and their skill folders</h2></div>
            <ul class="tp-rows">
              <li v-for="adapter in workspace.adapters||[]" :key="adapter.id" class="tp-adapter">
                <div class="v2-tool-row">
                  <span class="tp-row-main"><strong>{{adapter.label}}</strong><small v-if="adapter.reload">Picks up changes: {{adapter.reload}}</small></span>
                  <span class="tp-acts"><span v-if="adapter.status==='verified'" class="pill ok"><ic name="ok"></ic>Verified</span><span :class="['pill', precedenceTone(adapter)]" :title="(adapter.precedence||{}).notes"><ic :name="precedenceTone(adapter)==='ok'?'ok':'info'"></ic>{{precedenceLabel(adapter)}}</span><button type="button" class="sm-btn" @click="consumer=adapter.id;explain()">Explain</button></span>
                </div>
                <details class="tp-more"><summary>Folders and notes</summary><p v-if="(adapter.precedence||{}).notes" class="tp-fine">{{(adapter.precedence||{}).notes}}</p><p v-for="(root,i) in adapter.candidate_roots" :key="i" class="tp-mono tp-fine">{{root.absolute_path||root.relative_path||root.scope||'unknown'}}</p></details>
              </li>
            </ul>
          </section>
            </template>
          <form class="tp-inline tp-gap" @submit.prevent="explain">
            <label class="tp-field">Consumer to explain <select class="field" v-model="consumer" required><option value="" disabled>Choose an agent</option><option v-for="a in (workspace&&workspace.adapters)||[]" :key="a.id" :value="a.id">{{a.label}}</option></select></label>
            <button class="btn btn-soft" :disabled="!consumer">Explain consumer</button>
          </form>
          <section v-if="report" class="card tp-panel" aria-live="polite" aria-labelledby="tp-wr-h">
            <header class="tp-panel-h"><div><h2 id="tp-wr-h">{{reportTitle}}</h2><p v-if="report.explain && report.explain.resolution">Resolution: {{human(report.explain.resolution)}}</p></div></header>
            <p v-if="report.degraded && report.degraded.length" class="tp-fine">Incomplete evidence: {{report.degraded.map(d=>human(d.section||d)).join(', ')}}.</p>
            <p v-for="(issue,i) in (report.issues||[])" :key="i">{{human(issue.level||issue.severity)}} · {{issue.message||issue}}</p>
            <details class="tp-more" open><summary>Report details</summary><pre>{{pretty(report)}}</pre></details>
          </section>
          </div>
        </details>
      </template>

      <template v-else-if="page==='settings'">
        <h1 class="h1" id="h1" tabindex="-1">{{toolName}}</h1>
        <p class="lede">Appearance and scanning are stored in this browser only.</p>
        <section class="card tp-panel tp-track" aria-labelledby="tp-track-h">
          <h2 id="tp-track-h">What to track</h2>
          <p>{{trackingLine || 'Choose which agents, project folders and tool groups the app shows.'}}</p>
          <p><a class="tp-link" href="#/settings/tracking">What to track</a></p>
        </section>
        <section class="card tp-panel" aria-labelledby="tp-ap-h">
          <h2 id="tp-ap-h">Appearance</h2>
          <div class="tp-set">
            <div class="tp-set-row"><label for="tp-theme"><b>Theme</b><small>System follows your OS (currently {{systemDark?'dark':'light'}}).</small></label><select id="tp-theme" class="field" aria-label="Theme" :value="theme" @change="preference('theme',$event)"><option v-for="choice in prefs.theme" :key="choice" :value="choice">{{preferenceLabels[choice]}}</option></select></div>
            <div class="tp-set-row"><label for="tp-size"><b>Text size</b><small>Large raises every text size in the app by about 13%.</small></label><select id="tp-size" class="field" aria-label="Text size" :value="size" @change="preference('textSize',$event)"><option v-for="choice in prefs.textSize" :key="choice" :value="choice">{{preferenceLabels[choice]}}</option></select></div>
            <div class="tp-set-row"><label for="tp-loc"><b>Regional format</b><small>Numbers and dates: <span class="num">{{localePreview}}</span>. Does not translate the interface.</small></label><select id="tp-loc" class="field" aria-label="Regional format" :value="locale" @change="preference('locale',$event)"><option v-for="choice in prefs.locale" :key="choice" :value="choice">{{preferenceLabels[choice]}}</option></select></div>
          </div>
          <p class="tp-fine">Reduced motion is {{reducedMotion?'on':'off'}} in your OS; animations follow it automatically.</p>
        </section>
        <section class="card tp-panel" aria-labelledby="tp-sc-h">
          <h2 id="tp-sc-h">Security scanner</h2>
          <p class="tp-fine">Optionally run NVIDIA SkillSpector on a skill while you review a registry fetch or an update. Its findings are shown beside the review and never block or allow anything. It must be installed separately (<code>uv tool install skillspector</code>).</p>
          <div class="tp-set">
            <div class="tp-set-row"><label for="tp-scan"><b>Scan during reviews</b><small v-if="externalScan==='off'">Off. Nothing extra runs.</small><small v-else-if="externalScan==='static'">Pattern checks on this machine. Dependency names the skill declares may be sent to api.osv.dev.</small><small v-else>Adds SkillSpector's LLM review with your own key. Skill file contents are sent to that provider.</small></label><select id="tp-scan" class="field" aria-label="Scan during reviews" v-model="externalScan" @change="preference('externalScan',externalScan)"><option value="off">Off</option><option value="static">Static checks</option><option value="llm">Static + your LLM key</option></select></div>
          </div>
          <p v-if="externalScan==='llm'" class="tp-fine">Bring your own key: set <code>SKILLSPECTOR_PROVIDER</code> and that provider's key (for example <code>ANTHROPIC_API_KEY</code>) in the terminal before starting <code>sneck webui</code>. The key is passed only to SkillSpector, only for scans you ask for, and is never stored or shown here.</p>
        </section>
        <section class="card tp-panel" aria-labelledby="tp-ix-h">
          <h2 id="tp-ix-h">Index maintenance</h2>
          <p class="tp-fine">The files on disk are the truth; the index is a cache. Neither action edits a skill or repairs a broken document.</p>
          <div class="tp-set">
            <div class="tp-set-row"><span><b>Resync index</b><small>Add, refresh and drop rows to match the folders. Safe to run any time.</small></span><button class="btn btn-line" :disabled="busy" @click="maintain('resync')">Resync index</button></div>
            <div class="tp-set-row"><span><b>Rebuild index</b><small>Delete the index and read every folder again.</small></span><button class="btn btn-line" :disabled="busy" @click="maintain('rebuild')">Rebuild index</button></div>
          </div>
        </section>
        <ai-center page="ai-settings" tool-name="AI service" :section="true" :actions-shown="aiOn" :actions-ready="trackingReady!==false&&!trackingError" :records="records" :scopes="scopes" @toggle-actions="$emit('tool-group','ai',$event)" @changed="$emit('changed')"></ai-center>
      </template>

      <template v-else-if="page==='source-update'">
        <h1 class="h1" id="h1" tabindex="-1">{{toolName}}</h1>
        <p class="lede">Replace one copy of a skill with a newer version from a folder, for example one you pulled from your team’s repository. You see every file that changes first.</p>
        <ol class="tp-steps">
          <li>
            <h2 class="tp-step-h">Which copy to update</h2>
            <template v-if="!target">
              <div v-if="skillNames.length>50" class="tp-field tp-short"><label for="tp-source-filter">Filter skills</label><input id="tp-source-filter" class="field" type="search" v-model="copyFilter" autocomplete="off" :disabled="busy||!!sourceReview"></div>
              <div class="tp-field tp-short"><label for="tp-source-skill">Skill</label><select id="tp-source-skill" class="field" :value="sourceName" @change="pickSourceSkill($event.target.value)" :disabled="busy||!!sourceReview"><option value="">Choose a skill</option><option v-for="n in sourceNames" :key="n" :value="n">{{n}}</option></select></div>
              <fieldset v-if="sourceName" class="tp-radios" :disabled="busy||!!sourceReview"><legend>Copy</legend>
                <label v-for="c in sourceCopies" :key="c.i" class="tp-check"><input type="radio" name="tp-source-copy" :value="String(c.i)" v-model="chosen"><span class="agm" :data-a="markOf(c.r.scope)" aria-hidden="true"></span><span>{{scopeLabel(c.r.scope)}}</span><span class="tp-mono tp-path">{{homePath(c.r.physical_path||c.r.path)}}</span></label>
              </fieldset>
            </template>
            <p v-else-if="selected" class="tp-target"><strong class="tp-mono">{{selected.name}}</strong> in {{scopeLabel(selected.scope)}}<small class="tp-mono">{{homePath(selected.physical_path||selected.path)}}</small></p>
            <p v-if="selected && !selectedWritable" class="v2-tool-error">This copy can’t be written by the app. Choose a copy in a writable folder.</p>
            <p class="tp-fine">Only this one copy changes. To bring the others along afterwards, make them match from the Skills table.</p>
          </li>
          <li v-if="selectedWritable">
            <h2 class="tp-step-h">Choose the newer folder and review it</h2>
            <form v-if="!sourceReview" class="tp-acts" @submit.prevent="prepareSource">
              <label class="sm-btn tp-file"><input type="file" class="sr-only" webkitdirectory directory multiple aria-label="Candidate folder" @change="files=Array.from($event.target.files)">Choose a folder…</label>
              <span class="tp-mono tp-fine">{{folderLabel}}</span>
              <button class="sm-btn" :disabled="busy||!files.length">Review candidate</button>
            </form>
            <details v-if="!sourceReview" class="tp-more">
              <summary>Earlier versions of this copy<template v-if="snapshotRows"> ({{snapshotRows.length}})</template></summary>
              <p v-if="!snapshotRows" class="tp-acts"><button type="button" class="sm-btn" @click="loadSnapshots">Read earlier versions</button></p>
              <p v-else-if="!snapshotRows.length" class="tp-empty">No snapshots kept for this copy yet.</p>
              <ul v-else class="tp-rows"><li class="v2-tool-row" v-for="s in snapshotRows" :key="s.snapshot_id"><span class="tp-row-main"><strong>{{when(s.created_at)}}</strong><small v-if="s.provenance">{{provenanceLabel(s.provenance)}}</small><small class="tp-mono">{{s.snapshot_id}}</small></span><span class="tp-acts"><span v-if="s.available===false" class="pill off">Unavailable</span><button type="button" class="sm-btn" :disabled="busy||s.available===false" @click="snapshotReview(s)">Review rollback</button></span></li></ul>
            </details>
            <section v-if="sourceReview" class="tp-review" aria-label="Review candidate">
              <div><h3>{{changeRows.length ? plural(changeRows.length,'file') + (changeRows.length===1 ? ' changes.' : ' change.') : 'No file changes.'}}</h3>
                <p class="tp-fine">{{changeRows.length ? changeSaid : 'There is nothing to apply.'}} This review expires {{when(sourceReview.review_expires_at)}}.</p></div>
              <div v-if="localEdits && localEdits.state==='edited'" class="sm-banner jf-update-edits" role="note" aria-label="Local edits">
                <div>
                  <strong class="sm-banner__title"><ic name="warn"></ic>{{localEditTitle}}</strong>
                  <p v-if="localEditNewText" class="sm-banner__detail">{{localEditNewText}}</p>
                  <ul v-if="localEditFiles.length" class="jf-update-edit-list">
                    <li v-for="file in localEditFiles" :key="file.path">
                      <span class="jf-update-edit-word">{{localEditWord(file.change)}}</span>
                      <code class="tp-mono tp-path">{{file.path}}</code>
                      <span class="jf-update-edit-fate">{{localEditFate(file.path, file.change) || 'not sure'}}</span>
                    </li>
                  </ul>
                  <ul v-else-if="localEditReplaced.length" class="jf-update-edit-list">
                    <li v-for="path in localEditReplaced" :key="path">
                      <span class="jf-update-edit-word">Changed</span>
                      <code class="tp-mono tp-path">{{path}}</code>
                      <span class="jf-update-edit-fate">{{localEditFate(path) || 'not sure'}}</span>
                    </li>
                  </ul>
                  <p v-if="localEdits.files_total > localEditFiles.length" class="tp-count">{{localEdits.files_total - localEditFiles.length}} more files</p>
                  <p v-if="localEdits.snapshot && localEdits.snapshot.will_be_saved && localEdits.snapshot.where" class="tp-fine jf-update-snapshot">The old copy is kept in a new folder inside <code class="tp-mono tp-path jf-update-snapshot-path" :title="localEditSnapshotPath">{{localEditSnapshotPath}}</code> <button type="button" class="sm-btn jf-update-copy-path" @click="copySnapshotPath">Copy path</button> <span role="status">{{copiedPath==='failed'?'Couldn’t copy. Select the path instead.':copiedPath===localEdits.snapshot.where?'Copied':''}}</span></p>
                </div>
              </div>
              <div v-else-if="localEdits && localEdits.state==='unknown'" class="tp-issue" role="note" aria-label="Local edits unknown">
                <p>{{localEdits.sentence}}</p>
                <ul v-if="localEditReplaced.length" class="tp-rows">
                  <li v-for="path in localEditReplaced" :key="path"><code class="tp-mono tp-path">{{path}}</code> <span class="tp-count">· {{ localEditFate(path) || 'will be replaced or removed' }}</span></li>
                </ul>
                <p v-if="localEdits.replaced_total > localEditReplaced.length" class="tp-count">{{localEdits.replaced_total - localEditReplaced.length}} more files</p>
                <p v-if="localEdits.snapshot && localEdits.snapshot.will_be_saved && localEdits.snapshot.where" class="tp-fine jf-update-snapshot">A copy of your current files is kept in a new folder inside <code class="tp-mono tp-path jf-update-snapshot-path" :title="localEditSnapshotPath">{{localEditSnapshotPath}}</code> <button type="button" class="sm-btn jf-update-copy-path" @click="copySnapshotPath">Copy path</button> <span role="status">{{copiedPath==='failed'?'Couldn’t copy. Select the path instead.':copiedPath===localEdits.snapshot.where?'Copied':''}}</span></p>
              </div>
              <table v-if="changeRows.length" class="tp-table tp-rowcards tp-boxed" role="table" aria-label="Files that change">
                <thead role="rowgroup"><tr role="row"><th role="columnheader" scope="col">File</th><th role="columnheader" scope="col">Change</th></tr></thead>
                <tbody role="rowgroup"><tr v-for="row in changeRows" :key="row.path" role="row"><td role="cell"><span class="tp-mono">{{row.path}}</span></td><td role="cell"><span :class="['pill', row.tone]">{{row.label}}</span> {{row.note}}</td></tr></tbody>
              </table>
              <template v-for="(change,i) in changeRows" :key="'d'+change.path">
                <details v-if="(change.diff||[]).length" class="tp-more" :open="i<1"><summary><span class="tp-mono">{{change.path}}</span><span v-if="change.diff_truncated" class="tp-count"> · diff truncated</span></summary><pre class="tp-diff"><span v-for="(line,n) in change.diff" :key="n" :class="diffTone(line,n)">{{line}}</span></pre></details>
              </template>
              <p class="tp-checks-row"><span :class="['pill', sourceReview.validation && sourceReview.validation.valid ? 'ok':'bad']">{{sourceReview.validation && sourceReview.validation.valid ? 'Valid' : 'Blocked'}}</span> {{sourceReview.validation && sourceReview.validation.valid ? 'Still a valid skill.' : 'This change can’t be applied.'}}</p>
              <p class="tp-checks-row"><span :class="['pill', !sourceRisks ? 'off' : sourceRisks.length ? 'warn' : 'ok']">{{!sourceRisks ? 'Risk not checked' : sourceRisks.length ? plural(sourceRisks.length,'risk finding') : 'Nothing risky found'}}</span> These checks can miss things, so read the changes yourself.</p>
              <p v-for="(f,i) in (sourceRisks||[]).slice(0,50)" :key="i" class="tp-issue warn"><b v-if="f.kind">{{human(f.severity||'')}} · {{human(f.kind)}}</b> {{f.why||f.message||f}} <span v-if="f.evidence" class="tp-mono">{{f.evidence}}</span></p>
              <p v-for="(issue,i) in ((sourceReview.validation||{}).errors||[])" :key="'e'+i" class="tp-issue bad">{{issue.message||issue}}</p>
              <p v-for="(issue,i) in ((sourceReview.validation||{}).warnings||[])" :key="'w'+i" class="tp-issue warn">Warning: {{issue.message||issue}}</p>
${scanPanel('sourceReview.external_scan')}
              <ai-briefing v-if="aiOn && ((sourceReview.comparison||{}).changed_files||[]).length" kind="update" :review-id="sourceReview.review_id"></ai-briefing>
              <section v-if="aiOn && sourceReview.review_state==='pending' && sourceReview.validation?.valid" class="ai-brief" aria-labelledby="tp-ai-test">
                <div class="ai-card-h"><h3 id="tp-ai-test">Test old vs new with AI</h3><span class="ai-badge">Your AI service</span></div>
                <p class="tp-fine">Runs the same requests with each version as instructions. Repeats show whether a difference holds up.</p>
                <ai-compare v-if="aiOn" :key="sourceReview.review_id" :review-id="sourceReview.review_id" summary="Test old vs new with AI"></ai-compare>
              </section>
              <details class="tp-more"><summary>Review ID, hashes and raw evidence</summary>
                <dl class="tp-dl"><dt>Review ID</dt><dd><code>{{sourceReview.review_id||'not persisted'}}</code></dd><dt>Current tree</dt><dd><code>{{sourceReview.current_hash||'Not returned'}}</code></dd><dt>Candidate tree</dt><dd><code>{{sourceReview.candidate_hash||'Not returned'}}</code></dd></dl>
                <pre>{{pretty(sourceReview)}}</pre>
              </details>
            </section>
          </li>
          <li v-if="sourceReview">
            <h2 class="tp-step-h">Apply</h2>
            <label class="tp-check tp-trust"><input type="checkbox" v-model="trust"> I approve this exact reviewed change</label>
            <div class="tp-acts"><button type="button" class="sm-btn sm-btn--accent" :disabled="busy||!trust||sourceReview.review_state!=='pending'||!sourceReview.validation||sourceReview.validation.valid!==true||!((sourceReview.comparison||{}).changed_files||[]).length" @click="applySource">{{replaceSourceText}}</button><button type="button" class="sm-btn" :disabled="busy" @click="cancelSource">Cancel review</button></div>
            <p class="tp-fine">A full copy of the folder as it is now is kept first, so you can roll back. {{sourceStateText}}</p>
          </li>
        </ol>
        <section v-if="sourceSuccess" class="card tp-panel" aria-live="polite"><header class="tp-panel-h"><div><h2>Change applied</h2><p>Your previous copy is saved. <button v-if="sourceSuccess.snapshot_id" type="button" class="sm-btn" :disabled="busy" @click="restorePrevious">Restore it</button></p></div><span class="pill ok">Done</span></header><details class="tp-more"><summary>Details</summary><pre>{{pretty(sourceSuccess)}}</pre></details></section>
      </template>

      <template v-else-if="page==='recovery-extra'">
        <div class="tp-sec-h tp-gap tp-history-head"><h2 id="rec-text-history" tabindex="-1">History and text snapshots</h2><a class="tp-link" href="#/advanced/source-update">Whole-folder snapshots →</a></div>
        <p class="tp-fine">Text rollback restores an older skill document only; supporting files and the on/off state are not restored.</p>
        <form class="tp-inline" @submit.prevent="loadHistory">
          <label class="tp-field">Skill name <input class="field" v-model="historyName" placeholder="All skills" list="tp-names"></label>
          <datalist id="tp-names"><option v-for="n in skillNames" :key="n" :value="n"></option></datalist>
          <label class="tp-field">Scope <select class="field" aria-label="Scope" v-model="historyScope"><option value="global">{{scopeLabel('global')}}</option><option v-for="s in scopes.filter(s=>s.id!=='global')" :key="s.id" :value="s.id">{{scopeLabel(s.id)}}</option></select></label>
          <button class="btn btn-soft">Load history</button>
        </form>
        <div v-if="history" class="card tp-panel tp-flush">
          <p v-if="!history.length" class="tp-empty">No history recorded.</p>
          <ul class="tp-rows"><li class="v2-tool-row" v-for="(g,i) in historyGroups" :key="(g.rows[0].id||i)+':'+g.rows.length">
            <span v-if="g.rows.length===1" class="tp-hist"><strong class="tp-mono">{{g.rows[0].name}}</strong><span class="tp-act">{{human(g.action)}}</span></span>
            <details v-else class="tp-hist-group"><summary><span class="tp-hist"><strong>{{g.rows.length}} skills</strong><span class="tp-act">{{human(g.action)}}</span></span></summary><p class="tp-mono tp-fine">{{g.rows.map(r=>r.name).join(', ')}}</p></details>
            <time class="tp-count" :datetime="g.at">{{when(g.at)}}</time></li></ul>
        </div>
        <template v-if="textSnapshots">
          <h3 class="tp-eyebrow tp-gap">Text snapshots</h3>
          <p v-if="!(textSnapshots.snapshots||[]).length" class="tp-empty">No text snapshots kept for this skill.</p>
          <ul class="tp-rows"><li v-for="s in (textSnapshots.snapshots || [])" :key="typeof s==='string'?s:JSON.stringify(s)" class="v2-tool-row"><span class="tp-mono">{{s}}</span><button class="btn btn-line btn-sm" :disabled="busy||!textSnapshotTarget||textSnapshotTarget.name!==historyName||textSnapshotTarget.scope!==historyScope" @click="rollbackText(typeof s==='string'?s:(s.name||s.snapshot))">Restore text snapshot</button></li></ul>
        </template>
      </template>

      <section v-if="showResult" class="card tp-panel" aria-live="polite" aria-labelledby="tp-result-h">
        <header class="tp-panel-h"><div><h2 id="tp-result-h">Result</h2><p v-if="result.message">{{result.message}}</p></div>
          <span v-if="result.partial" class="pill warn">Partial</span><span v-else-if="result.exit_code!=null" :class="['pill', result.exit_code===0?'ok':'bad']">Exit code: {{result.exit_code}}</span></header>
        <p v-if="result.command" class="tp-cmd"><code>{{result.command}}</code></p>
        <pre v-if="result.stdout||result.stderr">{{result.stdout}}{{result.stderr ? String.fromCharCode(10)+result.stderr : ''}}</pre>
        <ul class="tp-rows"><li v-for="(row,i) in (result.results||[])" :key="i" class="v2-tool-row">
          <span class="tp-row-main"><strong class="tp-mono">{{row.name||((row.target||{}).name)||'Target'}}</strong><small>{{scopeLabel(row.scope||((row.target||{}).scope)||'')}} · <span class="tp-mono">{{row.path||((row.target||{}).path)||''}}</span></small></span>
          <span>{{row.result==='already-set'?'Already set; no change':row.status}} {{row.error||row.message||''}}</span>
        </li></ul>
        <p v-if="result.partial" class="v2-tool-error">Partial result: successful changes remain; some targets failed.</p>
        <p v-if="result.imported">{{result.imported.length}} imported: {{Array.isArray(result.imported)?result.imported.join(', '):result.imported}}</p>
        <p v-if="result.skipped">{{result.skipped.length}} skipped: {{Array.isArray(result.skipped)?result.skipped.join(', '):result.skipped}}</p>
        <details class="tp-more"><summary>Result details</summary><pre>{{pretty(result)}}</pre></details>
      </section>
        </div>
      </div>
    </section>`
  };
  window.Sneck.register((app) => {
    app.component("tool-center", ToolCenter);
  });
})();
