"""Contract and behaviour checks for the Find the problem skill screen.

Runs the shipped model, ``screen-problem-skill.js`` and the notice component of
``screen-skills.js`` under Node with a recording API handler, plus static checks
for registrations, copy and styles.
"""

from __future__ import annotations

import isolate_home  # noqa: F401  (first: a throwaway home folder)
import json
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
  formatNumber:(value,locale)=>new Intl.NumberFormat(locale==='system'?undefined:locale).format(value),
};
const ctx={window:{},console,Intl,URLSearchParams,location:{hash:''}};
ctx.window.window=ctx.window;
ctx.window.SkillManagerDomain=Domain;
ctx.window.Sneck={register(fn){fn({component(name,def){components[name]=def}})}};
vm.createContext(ctx);
for(const file of ['model.js','screen-problem-skill.js','screen-skills.js']) vm.runInContext(fs.readFileSync(webui+'/'+file,'utf8'),ctx);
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
    if(!(key in target)) target[key]={focus(){focused.push(String(key))},scrollIntoView(){}};
    return target[key];
  }});
  for(const [n,fn] of Object.entries(def.methods||{})) h[n]=fn.bind(h);
  for(const [n,fn] of Object.entries(def.computed||{})) Object.defineProperty(h,n,{get:()=>fn.call(h),configurable:true});
  h.unmount=()=>{if(def.beforeUnmount)def.beforeUnmount.call(h)};
  h.start$=()=>def.mounted&&def.mounted.call(h);
  return h;
}
const screen=(props)=>mount('jf-problem-skill-screen',props);

const agent=(id,name,mode,extra={})=>Object.assign({id,name,mode,found:true,selected:mode!=='unsupported',
  file:null,shared_file:false,status:'ok',reason:null,visible:1,off:0,off_elsewhere:0,notes:[]},extra);
const projects=[
  {path:'~/work/app',name:'app',showing:true,status:'ok',reason:null},
  {path:'~/work/other',name:'other',showing:false,status:'ok',reason:null},
];
const detail=(extra={})=>Object.assign({projects,project:'~/work/app',writable:true,write_reason:null,
  agents:[agent('claude-code','Claude Code','write'),agent('codex','Codex','launch'),
    agent('gemini','Gemini CLI','write',{selected:false}),agent('cursor','Grok Build','unsupported')],
  skills:[],not_controllable:[],last_change:null},extra);
const session=(extra={})=>Object.assign({id:'a'.repeat(32),rev:'b'.repeat(16),project:'~/work/app',agent:{id:'claude-code',name:'Claude Code'},
  step:0,phase:'all-off',result:null,off:['alpha','bravo','charlie'],off_count:3,suspects:3,total:3,questions_left_at_most:4,
  culprit:null,started_at:'2026-12-22T10:00:00Z',pending:false,busy:false,interrupted:false,interrupted_reason:null,
  interrupted_code:null,can_carry_on:false,added:0,uncontrolled:{count:0,names:[]},hint:null},extra);
