"""Regression checks for the Why page answers and wording."""

from __future__ import annotations

import isolate_home  # noqa: F401  (first: a throwaway home folder)
import json
import shutil
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
NODE = shutil.which("node") is not None

HARNESS = r"""
const fs=require('fs'), vm=require('vm');
let apiHandler=()=>Promise.resolve({explain:{}});
const calls=[];
const sandbox={console,URLSearchParams,setTimeout,clearTimeout,Promise};
sandbox.window={};sandbox.window.window=sandbox.window;
let component=null;
sandbox.window.Sneck={register(fn){fn({component(name,options){component=options;}});},
  router:{skillHref(name,screen='',query){return '#/skills/'+encodeURIComponent(name)+(screen?'/'+screen:'');},
    toolHref(id){return id==='settings'?'#/settings':'#/advanced/'+encodeURIComponent(id);}}};
sandbox.window.SkillManagerDomain={
  observeRecord(r){return {linkEscape:!!r.link_escape,notAddressable:r.addressable===false,
    malformedDocument:!!r.malformed,isDisabled:!!r.disabled};},
  api(url){calls.push(url);return apiHandler(url);}};
sandbox.window.SkillsV2Model={settingBlocks:new Set(['off','deny']),
  agentMark(id,label){return {id,name:label||id,initials:String(label||id).slice(0,2).toUpperCase(),mark:''};},
  placeName(id,label,kind){const project=kind==='project'||String(id).startsWith('project-');
    if(!project)return label||id;const folder=String(label||'').replace(/^Project\s+/i,'');
    return folder?'This project · '+folder:'This project';},
  homePath(p){return String(p||'');}};
vm.createContext(sandbox);
vm.runInContext(fs.readFileSync('sneck/webui/screen-why.js','utf8'),sandbox);
const C=component.computed, M=component.methods;
const makeCtx=(extra)=>Object.assign({name:'deploy',scopes:[],records:[],project:'',busy:false,error:'',
  readerHref:'',reports:new Map(),listingState:{},generation:0,checking:false,waitingForInventory:false,
  checked:false,discoveryError:false,copyStatus:'',$emit(){},$refs:{},
  joinNames:M.joinNames,checkDiscovery:M.checkDiscovery,loadListing:M.loadListing,checkAgain:M.checkAgain},extra||{});
const places=(ctx)=>{ctx.places=C.places.call(ctx);return ctx.places;};
const answers=(ctx)=>{places(ctx);ctx.href=C.href.call(ctx);ctx.editHref=C.editHref.call(ctx);
  ctx.pending=C.pending.call(ctx);return C.answers.call(ctx);};
const next=(ctx)=>{places(ctx);ctx.href=C.href.call(ctx);ctx.editHref=C.editHref.call(ctx);
  return C.next.call(ctx);};
const extraRows=(ctx)=>{places(ctx);return C.extraRows.call(ctx);};
const status=(ctx)=>{ctx.listingPending=C.listingPending.call(ctx);ctx.pending=C.pending.call(ctx);
  return C.status.call(ctx);};
const viewCtx=(ctx)=>{for(const name of ['placeEntries','placeIssues','placeFineCount','placeSkippedCount','placeSummary'])
  ctx[name]=(...args)=>M[name].call(ctx,...args);return ctx;};
const tick=()=>new Promise(r=>setTimeout(r,0));
const out=(async function(){__BODY__})();
Promise.resolve(out).then(value=>console.log(JSON.stringify(value)))
  .catch(error=>{console.error(error);process.exit(1);});
"""


def _node_why(body: str):
    script = HARNESS.replace("__BODY__", body)
    result = subprocess.run(["node", "-e", script], cwd=str(ROOT), encoding="utf-8",
                            capture_output=True, check=False)
    if result.returncode != 0:
        raise AssertionError(f"node failed: {result.stderr.strip()}")
    return json.loads(result.stdout)


BASIC_SCOPE = (
    "const scope=(over)=>Object.assign({id:'claude-code',label:'Claude Code',kind:'agent',"
    "exists:true,writable:true,availability:'writable',consumer:'claude-code',"
    "path:'/home/test/.claude/skills'},over||{});"
    "const rec=(over)=>Object.assign({name:'deploy',scope:'claude-code',scope_label:'Claude Code',"
    "description:'Does deploy. Use when testing.',disabled:0,malformed:false,addressable:true,"
    "content_hash:'h1',physical_path:'/home/test/.claude/skills/deploy',"
    "path:'/home/test/.claude/skills/deploy'},over||{});"
    "const native={consumer:'claude-code',sources:[{source:'user',status:'ok',declared:'allow'}],"
    "observed_setting:'allow'};"
    "const query=(consumer,listing,project)=>'/api/doctor?'+new URLSearchParams(Object.assign({explain:consumer,"
    "skill:'deploy',listing:listing?'1':'0'},project?{project}:{})).toString();"
)


