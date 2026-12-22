"""Contract and behaviour checks for the Move rules into skills screen.

Runs the shipped model, ``screen-rules-to-skills.js``, the shell hand-off and the
New skill form under Node with a recording API handler, plus static checks for
registrations, copy and styles.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WEBUI = ROOT / "skillsmgr" / "webui"
NODE = shutil.which("node") is not None

HARNESS = r"""
const fs=require('fs'),vm=require('vm');
const webui=__WEBUI__;
const components={};
const calls=[];
const clipboard=[];
let handler=async(url,opts)=>{throw new Error('unexpected request '+url)};
const Domain={
  api:(url,opts={})=>{calls.push({url,method:opts.method||'GET',fresh:!!opts.fresh});return handler(url,opts)},
  formatNumber:(value,locale)=>new Intl.NumberFormat(locale==='system'?undefined:locale).format(value),
};
const ctx={window:{},console,Intl,URLSearchParams,location:{hash:''},
  navigator:{clipboard:{writeText:async(text)=>{clipboard.push(text)}}}};
ctx.window.window=ctx.window;
ctx.window.SkillManagerDomain=Domain;
ctx.window.Jackfield={register(fn){fn({component(name,def){components[name]=def}})}};
vm.createContext(ctx);
for(const file of ['model.js','screen-rules-to-skills.js']) vm.runInContext(fs.readFileSync(webui+'/'+file,'utf8'),ctx);

function mount(props={}){
  const def=components['jf-rules-to-skills-screen'];
  if(!def) throw new Error('screen is not registered');
  const emitted=[];
  const h=Object.assign(def.data(),{trackingReady:true,trackingError:'',groupsOn:{},locale:'en'},props);
  h.$emit=(...args)=>emitted.push(args);
  h._emitted=emitted;
  for(const [n,fn] of Object.entries(def.methods||{})) h[n]=fn.bind(h);
  for(const [n,fn] of Object.entries(def.computed||{})) Object.defineProperty(h,n,{get:()=>fn.call(h),configurable:true});
  h.start=async()=>{await def.mounted.call(h); await tick(); await tick()};
  h.unmount=()=>def.beforeUnmount.call(h);
  return h;
}
const tick=()=>new Promise(resolve=>setImmediate(resolve));
const section=(index,heading,answer,extra={})=>Object.assign({index,heading,level:2,kind:'atx',start:index*10,end:index*10+8,
  heading_lines:1,heading_line:index*10,path:[heading],duplicate:false,front_matter:false,lines:9,tokens:120,imports:0,
  answer,answer_label:{keep:'Keep as a rule',skill:'Could be a skill',decide:'You decide'}[answer],
  reason:'A reason.',evidence:[{line:index*10,text:'## '+heading}],name:heading.toLowerCase(),pointer:heading+': use the '+heading.toLowerCase()+' skill.'},extra);
const file=(label,sections,extra={})=>Object.assign({label,layer:'user',agents:[],state:'ok',message:null,bytes:2048,lines:80,tokens:640,
  token_method:'heuristic',hash:'a'.repeat(64),imports:0,sections},extra);
const listing=(files,extra={})=>Object.assign({kind:'rules-to-skills',scope:'user',project:null,files,limits:{}},extra);
const projects=[{path:'~/work/app',name:'app',showing:true,status:'ok',reason:null},
  {path:'~/gone',name:'gone',showing:false,status:'missing',reason:'This folder doesn’t exist.'}];
