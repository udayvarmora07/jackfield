"""Behaviour and contract checks for the Pause all skills screens.

Runs the shipped model, ``screen-project-skills.js`` and the banner in
``screen-skills.js`` under Node with a recording API handler, plus static checks
for copy, icons, registrations and styles. The browser scenario in
``tools/e2e_v2`` renders the real page.
"""

from __future__ import annotations

import isolate_home  # noqa: F401  (first: a throwaway home folder)
import json
import os
import re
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
const Domain={
  api:(url,opts={})=>{calls.push({url,method:opts.method||'GET'});return handler(url,opts)},
  post:(url,body)=>{calls.push({url,method:'POST',body});return handler(url,{method:'POST',body})},
  formatNumber:(value,locale,options)=>new Intl.NumberFormat(locale==='system'?undefined:locale,options).format(value),
  formatDate:(value,locale,options)=>new Intl.DateTimeFormat(locale==='system'?undefined:locale,options).format(new Date(value)),
};
const ctx={window:{},console,Intl,URLSearchParams,location:{hash:''}};
ctx.window.window=ctx.window;
ctx.window.SkillManagerDomain=Domain;
ctx.window.Sneck={register(fn){fn({component(name,def){components[name]=def}})}};
vm.createContext(ctx);
for(const file of ['model.js','screen-project-skills.js','screen-skills.js']) vm.runInContext(fs.readFileSync(webui+'/'+file,'utf8'),ctx);
const tick=()=>new Promise(resolve=>setImmediate(resolve));

function mount(name,props={}){
  const def=components[name];
  if(!def) throw new Error(name+' is not registered');
  const emitted=[],focused=[];
  const h=Object.assign(def.data(),props);
  h.$emit=(...args)=>emitted.push(args);
  h.$nextTick=fn=>{if(fn)fn();return Promise.resolve()};
  h._emitted=emitted; h._focused=focused;
  h.$refs=new Proxy({},{get(target,key){
    if(!(key in target)){
      const ref={focus(){focused.push(String(key))},scrollIntoView(){}};
      ref.load=()=>{ref._loads=(ref._loads||0)+1};
      target[key]=ref;
    }
    return target[key];
  }});
  for(const [n,fn] of Object.entries(def.methods||{})) h[n]=fn.bind(h);
  for(const [n,fn] of Object.entries(def.computed||{})) Object.defineProperty(h,n,{get:()=>fn.call(h),configurable:true});
  h.unmount=()=>{if(def.beforeUnmount)def.beforeUnmount.call(h)};
  h.start$=()=>def.mounted&&def.mounted.call(h);
  return h;
}
const banner=(props)=>mount('jf-pause-banner',Object.assign({locale:'en-GB'},props));
const screen=(props)=>mount('jf-project-skills-screen',Object.assign({trackingReady:true,locale:'en-GB'},props));

const today=(hours,minutes)=>{const d=new Date();d.setUTCHours(hours,minutes,0,0);return d.toISOString()};
const live=(extra={})=>Object.assign({project:'~/work/app',name:'app',change_id:'a'.repeat(32),since:today(14,5),
  agents:[{id:'claude-code',name:'Claude Code',state:'applied',off:12}],can_resume:true,reason:null},extra);

const agent=(id,name,mode,extra={})=>Object.assign({id,name,mode,found:true,selected:mode!=='unsupported',
  file:null,shared_file:false,status:'ok',reason:null,visible:1,off:0,off_elsewhere:0,notes:[]},extra);
const projects=[
  {path:'~/work/app',name:'app',showing:true,status:'ok',reason:null},
  {path:'~/work/other',name:'other',showing:false,status:'ok',reason:null},
];
const detail=(extra={})=>Object.assign({projects,project:'~/work/app',writable:true,write_reason:null,
  agents:[agent('claude-code','Claude Code','write'),agent('codex','Codex','launch'),
    agent('gemini','Gemini CLI','write',{selected:false}),agent('cursor','Grok Build','unsupported')],
  skills:[
    {name:'deploy',description:'Ship it.',agents:['claude-code','codex'],on:['claude-code'],sources:['project']},
    {name:'lint',description:'Lint it.',agents:['claude-code'],on:['claude-code'],sources:['project']},
  ],not_controllable:[],last_change:null},extra);