function route(session_state){
  return async(url,opts)=>{
    if(url.startsWith('/api/problem-skill')&&!opts.method) return {session:session_state.value};
    if(url==='/api/project-skills') return {projects};
    if(url.startsWith('/api/project-skills?project=')) return detail();
    if(url==='/api/problem-skill'&&opts.method==='POST'){
      const out=session_state.reply(opts.body);
      if(out instanceof Error) throw out;
      return out;
    }
    throw new Error('unexpected request '+url);
  };
}
"""


def run_node(body: str):
    script = HARNESS.replace("__WEBUI__", json.dumps(str(WEBUI)))
    script += "\n(async()=>{" + body + "})().then(v=>console.log(JSON.stringify(v)))" \
        ".catch(e=>{console.error(e&&e.stack||e);process.exit(1)});"
    result = subprocess.run(["node", "-e", script], cwd=str(ROOT), encoding="utf-8", capture_output=True)
    if result.returncode:
        raise AssertionError(f"node failed:\n{result.stderr}")
    return json.loads(result.stdout)


def template_of(source: str) -> str:
    return source[source.index("template: `"):]


@unittest.skipUnless(NODE, "node is required")
class ProblemSkillRegistrationTests(unittest.TestCase):
    def test_tool_entry_is_listed_under_check_my_setup(self):
        out = run_node("""
        const M=ctx.window.SkillsV2Model;
        const group=M.toolGroups.find(g=>g.items.some(i=>i.id==='problem-skill'));
        const advanced=M.advancedDirectory.find(g=>g.sections.some(s=>s.items.some(i=>i.id==='problem-skill')));
        return {tool:M.toolItem('problem-skill'),group:group.key,groupName:group.trackingName,
          advanced:advanced.label,ids:M.toolIds,
          on:M.toolAvailable({},'problem-skill'),off:M.toolAvailable({inspect:false},'problem-skill')};
        """)
        self.assertEqual(out["tool"]["name"], "Find the problem skill")
        self.assertEqual(out["tool"]["commandLabel"], "Find the problem skill")
        self.assertEqual((out["group"], out["groupName"]), ("inspect", "Check my setup"))
        self.assertEqual(out["advanced"], "Check my setup")
        self.assertEqual(out["ids"].count("problem-skill"), 1)
        self.assertTrue(out["on"])
        self.assertFalse(out["off"])

    def test_router_and_palette_resolve_the_tool(self):
        script = r"""
const fs=require('fs'),vm=require('vm');
const ctx={window:{},URLSearchParams,location:{hash:''},history:{state:null,replaceState(){}}};
vm.createContext(ctx);
ctx.window.Sneck={};ctx.window.SkillManagerDomain={};
vm.runInContext(fs.readFileSync('sneck/webui/model.js','utf8'),ctx);
vm.runInContext(fs.readFileSync('sneck/webui/router.js','utf8'),ctx);
vm.runInContext(fs.readFileSync('sneck/webui/palette.js','utf8'),ctx);
const M=ctx.window.SkillsV2Model,R=ctx.window.Sneck.router,P=ctx.window.Sneck.palette;
const hit=P.search('problem skill',[],()=>'',M.toolItems,()=>true).flatMap(g=>g.items).filter(i=>i.path==='#/advanced/problem-skill');
console.log(JSON.stringify({route:R.parseRoute('#/advanced/problem-skill'),href:R.toolHref('problem-skill'),hit}));
"""
        result = subprocess.run(["node", "-e", script], cwd=str(ROOT), encoding="utf-8", capture_output=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        out = json.loads(result.stdout)
        self.assertEqual((out["route"]["page"], out["route"]["tool"]), ("tools", "problem-skill"))
        self.assertEqual(out["href"], "#/advanced/problem-skill")
        self.assertEqual(len(out["hit"]), 1)

    def test_lazy_manifest_and_index_entries(self):
        out = run_node("""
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
        self.assertEqual(out["scripts"].get("screen-problem-skill.js"), ["jf-problem-skill-screen"])
        self.assertIn("jf-problem-skill-screen", out["registered"])
        html = (WEBUI / "index.html").read_text(encoding="utf-8")
        self.assertNotIn('<script src="screen-problem-skill.js"', html)
        self.assertIn("<jf-problem-skill-screen", html)
        self.assertIn("route.page === 'tools' && route.tool === 'problem-skill'", html)

    def test_the_screen_ships_as_package_data(self):
        pyproject = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
        self.assertIn('"webui/*"', pyproject)
        self.assertTrue((WEBUI / "screen-problem-skill.js").is_file())

    def test_project_skills_links_to_the_search_and_both_pages_show_the_notice(self):
        project = (WEBUI / "screen-project-skills.js").read_text(encoding="utf-8")
        self.assertIn("Something is making my agent worse", project)
        self.assertIn('href="#/advanced/problem-skill"', project)
        self.assertIn("<jf-problem-notice", project)
        skills = (WEBUI / "screen-skills.js").read_text(encoding="utf-8")
        self.assertIn('<jf-problem-notice v-if="loaded">', skills)
        self.assertIn("A search for a problem skill is open.", skills)