@unittest.skipUnless(NODE, "node is required")
class WhyScreenAnswersTests(unittest.TestCase):
    def test_unknown_base_checks_go_to_could_not_check_in_plain_words(self):
        out = _node_why(BASIC_SCOPE + """
          const shared={id:'agents',label:'Shared folder',kind:'agent',exists:true,writable:true,
            availability:'writable',consumer:'opencode',path:'/home/test/.agents/skills'};
          const sharedRec=rec({scope:'agents',scope_label:'Shared folder',consumer:'opencode',
            physical_path:'/home/test/.agents/skills/deploy',path:'/home/test/.agents/skills/deploy'});
          const ctx=makeCtx({scopes:[shared],records:[sharedRec],
            reports:new Map([[query('opencode',false),{consumer:'opencode',skill:'deploy',checks:[]}]])});
          const ans=answers(ctx);
          const unreadable=makeCtx({scopes:[scope()],records:[rec({addressable:false})],
            reports:new Map([[query('claude-code',false),{consumer:'claude-code',skill:'deploy',
              checks:[{id:'listing',state:'ok',word:'Fits',text:'The listing fits.',fix:null,evidence:null}]}]])});
          const unreadableAns=answers(unreadable);
          return {
            shared:ans[0],
            unreadable:{line:unreadableAns[0].line,tone:unreadableAns[0].tone,fix:unreadableAns[0].fix},
          };
        """)
        self.assertEqual(out["shared"]["label"], "The shared folder")
        self.assertEqual(out["shared"]["line"], "whether its settings allow it")
        self.assertEqual(out["shared"]["tone"], "unknown")
        self.assertIsNone(out["shared"]["fix"])
        self.assertEqual(out["unreadable"]["line"],
                         "whether the skill file can be read and whether its settings allow it")
        self.assertEqual(out["unreadable"]["tone"], "unknown")

    def test_no_copy_line_tells_own_folders_from_a_project_copy(self):
        out = _node_why(BASIC_SCOPE + """
          const inProject=(id,label)=>scope({id,label,kind:'project',path:'/work/app/'+label});
          const line=(scopes,records)=>{const ctx=makeCtx({scopes,records});ctx.answers=answers(ctx);
            ctx.noCopyAnswers=C.noCopyAnswers.call(ctx);return M.joinNames(C.noCopyNames.call(ctx));};
          const claude=scope(), codex=scope({id:'codex',label:'Codex',consumer:'codex'});
          const project=inProject('project-claude','Project .claude');
          const agents=inProject('project-agents','Project .agents');
          const mine=rec(), theirs=rec({scope:'project-claude'});
          return {
            one:line([claude,project,agents],[theirs]),
            two:line([claude,codex,project,agents],[theirs]),
            plain:line([claude,codex],[mine]),
          };
        """)
        self.assertEqual(out["one"], "this project’s .agents folder and your own Claude Code folder")
        self.assertEqual(out["two"],
                         "this project’s .agents folder and your own folders for Claude Code and Codex")
        self.assertEqual(out["plain"], "Codex")

    def test_cloud_answer_uses_the_project_when_it_could_be_read(self):
        out = _node_why(BASIC_SCOPE + """
          const inProject=scope({id:'project-claude',label:'Project .claude',kind:'project',path:'/work/app/.claude/skills'});
          const cloud=(state,word)=>({id:'cloud',state,word,text:word+'.',fix:null,evidence:null});
          const show=(own,theirs,records,over)=>{const reports=new Map();
            if(own)reports.set(query('claude-code',false),{consumer:'claude-code',checks:[own]});
            if(theirs)reports.set(query('claude-code',false,'/work/app'),{consumer:'claude-code',checks:[theirs]});
            const ctx=makeCtx(Object.assign({scopes:[scope(),inProject],records,project:'/work/app',reports},over||{}));
            ctx.pending=C.pending.call(ctx);const check=C.cloud.call(ctx);return check&&check.word;};
          const mine=[rec()], both=[rec(),rec({scope:'project-claude'})];
          const wont=cloud('info','Won’t reach the cloud'), yes=cloud('ok','Reaches the cloud');
          const unread=cloud('unknown','Unknown');
          return {project:show(wont,yes,both), unreadNoCopy:show(wont,unread,mine),
            unreadCopy:show(wont,unread,both), unreadButAccount:show(yes,unread,both),
            none:show(null,null,mine), busy:show(yes,null,mine,{checking:true})};
        """)
        self.assertEqual(out, {
            "project": "Reaches the cloud", "unreadNoCopy": "Won’t reach the cloud",
            "unreadCopy": "Can’t tell", "unreadButAccount": "Reaches the cloud",
            "none": None, "busy": None})

    def test_unknown_check_beats_hint_and_shows_both(self):
        out = _node_why(BASIC_SCOPE + """
          const checks=[
            {id:'winner',state:'ok',word:'One copy wins',text:'Claude Code uses the copy.',
             fix:null,evidence:{path:'/home/test/.claude/skills/deploy',line:null,source_url:'u'}},
            {id:'description',state:'warn',word:'No when-to-use cue',
             text:'The description has no cue like Use ... when ....',
             fix:'Add a sentence such as Use this when ....',
             evidence:{path:'/home/test/.claude/skills/deploy/SKILL.md',line:3,source_url:'u'}},
            {id:'listing',state:'unknown',word:'Unknown',
             text:'Sneck can’t tell whether Codex lists descriptions because the feature setting could not be read.',
             fix:null,evidence:null}];
          const ctx=makeCtx({scopes:[scope()],records:[rec({native_state:native})],
            reports:new Map([[query('claude-code',false),{consumer:'claude-code',skill:'deploy',checks}]])});
          const ans=answers(ctx)[0];
          const baseUnknownReports=[{consumer:'claude-code',skill:'deploy',checks:[checks[0],checks[1],
            {id:'listing',state:'ok',word:'Fits',text:'The listing fits.',fix:null,evidence:null}]}];
          const settingsCtx=makeCtx({scopes:[scope()],records:[rec()],
            reports:new Map([[query('claude-code',false),baseUnknownReports[0]]])});
          const settingsAns=answers(settingsCtx)[0];
          return {ans, settings:{line:settingsAns.line,tone:settingsAns.tone,fix:settingsAns.fix}};
        """)
        self.assertEqual(out["ans"]["tone"], "unknown")
        self.assertEqual(out["ans"]["line"], "whether the skill list fits its budget")
        self.assertIn("no when-to-use cue", out["ans"]["fix"])
        self.assertIn("Add a sentence", out["ans"]["fix"])
        self.assertEqual(out["settings"]["tone"], "unknown")
        self.assertEqual(out["settings"]["line"], "whether its settings allow it")
        self.assertIn("no when-to-use cue", out["settings"]["fix"])

    def test_loaded_check_stays_quiet_and_fine_wording(self):
        out = _node_why(BASIC_SCOPE + """
          const cursor={id:'cursor',label:'Grok Build',kind:'agent',exists:true,writable:true,
            availability:'writable',consumer:'cursor',path:'/home/test/.cursor/skills'};
          const cursorRec=rec({scope:'cursor',scope_label:'Grok Build',consumer:'cursor',
            native_state:{consumer:'cursor',sources:[{source:'user',status:'ok',declared:'allow'}],
              observed_setting:'allow'},
            physical_path:'/home/test/.cursor/skills/deploy',path:'/home/test/.cursor/skills/deploy'});
          const ctx=makeCtx({scopes:[cursor],records:[cursorRec],
            reports:new Map([[query('cursor',false),{consumer:'cursor',skill:'deploy',checks:[]}]])});
          const ans=answers(ctx)[0];
          return {line:ans.line,tone:ans.tone,template:component.template};
        """)
        self.assertEqual(out["line"], "Nothing found that stops it")
        self.assertEqual(out["tone"], "ok")
        self.assertIn("Sneck found nothing that stops it in", out["template"])
        self.assertNotIn("Nothing stops it in", out["template"])
        self.assertIn("So far nothing found that stops it. Still checking the skill list…",
                      out["template"])

    def test_pending_listing_qualifies_answer_then_settles(self):
        out = _node_why(BASIC_SCOPE + """
          const copy='/home/test/.claude/skills/deploy';
          let resolveListing;
          apiHandler=(url)=>{
            if(url.includes('listing=1')) return new Promise(r=>{resolveListing=r;});
            return Promise.resolve({explain:{consumer:'claude-code',skill:'deploy',checks:[
              {id:'winner',state:'ok',word:'One copy wins',text:'Claude Code uses the copy.',fix:null,
               evidence:{path:copy,line:null,source_url:'u'}}]}});
          };
          const ctx=makeCtx({scopes:[scope()],records:[rec({native_state:native})]});
          const pending=M.checkDiscovery.call(ctx);
          await tick();
          const before=answers(ctx)[0];
          const beforeStatus=status(ctx);
          resolveListing({explain:{consumer:'claude-code',skill:'deploy',checks:[
            {id:'listing',state:'ok',word:'Fits',text:'The listing fits.',fix:null,evidence:null}]}});
          await pending;
          const after=answers(ctx)[0];
          return {before:{line:before.line,tone:before.tone},beforeStatus,
            after:{line:after.line,tone:after.tone}};
        """)
        self.assertEqual(out["before"]["line"],
                         "So far nothing found that stops it. Still checking the skill list…")
        self.assertEqual(out["before"]["tone"], "unknown")
        self.assertEqual(out["beforeStatus"], "Checking the listing budget…")
        self.assertEqual(out["after"], {"line": "Nothing found that stops it", "tone": "ok"})

    def test_missing_or_failed_listing_check_is_unknown(self):
        out = _node_why(BASIC_SCOPE + """
          const copy='/home/test/.claude/skills/deploy';
          const base={explain:{consumer:'claude-code',skill:'deploy',checks:[
            {id:'winner',state:'ok',word:'One copy wins',text:'Claude Code uses the copy.',fix:null,
             evidence:{path:copy,line:null,source_url:'u'}}]}};
          apiHandler=(url)=>url.includes('listing=1') ? Promise.resolve({explain:{
            consumer:'claude-code',skill:'deploy',checks:[]}}) : Promise.resolve(base);
          const missingCtx=makeCtx({scopes:[scope()],records:[rec({native_state:native})]});
          await M.checkDiscovery.call(missingCtx);
          const missing=answers(missingCtx)[0];
          apiHandler=(url)=>url.includes('listing=1') ? Promise.reject(new Error('offline')) : Promise.resolve(base);
          const failedCtx=makeCtx({scopes:[scope()],records:[rec({native_state:native})]});
          await M.checkDiscovery.call(failedCtx);
          const failed=answers(failedCtx)[0];
          return {missing:{line:missing.line,tone:missing.tone},
            failed:{line:failed.line,tone:failed.tone}};
        """)
        self.assertEqual(out["missing"], {"line": "whether the skill list fits its budget", "tone": "unknown"})
        self.assertEqual(out["failed"], {"line": "whether the skill list fits its budget", "tone": "unknown"})

    def test_codex_hint_says_descriptions_once_and_keeps_config_key(self):
        backend = (ROOT / "sneck" / "skill_checks.py").read_text(encoding="utf-8")
        self.assertIn("[features] omit_skill_descriptions = false in ~/.codex/config.toml", backend)
        self.assertNotIn("descriptions listed", backend)
        out = _node_why(BASIC_SCOPE + """
          const fix='Set [features] omit_skill_descriptions = false in ~/.codex/config.toml';
          const checks=[
            {id:'winner',state:'ok',word:'One copy wins',text:'Codex uses the copy.',fix:null,
             evidence:{path:'/home/test/.claude/skills/deploy',line:null,source_url:'u'}},
            {id:'listing',state:'warn',word:'Description not listed',
             text:'Codex lists skill names only in this mode, so this skill’s description is not shown',
             fix,evidence:{path:'/home/test/.claude/skills/deploy/SKILL.md',line:2,source_url:'u'}}];
          const ctx=makeCtx({scopes:[scope({consumer:'codex'})],
            records:[rec({native_state:{consumer:'codex',sources:[{source:'user',status:'ok',declared:'allow'}],
              observed_setting:'allow'}})],
            reports:new Map([[query('codex',false),{consumer:'codex',skill:'deploy',checks}]])});
          return answers(ctx)[0];
        """)
        self.assertEqual(out["line"], "lists it by name only.")
        self.assertEqual(out["fix"],
                         "To show descriptions, set [features] omit_skill_descriptions = false in ~/.codex/config.toml.")
        self.assertEqual(out["tone"], "warn")


