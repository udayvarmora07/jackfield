"""Contract and behaviour checks for the Project skills screen.

Runs the shipped model and ``screen-project-skills.js`` under Node with a
recording API handler, plus static checks for registrations and copy.
"""

from __future__ import annotations

import isolate_home  # noqa: F401  (first: a throwaway home folder)
import json
import shutil
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WEBUI = ROOT / "sneck" / "webui"
NODE = shutil.which("node") is not None


HARNESS = r"""
const fs=require('fs'),vm=require('vm');
const webui=__WEBUI__;
const components={};
const calls=[];
let handler=async(url,opts)=>{throw new Error('unexpected request '+url)};
const fmtNumber=(value,locale,options)=>new Intl.NumberFormat(locale==='system'?undefined:locale,options).format(value);
const fmtDate=(value,locale,options)=>new Intl.DateTimeFormat(locale==='system'?undefined:locale,options).format(new Date(value));
const Domain={
  api:(url,opts={})=>{calls.push({url,method:opts.method||'GET'});return handler(url,opts)},
  post:(url,body)=>{calls.push({url,method:'POST',body});return handler(url,{method:'POST',body})},
  formatNumber:fmtNumber,formatDate:fmtDate,
};
const ctx={window:{},console,Intl,URLSearchParams,location:{hash:''}};
ctx.window.window=ctx.window;
ctx.window.SkillManagerDomain=Domain;
ctx.window.Sneck={register(fn){fn({component(name,def){components[name]=def}})}};
vm.createContext(ctx);
vm.runInContext(fs.readFileSync(webui+'/model.js','utf8'),ctx);
vm.runInContext(fs.readFileSync(webui+'/screen-project-skills.js','utf8'),ctx);
const Model=ctx.window.SkillsV2Model;
const tick=()=>new Promise(resolve=>setImmediate(resolve));

function mount(props={}){
  const def=components['jf-project-skills-screen'];
  if(!def) throw new Error('screen-project-skills.js did not register jf-project-skills-screen');
  const emitted=[],focused=[];
  const h=Object.assign(def.data(),props);
  h.$emit=(...args)=>emitted.push(args);
  h.$nextTick=fn=>{if(fn)fn();return Promise.resolve()};
  h._emitted=emitted; h._focused=focused;
  h.$refs=new Proxy({},{get(target,key){
    if(!(key in target)) target[key]={focus(){focused.push(String(key))}};
    return target[key];
  }});
  for(const [name,fn] of Object.entries(def.methods||{})) h[name]=fn.bind(h);
  for(const [name,fn] of Object.entries(def.computed||{})) Object.defineProperty(h,name,{get:()=>fn.call(h),configurable:true});
  h.unmount=()=>{if(def.beforeUnmount)def.beforeUnmount.call(h)};
  return h;
}

const agent=(id,name,mode,extra={})=>Object.assign({
  id,name,mode,found:true,selected:mode!=='unsupported',file:null,shared_file:false,
  status:'ok',reason:null,visible:1,off:0,off_elsewhere:0,notes:[],
},extra);

function projectFixture(overrides={}){
  return Object.assign({
    projects:[
      {path:'~/work/app',name:'app',showing:true,status:'ok',reason:null},
      {path:'~/work/other',name:'other',showing:false,status:'ok',reason:null},
    ],
    project:'~/work/app',writable:true,write_reason:null,
    agents:[
      agent('claude-code','Claude Code','write',{selected:true,file:'~/work/app/.claude/settings.local.json',
        shared_file:false,notes:['Skills that come from Claude Code plugins are not affected.']}),
      agent('codex','Codex','launch',{selected:true}),
      agent('gemini','Gemini CLI','write',{selected:false,found:false,file:'~/work/app/.gemini/settings.json',shared_file:true}),
      agent('cursor','Grok Build','unsupported',{selected:false,file:null,status:'blocked'}),
    ],
    skills:[
      {name:'deploy',description:'Ship the app safely. Use when releasing.',agents:['claude-code','codex'],on:['claude-code'],sources:['project']},
      {name:'other',description:'Another skill.',agents:['claude-code'],on:[],sources:['personal']},
      {name:'gemini-only',description:'Only Gemini sees this.',agents:['gemini'],on:['gemini'],sources:['project']},
    ],
    not_controllable:[{name:'Bad Name',agents:['codex'],reason:'Sneck can only change names made of lowercase letters, digits and single hyphens. It cannot control this skill.'}],
    last_change:null,
  },overrides);
}

const previewAgent=(id,name,mode,status,extra={})=>Object.assign({
  id,name,mode,status,reason:null,file:null,creates_file:false,creates_folder:false,
  turn_off:[],turn_on:[],stay_on:[],still_off:[],diff:'',diff_note:null,
  command:null,snippet:null,saving:null,notes:[],
},extra);
"""


def run_node(body: str):
    script = HARNESS.replace("__WEBUI__", json.dumps(str(WEBUI)))
    script += "\n(async()=>{" + body + "})().then(v=>console.log(JSON.stringify(v)))" \
        ".catch(e=>{console.error(e&&e.stack||e);process.exit(1)});"
    result = subprocess.run(["node", "-e", script], cwd=str(ROOT), encoding="utf-8", capture_output=True)
    if result.returncode:
        raise AssertionError(f"node failed:\n{result.stderr}")
    return json.loads(result.stdout)