@unittest.skipUnless(NODE, "node is required")
class ProblemSkillCopyTests(unittest.TestCase):
    def test_copy_is_plain_and_never_blames(self):
        source = (WEBUI / "screen-problem-skill.js").read_text(encoding="utf-8")
        template = template_of(source)
        self.assertNotIn("—", source)
        self.assertNotIn("–", source)
        self.assertNotIn("v-html", source)
        self.assertNotIn("innerHTML", source)
        for word in ("bad", "unsafe", "dangerous", "malicious", "broken skill", "loaded", "culprit skill"):
            with self.subTest(word=word):
                self.assertIsNone(re.search(rf"\b{word}\b", re.sub(r"\{\{.*?\}\}", "", template), re.I))
        visible = re.sub(r"<[^>]+>", " ", re.sub(r"\{\{.*?\}\}", " ", template))
        self.assertIsNone(re.search(r"\w'\w", visible), "use curly apostrophes in visible copy")
        for text in ("Did the problem go away?", "Yes, it’s gone", "No, still there", "Not sure",
                     "Go back one step", "Stop and put everything back",
                     "Keep it off in this project", "Put everything back",
                     "Start a new session in", "try the same request, then answer.",
                     "Skills that come from plugins are not affected by this search.",
                     "at most", "Skills that are off"):
            with self.subTest(text=text):
                self.assertIn(text, source)
        for marker in ('aria-live="polite"', 'role="status"', 'role="alert"', 'tabindex="-1"', 'aria-busy', '<legend', '<fieldset'):
            with self.subTest(marker=marker):
                self.assertIn(marker, source)

    def test_icons_are_existing_names_only(self):
        ui = (WEBUI / "ui-core.js").read_text(encoding="utf-8")
        names = set(re.findall(r"^  (\w+): '<", ui, re.M))
        for file in ("screen-problem-skill.js", "screen-skills.js"):
            source = (WEBUI / file).read_text(encoding="utf-8")
            for name in re.findall(r'<ic name="(\w+)"', source):
                with self.subTest(file=file, name=name):
                    self.assertIn(name, names)

    def test_styles_use_tokens_and_cover_phone_sizes(self):
        css = (WEBUI / "tools.css").read_text(encoding="utf-8")
        block = css[css.index("/* Find the problem skill"):css.index("/* Import check overview")]
        self.assertIsNone(re.search(r"#[0-9a-fA-F]{3,8}\b", block))
        self.assertIsNone(re.search(r"\brgba?\(", block))
        self.assertIn("max-width: 600px", block)
        self.assertIn("var(--touch)", block)
        self.assertIn(".pk-notice", block)