SETTINGS_SCOPE_JS = """
const projectScope=scope({id:'project-claude',label:'Project .claude',kind:'project',
  path:'/home/test/project/.claude/skills'});
const projectRec=rec({scope:'project-claude',scope_label:'Project .claude',
  physical_path:'/home/test/project/.claude/skills/deploy',
  path:'/home/test/project/.claude/skills/deploy'});
const settingsChecks={
  fail:{id:'settings',state:'fail',word:'Turned off in settings',
    text:'This project’s settings turn this skill off in .claude/settings.json. Claude Code managed settings are not read.',
    fix:'Open Project skills to keep it, or change skillOverrides in .claude/settings.json.',
    evidence:{path:'/home/test/project/.claude/settings.json',line:null,source_url:'https://example.test/docs',place:'.claude/settings.json'}},
  warn:{id:'settings',state:'warn',word:'Only when you call it',
    text:'Your user settings in ~/.claude/settings.json stop Claude from picking this skill by itself. You can still call it by name.',
    fix:'Change skillOverrides in ~/.claude/settings.json.',
    evidence:{path:'/home/test/.claude/settings.json',line:null,source_url:'https://example.test/docs',place:'~/.claude/settings.json'}},
  unknown:{id:'settings',state:'unknown',word:'Unknown',
    text:'Sneck can’t tell whether this skill is turned off: it can’t read .claude/settings.json.',
    fix:null,
    evidence:{path:'/home/test/project/.claude/settings.json',line:null,source_url:'https://example.test/docs',place:'.claude/settings.json'}},
  ok:{id:'settings',state:'ok',word:'No block seen',
    text:'Sneck found no setting that turns this skill off in your user or project settings.',
    fix:null,evidence:{path:null,line:null,source_url:'https://example.test/docs',place:null}}
};
const withSettings=(place,check)=>{
  const isProject=place==='project';
  const project=isProject?'/home/test/project':'';
  const sc=isProject?projectScope:scope();
  const record=isProject?projectRec:rec({native_state:native});
  const q=query('claude-code',false,isProject?'/home/test/project':undefined);
  const ctx=viewCtx(makeCtx({scopes:[sc],records:[record],project,
    reports:new Map([[q,{consumer:'claude-code',skill:'deploy',checks:[check,
      {id:'listing',state:'ok',word:'Fits',text:'The listing fits.',fix:null,evidence:null}]}]])}));
  ctx.places=C.places.call(ctx);
  return ctx;
};
"""