const SAMPLE=listing([file('~/.claude/CLAUDE.md',[section(1,'Safety','keep'),section(2,'Release','skill'),section(3,'Notes','decide')])]);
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
class RegistrationTests(unittest.TestCase):
    def test_tool_entry_is_listed_under_add_skills(self):
        out = run_node("""
        const M=ctx.window.SkillsV2Model;
        const group=M.toolGroups.find(g=>g.items.some(i=>i.id==='rules-to-skills'));
        const advanced=M.advancedDirectory.find(g=>g.sections.some(s=>s.items.some(i=>i.id==='rules-to-skills')));
        return {tool:M.toolItem('rules-to-skills'),group:group.key,groupName:group.trackingName,advanced:advanced.label,
          ids:M.toolIds,on:M.toolAvailable({},'rules-to-skills'),off:M.toolAvailable({add:false},'rules-to-skills'),
          offOther:M.toolAvailable({inspect:false},'rules-to-skills')};
        """)
        self.assertEqual(out["tool"]["name"], "Move rules into skills")
        self.assertEqual(out["tool"]["commandLabel"], "Move rules into skills")
        self.assertEqual((out["group"], out["groupName"]), ("add", "Add skills"))
        self.assertEqual(out["advanced"], "Add skills")
        self.assertEqual(out["ids"].count("rules-to-skills"), 1)
        self.assertTrue(out["on"])
        self.assertFalse(out["off"])
        self.assertTrue(out["offOther"])

    def test_router_and_palette_resolve_the_tool(self):
        script = r"""
const fs=require('fs'),vm=require('vm');
const ctx={window:{},URLSearchParams,location:{hash:''},history:{state:null,replaceState(){}}};
vm.createContext(ctx);
ctx.window.Jackfield={};ctx.window.SkillManagerDomain={};
vm.runInContext(fs.readFileSync('skillsmgr/webui/model.js','utf8'),ctx);
vm.runInContext(fs.readFileSync('skillsmgr/webui/router.js','utf8'),ctx);
vm.runInContext(fs.readFileSync('skillsmgr/webui/palette.js','utf8'),ctx);
const M=ctx.window.SkillsV2Model,R=ctx.window.Jackfield.router,P=ctx.window.Jackfield.palette;
const hit=P.search('move rules',[],()=>'',M.toolItems,()=>true).flatMap(g=>g.items).filter(i=>i.path==='#/advanced/rules-to-skills');
console.log(JSON.stringify({route:R.parseRoute('#/advanced/rules-to-skills'),href:R.toolHref('rules-to-skills'),
  title:R.title(R.parseRoute('#/advanced/rules-to-skills')),hit}));
"""
        result = subprocess.run(["node", "-e", script], cwd=str(ROOT), encoding="utf-8", capture_output=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        out = json.loads(result.stdout)
        self.assertEqual((out["route"]["page"], out["route"]["tool"]), ("tools", "rules-to-skills"))
        self.assertEqual(out["href"], "#/advanced/rules-to-skills")
        self.assertEqual(out["title"], "Move rules into skills")
        self.assertEqual(len(out["hit"]), 1)

    def test_lazy_manifest_and_index_entries(self):
        out = run_node("""
        const lctx={window:{},Vue:{markRaw:x=>x},console};
        lctx.window.SkillManagerDomain={api:async()=>[],post:async()=>{},batchPlan:async()=>{}};
        lctx.window.SkillsV2Model={};
        vm.createContext(lctx);
        for(const file of ['state.js','lazy.js']) vm.runInContext(fs.readFileSync('skillsmgr/webui/'+file,'utf8'),lctx);
        const lazy=lctx.window.Jackfield.lazy;
        const registered=[];
        lctx.window.Jackfield.install({component:(name)=>registered.push(name)});
        return {scripts:lazy.scripts,registered};
        """)
        self.assertEqual(out["scripts"].get("screen-rules-to-skills.js"), ["jf-rules-to-skills-screen"])
        self.assertIn("jf-rules-to-skills-screen", out["registered"])
        html = (WEBUI / "index.html").read_text(encoding="utf-8")
        self.assertNotIn('<script src="screen-rules-to-skills.js"', html)
        self.assertIn("<jf-rules-to-skills-screen", html)
        self.assertIn("route.page === 'tools' && route.tool === 'rules-to-skills'", html)
        self.assertIn('@draft-skill="startNewSkillDraft($event)"', html)
        self.assertIn('@handoff-taken="newSkillHandoff = null"', html)

    def test_the_build_ships_the_screen_and_the_package_includes_it(self):
        self.assertTrue((WEBUI / "screen-rules-to-skills.js").is_file())
        self.assertTrue((WEBUI / "compiled" / "screen-rules-to-skills.js").is_file())
        manifest = (WEBUI / "compiled" / "manifest.json").read_text(encoding="utf-8")
        self.assertIn("screen-rules-to-skills.js", manifest)
        self.assertIn('"webui/*"', (ROOT / "pyproject.toml").read_text(encoding="utf-8"))


@unittest.skipUnless(NODE, "node is required")
class CopyTests(unittest.TestCase):
    def test_copy_is_plain_and_never_certifies(self):
        source = (WEBUI / "screen-rules-to-skills.js").read_text(encoding="utf-8")
        template = template_of(source)
        for dash in ("—", "–"):
            self.assertNotIn(dash, source)
        self.assertNotIn("v-html", source)
        self.assertNotIn("innerHTML", source)
        for word in ("safe", "unsafe", "dangerous", "malicious", "loaded", "bad"):
            with self.subTest(word=word):
                self.assertIsNone(re.search(rf"\b{word}\b", re.sub(r"\{\{.*?\}\}", "", template), re.I))
        visible = re.sub(r"<[^>]+>", " ", re.sub(r"\{\{.*?\}\}", " ", template))
        self.assertIsNone(re.search(r"\w'\w", visible), "use curly apostrophes in visible copy")
        for text in ("Move rules into skills", "Keep as a rule", "Could be a skill", "You decide", "Draft a skill",
                     "Sneck never edits these files", "Lines behind this answer", "Copy this line",
                     "After you save the skill", "My own rules", "Reload the list"):
            with self.subTest(text=text):
                self.assertIn(text, source)

    def test_the_weakening_warning_is_said_once(self):
        template = template_of((WEBUI / "screen-rules-to-skills.js").read_text(encoding="utf-8"))
        self.assertEqual(template.count("weakens it"), 1)
        self.assertEqual(template.count('role="note"'), 1)
        self.assertNotIn("all sections", template.lower())
        self.assertNotIn("Draft all", template)
        self.assertNotIn("Select all", template)

    def test_accessibility_hooks(self):
        source = (WEBUI / "screen-rules-to-skills.js").read_text(encoding="utf-8")
        for marker in ('aria-live="polite"', 'role="status"', 'role="alert"', 'tabindex="-1"', "aria-busy",
                       'for="rs-scope"', 'for="rs-filter"', "aria-labelledby", ":aria-label"):
            with self.subTest(marker=marker):
                self.assertIn(marker, source)

    def test_icons_are_existing_names_only(self):
        ui = (WEBUI / "ui-core.js").read_text(encoding="utf-8")
        names = set(re.findall(r"^  (\w+): '<", ui, re.M))
        source = (WEBUI / "screen-rules-to-skills.js").read_text(encoding="utf-8")
        for name in re.findall(r'<ic name="(\w+)"', source):
            with self.subTest(name=name):
                self.assertIn(name, names)

    def test_styles_use_tokens_and_cover_phone_sizes(self):
        css = (WEBUI / "tools.css").read_text(encoding="utf-8")
        block = css[css.index("/* Move rules into skills"):]
        self.assertIsNone(re.search(r"#[0-9a-fA-F]{3,8}\b", block))
        self.assertIsNone(re.search(r"\brgba?\(", block))
        self.assertIn("max-width: 600px", block)
        self.assertIn("var(--touch)", block)
        self.assertIn("overflow-wrap: anywhere", block)
        used = set(re.findall(r"class=\"([^\"]*\brs-[^\"]*)\"", (WEBUI / "screen-rules-to-skills.js").read_text(encoding="utf-8")))
        classes = {name for text in used for name in text.split() if name.startswith("rs-")}
        for name in sorted(classes):
            with self.subTest(name=name):
                self.assertIn("." + name, block)


@unittest.skipUnless(NODE, "node is required")
class BehaviourTests(unittest.TestCase):
    def test_it_reads_your_own_rules_first_and_counts_the_answers(self):
        out = run_node("""
        handler=async(url)=>{ if(url==='/api/project-skills') return {projects}; return SAMPLE; };
        const h=mount(); await h.start();
        return {urls:calls.map(c=>[c.url,c.fresh]),counts:h.counts,files:h.files.length,loading:h.loading,
          live:h.live,visible:h.visible(h.files[0]).map(r=>r.heading),title:h.title(h.files[0].sections[0])};
        """)
        self.assertEqual(out["urls"], [["/api/rules-to-skills", True], ["/api/project-skills", False]])
        self.assertEqual(out["counts"], {"all": 3, "skill": 1, "decide": 1, "keep": 1})
        self.assertFalse(out["loading"])
        self.assertEqual(out["live"], "Found 1 file and 3 sections for your own rules. "
                         "1 section could be a skill: about 120 of 640 tokens.")
        self.assertEqual(out["visible"], ["Safety", "Release", "Notes"])

    def test_the_filter_narrows_sections_without_a_request(self):
        out = run_node("""
        handler=async(url)=>url==='/api/project-skills'?{projects}:SAMPLE;
        const h=mount(); await h.start(); const before=calls.length;
        h.onFilter({target:{value:'skill'}});
        return {names:h.visible(h.files[0]).map(r=>r.heading),extra:calls.length-before,
          label:h.filterLabel(['skill','Could be a skill'])};
        """)
        self.assertEqual(out["names"], ["Release"])
        self.assertEqual(out["extra"], 0)
        self.assertEqual(out["label"], "Could be a skill (1)")

    def test_choosing_a_project_asks_for_that_project_only(self):
        out = run_node("""
        handler=async(url)=>{
          if(url==='/api/project-skills') return {projects};
          if(url.startsWith('/api/rules-to-skills?project=')) return listing([file('~/work/app/AGENTS.md',[section(1,'Deploy','skill')],{layer:'project'})],{scope:'project',project:'~/work/app'});
          return SAMPLE;
        };
        const h=mount(); await h.start();
        h.onScope({target:{value:'~/work/app'}}); await tick();
        return {urls:calls.map(c=>c.url),files:h.files.map(f=>f.label),usable:h.usableProjects.map(p=>p.path),
          label:h.scopeLabel,filter:h.filter};
        """)
        self.assertEqual(out["urls"][-1], "/api/rules-to-skills?project=~%2Fwork%2Fapp")
        self.assertEqual(out["files"], ["~/work/app/AGENTS.md"])
        self.assertEqual(out["usable"], ["~/work/app"])
        self.assertEqual(out["label"], "app")

    def test_a_late_answer_for_an_earlier_choice_is_dropped(self):
        out = run_node("""
        let release;
        handler=async(url)=>{
          if(url==='/api/project-skills') return {projects};
          if(url==='/api/rules-to-skills') return new Promise(resolve=>{release=()=>resolve(SAMPLE)});
          return listing([file('~/work/app/AGENTS.md',[section(1,'Deploy','skill')])],{scope:'project'});
        };
        const h=mount(); const started=h.start();
        await tick(); h.onScope({target:{value:'~/work/app'}}); await tick(); await tick();
        release(); await started; await tick();
        return h.files.map(f=>f.label);
        """)
        self.assertEqual(out, ["~/work/app/AGENTS.md"])

    def test_drafting_asks_for_one_section_and_never_sends_text_in_the_address(self):
        out = run_node("""
        const reply={draft:{name:'release',description:'Use when ... (Finish this sentence before you save.)',body:'## Release\\nsteps\\n'},
          after:{sentence:'Lines 20-28 of ~/.claude/CLAUDE.md can go once the skill works.',pointer:'Release: use the release skill.'}};
        handler=async(url)=>url==='/api/project-skills'?{projects}:url.includes('&hash=')?reply:SAMPLE;
        const h=mount(); await h.start();
        const f=h.files[0], row=f.sections[1];
        await h.draft(f,row);
        const url=calls[calls.length-1].url;
        return {url,fresh:calls[calls.length-1].fresh,emitted:h._emitted,drafting:h.drafting,error:h.sectionError};
        """)
        self.assertEqual(out["url"], "/api/rules-to-skills?file=~%2F.claude%2FCLAUDE.md&section=2&hash=" + "a" * 64)
        self.assertTrue(out["fresh"])
        self.assertEqual(out["emitted"], [["draft-skill", {"name": "release", "description": "Use when ... (Finish this sentence before you save.)",
                                                           "body": "## Release\nsteps\n"}]])
        self.assertEqual((out["drafting"], out["error"]), ("", None))
        self.assertNotIn("steps", out["url"])

    def test_drafting_from_a_project_names_the_project(self):
        out = run_node("""
        handler=async(url)=>url==='/api/project-skills'?{projects}:url.includes('&hash=')?{draft:{name:'a',description:'d',body:'b'},after:{}}:SAMPLE;
        const h=mount(); await h.start(); h.scope='~/work/app';
        await h.draft(h.files[0],h.files[0].sections[0]);
        return calls[calls.length-1].url;
        """)
        self.assertTrue(out.startswith("/api/rules-to-skills?project=~%2Fwork%2Fapp&file="))

    def test_a_second_click_while_drafting_is_ignored(self):
        out = run_node("""
        let release;
        handler=async(url)=>{
          if(url==='/api/project-skills') return {projects};
          if(url.includes('&hash=')) return new Promise(resolve=>{release=()=>resolve({draft:{name:'a',description:'d',body:'b'},after:{}})});
          return SAMPLE;
        };
        const h=mount(); await h.start();
        const f=h.files[0];
        const first=h.draft(f,f.sections[0]); await tick();
        const busy=h.drafting; await h.draft(f,f.sections[1]);
        const during=calls.filter(c=>c.url.includes('&hash=')).length;
        release(); await first;
        return {busy,during,emitted:h._emitted.length};
        """)
        self.assertEqual(out["busy"], "~/.claude/CLAUDE.md#1")
        self.assertEqual(out["during"], 1)
        self.assertEqual(out["emitted"], 1)

    def test_a_changed_file_shows_a_clear_message_and_offers_a_reload(self):
        out = run_node("""
        handler=async(url)=>{
          if(url==='/api/project-skills') return {projects};
          if(url.includes('&hash=')){const e=new Error('This file changed after Sneck listed it. Reload the list, then try again.');e.code='file_changed';throw e}
          return SAMPLE;
        };
        const h=mount(); await h.start();
        const f=h.files[0];
        await h.draft(f,f.sections[1]);
        const shown=h.errorFor(f,f.sections[1]), other=h.errorFor(f,f.sections[0]);
        await h.loadList();
        return {shown,other,after:h.sectionError,emitted:h._emitted.length};
        """)
        self.assertEqual(out["shown"]["code"], "file_changed")
        self.assertIn("changed", out["shown"]["message"])
        self.assertIsNone(out["other"])
        self.assertIsNone(out["after"])
        self.assertEqual(out["emitted"], 0)

    def test_error_messages_hide_file_paths_and_tracebacks(self):
        out = run_node("""
        const h=mount();
        return [h.friendly('PermissionError: [Errno 13] /home/someone/secret/dir/CLAUDE.md'),h.friendly('')];
        """)
        self.assertNotIn("/home/someone", out[0])
        self.assertNotIn("Errno", out[0])
        self.assertTrue(out[1])

    def test_a_list_that_fails_shows_a_retry_state(self):
        out = run_node("""
        let fail=true;
        handler=async(url)=>{ if(url==='/api/project-skills') return {projects}; if(fail) throw new Error('boom'); return SAMPLE; };
        const h=mount(); await h.start();
        const failed={error:h.loadError,loading:h.loading,files:h.files.length};
        fail=false; await h.loadList();
        return {failed,error:h.loadError,files:h.files.length};
        """)
        self.assertEqual(out["failed"], {"error": "boom", "loading": False, "files": 0})
        self.assertEqual((out["error"], out["files"]), ("", 1))

    def test_a_project_list_that_fails_leaves_your_own_rules_usable(self):
        out = run_node("""
        handler=async(url)=>{ if(url==='/api/project-skills') throw new Error('nope'); return SAMPLE; };
        const h=mount(); await h.start();
        return {files:h.files.length,projectsError:h.projectsError,loaded:h.projectsLoaded};
        """)
        self.assertEqual(out, {"files": 1, "projectsError": "nope", "loaded": True})

    def test_a_file_that_cannot_be_read_has_no_draft_button_data(self):
        out = run_node("""
        const broken=file('~/.claude/CLAUDE.md',[],{state:'too-large',message:'This file is over 256 KiB, so it is too large to read here.',bytes:300000,hash:null,lines:null,tokens:null});
        handler=async(url)=>url==='/api/project-skills'?{projects}:listing([broken]);
        const h=mount(); await h.start();
        await h.draft(h.files[0],{index:1,heading:'x'});
        return {calls:calls.filter(c=>c.url.includes('hash')).length,size:h.sizeNote(h.files[0]),
          has:h.hasSections};
        """)
        self.assertEqual(out["calls"], 0)
        self.assertEqual(out["size"], "It is 293 KiB.")
        self.assertFalse(out["has"])

    def test_section_titles_for_the_opening_text_and_duplicates(self):
        out = run_node("""
        const h=mount();
        return [h.title({heading:'',front_matter:false,duplicate:false}),h.title({heading:'',front_matter:true}),
          h.title({heading:'Notes',duplicate:true}),h.levelClass({level:6}),h.levelClass({level:0}),
          h.lineRange({start:5,end:5}),h.lineRange({start:1200,end:1300})];
        """)
        self.assertEqual(out, ["Opening text", "Front matter and opening text",
                               "Notes (same name as an earlier section)", "rs-l4", "rs-l1", "Line 5", "Lines 1,200-1,300"])

    def test_the_last_step_is_explained_after_a_draft_and_can_be_copied(self):
        out = run_node("""
        const reply={draft:{name:'release',description:'d',body:'b'},
          after:{sentence:'Lines 20-28 of ~/.claude/CLAUDE.md can go once the skill works.',pointer:'Release: use the release skill.'}};
        handler=async(url)=>url==='/api/project-skills'?{projects}:url.includes('&hash=')?reply:SAMPLE;
        const first=mount(); await first.start();
        await first.draft(first.files[0],first.files[0].sections[1]);
        const again=mount();
        const shown=again.after;
        await again.copyPointer();
        const copied=again.copied;
        again.dismissAfter();
        return {shown,clipboard,copied,gone:mount().after};
        """)
        self.assertEqual(out["shown"]["sentence"], "Lines 20-28 of ~/.claude/CLAUDE.md can go once the skill works.")
        self.assertEqual(out["shown"]["pointer"], "Release: use the release skill.")
        self.assertEqual(out["clipboard"], ["Release: use the release skill."])
        self.assertTrue(out["copied"])
        self.assertIsNone(out["gone"])

    def test_coming_back_after_a_draft_shows_the_same_project(self):
        out = run_node("""
        const reply={draft:{name:'release',description:'d',body:'b'},after:{sentence:'s',pointer:'p'}};
        const usable=projects.find(p=>p.status==='ok'); let listed=projects;
        handler=async(url)=>url==='/api/project-skills'?{projects:listed}:url.includes('&hash=')?reply:SAMPLE;
        const first=mount(); await first.start(); first.onScope({target:{value:usable.path}}); await tick();
        await first.draft(first.files[0],first.files[0].sections[1]);
        calls.length=0; const again=mount(); await again.start();
        const back={scope:again.scope,first:calls[0].url};
        listed=[]; calls.length=0; const gone=mount(); await gone.start(); await tick();
        return {path:usable.path,back,gone:gone.scope,last:calls.at(-1).url};
        """)
        self.assertEqual(out["back"]["scope"], out["path"])
        self.assertIn("project=", out["back"]["first"])
        self.assertEqual([out["gone"], out["last"]], ["", "/api/rules-to-skills"])

    def test_a_failed_copy_says_so(self):
        out = run_node("""
        ctx.navigator.clipboard.writeText=async()=>{throw new Error('denied')};
        const h=mount({after:{pointer:'x: use the x skill.',sentence:'s'}});
        await h.copyPointer();
        return {copied:h.copied,failed:h.copyFailed,live:h.live};
        """)
        self.assertEqual(out, {"copied": False, "failed": True, "live": "Could not copy. Select the line and copy it."})

    def test_a_switched_off_group_explains_itself(self):
        out = run_node("""
        const h=mount({groupsOn:{add:false}});
        const on=mount({groupsOn:{}});
        return {off:h.offGroup,on:on.offGroup};
        """)
        self.assertEqual(out["off"]["name"], "Add skills")
        self.assertIn("Project skills", out["off"]["others"])
        self.assertNotIn("Move rules into skills", out["off"]["others"])
        self.assertIsNone(out["on"])


@unittest.skipUnless(NODE, "node is required")
class HandoffTests(unittest.TestCase):
    SHELL = r"""
const fs=require('fs'),vm=require('vm');
let feature=null; const gone=[];
const ctx={window:{},Vue:{markRaw:x=>x},console,document:{addEventListener(){},querySelector(){return null}},history:{}};
ctx.window.window=ctx.window;
ctx.window.SkillManagerDomain={api:async()=>({})};
ctx.window.SkillsV2Model=new Proxy({},{get:()=>()=>{}});
ctx.window.JackfieldPrefs={get:()=>''};
ctx.window.Jackfield={router:{go:(h)=>gone.push(h),current:()=>({}),replace(){},toolHref(){return ''}},feature:(def)=>{feature=def}};
vm.createContext(ctx);
vm.runInContext(fs.readFileSync('skillsmgr/webui/shell.js','utf8'),ctx);
"""

    def run_shell(self, body: str):
        script = self.SHELL + "\n(async()=>{" + body + "})().then(v=>console.log(JSON.stringify(v)))" \
            ".catch(e=>{console.error(e&&e.stack||e);process.exit(1)});"
        result = subprocess.run(["node", "-e", script], cwd=str(ROOT), encoding="utf-8", capture_output=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout)

    def test_the_shell_keeps_the_draft_in_memory_and_goes_to_new_skill(self):
        out = self.run_shell("""
        const h={newSkillHandoff:null};
        feature.methods.startNewSkillDraft.call(h,{name:'release',description:'Use when ...',body:'## Release\\nx\\n',extra:'ignored'});
        const kept={...h.newSkillHandoff};
        feature.methods.startNewSkillDraft.call(h,{name:'',body:'x'});
        feature.methods.startNewSkillDraft.call(h,null);
        return {kept,gone,still:h.newSkillHandoff.name};
        """)
        self.assertEqual(out["kept"], {"name": "release", "description": "Use when ...", "body": "## Release\nx\n"})
        self.assertEqual(out["gone"], ["#/new"])
        self.assertEqual(out["still"], "release")
        self.assertNotIn("release", out["gone"][0])

    def test_the_draft_is_forgotten_when_the_route_leaves_new_skill(self):
        out = self.run_shell("""
        const kept={newSkillHandoff:{name:'x'},route:{screen:'new'},aiPanel:'a',aiPanelOpener:null,aiSeed:''};
        feature.watch.route.call(kept);
        const left={newSkillHandoff:{name:'x'},route:{screen:'skills'},aiPanel:'a',aiPanelOpener:null,aiSeed:''};
        feature.watch.route.call(left);
        return {kept:!!kept.newSkillHandoff,left:!!left.newSkillHandoff};
        """)
        self.assertEqual(out, {"kept": True, "left": False})

    def test_the_unfinished_mark_is_the_one_the_server_writes(self):
        from skillsmgr import rule_sections
        text = "## Release\n1. Tag.\n"
        draft = rule_sections.build_draft(text, rule_sections.split_sections(text)[0])
        source = (ROOT / "skillsmgr/webui/screen-new.js").read_text(encoding="utf-8")
        mark = re.search(r'const UNFINISHED = "([^"]+)"', source).group(1)
        self.assertIn(mark, draft["description"])

    def test_the_new_skill_form_fills_from_the_draft_and_tells_the_shell(self):
        script = r"""
const fs=require('fs'),vm=require('vm');
let component;
const ctx={window:{Jackfield:{register(fn){fn({component(name,value){component=value}})},router:{go(){}}},
  SkillManagerDomain:{enc:encodeURIComponent,api:async()=>({templates:[]})},
  SkillsV2Model:{validName:()=>true,shortPath:v=>v,homePath:v=>v,stripFrontmatter:v=>v,textLength:v=>v.length,MAX_DESCRIPTION:1024,MAX_NAME:64,NAME_RE:/^[a-z0-9-]+$/}},
  document:{activeElement:null},console};
vm.runInNewContext(fs.readFileSync('skillsmgr/webui/screen-new.js','utf8'),ctx);
function mount(handoff){
  const emitted=[],focused=[];
  const h=Object.assign(component.data(),{agents:[{id:'codex',path:'/n'}],scopes:[{id:'codex',path:'/n'}],records:[],loading:false,
    inventoryError:'',refreshInventory:async()=>true,friendly:s=>s,template:'',handoff,
    $refs:{name:{focus(){focused.push('name')}}},$nextTick:fn=>{if(fn)fn();return Promise.resolve()},$emit:(...a)=>emitted.push(a)});
  for(const [n,fn] of Object.entries(component.methods)) h[n]=fn.bind(h);
  for(const [n,fn] of Object.entries(component.computed)) Object.defineProperty(h,n,{get:()=>fn.call(h),configurable:true});
  h.emitted=emitted;h.focused=focused;
  return h;
}
(async()=>{
  const draft={name:'release',description:'Use when ... (Finish this sentence before you save.)',body:'## Release\n1. Tag {name}.\n'};
  const h=mount(draft); await component.mounted.call(h);
  const plain=mount(undefined); await component.mounted.call(plain);
  const saved=h.payload.body;
  h.preview={key:h.payloadKey};h.selected=['codex'];const blocked=[h.ready,h.submitLabel];
  h.form.description='Use when a version is released.';h.preview={key:h.payloadKey};const open=[h.ready,h.submitLabel];
  component.methods.applyStarter.call(h,{title:'Blank',body:'# {name}\n'});
  const starter=h.payload.body;h.form.name=draft.name;h.form.description=draft.description;h.form.body=draft.body;
  console.log(JSON.stringify({blocked,open,saved,starter,form:{name:h.form.name,description:h.form.description,body:h.form.body,template:h.form.template},
    dirty:h.dirty,taken:h.emitted.filter(e=>e[0]==='handoff-taken').length,focused:h.focused,
    plainName:plain.form.name,plainTaken:plain.emitted.length,plainDirty:plain.dirty}));
})().catch(e=>{console.error(e);process.exit(1)});
"""
        result = subprocess.run(["node", "-e", script], cwd=str(ROOT), encoding="utf-8", capture_output=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        out = json.loads(result.stdout)
        self.assertEqual(out["form"], {"name": "release", "description": "Use when ... (Finish this sentence before you save.)",
                                       "body": "## Release\n1. Tag {name}.\n", "template": ""})
        self.assertEqual(out["saved"], "## Release\n1. Tag {name}.\n", "drafted text is saved as written")
        self.assertEqual(out["blocked"], [False, "Finish the description first"])
        self.assertEqual(out["open"], [True, "Create in 1 place"])
        self.assertEqual(out["starter"], "# release\n", "a starter still fills in the name")
        self.assertTrue(out["dirty"])
        self.assertEqual(out["taken"], 1)
        self.assertEqual(out["plainName"], "")
        self.assertEqual((out["plainTaken"], out["plainDirty"]), (0, False))


if __name__ == "__main__":
    unittest.main()