@unittest.skipUnless(NODE, "node is required")
class ProblemSkillBehaviourTests(unittest.TestCase):
    def test_choosing_a_project_and_agent_then_starting(self):
        out = run_node("""
        const state={value:null,reply(body){return {session:session()}}};
        handler=route(state);
        const h=screen({trackingReady:true});
        await h.boot();
        const before={project:h.project,agent:h.agentId,canStart:h.canStart,view:h.view,
          agents:h.agents.map(a=>a.id)};
        calls.length=0;
        await h.start();
        return {before,calls,view:h.view,title:h.stepTitle,line:h.offLine,focused:h._focused,live:h.live};
        """)
        self.assertEqual(out["before"], {"project": "~/work/app", "agent": "claude-code", "canStart": True,
                                         "view": "choose", "agents": ["claude-code", "codex", "gemini"]})
        self.assertEqual(out["calls"], [{"url": "/api/problem-skill", "method": "POST",
                                         "body": {"action": "start", "project": "~/work/app", "agent": "claude-code"}}])
        self.assertEqual(out["view"], "step")
        self.assertEqual(out["title"], "Step 1 · at most 4 more")
        self.assertEqual(out["line"], "3 skills are off in ~/work/app for Claude Code.")
        self.assertIn("stepHeading", out["focused"])

    def test_the_step_text_matches_the_brief(self):
        out = run_node("""
        const state={value:session({step:2,questions_left_at_most:5,off:Array.from({length:12},(_,i)=>'s'+i)}),reply(){}};
        handler=route(state);
        const h=screen({trackingReady:true});
        await h.boot();
        return {title:h.stepTitle,line:h.offLine,view:h.view,calls:calls.map(c=>c.url)};
        """)
        self.assertEqual(out["title"], "Step 3 · at most 5 more")
        self.assertEqual(out["line"], "12 skills are off in ~/work/app for Claude Code.")
        self.assertEqual(out["view"], "step")

    def test_a_reload_returns_to_the_same_step_without_asking_for_projects(self):
        out = run_node("""
        const state={value:session({step:3,off:['delta']}),reply(){}};
        handler=route(state);
        const h=screen({trackingReady:true});
        await h.boot();
        return {urls:calls.map(c=>c.url),step:h.session.step,view:h.view,projects:h.projects.length};
        """)
        self.assertEqual(out["urls"], ["/api/problem-skill"])
        self.assertEqual((out["step"], out["view"], out["projects"]), (3, "step", 0))

    def test_answers_post_the_current_step_and_move_focus(self):
        out = run_node("""
        const state={value:session(),reply(body){
          const next=session({step:state.value.step+1,rev:'c'.repeat(16),off:['bravo'],questions_left_at_most:3});
          state.value=next;return {session:next};}};
        handler=route(state);
        const h=screen({trackingReady:true});
        await h.boot();
        calls.length=0;
        await h.answer('gone');
        const first=h.session.step;
        await h.answer('still');
        return {posts:calls.filter(c=>c.method==='POST').map(c=>c.body),first,last:h.session.step,
          focused:h._focused.filter(x=>x==='stepHeading').length,saving:h.saving};
        """)
        self.assertEqual(out["posts"][0], {"action": "answer", "session_id": "a" * 32, "rev": "b" * 16, "answer": "gone"})
        self.assertEqual(out["posts"][1]["rev"], "c" * 16)
        self.assertEqual((out["first"], out["last"], out["saving"]), (1, 2, False))
        self.assertEqual(out["focused"], 2)

    def test_buttons_are_off_while_saving_and_a_second_click_sends_nothing(self):
        out = run_node("""
        let release;
        const gate=new Promise(r=>{release=r});
        const state={value:session(),reply(){return {session:session({step:1})}}};
        const base=route(state);
        handler=async(url,opts)=>{if(opts.method==='POST'){await gate;}return base(url,opts)};
        const h=screen({trackingReady:true});
        await h.boot();
        calls.length=0;
        const first=h.answer('gone');
        await tick();
        const during={saving:h.saving,canBack:h.canGoBack};
        await h.answer('still');
        await h.back();
        await h.finish(false);
        release();
        await first;
        return {during,posts:calls.filter(c=>c.method==='POST').length,after:h.saving};
        """)
        self.assertEqual(out["during"], {"saving": True, "canBack": False})
        self.assertEqual((out["posts"], out["after"]), (1, False))
        source = (WEBUI / "screen-problem-skill.js").read_text(encoding="utf-8")
        self.assertGreaterEqual(source.count(':disabled="saving"'), 4)

    def test_errors_show_in_place_and_the_screen_resyncs(self):
        out = run_node("""
        const state={value:session({step:1}),reply(){
          return Object.assign(new Error('The search already moved on. Here is where it is now.'),{status:409,code:'step_mismatch'});}};
        handler=route(state);
        const h=screen({trackingReady:true});
        await h.boot();
        state.value=session({step:2});
        calls.length=0;
        await h.answer('gone');
        return {error:h.error,code:h.errorCode,step:h.session.step,saving:h.saving,
          urls:calls.map(c=>c.method+' '+c.url)};
        """)
        self.assertEqual(out["error"], "The search already moved on. Here is where it is now.")
        self.assertEqual(out["code"], "step_mismatch")
        self.assertEqual(out["step"], 2)
        self.assertFalse(out["saving"])
        self.assertEqual(out["urls"], ["POST /api/problem-skill", "GET /api/problem-skill"])

    def test_paths_never_reach_the_error_text(self):
        out = run_node("""
        const h=screen({trackingReady:true});
        return h.friendly("failed at /home/someone/work/app/.claude/settings.local.json [Errno 13]");
        """)
        self.assertNotIn("/home", out)
        self.assertNotIn("Errno", out)

    def test_go_back_and_stop_send_the_right_actions(self):
        out = run_node("""
        const state={value:session({step:2}),reply(body){
          if(body.action==='finish'){state.value=null;return {session:null,status:'restored',message:'Everything is back as it was.',left_off:[]};}
          return {session:session({step:1})};}};
        handler=route(state);
        const h=screen({trackingReady:true});
        await h.boot();
        calls.length=0;
        await h.back();
        await h.finish(false);
        return {posts:calls.filter(c=>c.method==='POST').map(c=>c.body),view:h.view,outcome:h.outcome};
        """)
        self.assertEqual(out["posts"][0], {"action": "back", "session_id": "a" * 32, "rev": "b" * 16})
        self.assertEqual(out["posts"][1], {"action": "finish", "session_id": "a" * 32, "rev": "b" * 16, "keep_off": False})
        self.assertEqual(out["view"], "choose")
        self.assertEqual(out["outcome"]["message"], "Everything is back as it was.")

    def test_go_back_is_off_on_the_first_step(self):
        out = run_node("""
        handler=route({value:session({step:0}),reply(){}});
        const h=screen({trackingReady:true});
        await h.boot();
        calls.length=0;
        await h.back();
        return {can:h.canGoBack,posts:calls.length};
        """)
        self.assertEqual(out, {"can": False, "posts": 0})

    def test_the_three_results(self):
        out = run_node("""
        const results={};
        for(const [result,culprit] of [['found','charlie'],['not-skills',null],['unclear',null]]){
          handler=route({value:session({phase:'done',result,culprit,off:culprit?[culprit]:['alpha']}),reply(){}});
          const h=screen({trackingReady:true});
          await h.boot();
          results[result]={view:h.view,title:h.resultTitle,href:h.culpritHref};
        }
        return results;
        """)
        self.assertEqual(out["found"]["title"], "The problem went away when charlie was off")
        self.assertEqual(out["found"]["href"], "#/skills/charlie")
        self.assertEqual(out["not-skills"]["title"], "The problem didn’t go away with every skill off")
        self.assertEqual(out["unclear"]["title"], "Sneck couldn’t narrow it down to one skill")
        for result in out.values():
            self.assertEqual(result["view"], "result")

    def test_keeping_the_found_skill_off_sends_keep_off(self):
        out = run_node("""
        const state={value:session({phase:'done',result:'found',culprit:'charlie',off:['charlie']}),reply(body){
          state.value=null;return {session:null,status:'kept',message:'The skill stays off in this project. Undo it in Project skills.',left_off:['charlie'],change_id:'b'.repeat(32)};}};
        handler=route(state);
        const h=screen({trackingReady:true});
        await h.boot();
        calls.length=0;
        await h.finish(true);
        return {body:calls.find(c=>c.method==='POST').body,outcome:h.outcome,view:h.view};
        """)
        self.assertEqual(out["body"], {"action": "finish", "session_id": "a" * 32, "rev": "b" * 16, "keep_off": True})
        self.assertEqual(out["outcome"]["status"], "kept")
        self.assertEqual(out["view"], "choose")

    def test_an_agent_sneck_cannot_write_for_is_explained_and_never_started(self):
        out = run_node("""
        handler=route({value:null,reply(){}});
        const h=screen({trackingReady:true});
        await h.boot();
        h.onAgent({target:{value:'codex'}});
        calls.length=0;
        await h.start();
        return {note:h.startNote,can:h.canStart,posts:calls.length};
        """)
        self.assertEqual(out, {"note": "Sneck can’t do this for Codex yet.", "can": False, "posts": 0})

    def test_pending_and_interrupted_searches_offer_only_safe_actions(self):
        out = run_node("""
        handler=route({value:session({step:1,pending:true}),reply(){}});
        const pending=screen({trackingReady:true});
        await pending.boot();
        handler=route({value:session({step:1,interrupted:true,interrupted_reason:'Something else changed this project’s settings during the search, so Sneck will not write to them now.'}),reply(){}});
        const stopped=screen({trackingReady:true});
        await stopped.boot();
        return {pendingBack:pending.canGoBack,stoppedBack:stopped.canGoBack,view:stopped.view};
        """)
        self.assertEqual(out, {"pendingBack": False, "stoppedBack": False, "view": "step"})
        source = template_of((WEBUI / "screen-problem-skill.js").read_text(encoding="utf-8"))
        self.assertIn('v-else-if="session.interrupted"', source)
        self.assertIn("Put everything back", source)
        self.assertIn("Carry on", source)
        self.assertIn('v-else-if="session.pending"', source)
        self.assertIn("@click=\"resume\"", source)

    def test_carry_on_sends_the_rev_and_keep_off_is_blocked_after_an_undo(self):
        out = run_node("""
        const state={value:session({step:1,interrupted:true,can_carry_on:true,interrupted_code:'file_changed',
          interrupted_reason:'Something else changed the settings file.'}),reply(body){
          state.value=session({step:1,rev:'d'.repeat(16)});return {session:state.value};}};
        handler=route(state);
        const h=screen({trackingReady:true});
        await h.boot();
        const help=h.interruptedHelp;
        calls.length=0;
        await h.resume();
        const post=calls.find(c=>c.method==='POST').body;
        h.session=session({interrupted:true,can_carry_on:true,interrupted_code:'undone'});
        return {help,post,keep:h.canKeepOff,after:h.session.interrupted};
        """)
        self.assertEqual(out["post"], {"action": "resume", "session_id": "a" * 32, "rev": "b" * 16})
        self.assertIn("keeps the other change", out["help"])
        self.assertFalse(out["keep"])

    def test_added_skills_uncontrolled_skills_and_the_pending_count_are_said_plainly(self):
        out = run_node("""
        handler=route({value:session({added:1,uncontrolled:{count:7,names:['a','b','c','d','e']}}),reply(){}});
        const h=screen({trackingReady:true});
        await h.boot();
        const one=h.addedLine;
        h.session.added=3;
        const many=h.addedLine;
        h.session.pending=true;
        const hidden=h.showCount;
        h.session.pending=false;h.session.busy=true;
        const busy=h.showCount;
        return {one,many,hidden,busy,line:h.uncontrolledLine(h.uncontrolled)};
        """)
        self.assertEqual(out["one"], "1 skill was added since the search began. It stays on and is not part of the search.")
        self.assertEqual(out["many"], "3 skills were added since the search began. They stay on and are not part of the search.")
        self.assertFalse(out["hidden"])
        self.assertFalse(out["busy"])
        self.assertIn("7 skills here: a, b, c, d, e and 2 more", out["line"])

    def test_a_failed_action_focuses_the_error_and_is_not_announced_twice(self):
        out = run_node("""
        const state={value:session(),reply(){
          return Object.assign(new Error('The disk is full.'),{status:409,code:'disk_full'});}};
        handler=route(state);
        const h=screen({trackingReady:true});
        await h.boot();
        h._focused.length=0;
        await h.answer('gone');
        return {error:h.error,live:h.live,focused:h._focused};
        """)
        self.assertEqual(out["error"], "The disk is full.")
        self.assertEqual(out["live"], "")
        self.assertIn("errorBlock", out["focused"])
        source = template_of((WEBUI / "screen-problem-skill.js").read_text(encoding="utf-8"))
        self.assertNotIn('class="state-note err pk-error" role="alert"', source)

    def test_a_discard_shows_what_the_server_says_not_a_fixed_promise(self):
        source = (WEBUI / "screen-problem-skill.js").read_text(encoding="utf-8")
        self.assertNotIn("No settings were changed", source)
        out = run_node("""
        const state={value:null,reply(){
          return {session:null,status:'discarded',message:'3 skills may still be off in app for Claude Code.',left_off:[],
            may_be_off:{count:3,name:'app'}};}};
        handler=async(url,opts)=>{
          if(url==='/api/problem-skill'&&!opts.method) return {session:null,damaged:'The saved search can’t be read.'};
          return route(state)(url,opts);
        };
        const h=screen({trackingReady:true});
        await h.boot();
        await h.discard();
        return h.outcome;
        """)
        self.assertEqual(out["message"], "3 skills may still be off in app for Claude Code.")
        self.assertEqual(out["may_be_off"]["count"], 3)

    def test_the_start_check_names_an_engine_limit_before_the_button(self):
        out = run_node("""
        handler=async(url,opts)=>{
          if(url.startsWith('/api/problem-skill?project=')) return {start:{count:300,limit:256,over_limit:true,
            message:'OpenCode accepts at most 256 names.',uncontrolled:{count:0,names:[]}}};
          return route({value:null,reply(){}})(url,opts);
        };
        const h=screen({trackingReady:true});
        await h.boot();
        await h.loadStartInfo();
        return {note:h.startNote,info:h.startInfo&&h.startInfo.over_limit};
        """)
        self.assertTrue(out["info"])
        self.assertEqual(out["note"], "OpenCode accepts at most 256 names.")

    def test_the_notice_asks_for_counts_only(self):
        out = run_node("""
        handler=async(url)=>({session:session({off:[],off_count:3})});
        const n=mount('jf-problem-notice');
        calls.length=0;
        await n.start$();
        return calls.map(c=>c.url);
        """)
        self.assertEqual(out, ["/api/problem-skill?view=notice"])


    def test_a_damaged_file_offers_to_discard_it(self):
        out = run_node("""
        const state={value:null,reply(body){state.damaged=false;return {session:null,status:'discarded'};}};
        handler=async(url,opts)=>{
          if(url==='/api/problem-skill'&&!opts.method) return state.damaged===false?{session:null}:{session:null,damaged:'The saved search can’t be read (it is not valid). Discard it to start again.'};
          return route(state)(url,opts);
        };
        const h=screen({trackingReady:true});
        await h.boot();
        const before=h.damaged;
        calls.length=0;
        await h.discard();
        return {before,after:h.damaged,body:calls.find(c=>c.method==='POST').body};
        """)
        self.assertIn("Discard it", out["before"])
        self.assertEqual(out["after"], "")
        self.assertEqual(out["body"], {"action": "discard"})

    def test_reading_failures_are_shown_with_a_retry(self):
        out = run_node("""
        handler=async()=>{throw new Error('HTTP 500')};
        const h=screen({trackingReady:true});
        await h.boot();
        return {error:h.bootError,booting:h.booting};
        """)
        self.assertEqual(out["error"], "HTTP 500")
        self.assertFalse(out["booting"])

    def test_the_tool_group_switch_is_offered_when_the_group_is_off(self):
        out = run_node("""
        const h=screen({trackingReady:true,groupsOn:{inspect:false}});
        return h.offGroup;
        """)
        self.assertEqual(out["key"], "inspect")
        self.assertEqual(out["name"], "Check my setup")

    def test_the_notice_names_the_open_search_and_stays_quiet_otherwise(self):
        out = run_node("""
        handler=async()=>({session:session({off:[],off_count:12})});
        const open=mount('jf-problem-notice');
        await open.start$();
        const shown=open.line;
        handler=async()=>({session:null});
        const none=mount('jf-problem-notice');
        await none.start$();
        handler=async()=>{throw new Error('nope')};
        const failed=mount('jf-problem-notice');
        await failed.start$();
        handler=async()=>({session:session({off:[],off_count:1})});
        const single=mount('jf-problem-notice');
        await single.start$();
        return {shown,none:none.session,failed:failed.session,single:single.line};
        """)
        self.assertEqual(out["shown"], "12 skills are off in ~/work/app.")
        self.assertEqual(out["single"], "1 skill is off in ~/work/app.")
        self.assertIsNone(out["none"])
        self.assertIsNone(out["failed"])


if __name__ == "__main__":
    unittest.main()