@unittest.skipUnless(NODE, "node is required")
class ProjectSkillsRegistrationTests(unittest.TestCase):
    def test_tool_entry_route_advanced_listing_and_palette(self):
        out = run_node("""
        const M=Model,R=ctx.window.Sneck.router||null;
        return {
          firstId:M.toolIds[0],
          tool:M.toolItem('project-skills'),
          addGroup:M.toolGroups[0],
          advancedFirst:M.advancedDirectory[0].sections[0].items[0],
          availableOn:M.toolAvailable({},'project-skills'),
          availableOff:M.toolAvailable({add:false},'project-skills'),
        };
        """)
        self.assertEqual(out["firstId"], "project-skills")
        self.assertEqual(out["tool"]["name"], "Project skills")
        self.assertEqual(out["tool"]["commandLabel"], "Choose skills for a project")
        self.assertEqual(out["addGroup"]["key"], "add")
        self.assertEqual(out["addGroup"]["items"][0]["id"], "project-skills")
        self.assertEqual(out["advancedFirst"]["id"], "project-skills")
        self.assertTrue(out["availableOn"])
        self.assertFalse(out["availableOff"])

    def test_router_and_palette_resolve_the_new_tool(self):
        script = r"""
const fs=require('fs'),vm=require('vm');
const ctx={window:{},URLSearchParams,location:{hash:''},history:{state:null,replaceState(){}}};
vm.createContext(ctx);
vm.runInContext(fs.readFileSync('sneck/webui/model.js','utf8'),ctx);
ctx.window.Sneck={};ctx.window.SkillManagerDomain={};
vm.runInContext(fs.readFileSync('sneck/webui/model.js','utf8'),ctx);
vm.runInContext(fs.readFileSync('sneck/webui/router.js','utf8'),ctx);
vm.runInContext(fs.readFileSync('sneck/webui/palette.js','utf8'),ctx);
const M=ctx.window.SkillsV2Model,R=ctx.window.Sneck.router,P=ctx.window.Sneck.palette;
const route=R.parseRoute('#/advanced/project-skills');
const hit=P.search('choose skills',[],()=>'',M.toolItems,()=>true).flatMap(g=>g.items).filter(i=>i.path==='#/advanced/project-skills');
console.log(JSON.stringify({route,href:R.toolHref('project-skills'),hit}));
"""
        result = subprocess.run(["node", "-e", script], cwd=str(ROOT), encoding="utf-8", capture_output=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        out = json.loads(result.stdout)
        self.assertEqual(out["route"]["page"], "tools")
        self.assertEqual(out["route"]["tool"], "project-skills")
        self.assertEqual(out["href"], "#/advanced/project-skills")
        self.assertEqual(len(out["hit"]), 1)
        self.assertEqual(out["hit"][0]["label"], "Choose skills for a project")

    def test_lazy_manifest_and_index_entries(self):
        out = run_node("""
        const fs=require('fs'),vm=require('vm');
        const lctx={window:{},Vue:{markRaw:x=>x},console};
        lctx.window.SkillManagerDomain={api:async()=>[],post:async()=>{},batchPlan:async()=>{}};
        lctx.window.SkillsV2Model={};
        vm.createContext(lctx);
        for(const file of ['state.js','lazy.js']) vm.runInContext(fs.readFileSync('sneck/webui/'+file,'utf8'),lctx);
        const lazy=lctx.window.Sneck.lazy;
        const registered=[];
        lctx.window.Sneck.install({component:(name)=>registered.push(name)});
        return {scripts:lazy.scripts,components:lazy.components,registered};
        """)
        self.assertEqual(out["scripts"].get("screen-project-skills.js"), ["jf-project-skills-screen"])
        self.assertIn("jf-project-skills-screen", out["components"])
        self.assertIn("jf-project-skills-screen", out["registered"])
        html = (WEBUI / "index.html").read_text(encoding="utf-8")
        self.assertNotIn('<script src="screen-project-skills.js"', html)
        self.assertIn("<jf-project-skills-screen", html)
        self.assertIn("route.page === 'tools' && route.tool === 'project-skills'", html)
        skills = (WEBUI / "screen-skills.js").read_text(encoding="utf-8")
        self.assertIn("#/advanced/project-skills", skills)
        self.assertIn("Choose skills for", skills)

    def test_screen_copy_and_accessibility_contract(self):
        source = (WEBUI / "screen-project-skills.js").read_text(encoding="utf-8")
        for text in (
            "Choose skills for a project",
            "Pick the skills this project needs. Sneck turns the others off in this project only. Your skill files and other projects stay as they are.",
            "Sneck changes this for you", "You start it with one command", "You paste one setting",
            "Can’t be set per project", "Shared with your team if you commit it",
            "Start from a profile", "Keep all", "Keep none", "Preview changes", "Back to choosing",
            "Start a new session in each agent to see the change.",
            "Something changed since the preview. Here is a new one.",
            "Sneck will change", "Needs you", "Not changed",
            "Changed", "Still needs you",
        ):
            with self.subTest(text=text):
                self.assertIn(text, source)
        for marker in ('aria-live="polite"', 'role="status"', 'role="alert"', 'tabindex="-1"', '<fieldset', '<legend', 'aria-busy'):
            with self.subTest(marker=marker):
                self.assertIn(marker, source)
        self.assertNotIn("v-html", source)
        self.assertNotIn("innerHTML", source)
        css = (WEBUI / "tools.css").read_text(encoding="utf-8")
        self.assertIn(".ps-", css)
        self.assertNotRegex(css[css.find("Project skills"):], r"#[0-9a-fA-F]{3,8}\b")


@unittest.skipUnless(NODE, "node is required")
class ProjectSkillsBehaviourTests(unittest.TestCase):
    def test_initial_load_selects_showing_project_and_keeps_on_skills(self):
        out = run_node("""
        const fixture=projectFixture();
        handler=async(url)=>{
          if(url==='/api/project-skills') return {projects:fixture.projects};
          if(url.startsWith('/api/project-skills?project=')) return fixture;
          throw new Error('unexpected '+url);
        };
        const h=mount({trackingReady:true,catalog:{profiles:{work:{skills:['deploy','other']}}}});
        await h.loadInitial();
        const kept=[...h.kept].sort();
        const phrases=fixture.agents.map(a=>h.agentPhrase(a));
        return {
          calls:calls.map(c=>c.url),project:h.project,loading:h.loading,kept,
          selected:h.selectedAgentIds,count:h.countLabel,off:h.offCount,
          phrases,profiles:h.profileOptions.map(p=>p.name),step:h.step,
          disabled:h.projectSelectDisabled,
          agentMark:h.agentMark('claude-code','Claude Code'),
        };
        """)
        self.assertEqual(out["calls"][0], "/api/project-skills")
        self.assertTrue(out["calls"][1].startswith("/api/project-skills?project="))
        self.assertEqual(out["project"], "~/work/app")
        self.assertFalse(out["loading"])
        self.assertEqual(out["step"], "form")
        self.assertEqual(out["kept"], ["deploy"])
        self.assertEqual(out["selected"], ["claude-code", "codex"])
        self.assertEqual(out["count"], "1 of 3 kept")
        self.assertEqual(out["off"], 2)
        self.assertEqual(out["phrases"], [
            "Sneck changes this for you", "You start it with one command",
            "Sneck changes this for you", "Can’t be set per project",
        ])
        self.assertEqual(out["profiles"], ["work"])
        self.assertFalse(out["disabled"])
        self.assertEqual(out["agentMark"]["mark"], "CC")

    def test_missing_and_unsupported_projects_keep_their_reason(self):
        out = run_node("""
        const row={path:'~/work/gone',name:'gone',showing:true,status:'missing',reason:'This folder doesn’t exist.'};
        handler=async(url)=>{
          if(url==='/api/project-skills') return {projects:[row]};
          return {projects:[row],project:row.path,writable:false,write_reason:row.reason,agents:[],skills:[],not_controllable:[],last_change:null};
        };
        const h=mount({trackingReady:true});
        await h.loadInitial();
        return {project:h.project,unusable:h.projectUnusable,reason:h.projectReason,showForm:h.showForm,
          disabled:h.previewDisabledReason,projects:h.projects.length};
        """)
        self.assertEqual(out["project"], "~/work/gone")
        self.assertTrue(out["unusable"])
        self.assertEqual(out["reason"], "This folder doesn’t exist.")
        self.assertFalse(out["showForm"])
        self.assertIn("This folder doesn’t exist.", out["disabled"])

    def test_read_only_project_shows_reason_and_allows_manual_preview(self):
        out = run_node("""
        const fixture=projectFixture({writable:false,write_reason:"This folder is read-only. Sneck can’t change settings in it."});
        fixture.agents[0].status='blocked';
        fixture.agents[0].reason=fixture.write_reason;
        fixture.agents[0].selected=true;
        handler=async(url)=>{
          if(url==='/api/project-skills') return {projects:fixture.projects};
          if(url.startsWith('/api/project-skills?')) return fixture;
          if(url==='/api/project-skills/preview') return {project:fixture.project,keep:['deploy'],plan_id:'a'.repeat(64),changes:true,missing:[],
            agents:[previewAgent('claude-code','Claude Code','write','blocked',{reason:fixture.write_reason,file:fixture.agents[0].file,
              turn_off:['other'],snippet:'{\\n  "skillOverrides": {\\n    "other": "off"\\n  }\\n}'})]};
          throw new Error('unexpected '+url);
        };
        const h=mount({trackingReady:true});
        await h.loadInitial();
        const phrase=h.agentPhrase(h.agents[0]);
        h.agentChoice={...h.agentChoice,'claude-code':true};
        await h.requestPreview();
        return {reason:h.writeReason,phrase,reasonDisabled:h.previewDisabledReason,step:h.step,
          apply:h.applyLabel,unavailable:h.applyUnavailableReason,snippet:h.preview.agents[0].snippet};
        """)
        self.assertIn("read-only", out["reason"])
        self.assertIn("read-only", out["phrase"])
        self.assertEqual(out["step"], "preview")
        self.assertEqual(out["apply"], "")
        self.assertTrue(out["unavailable"])
        self.assertIn("skillOverrides", out["snippet"])

    def test_loading_does_not_block_the_project_select_and_ignores_late_answers(self):
        out = run_node("""
        const app=projectFixture(),other=projectFixture({project:'~/work/other'});
        other.agents=other.agents.map(a=>({...a}));
        other.skills=[{name:'other-only',description:'Other project skill.',agents:['claude-code'],on:['claude-code'],sources:['project']}];
        let releaseApp=null;
        handler=async(url)=>{
          if(url==='/api/project-skills') return {projects:app.projects};
          const project=decodeURIComponent(url.split('project=')[1]);
          if(project==='/~/work/app') {} // not reached: path is ~/work/app
          if(project==='~/work/app'){
            await new Promise(resolve=>{releaseApp=resolve});
            return app;
          }
          if(project==='~/work/other') return other;
          throw new Error('unexpected '+url+' '+project);
        };
        const h=mount({trackingReady:true});
        const first=h.loadInitial();
        for(let i=0;i<30&&!releaseApp;i++) await tick();
        const mid={project:h.project,loading:h.loading,disabled:h.projectSelectDisabled,projects:h.projects.length};
        const second=h.selectProject('~/work/other');
        await second;
        const afterSwitch={project:h.project,loading:h.loading,dataProject:h.data.project,kept:[...h.kept]};
        releaseApp();
        await first;
        return {mid,afterSwitch,finalProject:h.project,dataProject:h.data.project,kept:[...h.kept]};
        """)
        self.assertEqual(out["mid"]["project"], "~/work/app")
        self.assertTrue(out["mid"]["loading"])
        self.assertFalse(out["mid"]["disabled"], "project select stays usable while loading")
        self.assertEqual(out["mid"]["projects"], 2)
        self.assertEqual(out["afterSwitch"], {"project": "~/work/other", "loading": False, "dataProject": "~/work/other", "kept": ["other-only"]})
        self.assertEqual(out["finalProject"], "~/work/other")
        self.assertEqual(out["dataProject"], "~/work/other")
        self.assertEqual(out["kept"], ["other-only"])

    def test_skills_chunk_search_keep_actions_profiles_and_counts(self):
        out = run_node("""
        const skills=Array.from({length:5000},(_,i)=>({name:'skill-'+String(i).padStart(4,'0'),
          description:i===4321?'The one with a special phrase.':'Routine skill.',agents:['claude-code'],on:i%2?['claude-code']:[],sources:['personal']}));
        const fixture=projectFixture({skills,not_controllable:[]});
        fixture.agents=[fixture.agents[0]];
        handler=async(url)=>{
          if(url==='/api/project-skills') return {projects:fixture.projects};
          if(url.startsWith('/api/project-skills?')) return fixture;
          throw new Error('unexpected '+url);
        };
        const h=mount({trackingReady:true,catalog:{profiles:{work:{skills:['skill-0001','skill-4321','ghost']}}}});
        await h.loadInitial();
        const start={visible:h.visibleSkills.length,remaining:h.remainingSkills,count:h.countLabel,kept:h.kept.size,off:h.offCount};
        h.showMoreSkills();
        const afterMore={visible:h.visibleSkills.length,remaining:h.remainingSkills};
        h.setQuery('special phrase');
        const searched={visible:h.visibleSkills.map(s=>s.name),remaining:h.remainingSkills,query:h.query};
        h.setQuery('');
        h.toggleSkill('skill-0000',true);
        const toggled=h.kept.has('skill-0000');
        h.keepAll();
        const all={kept:h.kept.size,count:h.countLabel,off:h.offCount};
        h.keepNone();
        const none={kept:h.kept.size,count:h.countLabel,off:h.offCount};
        h.profileName='work';
        h.applyProfile();
        const profile={kept:[...h.kept].sort(),profileName:h.profileName};
        h.setQuery('');
        return {start,afterMore,searched,toggled,all,none,profile};
        """)
        self.assertEqual(out["start"]["visible"], 100)
        self.assertEqual(out["start"]["remaining"], 4900)
        self.assertEqual(out["start"]["kept"], 2500)
        self.assertEqual(out["start"]["off"], 2500)
        self.assertEqual(out["start"]["count"], "2,500 of 5,000 kept")
        self.assertEqual(out["afterMore"], {"visible": 200, "remaining": 4800})
        self.assertEqual(out["searched"], {"visible": ["skill-4321"], "remaining": 0, "query": "special phrase"})
        self.assertTrue(out["toggled"])
        self.assertEqual(out["all"], {"kept": 5000, "count": "5,000 of 5,000 kept", "off": 0})
        self.assertEqual(out["none"], {"kept": 0, "count": "0 of 5,000 kept", "off": 5000})
        self.assertEqual(out["profile"]["kept"], ["skill-0001", "skill-4321"])
        self.assertEqual(out["profile"]["profileName"], "")

    def test_bar_count_line_counts_only_unticked_skills_chosen_agents_read(self):
        out = run_node("""
        const agents=[
          agent('claude-code','Claude Code','write',{selected:true}),
          agent('gemini','Gemini CLI','write',{selected:false,found:true}),
        ];
        const skills=[
          {name:'deploy',description:'Ship it.',agents:['claude-code'],on:['claude-code'],sources:['project']},
          {name:'only-gemini',description:'Gemini only.',agents:['gemini'],on:['gemini'],sources:['project']},
        ];
        const fixture=projectFixture({agents,skills,not_controllable:[]});
        handler=async(url)=>{
          if(url==='/api/project-skills') return {projects:fixture.projects};
          return fixture;
        };
        const h=mount({trackingReady:true});
        await h.loadInitial();
        const initial={bar:h.barCountLine,off:h.offCount,selected:h.selectedAgentIds};
        h.toggleSkill('deploy',false);
        const claudeOnly={bar:h.barCountLine};
        h.toggleAgent('gemini',true);
        const both={bar:h.barCountLine};
        h.toggleAgent('claude-code',false);
        const geminiOnly={bar:h.barCountLine};
        h.toggleAgent('gemini',false);
        const noAgents={bar:h.barCountLine};
        h.toggleAgent('claude-code',true);
        h.keepAll();
        const allKept={bar:h.barCountLine};
        const emptyFixture=projectFixture({skills:[],not_controllable:[]});
        handler=async(url)=>{
          if(url==='/api/project-skills') return {projects:emptyFixture.projects};
          return emptyFixture;
        };
        const empty=mount({trackingReady:true});
        await empty.loadInitial();
        const manySkills=Array.from({length:5000},(_,i)=>({
          name:'skill-'+String(i).padStart(4,'0'),description:'Routine.',
          agents:['claude-code'],on:['claude-code'],sources:['project']}));
        const manyFixture=projectFixture({agents:[agents[0]],skills:manySkills,not_controllable:[]});
        handler=async(url)=>{
          if(url==='/api/project-skills') return {projects:manyFixture.projects};
          return manyFixture;
        };
        const many=mount({trackingReady:true});
        await many.loadInitial();
        many.keepNone();
        const started=Date.now();
        const manyBar=many.barCountLine;
        const manyMs=Date.now()-started;
        return {initial,claudeOnly,both,geminiOnly,noAgents,allKept,
          empty:empty.barCountLine,many:{bar:manyBar,ms:manyMs}};
        """)
        self.assertEqual(out["initial"], {"bar": "Nothing to turn off for the chosen agents", "off": 1, "selected": ["claude-code"]})
        self.assertEqual(out["claudeOnly"], {"bar": "1 skill will be off here"})
        self.assertEqual(out["both"], {"bar": "2 skills will be off here"})
        self.assertEqual(out["geminiOnly"], {"bar": "1 skill will be off here"})
        self.assertEqual(out["noAgents"], {"bar": "No agents chosen"})
        self.assertEqual(out["allKept"], {"bar": "Every skill kept"})
        self.assertEqual(out["empty"], "No skills found here")
        self.assertEqual(out["many"]["bar"], "5,000 skills will be off here")
        self.assertLess(out["many"]["ms"], 2000)

    def test_skill_read_only_by_unchosen_agents_is_not_called_missing(self):
        out = run_node("""
        const agents=[
          agent('claude-code','Claude Code','write',{selected:true}),
          agent('gemini','Gemini CLI','write',{selected:false,found:true}),
        ];
        const skills=[
          {name:'deploy',description:'Ship it.',agents:['claude-code'],on:['claude-code'],sources:['project']},
          {name:'only-gemini',description:'Gemini only.',agents:['gemini'],on:['gemini'],sources:['project']},
        ];
        const fixture=projectFixture({agents,skills,not_controllable:[]});
        handler=async(url)=>{
          if(url==='/api/project-skills') return {projects:fixture.projects};
          return fixture;
        };
        const h=mount({trackingReady:true});
        await h.loadInitial();
        const show=(missing)=>{
          h.preview={keep:['deploy','only-gemini'],plan_id:'a'.repeat(64),changes:false,missing,
            agents:[previewAgent('claude-code','Claude Code','write','no-change',{})]};
          return {missing:h.previewMissing,text:h.previewMissingText};
        };
        return {unread:show(['only-gemini']),gone:show(['deploy','only-gemini','vanished'])};
        """)
        self.assertEqual(out["unread"], {"missing": [], "text": ""})
        self.assertEqual(out["gone"]["missing"], ["deploy", "vanished"])
        self.assertIn("“deploy” and “vanished”", out["gone"]["text"])

    def test_preview_button_explains_when_chosen_agents_have_nothing_to_change(self):
        out = run_node("""
        const agents=[
          agent('claude-code','Claude Code','write',{selected:true}),
          agent('gemini','Gemini CLI','write',{selected:false,found:true}),
        ];
        const load=async(deployOn)=>{
          const fixture=projectFixture({agents,not_controllable:[],skills:[
            {name:'deploy',description:'Ship it.',agents:['claude-code'],on:deployOn,sources:['project']},
            {name:'only-gemini',description:'Gemini only.',agents:['gemini'],on:['gemini'],sources:['project']},
          ]});
          handler=async(url)=>{
            if(url==='/api/project-skills') return {projects:fixture.projects};
            return fixture;
          };
          const h=mount({trackingReady:true});
          await h.loadInitial();
          h.keepNone();
          h.toggleSkill('deploy',true);
          return h;
        };
        const same=await load(['claude-code']);
        const turnsOn=await load([]);
        const result={same:{bar:same.barCountLine,reason:same.previewDisabledReason},
          turnsOn:{reason:turnsOn.previewDisabledReason}};
        same.toggleSkill('deploy',false);
        result.off={bar:same.barCountLine,reason:same.previewDisabledReason};
        return result;
        """)
        self.assertEqual(out["same"], {
            "bar": "Nothing to turn off for the chosen agents",
            "reason": "The chosen agents don’t read the skills you unticked."})
        self.assertEqual(out["turnsOn"], {"reason": ""})
        self.assertEqual(out["off"], {"bar": "1 skill will be off here", "reason": ""})

    def test_not_controllable_list_key_includes_reason(self):
        source = (WEBUI / "screen-project-skills.js").read_text(encoding="utf-8")
        self.assertRegex(
            source,
            r'v-for="row in notControllable" :key="[^"]*row\.name[^"]*row\.reason[^"]*"',
        )

    def test_zero_one_and_everything_kept_states(self):
        out = run_node("""
        async function loadWith(skills){
          const fixture=projectFixture({skills,not_controllable:[]});
          fixture.agents=[fixture.agents[0]];
          handler=async(url)=>{
            if(url==='/api/project-skills') return {projects:fixture.projects};
            return fixture;
          };
          const h=mount({trackingReady:true});
          await h.loadInitial();
          return h;
        }
        const zero=await loadWith([]);
        const zeroState={reason:zero.previewDisabledReason,count:zero.countLabel};
        const one=await loadWith([{name:'deploy',description:'Ship it.',agents:['claude-code'],on:['claude-code'],sources:['project']}]);
        const oneStart={count:one.countLabel,disabled:one.previewDisabledReason};
        one.keepNone();
        const oneNone={count:one.countLabel,off:one.offCount,disabled:one.previewDisabledReason};
        one.requestPreview=one.requestPreview;
        return {zeroState,oneStart,oneNone};
        """)
        self.assertIn("no skills", out["zeroState"]["reason"].lower())
        self.assertEqual(out["zeroState"]["count"], "0 of 0 kept")
        self.assertEqual(out["oneStart"]["count"], "1 of 1 kept")
        self.assertIn("Every skill is kept", out["oneStart"]["disabled"])
        self.assertEqual(out["oneNone"], {"count": "0 of 1 kept", "off": 1, "disabled": ""})

    def test_preview_groups_apply_button_estimates_and_focus(self):
        out = run_node("""
        const fixture=projectFixture({agents:[
          agent('claude-code','Claude Code','write',{selected:true,file:'~/work/app/.claude/settings.local.json',
            notes:['Skills that come from Claude Code plugins are not affected.']}),
          agent('codex','Codex','launch',{selected:true}),
          agent('opencode','OpenCode','write',{selected:false,file:'~/work/app/opencode.json'}),
          agent('gemini','Gemini CLI','write',{selected:false,found:false,file:'~/work/app/.gemini/settings.json',shared_file:true}),
          agent('commandcode','Command Code','manual',{selected:false,file:'~/work/app/.commandcode/settings.local.json'}),
        ]});
        const preview={
          project:fixture.project,keep:['deploy'],plan_id:'b'.repeat(64),changes:true,missing:['gone'],
          agents:[
            previewAgent('claude-code','Claude Code','write','will-change',{file:'~/work/app/.claude/settings.local.json',
              turn_off:['other','old'],turn_on:['deploy'],stay_on:['stay'],still_off:['still'],diff:'--- a\\n+++ b\\n',
              saving:{tokens:1240,before:3000,after:1760,counted:2},
              notes:['Skills that come from Claude Code plugins are not affected.']}),
            previewAgent('gemini','Gemini CLI','write','no-change',{file:'~/work/app/.gemini/settings.json'}),
            previewAgent('codex','Codex','launch','manual-step',{command:"codex -c 'skills.config=[]'"}),
            previewAgent('commandcode','Command Code','manual','manual-step',{file:'~/work/app/.commandcode/settings.local.json',snippet:'{\\n  "disabledSkills": []\\n}'}),
            previewAgent('opencode','OpenCode','write','blocked',{reason:'The settings file can’t be read as plain JSON.',file:'~/work/app/opencode.json',
              turn_off:['other'],snippet:'{\\n  "permission": {\\n    "skill": {\\n      "other": "deny"\\n    }\\n  }\\n}'}),
          ],
        };
        handler=async(url,opts)=>{
          if(url==='/api/project-skills') return {projects:fixture.projects};
          if(url.startsWith('/api/project-skills?')) return fixture;
          if(url==='/api/project-skills/preview') return preview;
          throw new Error('unexpected '+url);
        };
        const h=mount({trackingReady:true,catalog:{profiles:{}}});
        await h.loadInitial();
        for(const id of ['commandcode','opencode','gemini']) h.agentChoice={...h.agentChoice,[id]:true};
        h.kept=new Set(['deploy']);
        await h.requestPreview();
        const body=calls.find(c=>c.url==='/api/project-skills/preview').body;
        const groups=Object.fromEntries(h.previewGroups.map(g=>[g.title,g.agents.map(a=>a.id)]));
        const first=h.preview.agents[0];
        return {
          body,groups,step:h.step,apply:h.applyLabel,unavailable:h.applyUnavailableReason,
          missing:h.previewMissing,live:h.live,focused:h._focused,
          estimate:{tokens:first.saving.tokens},still:first.still_off,notes:first.notes.length,
          groupTitles:h.previewGroups.map(g=>g.title),
        };
        """)
        self.assertEqual(out["body"]["project"], "~/work/app")
        self.assertEqual(out["body"]["keep"], ["deploy"])
        self.assertEqual(out["body"]["agents"], ["claude-code", "codex", "opencode", "gemini", "commandcode"])
        self.assertEqual(out["step"], "preview")
        self.assertEqual(out["groups"], {
            "Sneck will change": ["claude-code"],
            "Needs you": ["codex", "commandcode", "opencode"],
            "Not changed": ["gemini"],
        })
        self.assertEqual(out["apply"], "Apply to Claude Code")
        self.assertEqual(out["groupTitles"], ["Sneck will change", "Needs you", "Not changed"])
        self.assertEqual(out["missing"], ["gone"])
        self.assertIn("preview", out["live"].lower())
        self.assertIn("previewHeading", out["focused"])
        self.assertEqual(out["still"], ["still"])
        self.assertEqual(out["estimate"], {"tokens": 1240})

    def test_apply_button_names_every_changed_agent_and_manual_only_has_none(self):
        out = run_node("""
        const fixture=projectFixture();
        handler=async(url)=>{
          if(url==='/api/project-skills') return {projects:fixture.projects};
          if(url.startsWith('/api/project-skills?')) return fixture;
          if(url==='/api/project-skills/preview'){
            const body=calls.filter(c=>c.url==='/api/project-skills/preview').at(-1).body;
            const onlyCodex=body.agents.length===1&&body.agents[0]==='codex';
            return {project:fixture.project,keep:body.keep,plan_id:'c'.repeat(64),changes:true,missing:[],
              agents:onlyCodex?[previewAgent('codex','Codex','launch','manual-step',{command:'codex -c x'})]:[
                previewAgent('claude-code','Claude Code','write','will-change',{turn_off:['other']}),
                previewAgent('gemini','Gemini CLI','write','will-change',{turn_off:['other']}),
              ]};
          }
          throw new Error('unexpected '+url);
        };
        const h=mount({trackingReady:true});
        await h.loadInitial();
        h.agentChoice={...h.agentChoice,'claude-code':true,'gemini':true,'codex':false};
        await h.requestPreview();
        const both=h.applyLabel;
        h.backToChoosing();
        h.agentChoice={...h.agentChoice,'claude-code':false,'gemini':false,'codex':true};
        await h.requestPreview();
        return {both,onlyManual:h.applyLabel,unavailable:h.applyUnavailableReason,step:h.step};
        """)
        self.assertEqual(out["both"], "Apply to Claude Code and Gemini CLI")
        self.assertEqual(out["onlyManual"], "")
        self.assertTrue(out["unavailable"])
        self.assertEqual(out["step"], "preview")

    def test_nothing_kept_says_so_and_back_returns_focus(self):
        out = run_node("""
        const fixture=projectFixture();
        handler=async(url)=>{
          if(url==='/api/project-skills') return {projects:fixture.projects};
          if(url.startsWith('/api/project-skills?')) return fixture;
          if(url==='/api/project-skills/preview') return {project:fixture.project,keep:[],plan_id:'d'.repeat(64),changes:true,missing:[],
            agents:[previewAgent('claude-code','Claude Code','write','will-change',{turn_off:['deploy','other','gemini-only']})]};
          throw new Error('unexpected '+url);
        };
        const h=mount({trackingReady:true});
        await h.loadInitial();
        h.keepNone();
        await h.requestPreview();
        const sentence=h.zeroKeepSentence;
        h.backToChoosing();
        return {sentence,step:h.step,focused:h._focused};
        """)
        self.assertEqual(out["sentence"], "You chose to keep no skills.")
        self.assertNotIn("turned off", out["sentence"].lower())
        self.assertEqual(out["step"], "form")
        self.assertIn("previewButton", out["focused"])

    def test_preview_payload_sorted_unique_and_generation_guard_on_project_switch(self):
        out = run_node("""
        const app=projectFixture(),other=projectFixture({project:'~/work/other'});
        other.skills=[{name:'other-only',description:'Other.',agents:['claude-code'],on:['claude-code'],sources:['project']}];
        let releasePreview=null;
        handler=async(url,opts)=>{
          if(url==='/api/project-skills') return {projects:app.projects};
          if(url.startsWith('/api/project-skills?')){
            const project=decodeURIComponent(url.split('project=')[1]);
            return project==='~/work/other'?other:app;
          }
          if(url==='/api/project-skills/preview'){
            await new Promise(resolve=>{releasePreview=resolve});
            return {project:app.project,keep:['deploy'],plan_id:'e'.repeat(64),changes:true,missing:[],
              agents:[previewAgent('claude-code','Claude Code','write','will-change',{turn_off:['other']})]};
          }
          throw new Error('unexpected '+url);
        };
        const h=mount({trackingReady:true});
        await h.loadInitial();
        h.kept=new Set(['other','deploy']);
        const previewing=h.requestPreview();
        for(let i=0;i<30&&!releasePreview;i++) await tick();
        const mid={previewing:h.previewing,step:h.step};
        await h.selectProject('~/work/other');
        releasePreview();
        await previewing;
        return {mid,step:h.step,preview:h.preview,project:h.project,kept:[...h.kept],live:h.live};
        """)
        self.assertEqual(out["mid"], {"previewing": True, "step": "form"})
        self.assertEqual(out["project"], "~/work/other")
        self.assertIsNone(out["preview"])
        self.assertEqual(out["step"], "form")
        self.assertEqual(out["kept"], ["other-only"])

    def test_stale_plan_keeps_choice_reloads_and_shows_a_new_preview(self):
        out = run_node("""
        const fixture=projectFixture();
        let previewCount=0,applyAttempt=0;
        const previews=[];
        handler=async(url)=>{
          if(url==='/api/project-skills') return {projects:fixture.projects};
          if(url.startsWith('/api/project-skills?')) return fixture;
          if(url==='/api/project-skills/preview'){
            previewCount++;
            return {project:fixture.project,keep:['deploy','other'],plan_id:(previewCount===1?'1':'2').repeat(64),changes:true,missing:[],
              agents:[previewAgent('claude-code','Claude Code','write','will-change',{turn_off:['gemini-only']})]};
          }
          if(url==='/api/project-skills/apply'){
            applyAttempt++;
            throw Object.assign(new Error('Something changed since the preview. Review the new preview and try again.'),{status:409,code:'stale_plan'});
          }
          throw new Error('unexpected '+url);
        };
        const h=mount({trackingReady:true});
        await h.loadInitial();
        h.kept=new Set(['other','deploy']);
        h.agentChoice={...h.agentChoice,'claude-code':true,'codex':false};
        await h.requestPreview();
        const firstPlan=h.preview.plan_id;
        await h.applyPreview();
        return {firstPlan,plan:h.preview.plan_id,previewCount,applyAttempt,kept:[...h.kept].sort(),
          agents:h.selectedAgentIds,step:h.step,notice:h.notice,live:h.live,
          applyCalls:calls.filter(c=>c.method==='POST').map(c=>c.url)};
        """)
        self.assertEqual(out["firstPlan"], "1" * 64)
        self.assertEqual(out["plan"], "2" * 64)
        self.assertEqual(out["previewCount"], 2)
        self.assertEqual(out["applyAttempt"], 1)
        self.assertEqual(out["kept"], ["deploy", "other"])
        self.assertEqual(out["agents"], ["claude-code"])
        self.assertEqual(out["step"], "preview")
        self.assertEqual(out["notice"], "Something changed since the preview. Here is a new one.")
        self.assertIn("Something changed since the preview. Here is a new one.", out["live"])
        self.assertEqual(out["applyCalls"], ["/api/project-skills/preview", "/api/project-skills/apply",
                                            "/api/project-skills/preview"])

    def test_apply_success_groups_past_tense_undo_and_refusal(self):
        out = run_node("""
        const fixture=projectFixture();
        let previews=0;
        const lastChange={id:'9'.repeat(32),at:'2026-12-21T12:00:00Z',complete:true,can_undo:true,
          agents:[{id:'claude-code',name:'Claude Code',state:'changed',reason:null},
                  {id:'gemini',name:'Gemini CLI',state:'changed',reason:null}]};
        handler=async(url)=>{
          if(url==='/api/project-skills') return {projects:fixture.projects};
          if(url.startsWith('/api/project-skills?')) return fixture;
          if(url==='/api/project-skills/preview'){previews++;return {project:fixture.project,keep:['deploy'],plan_id:(previews===1?'1':'2').repeat(64),
            changes:true,missing:[],agents:[
              previewAgent('claude-code','Claude Code','write','will-change',{turn_off:['other'],file:fixture.agents[0].file}),
              previewAgent('gemini','Gemini CLI','write','will-change',{turn_off:['gemini-only'],file:fixture.agents[2].file}),
              previewAgent('codex','Codex','launch','manual-step',{command:'codex -c x'}),
            ]};}
          if(url==='/api/project-skills/apply') return {status:'applied',change_id:'a'.repeat(32),agents:[
            {id:'claude-code',name:'Claude Code',state:'changed'},
            {id:'gemini',name:'Gemini CLI',state:'changed'},
            {id:'codex',name:'Codex',state:'manual-step'},
          ]};
          if(url==='/api/project-skills/undo') return {status:'partly-undone',agents:[
            {id:'claude-code',name:'Claude Code',state:'restored',reason:null},
            {id:'gemini',name:'Gemini CLI',state:'changed-since',reason:'The settings file changed after Sneck wrote it.'},
          ]};
          throw new Error('unexpected '+url);
        };
        const h=mount({trackingReady:true});
        await h.loadInitial();
        h.kept=new Set(['deploy']);
        h.agentChoice={...h.agentChoice,'claude-code':true,'gemini':true,'codex':true};
        await h.requestPreview();
        const previewApply=h.applyLabel;
        await h.applyPreview();
        const groups=Object.fromEntries(h.appliedGroups.map(g=>[g.title,g.agents.map(a=>a.id)]));
        const afterApply={step:h.step,groups,focused:h._focused,live:h.live,changeId:h.applied.change_id,
          copyCommandStill:h.preview.agents.find(a=>a.id==='codex').command};
        await h.undoChange('a'.repeat(32));
        return {previewApply,afterApply,afterUndo:{step:h.step,outcome:h.undoOutcome.status,live:h.live,
          text:h.undoOutcomeText,focused:h._focused,kept:[...h.kept].sort()}};
        """)
        self.assertEqual(out["previewApply"], "Apply to Claude Code and Gemini CLI")
        self.assertEqual(out["afterApply"]["step"], "applied")
        self.assertEqual(out["afterApply"]["groups"], {
            "Changed": ["claude-code", "gemini"],
            "Still needs you": ["codex"],
            "Not changed": [],
        })
        self.assertIn("appliedHeading", out["afterApply"]["focused"])
        self.assertEqual(out["afterApply"]["changeId"], "a" * 32)
        self.assertEqual(out["afterApply"]["copyCommandStill"], "codex -c x")
        self.assertEqual(out["afterUndo"]["step"], "form")
        self.assertEqual(out["afterUndo"]["outcome"], "partly-undone")
        self.assertIn("left alone", out["afterUndo"]["text"])
        self.assertIn("changed after Sneck wrote it", out["afterUndo"]["text"])
        self.assertIn("Undo", out["afterUndo"]["live"])
        self.assertEqual(out["afterUndo"]["kept"], ["deploy"])

    def test_apply_failure_and_disconnect_reload_and_keep_the_choice(self):
        out = run_node("""
        const fixture=projectFixture();
        handler=async(url)=>{
          if(url==='/api/project-skills') return {projects:fixture.projects};
          if(url.startsWith('/api/project-skills?')) return fixture;
          if(url==='/api/project-skills/preview') return {project:fixture.project,keep:['deploy'],plan_id:'f'.repeat(64),changes:true,
            missing:[],agents:[previewAgent('claude-code','Claude Code','write','will-change',{turn_off:['other']})]};
          if(url==='/api/project-skills/apply') throw Object.assign(new Error('The change failed. Sneck restored Claude Code.'),{status:409,code:'apply_failed'});
          throw new Error('unexpected '+url);
        };
        let h=mount({trackingReady:true});
        await h.loadInitial();
        h.kept=new Set(['deploy','other']);
        h.agentChoice={...h.agentChoice,'codex':false};
        await h.requestPreview();
        await h.applyPreview();
        const failed={step:h.step,notice:h.notice,live:h.live,kept:[...h.kept].sort(),agents:h.selectedAgentIds,loads:calls.filter(c=>c.method==='GET').length};
        h=mount({trackingReady:true});
        let attempts=0;
        handler=async(url)=>{
          if(url==='/api/project-skills') return {projects:fixture.projects};
          if(url.startsWith('/api/project-skills?')) return fixture;
          if(url==='/api/project-skills/preview') return {project:fixture.project,keep:['deploy'],plan_id:'g'.repeat(64),changes:true,
            missing:[],agents:[previewAgent('claude-code','Claude Code','write','will-change',{turn_off:['other']})]};
          if(url==='/api/project-skills/apply'){attempts++;throw new TypeError('Failed to fetch')}
          throw new Error('unexpected '+url);
        };
        await h.loadInitial();
        h.kept=new Set(['deploy']);
        await h.requestPreview();
        await h.applyPreview();
        return {failed,disconnect:{step:h.step,notice:h.notice,live:h.live,attempts,kept:[...h.kept].sort()}};
        """)
        self.assertEqual(out["failed"]["step"], "form")
        self.assertIn("The change failed. Sneck restored Claude Code.", out["failed"]["notice"])
        self.assertEqual(out["failed"]["kept"], ["deploy", "other"])
        self.assertEqual(out["failed"]["agents"], ["claude-code"])
        self.assertEqual(out["disconnect"]["step"], "form")
        self.assertIn("could not confirm", out["disconnect"]["notice"].lower())
        self.assertIn("read", out["disconnect"]["notice"].lower())
        self.assertEqual(out["disconnect"]["attempts"], 1)
        self.assertEqual(out["disconnect"]["kept"], ["deploy"])

    def test_double_clicks_and_leaving_during_request_are_guarded(self):
        out = run_node("""
        const fixture=projectFixture();
        let releasePreview=null,releaseApply=null;
        let previewCalls=0,applyCalls=0,undoCalls=0;
        handler=async(url)=>{
          if(url==='/api/project-skills') return {projects:fixture.projects};
          if(url.startsWith('/api/project-skills?')) return fixture;
          if(url==='/api/project-skills/preview'){
            previewCalls++;
            await new Promise(resolve=>{releasePreview=resolve});
            return {project:fixture.project,keep:['deploy'],plan_id:'1'.repeat(64),changes:true,missing:[],
              agents:[previewAgent('claude-code','Claude Code','write','will-change',{turn_off:['other']})]};
          }
          if(url==='/api/project-skills/apply'){
            applyCalls++;
            await new Promise(resolve=>{releaseApply=resolve});
            return {status:'applied',change_id:'b'.repeat(32),agents:[{id:'claude-code',name:'Claude Code',state:'changed'}]};
          }
          if(url==='/api/project-skills/undo'){undoCalls++;return {status:'undone',agents:[]}}
          throw new Error('unexpected '+url);
        };
        const h=mount({trackingReady:true});
        await h.loadInitial();
        h.kept=new Set(['deploy']);
        const p1=h.requestPreview(),p2=h.requestPreview();
        for(let i=0;i<30&&!releasePreview;i++) await tick();
        releasePreview();
        await Promise.all([p1,p2]);
        const a1=h.applyPreview(),a2=h.applyPreview();
        for(let i=0;i<30&&!releaseApply;i++) await tick();
        releaseApply();
        await Promise.all([a1,a2]);
        const u1=h.undoChange('b'.repeat(32)),u2=h.undoChange('b'.repeat(32));
        await Promise.all([u1,u2]);

        // A request answered after the screen was left must not update it.
        const late=mount({trackingReady:true});
        await late.loadInitial();
        late.kept=new Set(['deploy']);
        let releaseLate=null,lateCalls=0;
        handler=async(url)=>{
          if(url==='/api/project-skills/preview'){lateCalls++;await new Promise(r=>{releaseLate=r});
            return {project:fixture.project,keep:['deploy'],plan_id:'2'.repeat(64),changes:true,missing:[],agents:[]}}
          throw new Error('unexpected '+url);
        };
        const pending=late.requestPreview();
        for(let i=0;i<30&&!releaseLate;i++) await tick();
        late.unmount();
        releaseLate();
        await pending;
        return {previewCalls,applyCalls,undoCalls,lateCalls,lateState:{preview:late.preview,step:late.step,previewing:late.previewing,live:late.live}};
        """)
        self.assertEqual(out["previewCalls"], 1)
        self.assertEqual(out["applyCalls"], 1)
        self.assertEqual(out["undoCalls"], 1)
        self.assertEqual(out["lateCalls"], 1)
        self.assertEqual(out["lateState"], {"preview": None, "step": "form", "previewing": False, "live": ""})

    def test_error_with_retry_and_copy_feedback(self):
        out = run_node("""
        const fixture=projectFixture();
        let fail=true;
        handler=async(url)=>{
          if(url==='/api/project-skills') return {projects:fixture.projects};
          if(url.startsWith('/api/project-skills?project=')){
            if(fail) throw new Error('Project could not be read.');
            return fixture;
          }
          throw new Error('unexpected '+url);
        };
        const h=mount({trackingReady:true});
        await h.loadInitial();
        const failed={error:h.loadError,live:h.live,project:h.project,loading:h.loading};
        fail=false;
        await h.retryProject();
        const retried={error:h.loadError,loading:h.loading,kept:[...h.kept]};
        let copied='';
        ctx.navigator={clipboard:{writeText:async value=>{copied=value}}};
        await h.copyText('cmd-codex','codex -c x');
        const ok={copied,state:h.copied,live:h.live};
        ctx.navigator={clipboard:{writeText:async()=>{throw new Error('blocked')}}};
        await h.copyText('cmd-codex','codex -c x');
        const refused={copied,state:h.copied,live:h.live};
        return {failed,retried,ok,refused};
        """)
        self.assertEqual(out["failed"]["error"], "Project could not be read.")
        self.assertEqual(out["failed"]["project"], "~/work/app")
        self.assertEqual(out["failed"]["live"], "Project could not be read.")
        self.assertEqual(out["retried"]["error"], "")
        self.assertEqual(out["retried"]["kept"], ["deploy"])
        self.assertEqual(out["ok"], {"copied": "codex -c x", "state": "cmd-codex", "live": "Copied to the clipboard."})
        self.assertEqual(out["refused"]["state"], "")
        self.assertIn("Could not copy", out["refused"]["live"])

    def test_project_switch_resets_preview_and_newer_request_state_survives(self):
        out = run_node("""
        const app=projectFixture(),other=projectFixture({project:'~/work/other'});
        other.skills=[{name:'other-only',description:'Other.',agents:['claude-code'],on:[],sources:['project']}];
        let rejectOld=null,releaseNew=null,releaseApply=null,releaseUndo=null,previewCalls=0;
        handler=async(url)=>{
          if(url==='/api/project-skills') return {projects:app.projects};
          if(url.startsWith('/api/project-skills?')){
            const project=decodeURIComponent(url.split('project=')[1]);
            return project==='~/work/other'?other:app;
          }
          if(url==='/api/project-skills/preview'){
            previewCalls++;
            if(previewCalls===1) await new Promise((resolve,reject)=>{rejectOld=reject});
            else await new Promise(resolve=>{releaseNew=resolve});
            return {project:'~/work/other',keep:['other-only'],plan_id:'e'.repeat(64),changes:true,missing:[],
              agents:[previewAgent('claude-code','Claude Code','write','will-change',{turn_off:['other']})]};
          }
          if(url==='/api/project-skills/apply'){
            await new Promise(resolve=>{releaseApply=resolve});
            return {status:'applied',change_id:'a'.repeat(32),agents:[{id:'claude-code',name:'Claude Code',state:'changed'}]};
          }
          if(url==='/api/project-skills/undo'){
            await new Promise(resolve=>{releaseUndo=resolve});
            return {status:'undone',agents:[]};
          }
          throw new Error('unexpected '+url);
        };
        const h=mount({trackingReady:true});
        await h.loadInitial();
        h.kept=new Set(['deploy']);
        const old=h.requestPreview();
        for(let i=0;i<30&&!rejectOld;i++) await tick();
        const duringOld={previewing:h.previewing,busy:h.busy};
        await h.selectProject('~/work/other');
        const afterSwitch={previewing:h.previewing,busy:h.busy,step:h.step,preview:h.preview,project:h.project};
        h.kept=new Set(['other-only']);
        const fresh=h.requestPreview();
        for(let i=0;i<30&&!releaseNew;i++) await tick();
        rejectOld(new Error('old answer failed'));
        await old;
        const afterOldError={previewing:h.previewing,previewError:h.previewError,step:h.step};
        releaseNew();
        await fresh;
        const afterNew={previewing:h.previewing,step:h.step,hasPreview:!!h.preview};
        const applying=h.applyPreview();
        for(let i=0;i<30&&!releaseApply;i++) await tick();
        const duringApply={selectDisabled:h.projectSelectDisabled,applying:h.applying};
        releaseApply();
        await applying;
        const undoing=h.undoChange(h.applied.change_id);
        for(let i=0;i<30&&!releaseUndo;i++) await tick();
        const duringUndo={selectDisabled:h.projectSelectDisabled,undoing:h.undoing};
        releaseUndo();
        await undoing;
        return {duringOld,afterSwitch,afterOldError,afterNew,duringApply,duringUndo,previewCalls};
        """)
        self.assertEqual(out["duringOld"], {"previewing": True, "busy": True})
        self.assertEqual(out["afterSwitch"], {"previewing": False, "busy": False, "step": "form", "preview": None, "project": "~/work/other"})
        self.assertEqual(out["afterOldError"], {"previewing": True, "previewError": "", "step": "form"})
        self.assertEqual(out["afterNew"], {"previewing": False, "step": "preview", "hasPreview": True})
        self.assertEqual(out["duringApply"], {"selectDisabled": True, "applying": True})
        self.assertEqual(out["duringUndo"], {"selectDisabled": True, "undoing": True})
        self.assertEqual(out["previewCalls"], 2)

    def test_keep_all_previews_when_a_kept_skill_is_off_and_bar_names_choice(self):
        out = run_node("""
        const fixture=projectFixture();
        handler=async(url,opts)=>{
          if(url==='/api/project-skills') return {projects:fixture.projects};
          if(url.startsWith('/api/project-skills?')) return fixture;
          if(url==='/api/project-skills/preview'){
            const body=calls.filter(c=>c.url==='/api/project-skills/preview').at(-1).body;
            return {project:fixture.project,keep:body.keep,plan_id:'b'.repeat(64),changes:true,missing:[],
              agents:[previewAgent('codex','Codex','launch','manual-step',{command:'codex -c x',turn_on:['deploy']})]};
          }
          throw new Error('unexpected '+url);
        };
        const h=mount({trackingReady:true});
        await h.loadInitial();
        h.keepAll();
        const allowed={reason:h.previewDisabledReason,bar:h.barCountLine};
        await h.requestPreview();
        const after={step:h.step,keep:h.preview.keep,bar:h.barCountLine};
        const clean=projectFixture({skills:[{name:'deploy',description:'Ship it.',agents:['claude-code'],on:['claude-code'],sources:['project']}]});
        handler=async(url)=>{
          if(url==='/api/project-skills') return {projects:clean.projects};
          return clean;
        };
        const h2=mount({trackingReady:true});
        await h2.loadInitial();
        h2.keepAll();
        const nothingOff={reason:h2.previewDisabledReason,bar:h2.barCountLine};
        return {allowed,after,nothingOff};
        """)
        self.assertEqual(out["allowed"], {"reason": "", "bar": "Every skill kept"})
        self.assertEqual(out["after"], {"step": "preview", "keep": ["deploy", "gemini-only", "other"], "bar": "Every skill kept"})
        self.assertEqual(out["nothingOff"], {"reason": "Every skill is kept, so there is nothing to change.", "bar": "Every skill kept"})

    def test_no_change_agent_with_still_off_shows_details_not_already_match(self):
        out = run_node("""
        const fixture=projectFixture();
        handler=async(url)=>{
          if(url==='/api/project-skills') return {projects:fixture.projects};
          return fixture;
        };
        const h=mount({trackingReady:true});
        await h.loadInitial();
        h.preview={project:fixture.project,keep:['deploy'],plan_id:'b'.repeat(64),changes:true,missing:[],agents:[
          previewAgent('claude-code','Claude Code','write','will-change',{turn_off:['other']}),
          previewAgent('codex','Codex','launch','no-change',{}),
          previewAgent('gemini','Gemini CLI','write','no-change',{still_off:['deploy'],reason:'Another settings layer turns it off.'}),
        ]};
        const previewSame=h.previewGroups.find(g=>g.key==='same');
        const preview={groupMatch:h.groupMatchLine(previewSame),detail:h.groupDetailAgents(previewSame).map(a=>a.id),
          detailStillOff:h.groupDetailAgents(previewSame).map(a=>a.still_off)};
        const previewWill=h.previewGroups.find(g=>g.key==='will');
        const willDetail=h.groupDetailAgents(previewWill).map(a=>a.id);
        h.applied={status:'applied',change_id:'c'.repeat(32),agents:[
          {id:'claude-code',name:'Claude Code',state:'changed'},
          {id:'codex',name:'Codex',state:'unchanged'},
          {id:'gemini',name:'Gemini CLI',state:'unchanged'},
        ]};
        const appliedSame=h.appliedGroups.find(g=>g.key==='same');
        const applied={groupMatch:h.groupMatchLine(appliedSame),detail:h.groupDetailAgents(appliedSame).map(a=>a.id)};
        return {preview,applied,willDetail};
        """)
        self.assertEqual(out["preview"], {"groupMatch": "Codex already matches this choice.", "detail": ["gemini"], "detailStillOff": [["deploy"]]})
        self.assertEqual(out["applied"], {"groupMatch": "Codex already matches this choice.", "detail": ["gemini"]})
        self.assertEqual(out["willDetail"], ["claude-code"])

    def test_stale_plan_failed_refresh_returns_to_form_with_choices_and_error(self):
        out = run_node("""
        const fixture=projectFixture();
        let previews=0;
        handler=async(url)=>{
          if(url==='/api/project-skills') return {projects:fixture.projects};
          if(url.startsWith('/api/project-skills?')) return fixture;
          if(url==='/api/project-skills/preview'){
            previews++;
            if(previews>1) throw new Error('offline');
            return {project:fixture.project,keep:['deploy','other'],plan_id:'1'.repeat(64),changes:true,missing:[],
              agents:[previewAgent('claude-code','Claude Code','write','will-change',{turn_off:['gemini-only']})]};
          }
          if(url==='/api/project-skills/apply'){
            throw Object.assign(new Error('Something changed since the preview. Review the new preview and try again.'),{status:409,code:'stale_plan'});
          }
          throw new Error('unexpected '+url);
        };
        const h=mount({trackingReady:true});
        await h.loadInitial();
        h.kept=new Set(['deploy','other']);
        h.agentChoice={...h.agentChoice,'claude-code':true,'codex':false};
        await h.requestPreview();
        await h.applyPreview();
        return {step:h.step,preview:h.preview,previewing:h.previewing,previewError:h.previewError,
          notice:h.notice,live:h.live,kept:[...h.kept].sort(),agents:h.selectedAgentIds,previews};
        """)
        self.assertEqual(out["step"], "form")
        self.assertIsNone(out["preview"])
        self.assertFalse(out["previewing"])
        self.assertEqual(out["previewError"], "offline")
        self.assertEqual(out["notice"], "Something changed since the preview.")
        self.assertNotIn("new one", out["notice"].lower())
        self.assertNotIn("new one", out["live"].lower())
        self.assertIn("offline", out["live"])
        self.assertEqual(out["kept"], ["deploy", "other"])
        self.assertEqual(out["agents"], ["claude-code"])
        self.assertEqual(out["previews"], 2)

    def test_applied_result_tense_follows_each_agent_state(self):
        out = run_node("""
        const fixture=projectFixture();
        handler=async(url)=>{
          if(url==='/api/project-skills') return {projects:fixture.projects};
          return fixture;
        };
        const h=mount({trackingReady:true});
        await h.loadInitial();
        h.preview={project:fixture.project,keep:['deploy'],plan_id:'b'.repeat(64),changes:true,missing:[],agents:[
          previewAgent('claude-code','Claude Code','write','will-change',{turn_off:['other']}),
          previewAgent('codex','Codex','launch','manual-step',{turn_off:['alpha'],command:'codex -c x'}),
          previewAgent('opencode','OpenCode','write','blocked',{turn_off:['beta'],reason:'The settings file can’t be read as plain JSON.'}),
        ]};
        h.applied={status:'applied',change_id:'c'.repeat(32),agents:[
          {id:'claude-code',name:'Claude Code',state:'changed'},
          {id:'codex',name:'Codex',state:'manual-step'},
          {id:'opencode',name:'OpenCode',state:'blocked'},
        ]};
        const rows=Object.fromEntries(h.appliedGroups.flatMap(group=>group.agents.map(a=>[
          a.id,{state:a.applyState,past:a.past,line:h.changeNumbers(a,a.past)}
        ])));
        return rows;
        """)
        self.assertEqual(out["claude-code"], {"state": "changed", "past": True, "line": "Turned off 1"})
        self.assertEqual(out["codex"], {"state": "manual-step", "past": False, "line": "Turns off 1"})
        self.assertEqual(out["opencode"], {"state": "blocked", "past": False, "line": "Not changed"})

    def test_copy_failure_shows_the_full_text(self):
        out = run_node("""
        const long=Array.from({length:120},(_,i)=>'skill-'+i).join(',');
        const agent={id:'claude-code',status:'manual-step',command:"codex -c 'skills.config=["+long+"]'",snippet:null};
        ctx.navigator={clipboard:{writeText:async()=>{throw new Error('blocked')}}};
        const h=mount({trackingReady:true});
        const truncated=h.commandShown(agent);
        await h.copyText('cmd-claude-code',agent.command);
        const failed={copied:h.copied,copyFailed:h.copyFailed,shown:h.codeDisplay(agent),full:agent.command,
          live:h.live,label:h.copyButtonLabel('cmd-claude-code',agent,'command')};
        ctx.navigator={clipboard:{writeText:async()=>{}}};
        await h.copyText('cmd-claude-code',agent.command);
        const ok={copied:h.copied,copyFailed:h.copyFailed,shown:h.codeDisplay(agent)};
        return {truncatedLength:truncated.length,failed,ok};
        """)
        self.assertEqual(out["failed"]["copied"], "")
        self.assertEqual(out["failed"]["copyFailed"], "cmd-claude-code")
        self.assertEqual(out["failed"]["shown"], out["failed"]["full"])
        self.assertGreater(len(out["failed"]["shown"]), out["truncatedLength"])
        self.assertIn("Could not copy", out["failed"]["live"])
        self.assertEqual(out["ok"]["copied"], "cmd-claude-code")
        self.assertEqual(out["ok"]["copyFailed"], "")
        self.assertLess(len(out["ok"]["shown"]), len(out["failed"]["full"]))

    def test_undo_failure_is_reported_and_network_failure_rereads(self):
        out = run_node("""
        const change={id:'c'.repeat(32),at:'2026-12-21T12:34:00Z',complete:true,can_undo:true,
          agents:[{id:'claude-code',name:'Claude Code',state:'applied',reason:null}]};
        const fixture=projectFixture({last_change:change});
        handler=async(url,opts)=>{
          if(url==='/api/project-skills') return {projects:fixture.projects};
          if(url.startsWith('/api/project-skills?')) return fixture;
          if(url==='/api/project-skills/undo'){
            throw Object.assign(new Error('The settings file changed after Sneck wrote it.'),{status:409,code:'undo_failed'});
          }
          throw new Error('unexpected '+url);
        };
        const h=mount({trackingReady:true});
        await h.loadInitial();
        await h.undoChange(change.id);
        const refused={step:h.step,undoing:h.undoing,undoError:h.undoError,live:h.live,
          loads:calls.filter(c=>c.method==='GET'&&c.url.startsWith('/api/project-skills?')).length};
        let releaseUndo=null;
        handler=async(url)=>{
          if(url==='/api/project-skills') return {projects:fixture.projects};
          if(url.startsWith('/api/project-skills?')) return fixture;
          if(url==='/api/project-skills/undo'){
            await new Promise(resolve=>{releaseUndo=resolve});
            throw new TypeError('Failed to fetch');
          }
          throw new Error('unexpected '+url);
        };
        const h2=mount({trackingReady:true});
        await h2.loadInitial();
        h2.kept=new Set(['deploy']);
        const pending=h2.undoChange(change.id);
        for(let i=0;i<30&&!releaseUndo;i++) await tick();
        releaseUndo();
        await pending;
        const unknown={step:h2.step,undoing:h2.undoing,undoError:h2.undoError,live:h2.live,
          outcome:h2.undoOutcome,kept:[...h2.kept],
          loads:calls.filter(c=>c.method==='GET'&&c.url.startsWith('/api/project-skills?')).length};
        return {refused,unknown};
        """)
        self.assertEqual(out["refused"]["step"], "form")
        self.assertFalse(out["refused"]["undoing"])
        self.assertEqual(out["refused"]["undoError"], "The settings file changed after Sneck wrote it.")
        self.assertEqual(out["refused"]["live"], "The settings file changed after Sneck wrote it.")
        self.assertEqual(out["refused"]["loads"], 1)
        self.assertEqual(out["unknown"]["step"], "form")
        self.assertFalse(out["unknown"]["undoing"])
        self.assertIn("does not know whether the undo happened", out["unknown"]["undoError"])
        self.assertIn("Reading the files again", out["unknown"]["undoError"])
        self.assertEqual(out["unknown"]["live"], out["unknown"]["undoError"])
        self.assertIsNone(out["unknown"]["outcome"])
        self.assertEqual(out["unknown"]["kept"], ["deploy"])
        self.assertGreaterEqual(out["unknown"]["loads"], 3)

    def test_last_change_line_names_agents_and_offers_undo(self):
        out = run_node("""
        const fixture=projectFixture({last_change:{id:'c'.repeat(32),at:'2026-12-21T12:34:00Z',complete:false,can_undo:true,
          agents:[{id:'claude-code',name:'Claude Code',state:'applied',reason:null},
                  {id:'gemini',name:'Gemini CLI',state:'not-applied',reason:"Sneck didn’t record a change for this agent."}]}});
        handler=async(url)=>{
          if(url==='/api/project-skills') return {projects:fixture.projects};
          if(url.startsWith('/api/project-skills?')) return fixture;
          throw new Error('unexpected '+url);
        };
        const h=mount({trackingReady:true});
        await h.loadInitial();
        return {line:h.lastChangeLine,canUndo:h.lastChange.can_undo,id:h.lastChange.id};
        """)
        self.assertIn("Claude Code", out["line"])
        self.assertIn("didn’t change", out["line"])
        self.assertIn("Gemini CLI", out["line"])
        self.assertTrue(out["canUndo"])


@unittest.skipUnless(NODE, "node is required")
class ProjectSkillsDesignRoundTests(unittest.TestCase):
    def test_redesigned_layout_copy_and_typography_contract(self):
        source = (WEBUI / "screen-project-skills.js").read_text(encoding="utf-8")
        for text in (
            "For ", "Change", "can’t be set per project",
            "Not available to change for these agents", "Copy the whole",
            "Turned off", "turned back on", "You still need to do the steps for",
            "Start a new session in each agent to see the change.", "Sneck didn’t change anything",
        ):
            with self.subTest(text=text):
                self.assertIn(text, source)
        for straight in ("Can't", "can't", "didn't", "doesn't", "isn't", "won't"):
            with self.subTest(straight=straight):
                self.assertNotIn(straight, source)
        css = (WEBUI / "tools.css").read_text(encoding="utf-8")
        block = css[css.find("/* Project skills"):]
        self.assertIn(".ps-layout", block)
        self.assertIn(".ps-agents-toggle", block)
        self.assertRegex(block, r"\.ps-bar\s*\{[^}]*position:\s*sticky")
        self.assertRegex(block, r"\.ps-bar\s*\{[^}]*border-top:\s*1px solid")
        self.assertNotRegex(block, r"\.ps-bar\s*\{[^}]*box-shadow")

    def test_agent_summary_unsupported_line_and_plugin_note(self):
        out = run_node("""
        const fixture=projectFixture();
        fixture.agents.push(agent('antigravity','Antigravity','unsupported',{selected:false,found:true,status:'blocked',
          reason:'Sneck knows no documented project setting for Antigravity.'}));
        handler=async(url)=>{
          if(url==='/api/project-skills') return {projects:fixture.projects};
          return fixture;
        };
        const h=mount({trackingReady:true});
        await h.loadInitial();
        const initial=h.selectedAgentSummary;
        h.toggleAgent('gemini',true);
        h.toggleAgent('opencode',true);
        const many=h.selectedAgentSummary;
        h.toggleAgent('claude-code',false);
        h.toggleAgent('gemini',false);
        const one=h.selectedAgentSummary;
        for(const id of ['claude-code','codex','opencode']) h.toggleAgent(id,false);
        const none=h.selectedAgentSummary;
        return {initial,many,one,none,
          controllable:h.controllableAgents.map(a=>a.id),
          unsupported:h.unsupportedAgents.map(a=>a.id),
          unsupportedLine:h.unsupportedLine,
          plugin:h.pluginNote,
          notes:h.agentNotes({id:'claude-code',notes:['Skills that come from Claude Code plugins are not affected.','Start a new Claude Code session to see the change.','Keep this one.']}),
          previewNotes:h.previewNotes({id:'codex',notes:['Start Codex with the command for this project.','Keep this one.']}),
        };
        """)
        self.assertEqual(out["initial"], "For Claude Code and Codex")
        self.assertIn("Claude Code", out["many"])
        self.assertIn("more", out["many"])
        self.assertEqual(out["one"], "For Codex")
        self.assertEqual(out["none"], "No agents chosen")
        self.assertNotIn("cursor", out["controllable"])
        self.assertIn("cursor", out["unsupported"])
        self.assertIn("antigravity", out["unsupported"])
        self.assertEqual(out["unsupportedLine"], "Grok Build and Antigravity can’t be set per project")
        self.assertEqual(out["plugin"], "Skills that come from Claude Code plugins are not affected.")
        self.assertEqual(out["notes"], ["Keep this one."])
        self.assertEqual(out["previewNotes"], ["Keep this one."])

    def test_result_past_tense_missing_answer_and_long_command_copy(self):
        out = run_node("""
        const fixture=projectFixture();
        handler=async(url)=>{
          if(url==='/api/project-skills') return {projects:fixture.projects};
          return fixture;
        };
        const h=mount({trackingReady:true});
        await h.loadInitial();
        const short={turn_off:['a','b'],turn_on:['deploy'],status:'will-change'};
        const long=Array.from({length:260},(_,i)=>'name-'+i).join(',');
        const longAgent={command:"codex -c 'skills.config=["+long+"]'",snippet:null};
        const longSnippet={command:null,snippet:'{\\n  "disabled": [\\n'+Array.from({length:120},(_,i)=>'    "skill-'+i+'"').join(',\\n')+'\\n  ]\\n}'};
        h.preview={keep:['deploy'],plan_id:'a'.repeat(64),changes:true,missing:['gone','old-one'],agents:[
          previewAgent('claude-code','Claude Code','write','will-change',{turn_off:['a','b'],turn_on:['deploy']}),
          previewAgent('gemini','Gemini CLI','write','no-change',{file:'~/w/.gemini/settings.json'}),
        ]};
        h.applied={status:'applied',change_id:'c'.repeat(32),agents:[
          {id:'claude-code',name:'Claude Code',state:'changed'},{id:'gemini',name:'Gemini CLI',state:'unchanged'}]};
        const shownCommand=h.commandShown(longAgent);
        const shownSnippet=h.commandShown(longSnippet);
        return {
          live:h.changeNumbers({turn_off:['a','b'],turn_on:['deploy'],status:'will-change'},false),
          past:h.changeNumbers({turn_off:['a','b'],turn_on:['deploy'],status:'will-change'},true),
          empty:h.changeNumbers({turn_off:[],turn_on:[],status:'no-change'},true),
          missing:h.previewMissingText,
          answer:h.appliedAnswer,
          plugin:h.showPluginNote,
          longCommand:{long:h.commandIsLong(longAgent),shown:shownCommand,label:h.copyButtonLabel('cmd-x',longAgent,'command'),size:shownCommand.length},
          shortCommand:{long:h.commandIsLong({command:'codex -c x'}),label:h.copyButtonLabel('cmd-y',{command:'codex -c x'},'command')},
          longSnippet:{long:h.commandIsLong(longSnippet),label:h.copyButtonLabel('snip-x',longSnippet,'snippet'),shownLength:h.commandShown(longSnippet).length},
        };
        """)
        self.assertEqual(out["live"], "Turns off 2 · turns back on 1")
        self.assertEqual(out["past"], "Turned off 2 · turned back on 1")
        self.assertEqual(out["empty"], "Nothing to change")
        self.assertEqual(out["missing"], "Not available to change for these agents: “gone” and “old-one”. Reload the page to see the current list.")
        self.assertEqual(out["answer"], "Sneck changed Claude Code. Start a new session in each agent to see the change.")
        self.assertTrue(out["plugin"])
        self.assertTrue(out["longCommand"]["long"])
        self.assertTrue(out["longCommand"]["shown"].endswith("…"))
        self.assertLess(out["longCommand"]["size"], 1200)
        self.assertRegex(out["longCommand"]["label"], r"^Copy the whole command \(\d+ KB\)$")
        self.assertFalse(out["shortCommand"]["long"])
        self.assertEqual(out["shortCommand"]["label"], "Copy")
        self.assertTrue(out["longSnippet"]["long"])
        self.assertRegex(out["longSnippet"]["label"], r"^Copy the whole setting \(\d+ KB\)$")
        self.assertLess(out["longSnippet"]["shownLength"], 1200)


    def test_review_fixes_template_copy_and_css_contract(self):
        source = (WEBUI / "screen-project-skills.js").read_text(encoding="utf-8")
        for text in (
            "{{ diffNote(agent) }}", "{{ codeDisplay(agent) }}",
            "groupMatchLine(group)", "groupDetailAgents(group)",
            "v-if=\"undoError && step === 'form'\"",
            "You chose to keep no skills.", "Every skill kept",
            ':disabled="projectSelectDisabled"',
        ):
            with self.subTest(text=text):
                self.assertIn(text, source)
        self.assertNotIn("{{ agent.diff_note }}", source)
        self.assertNotIn("{{ commandShown(agent) }}", source)
        self.assertNotRegex(source, r"joinNames\(group\.agents\.map\(agent => agent\.name\)\) already match this choice")
        self.assertNotIn('class="ps-none"', source)
        preview_section = source[source.find('v-for="group in previewGroups"'):source.find('v-for="group in previewGroups"') + 400]
        self.assertIn('v-show="group.agents.length"', preview_section)
        css = (WEBUI / "tools.css").read_text(encoding="utf-8")
        block = css[css.find("/* Project skills"):]
        bar = block[block.find(".ps-bar {"):block.find(".ps-bar {") + 320]
        self.assertIn("background: transparent", bar)
        stuck = block[block.find(".ps-bar.is-stuck {"):block.find(".ps-bar.is-stuck {") + 200]
        self.assertIn("background: var(--surface)", stuck)
        self.assertRegex(block, r"\.ps-step-title\s*\{[^}]*margin:\s*var\(--space-5\) 0")
        self.assertRegex(block, r"\.ps-step-head\s*\{[^}]*margin:\s*var\(--space-5\) 0")

    def test_diff_note_maps_the_suppressed_sentence(self):
        out = run_node("""
        const h=mount({trackingReady:true});
        return {
          mapped:h.diffNote({diff_note:'Full diff suppressed because changed lines may contain unrelated settings.'}),
          other:h.diffNote({diff_note:'Other note.'}),
          empty:h.diffNote({diff_note:null}),
        };
        """)
        self.assertEqual(out["mapped"], "The full change isn’t shown because those lines may hold other settings.")
        self.assertEqual(out["other"], "Other note.")
        self.assertEqual(out["empty"], "")


if __name__ == "__main__":
    unittest.main()