@unittest.skipUnless(NODE, "node is required")
class WhySettingsCheckTests(unittest.TestCase):
    def test_settings_check_states_drive_row_for_user_and_project_places(self):
        out = _node_why(BASIC_SCOPE + SETTINGS_SCOPE_JS + """
          const result={};
          for(const [state,check] of Object.entries(settingsChecks)){
            for(const place of ['user','project']){
              const ctx=withSettings(place,check);
              const pl=ctx.places[0];
              const row=pl.checks[3];
              const entries=ctx.placeEntries(pl);
              const settingsRows=entries.filter(e=>e.id==='settings');
              const extraSettings=entries.filter(e=>e.id==='settings'&&e.key.startsWith('extra:'));
              result[place+'-'+state]={state:row.state,word:row.word,
                text:settingsRows[0]&&settingsRows[0].text,fix:settingsRows[0]&&settingsRows[0].fix,
                count:settingsRows.length,extra:extraSettings.length,
                extraRows:extraRows(ctx).map(r=>r.id),
                shown:ctx.placeIssues(pl).filter(e=>e.id==='settings').length};
            }
          }
          return result;
        """)
        words = {"fail": "Turned off in settings", "warn": "Only when you call it",
                 "unknown": "Unknown", "ok": "No block seen"}
        for state in ("fail", "warn", "unknown", "ok"):
            for place in ("user", "project"):
                key = place + "-" + state
                self.assertEqual(out[key]["state"], state, key)
                self.assertEqual(out[key]["word"], words[state], key)
                self.assertEqual(out[key]["count"], 1, key)
                self.assertEqual(out[key]["extra"], 0, key)
                self.assertNotIn("settings", out[key]["extraRows"], key)
                self.assertTrue(out[key]["text"], key)
                self.assertEqual(out[key]["shown"], 1, key)
                if state in ("fail", "warn"):
                    self.assertTrue(out[key]["fix"], key)

    def test_missing_settings_check_keeps_fallback_for_loading_error_and_absent(self):
        out = _node_why(BASIC_SCOPE + SETTINGS_SCOPE_JS + """
          const offNative={consumer:'claude-code',sources:[{source:'user',status:'ok',declared:'off'}],observed_setting:'off'};
          const run=(project,native,reports)=>{
            const projectPath=project?'/home/test/project':'';
            const sc=project?projectScope:scope();
            const record=project?projectRec:rec({native_state:native});
            const ctx=makeCtx({scopes:[sc],records:[record],project:projectPath,reports:reports||new Map()});
            const pl=C.places.call(ctx)[0];
            return {state:pl.checks[3].state,word:pl.checks[3].word,path:pl.checks[3].path,
              applied:pl.settingsCheck===null||pl.settingsCheck===undefined?'none':'check'};
          };
          const result={};
          const presentReport=(consumer,checks)=>new Map([[query(consumer,false,undefined),
            {consumer,skill:'deploy',checks}]]);
          const absentProject=new Map([[query('claude-code',false,'/home/test/project'),
            {consumer:'claude-code',skill:'deploy',checks:[]}]]);
          for(const [mode,observed] of [['userOff',offNative],['userAllow',native]]){
            result[mode+'-loading-project']=run(true,observed,new Map());
            result[mode+'-loading-user']=run(false,observed,new Map());
            result[mode+'-absent-project']=run(true,observed,absentProject);
            result[mode+'-absent-user']=run(false,observed,presentReport('claude-code',[
              {id:'winner',state:'ok',word:'One copy wins',text:'Claude Code uses the copy.',fix:null,
               evidence:{path:'/home/test/.claude/skills/deploy',line:null,source_url:'u'}}]));
          }
          const cursorScope=scope({id:'cursor',label:'Grok Build',consumer:'cursor',path:'/home/test/.cursor/skills'});
          const cursorRec=rec({scope:'cursor',scope_label:'Grok Build',consumer:'cursor',
            native_state:{consumer:'cursor',sources:[{source:'user',status:'ok',declared:'allow'}],observed_setting:'allow'},
            physical_path:'/home/test/.cursor/skills/deploy',path:'/home/test/.cursor/skills/deploy'});
          const cursorCtx=makeCtx({scopes:[cursorScope],records:[cursorRec],
            reports:presentReport('cursor',[])});
          const cursorRow=C.places.call(cursorCtx)[0].checks[3];
          result['noCheckAgent-user']={state:cursorRow.state,word:cursorRow.word,path:cursorRow.path};
          const saved=apiHandler;
          apiHandler=()=>Promise.reject(new Error('offline'));
          const errors={};
          for(const project of [true,false]){
            const sc=project?projectScope:scope();
            const record=project?projectRec:rec({native_state:offNative});
            const ctx=viewCtx(makeCtx({scopes:[sc],records:[record],project:project?'/home/test/project':''}));
            await M.checkDiscovery.call(ctx);
            const pl=C.places.call(ctx)[0];
            errors[(project?'project':'user')+'-error']={state:pl.checks[3].state,word:pl.checks[3].word,
              reports:ctx.reports.size,discoveryError:ctx.discoveryError};
          }
          apiHandler=saved;
          return {result,errors};
        """)
        for mode in ("userOff", "userAllow"):
            self.assertEqual(out["result"][mode + "-loading-project"]["state"], "unknown")
            self.assertEqual(out["result"][mode + "-loading-project"]["word"], "Unknown")
            self.assertEqual(out["result"][mode + "-absent-project"]["word"], "Unknown")
        self.assertEqual(out["result"]["userOff-loading-user"]["state"], "fail")
        self.assertEqual(out["result"]["userOff-loading-user"]["word"], "Turned off")
        self.assertEqual(out["result"]["userOff-loading-user"]["path"], "~/.claude/settings.json")
        self.assertEqual(out["result"]["userOff-absent-user"]["word"], "Turned off")
        self.assertEqual(out["result"]["userAllow-loading-user"]["word"], "No block seen")
        self.assertEqual(out["result"]["userAllow-absent-user"]["word"], "No block seen")
        self.assertEqual(out["result"]["noCheckAgent-user"]["word"], "No block seen")
        self.assertEqual(out["result"]["userOff-loading-user"]["applied"], "none")
        self.assertEqual(out["result"]["userAllow-absent-user"]["applied"], "none")
        self.assertEqual(out["errors"]["project-error"]["state"], "unknown")
        self.assertEqual(out["errors"]["project-error"]["word"], "Unknown")
        self.assertEqual(out["errors"]["user-error"]["word"], "Turned off")
        self.assertEqual(out["errors"]["project-error"]["reports"], 0)
        self.assertTrue(out["errors"]["project-error"]["discoveryError"])

    def test_refused_project_report_shows_an_honest_unknown_settings_row(self):
        out = _node_why(BASIC_SCOPE + SETTINGS_SCOPE_JS + """
          const reason='Sneck did not read this project folder because it is outside the folders this page may read.';
          const q=query('claude-code',false,'/home/test/project');
          const ctx=viewCtx(makeCtx({scopes:[projectScope],records:[projectRec],project:'/home/test/project',
            reports:new Map([[q,{consumer:'claude-code',skill:'deploy',resolution:'project-outside-managed-roots',
              checks:[{id:'settings',state:'unknown',word:'Unknown',text:reason,fix:null,
                evidence:{path:null,line:null,source_url:'https://example.test/docs',place:null}}]}]])}));
          ctx.places=C.places.call(ctx);
          const pl=ctx.places[0];
          const entry=ctx.placeEntries(pl).find(e=>e.id==='settings');
          const ans=answers(ctx)[0];
          return {state:pl.checks[3].state,word:pl.checks[3].word,text:entry&&entry.text,
            applied:pl.settingsCheck?'check':'none',tone:ans.tone,line:ans.line};
        """)
        self.assertEqual(out["state"], "unknown")
        self.assertEqual(out["word"], "Unknown")
        self.assertIn("did not read this project folder", out["text"])
        self.assertEqual(out["applied"], "check")
        self.assertEqual(out["tone"], "unknown")
        self.assertIn("whether its settings allow it", out["line"])

    def test_settings_row_skips_when_copy_missing_unreadable_or_switched_off(self):
        out = _node_why(BASIC_SCOPE + SETTINGS_SCOPE_JS + """
          const check=settingsChecks.fail;
          const projectQ=query('claude-code',false,'/home/test/project');
          const make=(records)=>{
            const ctx=viewCtx(makeCtx({scopes:[projectScope],records,project:'/home/test/project',
              reports:new Map([[projectQ,{consumer:'claude-code',skill:'deploy',checks:[check]}]])}));
            ctx.places=C.places.call(ctx);
            return ctx;
          };
          const unreadable=rec({scope:'project-claude',scope_label:'Project .claude',malformed:true,
            physical_path:'/home/test/project/.claude/skills/deploy',
            path:'/home/test/project/.claude/skills/deploy'});
          const switchedOff=Object.assign({},projectRec,{disabled:1});
          const cases={};
          for(const [name,records] of [['noCopy',[]],['unreadable',[unreadable]],['switchedOff',[switchedOff]]]){
            const ctx=make(records); const pl=ctx.places[0];
            const row=pl.checks[3]; const entry=ctx.placeEntries(pl).find(e=>e.id==='settings');
            cases[name]={state:row.state,word:row.word,text:entry&&entry.text,fix:entry&&entry.fix,
              applied:pl.settingsCheck===null||pl.settingsCheck===undefined?'none':'check'};
          }
          return cases;
        """)
        for name in ("noCopy", "unreadable", "switchedOff"):
            self.assertEqual(out[name]["state"], "skip", name)
            self.assertEqual(out[name]["word"], "—", name)
            self.assertEqual(out[name]["applied"], "none", name)
            self.assertEqual(out[name]["text"], "", name)
            self.assertEqual(out[name]["fix"], "", name)

    def test_settings_fail_uses_check_text_fix_and_links_project_skills(self):
        out = _node_why(BASIC_SCOPE + SETTINGS_SCOPE_JS + """
          const projectCtx=withSettings('project',settingsChecks.fail);
          const ans=answers(projectCtx)[0], nx=next(projectCtx);
          const check=settingsChecks.fail;
          const plainFix={...check,fix:'Change skillOverrides in .claude/settings.json.'};
          const plainCtx=withSettings('project',plainFix);
          const plainAns=answers(plainCtx)[0], plainNext=next(plainCtx);
          const userCheck={...check,
            text:'Your user settings turn this skill off in ~/.claude/settings.json.',
            fix:'Change skillOverrides in ~/.claude/settings.json.',
            evidence:{path:'/home/test/.claude/settings.json',line:null,source_url:'u',place:'~/.claude/settings.json'}};
          const userCtx=withSettings('user',userCheck);
          const userAns=answers(userCtx)[0], userNext=next(userCtx);
          return {
            check:{text:check.text,fix:check.fix},
            answer:{tone:ans.tone,line:ans.line,fix:ans.fix,href:ans.href,label:ans.linkLabel},
            next:{title:nx&&nx.title,text:nx&&nx.text,href:nx&&nx.linkHref,label:nx&&nx.linkLabel,path:nx&&nx.path},
            plain:{ansHref:plainAns.href,ansLabel:plainAns.linkLabel,nextHref:plainNext&&plainNext.linkHref},
            user:{ansHref:userAns.href,ansLabel:userAns.linkLabel,nextHref:userNext&&userNext.linkHref,
              nextLabel:userNext&&userNext.linkLabel,nextPath:userNext&&userNext.path}
          };
        """)
        check = out["check"]
        answer = out["answer"]
        self.assertEqual(answer["tone"], "fail")
        self.assertEqual(answer["line"], check["text"])
        self.assertEqual(answer["fix"], check["fix"])
        self.assertEqual(answer["href"], "#/advanced/project-skills")
        self.assertEqual(answer["label"], "Open Project skills")
        nxt = out["next"]
        self.assertIn(check["text"], nxt["text"])
        self.assertIn(check["fix"], nxt["text"])
        self.assertEqual(nxt["href"], "#/advanced/project-skills")
        self.assertEqual(nxt["label"], "Open Project skills")
        self.assertEqual(nxt["path"], "")
        self.assertNotIn("This page never changes agent settings files", nxt["text"])
        self.assertEqual(out["plain"]["ansHref"], "")
        self.assertEqual(out["plain"]["nextHref"], "#/skills/deploy")
        self.assertEqual(out["user"]["ansHref"], "")
        self.assertEqual(out["user"]["nextHref"], "#/skills/deploy")
        self.assertEqual(out["user"]["nextPath"], "~/.claude/settings.json")
        self.assertNotEqual(out["user"]["nextHref"], "#/advanced/project-skills")

    def test_settings_warn_is_a_hint_and_never_outranks_a_real_failure(self):
        out = _node_why(BASIC_SCOPE + SETTINGS_SCOPE_JS + """
          const warnCtx=withSettings('user',settingsChecks.warn);
          const warnAns=answers(warnCtx)[0], warnNext=next(warnCtx);
          const headerFail={id:'header',state:'fail',word:'Missing description',
            text:'The header has no description.',fix:'Add a description to the header.',
            evidence:{path:'/home/test/.claude/skills/deploy/SKILL.md',line:1,source_url:'u'}};
          const q=query('claude-code',false);
          const bothCtx=viewCtx(makeCtx({scopes:[scope()],records:[rec({native_state:native})],
            reports:new Map([[q,{consumer:'claude-code',skill:'deploy',checks:[settingsChecks.warn,headerFail]}]])}));
          bothCtx.places=C.places.call(bothCtx);
          const bothAns=answers(bothCtx)[0], bothNext=next(bothCtx), bothPl=bothCtx.places[0];
          const issues=bothCtx.placeIssues(bothPl).map(e=>[e.id,e.state,e.word]);
          const summary=bothCtx.placeSummary(bothPl);
          const shared={id:'agents',label:'Shared folder',kind:'agent',exists:true,writable:true,
            availability:'writable',consumer:'opencode',path:'/home/test/.agents/skills'};
          const sharedRec=rec({scope:'agents',scope_label:'Shared folder',consumer:'opencode',
            physical_path:'/home/test/.agents/skills/deploy',path:'/home/test/.agents/skills/deploy'});
          const sharedQ=query('opencode',false);
          const listingOk={id:'listing',state:'ok',word:'Fits',text:'The listing fits.',fix:null,evidence:null};
          const multiCtx=viewCtx(makeCtx({scopes:[scope(),shared],records:[rec({native_state:native}),sharedRec],
            reports:new Map([[q,{consumer:'claude-code',skill:'deploy',checks:[settingsChecks.warn,listingOk]}],
              [sharedQ,{consumer:'opencode',skill:'deploy',checks:[headerFail]}]])}));
          multiCtx.places=C.places.call(multiCtx);
          const multiAns=answers(multiCtx), multiNext=next(multiCtx);
          return {warn:{tone:warnAns.tone,line:warnAns.line,fix:warnAns.fix},warnNext:warnNext&&warnNext.title,
            both:{tone:bothAns.tone,line:bothAns.line,issues,summary},
            bothNext:bothNext&&bothNext.title,
            multi:{tones:multiAns.map(a=>a.tone),nextTitle:multiNext&&multiNext.title,
              problems:multiAns.filter(a=>a.tone==='fail').length}};
        """)
        self.assertEqual(out["warn"]["tone"], "warn")
        self.assertEqual(out["warn"]["line"], "only when you call it.")
        self.assertIn("Change skillOverrides", out["warn"]["fix"])
        self.assertIsNone(out["warnNext"])
        self.assertEqual(out["both"]["tone"], "fail")
        self.assertNotIn("only when you call it", out["both"]["line"])
        self.assertTrue(out["both"]["issues"][0][0] == "header" and out["both"]["issues"][0][1] == "fail",
                        out["both"]["issues"])
        self.assertTrue(out["both"]["summary"].startswith("Header:"), out["both"]["summary"])
        self.assertIn("header", out["bothNext"].lower())
        self.assertEqual(out["multi"]["tones"], ["warn", "fail"])
        self.assertEqual(out["multi"]["problems"], 1)
        self.assertIn("header", out["multi"]["nextTitle"].lower())


if __name__ == "__main__":
    unittest.main()