const row=(id,name,status,extra={})=>Object.assign({id,name,mode:'write',status,reason:null,file:null,
  creates_file:false,creates_folder:false,turn_off:[],turn_on:[],stay_on:[],still_off:[],diff:'',diff_note:null,
  command:null,snippet:null,saving:null,notes:[]},extra);
const pausePlan=(extra={},pause={})=>Object.assign({project:'~/work/app',keep:[],plan_id:'f'.repeat(64),changes:true,
  agents:[row('claude-code','Claude Code','will-change',{turn_off:['deploy','lint']})],missing:[],
  pause:Object.assign({ready:true,code:null,count:2,
    message:'Turns off 2 skills in app for Claude Code until you resume. Plugin skills are not affected.',
    agents:[{id:'claude-code',name:'Claude Code'}],not_paused:[{id:'codex',name:'Codex',
      reason:'Codex starts from a command you run yourself, so Sneck can’t pause it for you.'}]},pause)},extra);
async function loaded(){
  handler=async(url)=>{
    if(url==='/api/project-skills') return {projects};
    if(url.startsWith('/api/project-skills?project=')) return detail();
    throw new Error('unexpected request '+url);
  };
  const h=screen();
  await h.loadInitial();
  calls.length=0;
  return h;
}
"""


def run_node(body: str):
    script = HARNESS.replace("__WEBUI__", json.dumps(str(WEBUI)))
    script += "\n(async()=>{" + body + "})().then(v=>console.log(JSON.stringify(v)))" \
        ".catch(e=>{console.error(e&&e.stack||e);process.exit(1)});"
    result = subprocess.run(["node", "-e", script], cwd=str(ROOT), encoding="utf-8", capture_output=True,
                            env={**os.environ, "TZ": "UTC"})
    if result.returncode:
        raise AssertionError(f"node failed:\n{result.stderr}")
    return json.loads(result.stdout)


@unittest.skipUnless(NODE, "node is required")
class PauseBannerTests(unittest.TestCase):
    def test_the_banner_says_since_when_and_how_many(self):
        out = run_node("""
        handler=async()=>({paused:[live()]});
        const h=banner();
        await h.start$();
        return {line:h.line(h.items[0]),shown:h.shown.length,calls};
        """)
        self.assertEqual(out["line"], "Paused since 14:05. 12 skills are off in app for Claude Code.")
        self.assertEqual(out["shown"], 1)
        self.assertEqual(out["calls"], [{"url": "/api/pause", "method": "GET"}])

    def test_an_older_pause_shows_its_date(self):
        out = run_node("""
        handler=async()=>({paused:[live({since:'2026-12-20T14:05:00Z'})]});
        const h=banner();
        await h.start$();
        return h.line(h.items[0]);
        """)
        self.assertEqual(out, "Paused since 20 Dec 2026, 14:05. 12 skills are off in app for Claude Code.")

    def test_counts_for_one_two_and_three_agents(self):
        out = run_node("""
        const agents=(...rows)=>rows.map(([id,name,off])=>({id,name,state:'applied',off}));
        const h=banner();
        const line=(rows)=>h.line(live({agents:agents(...rows)}));
        return [
          line([['claude-code','Claude Code',1]]),
          line([['claude-code','Claude Code',12],['opencode','OpenCode',12]]),
          line([['claude-code','Claude Code',12],['opencode','OpenCode',9]]),
          line([['claude-code','Claude Code',12],['opencode','OpenCode',9],['gemini','Gemini CLI',1]]),
          line([['claude-code','Claude Code',null]]),
        ];
        """)
        self.assertEqual(out, [
            "Paused since 14:05. 1 skill is off in app for Claude Code.",
            "Paused since 14:05. 12 skills are off in app for Claude Code and OpenCode.",
            "Paused since 14:05. 12 skills are off in app for Claude Code and 9 for OpenCode.",
            "Paused since 14:05. 12 skills are off in app for Claude Code, 9 for OpenCode and 1 for Gemini CLI.",
            "Paused since 14:05. How many skills are off in app is Unknown.",
        ])

    def test_changed_settings_are_said_and_there_is_no_resume(self):
        out = run_node("""
        const reason='The settings changed after Sneck paused your skills: Gemini CLI. Sneck won’t resume them blindly. Review them in Project skills.';
        const item=live({can_resume:false,reason,agents:[
          {id:'claude-code',name:'Claude Code',state:'applied',off:12},
          {id:'gemini',name:'Gemini CLI',state:'changed-since',off:null}]});
        handler=async()=>({paused:[item]});
        const h=banner({link:true});
        await h.start$();
        return {line:h.line(item),canResume:item.can_resume};
        """)
        self.assertEqual(out["line"], "Paused since 14:05. The settings changed after Sneck paused your skills: "
                                       "Gemini CLI. Sneck won’t resume them blindly. Review them in Project skills.")
        self.assertFalse(out["canResume"])

    def test_a_pause_whose_file_changed_keeps_its_banner_with_the_count_and_note(self):
        out = run_node("""
        const note='Something else changed the settings file. Resume keeps that change.';
        const item=live({note,agents:[{id:'claude-code',name:'Claude Code',state:'changed-since',off:12}]});
        handler=async()=>({paused:[item]});
        const h=banner();
        await h.start$();
        return {line:h.line(item),shown:h.shown.length};
        """)
        self.assertEqual(out["shown"], 1)
        self.assertEqual(out["line"], "Paused since 14:05. 12 skills are off in app for Claude Code. "
                                       "Something else changed the settings file. Resume keeps that change.")

    def test_a_busy_answer_says_so_and_keeps_the_last_banner(self):
        out = run_node("""
        handler=async()=>({paused:[live()]});
        const h=banner();
        await h.start$();
        handler=async()=>({paused:[],busy:true});
        await h.load();
        return {busy:h.busy,shown:h.shown.length};
        """)
        self.assertEqual(out, {"busy": True, "shown": 1})

    def test_a_project_page_shows_only_its_own_project(self):
        out = run_node("""
        const other=live({project:'~/work/other',name:'other',change_id:'b'.repeat(32)});
        handler=async()=>({paused:[live(),other]});
        const here=banner({project:'~/work/other'});
        await here.start$();
        const everywhere=banner();
        await everywhere.start$();
        const none=banner({project:'~/work/third'});
        await none.start$();
        return {here:here.shown.map(i=>i.project),all:everywhere.shown.length,none:none.shown.length};
        """)
        self.assertEqual(out, {"here": ["~/work/other"], "all": 2, "none": 0})

    def test_a_failed_or_empty_read_says_nothing(self):
        out = run_node("""
        handler=async()=>{throw new Error('nope')};
        const failed=banner();
        await failed.start$();
        handler=async()=>({paused:[]});
        const empty=banner();
        await empty.start$();
        handler=async()=>({});
        const odd=banner();
        await odd.start$();
        return [failed.items.length,failed.failure,empty.items.length,odd.items.length];
        """)
        self.assertEqual(out, [0, "", 0, 0])

    def test_resume_posts_the_group_reads_again_and_tells_the_page(self):
        out = run_node("""
        let paused=[live()];
        handler=async(url,opts)=>{
          if(url==='/api/pause'&&!opts.method) return {paused};
          if(url==='/api/pause/resume'){paused=[];return {status:'resumed',message:'Skills are back on in app for Claude Code.'}}
          throw new Error('unexpected '+url);
        };
        const h=banner();
        await h.start$();
        calls.length=0;
        const first=h.resume(h.items[0]);
        const second=h.resume(h.items[0]);
        const working=h.working;
        await Promise.all([first,second]);
        return {working,calls,items:h.items.length,done:h.done,failure:h.failure,emitted:h._emitted,left:h.working};
        """)
        self.assertEqual(out["working"], "a" * 32)
        self.assertEqual([call["url"] for call in out["calls"]], ["/api/pause/resume", "/api/pause"])
        self.assertEqual(out["calls"][0]["body"], {"project": "~/work/app", "change_id": "a" * 32})
        self.assertEqual(out["items"], 0)
        self.assertEqual(out["done"], "Skills are back on in app for Claude Code.")
        self.assertEqual(out["failure"], "")
        self.assertEqual(out["emitted"], [["resumed", {"project": "~/work/app",
                                                       "message": "Skills are back on in app for Claude Code."}]])
        self.assertEqual(out["left"], "")

    def test_a_refused_resume_shows_the_reason_and_reads_again(self):
        out = run_node("""
        let reads=0;
        handler=async(url,opts)=>{
          if(url==='/api/pause'&&!opts.method){reads++;return {paused:[live()]}}
          const error=new Error('The settings changed after Sneck paused your skills: Claude Code. Sneck won’t resume them blindly. Review them in Project skills.');
          error.code='changed_since';error.status=409;throw error;
        };
        const h=banner();
        await h.start$();
        await h.resume(h.items[0]);
        return {failure:h.failure,reads,done:h.done,emitted:h._emitted.length,working:h.working};
        """)
        self.assertIn("won’t resume them blindly", out["failure"])
        self.assertEqual(out["reads"], 2)
        self.assertEqual((out["done"], out["emitted"], out["working"]), ("", 0, ""))

    def test_leaving_the_page_stops_late_answers(self):
        out = run_node("""
        let release;
        handler=()=>new Promise((resolve)=>{release=()=>resolve({paused:[live()]})});
        const h=banner();
        const started=h.start$();
        h.unmount();
        release();
        await started;
        return h.items.length;
        """)
        self.assertEqual(out, 0)


@unittest.skipUnless(NODE, "node is required")
class PauseScreenTests(unittest.TestCase):
    def test_the_button_needs_an_agent_sneck_can_write_for(self):
        out = run_node("""
        const h=await loaded();
        const base=h.pauseDisabledReason;
        h.agentChoice={'claude-code':false,codex:true,gemini:false};
        const onlyCodex=h.pauseDisabledReason;
        h.agentChoice={'claude-code':false,codex:false,gemini:false};
        const none=h.pauseDisabledReason;
        h.agentChoice={'claude-code':false,codex:false,gemini:true};
        const gemini=h.pauseDisabledReason;
        const noSkills=await (async()=>{h.data={...h.data,skills:[]};return h.pauseDisabledReason})();
        return {base,onlyCodex,none,gemini,noSkills};
        """)
        self.assertEqual(out["base"], "")
        self.assertEqual(out["onlyCodex"], "Sneck can pause Claude Code and Gemini CLI for you. Choose one of them.")
        self.assertEqual(out["none"], "Choose at least one agent first.")
        self.assertEqual(out["gemini"], "")
        self.assertEqual(out["noSkills"], "There are no skills in this project to pause.")

    def test_pausing_previews_first_with_the_chosen_agents_and_keeps_nothing(self):
        out = run_node("""
        const h=await loaded();
        handler=async(url,opts)=>pausePlan();
        const ok=await h.requestPause();
        return {ok,calls,step:h.step,label:h.applyLabel,reason:h.applyUnavailableReason,
          message:h.pausePlan.pause.message,notPaused:h.pauseNotPaused.map(i=>i.id),
          groups:h.previewGroups.map(g=>[g.key,g.agents.map(a=>a.id)]),live:h.live,
          previewed:h.previewed,focused:h._focused};
        """)
        self.assertTrue(out["ok"])
        self.assertEqual(out["calls"], [{"url": "/api/pause/preview", "method": "POST",
                                         "body": {"project": "~/work/app", "agents": ["claude-code", "codex"]}}])
        self.assertEqual(out["step"], "preview")
        self.assertEqual(out["label"], "Pause all skills")
        self.assertEqual(out["reason"], "")
        self.assertEqual(out["message"], "Turns off 2 skills in app for Claude Code until you resume. "
                                          "Plugin skills are not affected.")
        self.assertEqual(out["notPaused"], ["codex"])
        self.assertEqual(out["groups"][0], ["will", ["claude-code"]])
        self.assertEqual(out["live"], out["message"])
        self.assertEqual(out["previewed"]["keep"], [])
        self.assertIn("previewHeading", out["focused"])

    def test_applying_posts_the_plan_to_the_pause_route_and_refreshes_the_banner(self):
        out = run_node("""
        const h=await loaded();
        handler=async()=>pausePlan();
        await h.requestPause();
        calls.length=0;
        handler=async()=>({status:'paused',change_id:'c'.repeat(32),
          agents:[{id:'claude-code',name:'Claude Code',state:'changed'}],
          message:'Paused. Skills are off in app for Claude Code. Start a new session in each agent to see the change.'});
        await h.applyPreview();
        return {calls,step:h.step,headline:h.appliedHeadline,answer:h.appliedAnswer,live:h.live,
          loads:h.$refs.pause._loads,groups:h.appliedGroups.map(g=>[g.key,g.agents.length])};
        """)
        self.assertEqual(out["calls"], [{"url": "/api/pause/apply", "method": "POST",
                                         "body": {"project": "~/work/app", "agents": ["claude-code", "codex"],
                                                  "plan_id": "f" * 64}}])
        self.assertEqual(out["step"], "applied")
        self.assertEqual(out["headline"], "Skills paused")
        self.assertTrue(out["answer"].startswith("Paused. Skills are off in app for Claude Code."))
        self.assertEqual(out["live"], out["answer"])
        self.assertEqual(out["loads"], 1)
        self.assertEqual(out["groups"][0], ["changed", 1])

    def test_a_refusal_is_said_plainly_and_nothing_else_happens(self):
        out = run_node("""
        const h=await loaded();
        const refusal=pausePlan({agents:[],plan_id:null,changes:false},
          {ready:false,code:'already_paused',message:'Skills are already paused in app. Resume them first.',
           agents:[],not_paused:[]});
        handler=async()=>refusal;
        await h.requestPause();
        return {step:h.step,message:h.pausePlan.pause.message,label:h.applyLabel,reason:h.applyUnavailableReason,
          groups:h.previewGroups.map(g=>g.agents.length)};
        """)
        self.assertEqual(out["step"], "preview")
        self.assertEqual(out["message"], "Skills are already paused in app. Resume them first.")
        self.assertEqual(out["label"], "")
        self.assertEqual(out["reason"], "")
        self.assertEqual(out["groups"], [0, 0, 0])

    def test_a_failed_preview_keeps_the_form_and_offers_a_retry(self):
        out = run_node("""
        const h=await loaded();
        handler=async()=>{const e=new Error('Sneck could not read /home/someone/work/app/.claude');e.status=500;throw e};
        const ok=await h.requestPause();
        return {ok,step:h.step,error:h.pauseError,previewing:h.previewing,plan:h.pausePlan};
        """)
        self.assertFalse(out["ok"])
        self.assertEqual(out["step"], "form")
        self.assertEqual(out["error"], "Sneck could not read .claude")
        self.assertFalse(out["previewing"])
        self.assertIsNone(out["plan"])

    def test_a_stale_pause_plan_gets_a_new_preview(self):
        out = run_node("""
        const h=await loaded();
        handler=async()=>pausePlan();
        await h.requestPause();
        calls.length=0;
        let first=true;
        handler=async(url)=>{
          if(url==='/api/pause/apply'){const e=new Error('Something changed since the preview. Review the new preview and try again.');e.code='stale_plan';e.status=409;throw e}
          if(url==='/api/pause/preview') return pausePlan({plan_id:'e'.repeat(64)});
          throw new Error('unexpected '+url);
        };
        await h.applyPreview();
        return {urls:calls.map(c=>c.url),step:h.step,plan:h.preview.plan_id,notice:h.notice,paused:!!h.pausePlan,
          applying:h.applying};
        """)
        self.assertEqual(out["urls"], ["/api/pause/apply", "/api/pause/preview"])
        self.assertEqual(out["step"], "preview")
        self.assertEqual(out["plan"], "e" * 64)
        self.assertEqual(out["notice"], "Something changed since the preview. Here is a new one.")
        self.assertTrue(out["paused"])
        self.assertFalse(out["applying"])

    def test_a_refused_apply_goes_back_to_the_form_with_the_reason_and_fresh_data(self):
        out = run_node("""
        const h=await loaded();
        handler=async()=>pausePlan();
        await h.requestPause();
        calls.length=0;
        handler=async(url)=>{
          if(url==='/api/pause/apply'){const e=new Error('Another change is open in app. Undo it in Project skills first.');e.code='change_open';e.status=409;throw e}
          if(url.startsWith('/api/project-skills?project=')) return detail();
          throw new Error('unexpected '+url);
        };
        await h.applyPreview();
        return {urls:calls.map(c=>c.url),step:h.step,notice:h.notice,error:h.noticeError,plan:h.pausePlan,
          preview:h.preview};
        """)
        self.assertEqual(out["urls"], ["/api/pause/apply", "/api/project-skills?project=~%2Fwork%2Fapp"])
        self.assertEqual(out["step"], "form")
        self.assertEqual(out["notice"], "Another change is open in app. Undo it in Project skills first.")
        self.assertTrue(out["error"])
        self.assertIsNone(out["plan"])
        self.assertIsNone(out["preview"])

    def test_going_back_and_the_ordinary_preview_forget_the_pause(self):
        out = run_node("""
        const h=await loaded();
        handler=async()=>pausePlan();
        await h.requestPause();
        await h.backToChoosing();
        const afterBack=[h.step,h.pausePlan];
        handler=async()=>({project:'~/work/app',keep:['deploy'],plan_id:'d'.repeat(64),changes:true,
          agents:[row('claude-code','Claude Code','will-change',{turn_off:['lint']})],missing:[]});
        await h.requestPreview();
        return {afterBack,plan:h.pausePlan,label:h.applyLabel};
        """)
        self.assertEqual(out["afterBack"], ["form", None])
        self.assertIsNone(out["plan"])
        self.assertEqual(out["label"], "Apply to Claude Code")

    def test_the_ordinary_preview_apply_still_uses_the_project_skills_route(self):
        out = run_node("""
        const h=await loaded();
        handler=async()=>({project:'~/work/app',keep:['deploy'],plan_id:'d'.repeat(64),changes:true,
          agents:[row('claude-code','Claude Code','will-change',{turn_off:['lint']})],missing:[]});
        h.kept=new Set(['deploy']);
        await h.requestPreview();
        calls.length=0;
        handler=async()=>({status:'applied',change_id:'c'.repeat(32),agents:[{id:'claude-code',state:'changed'}]});
        await h.applyPreview();
        return {calls,headline:h.appliedHeadline};
        """)
        self.assertEqual(out["calls"][0]["url"], "/api/project-skills/apply")
        self.assertEqual(out["calls"][0]["body"]["keep"], ["deploy"])
        self.assertEqual(out["headline"], "Changes applied")

    def test_after_a_resume_the_project_is_read_again_and_the_answer_is_shown(self):
        out = run_node("""
        const h=await loaded();
        handler=async(url)=>{
          if(url.startsWith('/api/project-skills?project=')) return detail();
          throw new Error('unexpected '+url);
        };
        await h.onResumed({project:'~/work/app',message:'Skills are back on in app for Claude Code.'});
        return {urls:calls.map(c=>c.url),notice:h.notice,error:h.noticeError,step:h.step,
          kept:[...h.kept].sort(),live:h.live};
        """)
        self.assertEqual(out["urls"], ["/api/project-skills?project=~%2Fwork%2Fapp"])
        self.assertEqual(out["notice"], "Skills are back on in app for Claude Code.")
        self.assertFalse(out["error"])
        self.assertEqual(out["step"], "form")
        self.assertEqual(out["kept"], ["deploy", "lint"])
        self.assertEqual(out["live"], out["notice"])


class PauseContractTests(unittest.TestCase):
    def test_both_pages_and_the_search_page_load_the_banner_after_their_own_data(self):
        skills = (WEBUI / "screen-skills.js").read_text(encoding="utf-8")
        self.assertIn('<jf-pause-banner v-if="loaded" :locale="locale" link></jf-pause-banner>', skills)
        self.assertLess(skills.index('<jf-problem-notice v-if="loaded">'),
                        skills.index('<jf-pause-banner v-if="loaded"'))
        project = (WEBUI / "screen-project-skills.js").read_text(encoding="utf-8")
        self.assertIn('<jf-pause-banner v-if="data && !loading" ref="pause" :project="project"', project)
        self.assertIn('@resumed="onResumed"', project)
        search = (WEBUI / "screen-problem-skill.js").read_text(encoding="utf-8")
        self.assertIn('<jf-pause-banner v-if="project" :project="project" :locale="locale">', search)
        html = (WEBUI / "index.html").read_text(encoding="utf-8")
        self.assertIn(':ai-available="aiOn" :locale="formatLocale" @ask-ai', html)

    def test_the_copy_is_the_agreed_copy(self):
        skills = (WEBUI / "screen-skills.js").read_text(encoding="utf-8")
        project = (WEBUI / "screen-project-skills.js").read_text(encoding="utf-8")
        for text in ('"Paused since "', '" How many skills are off in "', "Resume", "Resuming…",
                     "Open Project skills"):
            with self.subTest(text=text):
                self.assertIn(text, skills)
        for text in ("Pause all skills", "Skills paused", "Not paused",
                     "Is it your skills or the agent? Turn every skill off for a moment, then resume to "
                     "get them back exactly as they were.",
                     "Choose at least one agent first.", "There are no skills in this project to pause.",
                     "Something changed since the preview. Here is a new one."):
            with self.subTest(text=text):
                self.assertIn(text, project)

    def test_the_new_copy_is_plain(self):
        for name in ("screen-skills.js", "screen-project-skills.js"):
            source = (WEBUI / name).read_text(encoding="utf-8")
            start = source.index("jf-pause-banner") if name == "screen-skills.js" else 0
            text = source[start:]
            with self.subTest(name=name):
                self.assertNotIn("v-html", source)
                self.assertIsNone(re.search(r"\b(unsafe|dangerous|malicious)\b", text, re.I))
                self.assertIsNone(re.search(r"\bagent (loaded|is using|used)\b", text, re.I))
        project = (WEBUI / "screen-project-skills.js").read_text(encoding="utf-8")
        added = [line for line in project.splitlines() if re.search(r"pause|Pause|resume|Resume", line)]
        self.assertGreater(len(added), 20)
        for line in added:
            with self.subTest(line=line.strip()[:60]):
                self.assertNotIn("—", line)
                self.assertNotIn("–", line)
        banner = (WEBUI / "screen-skills.js").read_text(encoding="utf-8")
        template = banner[banner.index('<div class="pa-wrap">'):banner.index("</div>`,\n  });", banner.index('<div class="pa-wrap">'))]
        visible = re.sub(r"<[^>]+>", " ", re.sub(r"\{\{.*?\}\}", " ", template))
        self.assertIsNone(re.search(r"\w'\w", visible), "use curly apostrophes in visible copy")

    def test_icons_are_existing_names_only(self):
        ui = (WEBUI / "ui-core.js").read_text(encoding="utf-8")
        names = set(re.findall(r"^  (\w+): '<", ui, re.M))
        source = (WEBUI / "screen-skills.js").read_text(encoding="utf-8")
        banner = source[source.index('app.component("jf-pause-banner"'):source.index('app.component("jf-skill-row"')]
        used = re.findall(r'<ic name="(\w+)"', banner)
        self.assertTrue(used)
        for name in used:
            with self.subTest(name=name):
                self.assertIn(name, names)

    def test_the_styles_exist_use_tokens_and_reach_320_pixels(self):
        css = (WEBUI / "tools.css").read_text(encoding="utf-8")
        for selector in (".ps-pause {", ".ps-pause-text {", ".pa-banner .pa-line {", ".pa-resume, .pa-link {"):
            with self.subTest(selector=selector):
                self.assertIn(selector, css)
        block = css[css.index("/* Pause all skills:"):css.index("/* Import check overview")]
        self.assertIsNone(re.search(r"#[0-9a-fA-F]{3,8}\b|rgba?\(|hsla?\(", block))
        self.assertIn("min-width: 0", block)
        self.assertIn(".ps-pause-btn, .pa-resume { min-height: var(--touch); }", block)

    @unittest.skipUnless(shutil.which("node") and (ROOT / "tools/webui_build/node_modules").is_dir(),
                         "needs the page build tools (CI checks this in its browser job)")
    def test_the_compiled_page_matches_the_sources(self):
        result = subprocess.run(["node", "tools/webui_build/build.mjs", "--check"], cwd=str(ROOT),
                                encoding="utf-8", capture_output=True)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)


if __name__ == "__main__":
    unittest.main()
