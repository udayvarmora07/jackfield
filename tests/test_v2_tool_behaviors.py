"""Exercise shipped v2 operation guards under Node, with no real user data."""

import isolate_home  # noqa: F401  (first: a throwaway home folder)
import json
from pathlib import Path
import shutil
import subprocess
import unittest


ROOT = Path(__file__).resolve().parent.parent
V2 = ROOT / "sneck" / "webui"
HARNESS = r"""
const fs=require('fs'),vm=require('vm');
const loadSneck=require('./tests/fixtures/load_sneck.cjs');
let calls=[],events=[],handler=async()=>({});
const api=async(url,opts={})=>{calls.push({url,opts});return handler(url,opts)};
class Form { constructor(){this.parts=[]} append(...part){this.parts.push(part)} }
const components={};
const ctx={components,window:{Sneck:{register:(fn)=>fn({component:(name,def)=>{components[name]=def}})},SkillManagerDomain:{api,enc:encodeURIComponent,esc:s=>String(s==null?'':s).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c])),observeRecord:()=>({linkEscape:false})}},console,
 localStorage:{getItem:()=>null,setItem:()=>{}},matchMedia:()=>({matches:false}),
 URLSearchParams,FormData:Form,confirm:()=>true,navigator:{clipboard:{writeText:async()=>{}},locks:{request:async(name,options,fn)=>fn()}},location:{hash:''},
 Vue:{createApp(def){ctx.appDef=def;return {component(){return this},mount(){}}},markRaw:v=>v}};
vm.createContext(ctx);{const d=ctx.window.SkillManagerDomain;d.enc=encodeURIComponent;d.post=(u,b)=>d.api(u,{method:'POST',body:b===undefined?undefined:JSON.stringify(b)});
 // the shipped batch and review helpers, over the recording api
 const real={window:{},fetch:async(url,opts)=>{const data=await api(url,opts);return {ok:true,headers:{get:()=>'application/json'},json:async()=>data}}};
 vm.runInNewContext(fs.readFileSync(V2+'/domain.js','utf8'),real);
 for(const name of ['batchPlan','discardReview','formatNumber','formatDate'])d[name]=real.window.SkillManagerDomain[name];}
vm.runInContext(fs.readFileSync(V2+'/preferences.js','utf8'),ctx);
vm.runInContext(fs.readFileSync(V2+'/model.js','utf8'),ctx);
for(const name of ['library-tools.js','tool-center.js'])vm.runInContext(fs.readFileSync(V2+'/'+name,'utf8'),ctx);
function mount(component,props={}){
 const h=Object.assign(component.data(),{records:[],scopes:[],names:[],agentFilter:'all',catalog:{},page:'tools',alive:true,target:null},props);
 h.$emit=(...args)=>events.push(args);h.$nextTick=fn=>Promise.resolve().then(fn);
 h.$refs={review:{showModal(){},close(){}}};
 for(const [name,fn] of Object.entries(component.methods))h[name]=fn.bind(h);
 for(const [name,fn] of Object.entries(component.computed))Object.defineProperty(h,name,{get:()=>fn.call(h),configurable:true});
 return h;
}
const tick=()=>new Promise(r=>setImmediate(r));
"""


def run_node(body):
    script = "const V2=" + json.dumps(str(V2)) + ";" + HARNESS + "\n(async()=>{" + body + "})().then(v=>console.log(JSON.stringify(v))).catch(e=>{console.error(e);process.exit(1)});"
    result = subprocess.run(["node", "-e", script], cwd=ROOT, encoding="utf-8", capture_output=True, check=True)
    return json.loads(result.stdout)


@unittest.skipUnless(shutil.which("node"), "Node is required for frontend behavior checks")
class ToolBehaviorTests(unittest.TestCase):
    def test_settings_preference_writes_and_recovers_from_storage_failure(self):
        out = run_node(r"""
          const values={};ctx.window.localStorage={getItem:k=>values[k]??null,setItem:(k,v)=>values[k]=v};
          const h=mount(ctx.components['tool-center'],{theme:'light',size:'standard',locale:'system'});
          h.preference('theme',{target:{value:'dark'}});
          const saved={value:values['sneck-theme'],events:events.slice()};
          ctx.window.localStorage.setItem=()=>{throw Error('blocked')};
          const target={value:'large'};h.preference('textSize',{target});
          return {saved,reset:target.value,error:h.error,events:events.length};
        """)
        self.assertEqual(out['saved'], {'value': 'dark', 'events': [['preference']]})
        self.assertEqual(out['reset'], 'standard')
        self.assertIn('could not be saved', out['error'])
        self.assertEqual(out['events'], 1)

    def test_tool_group_availability_preserves_settings_and_recovery(self):
        out = run_node(r"""
          const m=ctx.window.SkillsV2Model, off={add:false,inspect:false,ai:false};
          return {ids:m.toolGroups.map(g=>g.trackingId),
            disabled:['install','quality','ai-ask'].map(id=>m.toolAvailable(off,id)),
            accessible:['settings','recovery-extra','unknown'].map(id=>m.toolAvailable(off,id)),
            enabled:m.toolAvailable({...off,ai:true},'ai-ask')};
        """)
        self.assertEqual(out['ids'], ['add-skills', 'check-setup', 'ai-assist'])
        self.assertEqual(out['disabled'], [False, False, False])
        self.assertEqual(out['accessible'], [True, True, True])
        self.assertTrue(out['enabled'])

    def test_shared_folder_labels_follow_the_tracking_report(self):
        out = run_node(r"""
          vm.runInContext(fs.readFileSync(V2+'/screen-skills.js','utf8'),ctx);
          const text=ctx.components['jf-skills-screen'].computed.sharedReaderText;
          return [null,[],['Gemini'],['Codex','Claude Code']].map(sharedReaders=>text.call({sharedReaders}));
        """)
        self.assertEqual(out, [
            'Reader information is unavailable. It has no switch of its own.',
            'No tracked agent currently reads it. It has no switch of its own.',
            'Shown while Gemini reads it. It has no switch of its own.',
            'Shown while Codex and Claude Code read it. It has no switch of its own.',
        ])

    def test_skills_subtitle_pluralises_skills_and_places(self):
        out = run_node(r"""
          vm.runInContext(fs.readFileSync(V2+'/screen-skills.js','utf8'),ctx);
          const comp=ctx.components['jf-skills-screen'];
          const subtitle=comp.computed.skillsSubtitle, plural=comp.methods.plural;
          const of=(rows,agents,agentsFound=false,narrow=false)=>
            subtitle.call({rows:Array(rows),agents:Array(agents),agentsFound,narrow,plural});
          return {
            zero:of(0,0), one:of(1,1), many:of(5015,4), zeroPlaces:of(2,0),
            oneSkillManyPlaces:of(1,3), narrowMany:of(5015,1,false,true),
            narrowOne:of(1,1,false,true), noAgents:of(0,0,true,false),
          };
        """)
        self.assertEqual(out, {
            'zero': '0 skills in 0 places',
            'one': '1 skill in 1 place',
            'many': '5015 skills in 4 places',
            'zeroPlaces': '2 skills in 0 places',
            'oneSkillManyPlaces': '1 skill in 3 places',
            'narrowMany': '5015 in 1 place',
            'narrowOne': '1 in 1 place',
            'noAgents': 'No agents are tracked',
        })

    def test_skills_filter_sees_in_place_edits_and_skips_stale_order_indices(self):
        out = run_node(r"""
          vm.runInContext(fs.readFileSync(V2+'/router.js','utf8'),ctx);
          vm.runInContext(fs.readFileSync(V2+'/palette.js','utf8'),ctx);
          const P=ctx.window.Sneck.palette;
          const rows=[{name:'alpha',description:'oldterm',category:'',presentIn:''},
                      {name:'beta',description:'other',category:'',presentIn:''}];
          const names=(q,opts)=>P.filterRows(rows,q,opts).map(r=>r.name);
          const before=names('oldterm');
          rows[0].description='newterm';
          const edited={newterm:names('newterm'),oldterm:names('oldterm')};
          rows[1]={name:'gamma',description:'replaced',category:'',presentIn:'Codex'};
          const replaced={replaced:names('replaced'),other:names('other'),agent:names('codex')};
          const stale=names('',{order:[1,99,-1,0]});
          return {before,edited,replaced,stale};
        """)
        self.assertEqual(out, {
            "before": ["alpha"],
            "edited": {"newterm": ["alpha"], "oldterm": []},
            "replaced": {"replaced": ["gamma"], "other": [], "agent": ["gamma"]},
            "stale": ["gamma", "alpha"],
        })

    def test_skills_filter_keeps_exact_order_and_invalidates_haystacks_on_refresh(self):
        out = run_node(r"""
          vm.runInContext(fs.readFileSync(V2+'/router.js','utf8'),ctx);
          vm.runInContext(fs.readFileSync(V2+'/palette.js','utf8'),ctx);
          vm.runInContext(fs.readFileSync(V2+'/screen-skills.js','utf8'),ctx);
          const P=ctx.window.Sneck.palette, comp=ctx.components['jf-skills-screen'];
          const row=(name,description='',category='',presentIn='',tokens=10,places=1,attention=false)=>
            ({name,description,category,presentIn,tokens,places,attention});
          const rows=[
            row('zeta-skill','Deploy services with a checklist','operations','Claude Code Codex',120,2),
            row('café-résumé','Évaluation naïve with ÜBER text','writing','Claude Code',80,1,true),
            row('東京-ワークフロー','Localized 東京 workflow; handles résumé','data','Codex',80,3),
            row('disabled-skill','Disabled row still filterable','uncategorized','',40,1,true),
            row('invalid-skill','Malformed document [a-z]+ wildcard * and ? and .* test','security','OpenCode',40,1,true),
            row('plain-star','Literal star * only here','','Claude Code',200,4),
            row('null-fields',null,null,null,0,0),
            row('empty-desc','','plain','',30,1,true),
            row('Über-Skill','Upper case MIXED with Über','other','Shared folder',30,1),
            row('alpha-beta-gamma','hyphen split names','other','',30,1),
          ];
          const reference=(rows,query,onlyAttention,sort)=>{
            const words=P.wordsOf(query);
            const result=rows.filter((row)=>{
              if(onlyAttention && !row.attention) return false;
              return P.matches([row.name,row.description,row.category,row.presentIn].join(' '),words);
            });
            return result.sort((a,b)=>comp.methods.compareRows.call({sort},a,b));
          };
          const precomputed=(rows,query,onlyAttention,sort)=>{
            const context={rows,query,onlyAttention,sort};
            context.compareRows=(a,b,sortArg)=>comp.methods.compareRows.call(context,a,b,sortArg);
            context.sortedOrder=comp.computed.sortedOrder.call(context);
            return comp.computed.filtered.call(context);
          };
          const queries=['','   ','deploy','deploy checklist','café','CAFÉ','évaluation','naïve','über','ÜBER',
            '東京','ワークフロー','disabled','invalid','malformed','*','?','[a-z]+','.*','a*','star *',
            'alpha-beta','alpha beta','null','empty','%','_','\\','(',')','.','no-such-match'];
          const mismatches=[], counts={};
          for(const query of queries) for(const onlyAttention of [false,true]) for(const sort of ['name','size','places']){
            const expected=reference(rows,query,onlyAttention,sort).map(r=>r.name);
            const actual=precomputed(rows,query,onlyAttention,sort).map(r=>r.name);
            if(JSON.stringify(expected)!==JSON.stringify(actual)) mismatches.push({query,onlyAttention,sort,expected,actual});
            counts[query+'|'+onlyAttention+'|'+sort]=actual.length;
          }
          const names=(query,onlyAttention=false,sort='name')=>precomputed(rows,query,onlyAttention,sort).map(r=>r.name);
          const stale=[row('refresh-skill','alpha first description'),row('stay-skill','unchanged')];
          const firstAlpha=namesFrom(stale,'alpha'); function namesFrom(list,q,only=false,sort='name'){
            return precomputed(list,q,only,sort).map(r=>r.name);
          }
          const refreshed=[row('refresh-skill','omega changed description'),stale[1]];
          const shared=stale.slice(); shared[0].description='gamma changed description';
          return {
            mismatches,
            counts,
            all:names(''),
            onlyAttention:names('',true),
            café:names('CAFÉ'),
            tokyo:names('東京'),
            star:names('*'),
            question:names('?'),
            brackets:names('[a-z]+'),
            dotStar:names('.*'),
            nullFields:names('null'),
            refresh:{
              firstAlpha,
              refreshedAlpha:namesFrom(refreshed,'alpha'),
              refreshedOmega:namesFrom(refreshed,'omega'),
              sharedGamma:namesFrom(shared,'gamma'),
              sharedAlpha:namesFrom(shared,'alpha'),
            },
          };
        """)
        self.assertEqual(out["mismatches"], [])
        self.assertEqual(len(out["all"]), 10)
        self.assertEqual(sorted(out["onlyAttention"]), ["café-résumé", "disabled-skill", "empty-desc", "invalid-skill"])
        self.assertEqual(out["café"], ["café-résumé"])
        self.assertEqual(out["tokyo"], ["東京-ワークフロー"])
        self.assertEqual(out["star"], ["invalid-skill", "plain-star"])
        self.assertEqual(out["question"], ["invalid-skill"])
        self.assertEqual(out["brackets"], ["invalid-skill"])
        self.assertEqual(out["dotStar"], ["invalid-skill"])
        self.assertEqual(out["nullFields"], ["null-fields"])
        self.assertEqual(out["refresh"], {
            "firstAlpha": ["refresh-skill"],
            "refreshedAlpha": [],
            "refreshedOmega": ["refresh-skill"],
            "sharedGamma": ["refresh-skill"],
            "sharedAlpha": [],
        })

    def test_advanced_tools_name_each_project_folder(self):
        # A project can have several skill folders. Advanced lists each one on
        # its own, so the names must stay distinct (Location filter, Sync).
        out = run_node(r"""
          const scopes=[{id:'global',label:'Global',kind:'global'},{id:'agents',label:'Agents'},
            {id:'claude-code',label:'Claude Code'},{id:'project-claude',label:'Project .claude',kind:'project'},
            {id:'project-agents',label:'Project .agents',kind:'project'},{id:'project-skills',label:'Project skills',kind:'project'},
            {id:'project-gemini'}];
          const names=c=>{const h=mount(c,{scopes});return scopes.map(s=>h.scopeLabel(s.id));};
          return {copies:names(ctx.components['library-tools']),tools:names(ctx.components['tool-center']),
            merged:ctx.window.SkillsV2Model.placeName('project'),table:ctx.window.SkillsV2Model.scopeName('project-claude','Project .claude')};
        """)
        expected = ['Your library', 'Shared folder', 'Claude Code', 'This project · .claude',
                    'This project · .agents', 'This project · skills', 'This project · gemini']
        self.assertEqual(out['copies'], expected)
        self.assertEqual(out['tools'], expected)
        self.assertEqual(out['merged'], 'This project')
        self.assertEqual(out['table'], 'This project')

    def test_recovery_and_catalog_reads_discard_superseded_results(self):
        out = run_node(r"""
          loadSneck(ctx, V2+'/app.js');
          const h=mount(ctx.appDef,{m:{agents:[{id:'codex',name:'Codex',writable:true}]}});
          const reads=[];
          handler=url=>new Promise((resolve,reject)=>reads.push({url,resolve,reject}));
          const older=[h.loadTrash(),h.loadAgentTrash(),h.loadCatalog()];
          const newer=[h.loadTrash(),h.loadAgentTrash(),h.loadCatalog()];
          reads[3].resolve([{name:'current-global'}]);
          reads[4].resolve([{name:'current-agent',trash_path:'/trash/current-agent'}]);
          reads[5].resolve({tags:{skill:['current']},profiles:{}});
          await Promise.all(newer);
          reads[0].resolve([{name:'old-global'}]);
          reads[1].reject(Error('old agent failure'));
          reads[2].reject(Error('old catalog failure'));
          await Promise.all(older);
          return {trash:h.trash,agentTrash:h.agentTrash,tags:h.catalog.tags,
            errors:[h.trashError,h.agentTrashErrors,h.catalogError],loading:[h.trashLoading,h.agentTrashLoading]};
        """)
        self.assertEqual(out['trash'], [{'name': 'current-global'}])
        self.assertEqual(out['agentTrash'], [{
            'name': 'current-agent', 'trash_path': '/trash/current-agent',
            'scope': 'codex', 'scopeLabel': 'Codex', 'canRestore': True,
        }])
        self.assertEqual(out['tags'], {'skill': ['current']})
        self.assertEqual(out['errors'], ['', [], ''])
        self.assertEqual(out['loading'], [False, False])

    def test_inventory_history_error_belongs_to_latest_refresh(self):
        out = run_node(r"""
          loadSneck(ctx, V2+'/app.js');
          const h=mount(ctx.appDef);
          const history=[];
          handler=async url=>url==='/api/history?limit=8'
            ? new Promise((resolve,reject)=>history.push({resolve,reject})) : [];
          const older=h.refresh(),newer=h.refresh();
          history[1].resolve([{name:'current'}]);await newer;
          history[0].reject(Error('old history failure'));await older;
          return {rows:h.history,error:h.historyError};
        """)
        self.assertEqual(out, {'rows': [{'name': 'current'}], 'error': ''})

    def test_history_collapses_runs_of_one_action_in_one_minute(self):
        out = run_node(r"""
          const h=mount(ctx.components['tool-center'],{page:'recovery-extra'});
          h.history=[
            {id:1,name:'a',action:'create',at:'2026-11-20T10:09:05Z'},
            {id:2,name:'b',action:'create',at:'2026-11-20T10:09:40Z'},
            {id:3,name:'c',action:'edit',at:'2026-11-20T10:09:41Z'},
            {id:4,name:'d',action:'create',at:'2026-11-20T10:09:42Z'},
            {id:5,name:'e',action:'create',at:'2026-11-20T10:10:01Z'},
            {id:6,name:'f',action:'',at:'2026-11-20T10:10:02Z'},
            {id:7,name:'g',action:'',at:'2026-11-20T10:10:03Z'}];
          const groups=h.historyGroups.map(g=>g.rows.map(r=>r.name).join(''));
          h.history=[];const empty=h.historyGroups.length;
          h.history=null;const none=h.historyGroups.length;
          return {groups,empty,none};
        """)
        # Only consecutive rows with the same action in the same minute merge;
        # an interleaved action, a new minute or a missing action splits them.
        self.assertEqual(out["groups"], ["ab", "c", "d", "e", "f", "g"])
        self.assertEqual(out["empty"], 0)
        self.assertEqual(out["none"], 0)

    def test_document_baseline_requires_explicit_save_and_stores_only_hashes(self):
        out = run_node(r"""
          const memory=new Map();let writes=0;
          ctx.localStorage={getItem:k=>memory.get(k)||null,setItem:(k,v)=>{writes++;memory.set(k,v)},removeItem:k=>memory.delete(k)};
          const h=mount(ctx.components['tool-center'],{page:'quality'});
          const envelope={data_dir:'/private/store',hygiene:{summary:{},degraded:[],document_fingerprints:{version:1,status:'observed',coverage:'Primary document text only',context_id:'a'.repeat(64),omitted:0,
            instances:[{id:'b'.repeat(64),content_hash:'c'.repeat(64),name:'private-name',scope:'codex'}]}}};
          handler=async()=>envelope;await h.loadQuality();const before=writes;
          await h.saveDocumentBaseline();const raw=[...memory.values()][0];
          const h2=mount(ctx.components['tool-center'],{page:'quality'});await h2.loadQuality();
          return {before,writes,raw,status:h2.documentComparison.status,count:h2.documentComparison.compared_count};
        """)
        self.assertEqual(out['before'], 0)
        self.assertEqual(out['writes'], 1)
        self.assertEqual(out['status'], 'compared')
        self.assertEqual(out['count'], 1)
        for forbidden in ('private', 'codex', 'data_dir', 'body', 'description'):
            self.assertNotIn(forbidden, out['raw'])

    def test_failed_or_stale_scans_cannot_save_or_replace_document_baseline(self):
        out = run_node(r"""
          let writes=0;ctx.localStorage={getItem:()=>null,setItem:()=>writes++};
          const h=mount(ctx.components['tool-center'],{page:'quality'});
          let resolve;handler=()=>new Promise(r=>resolve=r);const request=h.loadQuality();
          h.changeProject('/new-context');
          resolve({hygiene:{document_fingerprints:{version:1,status:'observed',coverage:'Primary document text only',context_id:'a'.repeat(64),omitted:0,instances:[]}}});await request;
          await h.saveDocumentBaseline();const stale=writes;
          handler=async()=>{throw Error('Scan failed')};await h.loadQuality();await h.saveDocumentBaseline();
          return {stale,writes,quality:h.quality};
        """)
        self.assertEqual(out['stale'], 0)
        self.assertEqual(out['writes'], 0)
        self.assertIsNone(out['quality'])

    def test_storage_change_and_quota_failure_preserve_existing_baseline(self):
        out = run_node(r"""
          const B=ctx.window.SkillsV2Model.documentBaseline;
          const envelope={hygiene:{summary:{},degraded:[],document_fingerprints:{version:1,status:'observed',coverage:'Primary document text only',context_id:'a'.repeat(64),omitted:0,
            instances:[{id:'b'.repeat(64),content_hash:'c'.repeat(64),name:'one',scope:'global'}]}}};
          const original=JSON.stringify(B.merge(B.snapshot(envelope),null,'2026-11-17T12:00:00.000Z'));
          let raw=original,writes=0,quota=false;
          ctx.localStorage={getItem:()=>raw,setItem:(k,v)=>{if(quota)throw Error('quota');writes++;raw=v},removeItem:()=>{raw=null}};
          const h=mount(ctx.components['tool-center'],{page:'quality'});handler=async()=>envelope;await h.loadQuality();
          raw=original+' ';await h.saveDocumentBaseline();const concurrent={writes,error:h.baselineError};
          const external=raw;h.loadDocumentBaseline();quota=true;await h.saveDocumentBaseline();
          return {concurrent,writes,preserved:raw===external,error:h.baselineError};
        """)
        self.assertEqual(out['concurrent']['writes'], 0)
        self.assertIn('changed', out['concurrent']['error'].lower())
        self.assertEqual(out['writes'], 0)
        self.assertTrue(out['preserved'])
        self.assertTrue(out['error'])

    def test_partial_and_other_context_scans_do_not_overwrite_saved_baseline(self):
        out = run_node(r"""
          let raw=null,writes=0;ctx.localStorage={getItem:()=>raw,setItem:(k,v)=>{writes++;raw=v},removeItem:()=>{raw=null}};
          const h=mount(ctx.components['tool-center'],{page:'quality'});
          let envelope={hygiene:{summary:{},degraded:[],document_fingerprints:{version:1,status:'observed',coverage:'Primary document text only',context_id:'a'.repeat(64),omitted:0,instances:[]}}};
          handler=async()=>envelope;await h.loadQuality();await h.saveDocumentBaseline();const original=raw;
          envelope.hygiene.degraded=[{section:'scope-scan'}];await h.loadQuality();await h.saveDocumentBaseline();const partialPreserved=raw===original;
          envelope=JSON.parse(JSON.stringify(envelope));envelope.hygiene.degraded=[];envelope.hygiene.document_fingerprints.context_id='d'.repeat(64);
          await h.loadQuality();await h.saveDocumentBaseline();const otherPreserved=raw===original;
          h.loadDocumentBaseline();await h.saveDocumentBaseline(true);return {partialPreserved,otherPreserved,writes,context:JSON.parse(raw).context_id};
        """)
        self.assertTrue(out['partialPreserved'])
        self.assertTrue(out['otherPreserved'])
        self.assertEqual(out['writes'], 2)
        self.assertEqual(out['context'], 'd' * 64)

    def test_corrupt_baseline_needs_explicit_forget_and_storage_read_failure_is_clean(self):
        out = run_node(r"""
          let raw='{broken',writes=0;
          ctx.localStorage={getItem:()=>raw,setItem:()=>writes++,removeItem:()=>{raw=null}};
          const h=mount(ctx.components['tool-center'],{page:'quality'});
          handler=async()=>({hygiene:{summary:{},degraded:[],document_fingerprints:{version:1,status:'observed',coverage:'Primary document text only',context_id:'a'.repeat(64),omitted:0,instances:[]}}});
          await h.loadQuality();await h.saveDocumentBaseline();const invalid={raw,writes,error:h.baselineError};
          await h.forgetDocumentBaseline();const forgotten=raw;
          ctx.localStorage.getItem=()=>{throw Error('disabled')};h.loadDocumentBaseline();
          return {invalid,forgotten,error:h.baselineError};
        """)
        self.assertEqual(out['invalid']['raw'], '{broken')
        self.assertEqual(out['invalid']['writes'], 0)
        self.assertTrue(out['invalid']['error'])
        self.assertIsNone(out['forgotten'])
        self.assertTrue(out['error'])

    def test_baseline_writes_share_a_lock_and_reject_stale_tabs_and_scans(self):
        out = run_node(r"""
          let raw=null;ctx.localStorage={getItem:()=>raw,setItem:(k,v)=>{raw=v},removeItem:()=>{raw=null}};
          const queued=[];ctx.navigator.locks={request:(name,opts,fn)=>new Promise((resolve,reject)=>queued.push({name,run:async()=>{try{resolve(await fn())}catch(e){reject(e)}}}))};
          const report=i=>({hygiene:{summary:{},degraded:[],document_fingerprints:{version:1,status:'observed',coverage:'Primary text',context_id:'a'.repeat(64),omitted:0,
            instances:[{id:i.repeat(64),content_hash:'c'.repeat(64),name:'one',scope:'global'}]}}});
          const a=mount(ctx.components['tool-center'],{page:'quality',qualityEnvelope:report('b')});
          const b=mount(ctx.components['tool-center'],{page:'quality',qualityEnvelope:report('d')});
          a.loadDocumentBaseline();b.loadDocumentBaseline();
          const first=a.saveDocumentBaseline(),second=b.saveDocumentBaseline();
          await queued.shift().run();await first;await queued.shift().run();await second;
          const refused=b.baselineError,firstIDs=JSON.parse(raw).instances.map(x=>x[0]);
          b.loadDocumentBaseline();const retry=b.saveDocumentBaseline();await queued.shift().run();await retry;
          const union=JSON.parse(raw).instances.map(x=>x[0]);
          const stale=a.saveDocumentBaseline();a.changeProject('/new');await queued.shift().run();await stale;
          a.loadDocumentBaseline();const forgotten=a.forgetDocumentBaseline();const lockName=queued[0].name;await queued.shift().run();await forgotten;
          return {refused,firstIDs,union,lockName,raw};
        """)
        self.assertIn('changed', out['refused'].lower())
        self.assertEqual(out['firstIDs'], ['b' * 64])
        self.assertEqual(out['union'], ['b' * 64, 'd' * 64])
        self.assertEqual(out['lockName'], 'sneck-document-baseline-v1')
        self.assertIsNone(out['raw'])

    def test_browser_without_locks_cannot_write_or_forget_the_saved_baseline(self):
        out = run_node(r"""
          let writes=0;ctx.localStorage={getItem:()=>null,setItem:()=>writes++,removeItem:()=>writes++};
          delete ctx.navigator.locks;
          const h=mount(ctx.components['tool-center'],{page:'quality'});
          handler=async()=>({hygiene:{summary:{},degraded:[],document_fingerprints:{version:1,status:'observed',coverage:'Primary text',context_id:'a'.repeat(64),omitted:0,instances:[]}}});
          await h.loadQuality();await h.saveDocumentBaseline();await h.forgetDocumentBaseline();
          return {writes,error:h.baselineError,canSave:h.canSaveDocumentBaseline};
        """)
        self.assertEqual(out['writes'], 0)
        self.assertFalse(out['canSave'])
        self.assertIn('coordinate', out['error'].lower())

    def test_tool_catalog_drives_routes_listing_and_command_choices(self):
        out = run_node(r"""
          ctx.Vue={createApp(def){ctx.appDef=def;return {component(){return this},mount(){}}},markRaw:v=>v};
          loadSneck(ctx, V2+'/app.js');
          const M=ctx.window.SkillsV2Model, route=()=>ctx.appDef.data().route;
          const routes=[];
          for(const id of M.toolIds){ctx.location.hash='#/tools/'+id;routes.push(route().tool)}
          ctx.location.hash='#/tools/unknown';const unknown=route().page;
          ctx.location.hash='#/tools';const base=route().tool;
          const search=ctx.window.Sneck.palette.search;
          const choices=search('quality',[],()=>'',M.toolItems,id=>id!=='source-update').flatMap(g=>g.items);
          const groups=ctx.components['tool-center'].computed.toolGroups.call({});
          const owner=id=>M.toolGroups.find(g=>g.items.some(item=>item.id===id)).key;
          const disabled=mount(ctx.components['tool-center'],{groupsOn:{add:false,inspect:false,ai:false}});
          return {routes,ids:M.toolIds,unknown,base,groups,choices,
            owners:[owner('source-update'),owner('doctor')],visible:disabled.toolGroups.flatMap(g=>g.items.map(i=>i.id))};
        """)
        self.assertEqual(out["routes"], out["ids"])
        self.assertEqual(out["unknown"], "missing")
        self.assertEqual(out["base"], "tools")
        self.assertEqual([item["id"] for group in out["groups"] for item in group["items"]], out["ids"])
        self.assertEqual(out["owners"], ["add", "inspect"])
        self.assertEqual(out["visible"], ["settings"])
        self.assertNotIn("#/advanced/source-update", [item.get("path") for item in out["choices"]])
        self.assertIn(("Quality and validation", "#/advanced/quality"),
                      [(item["label"], item.get("path")) for item in out["choices"]])

    def test_command_palette_lists_the_primary_places(self):
        out = run_node(r"""
          loadSneck(ctx, V2+'/app.js');
          return ctx.window.Sneck.palette.search('',[],()=>'',[],()=>true)
            .find(group=>group.title==='Pages').items.map(item=>item.path);
        """)
        for page in ("skills", "attention", "trash", "advanced"):
            self.assertIn(f"#/{page}", out)

    def test_every_ai_tool_page_is_headed_by_its_own_name(self):
        out = run_node(r"""
          const items=ctx.window.SkillsV2Model.toolItems.filter(item=>item.id.startsWith('ai-'));
          return items.map(item=>[item.name,mount(ctx.components['tool-center'],{page:item.id}).toolName]);
        """)
        self.assertTrue(out)
        for name, heading in out:
            self.assertEqual(heading, name)

    def test_shared_name_guard_covers_lengths_and_malformed_library_records(self):
        out = run_node(r"""
          const valid=ctx.window.SkillsV2Model.validName;
          const c=ctx.components['library-tools'];
          const h=mount(c,{scopes:[{id:'codex',writable:true}]});
          return {valid64:valid('a'.repeat(64)),valid65:valid('a'.repeat(65)),validName:valid('valid-name'),
            malformed:[{name:'Bad Name'},{name:'UPPER'},{name:'bad--name'},{name:'.'},{name:'a/b'}].map(r=>h.selectable(r)),
            accepted:h.selectable({name:'valid-name',scope:'codex'})};
        """)
        self.assertTrue(out["valid64"])
        self.assertFalse(out["valid65"])
        self.assertTrue(out["validName"])
        self.assertEqual(out["malformed"], [False] * 5)
        self.assertTrue(out["accepted"])

    def test_independent_report_reads_do_not_discard_each_others_results(self):
        out = run_node(r"""
          const resolve={};handler=url=>new Promise(r=>resolve[url]=r);
          const h=mount(ctx.components['tool-center']);
          const a=h.read('/quality','quality'),b=h.read('/stats','report');
          resolve['/stats']({total:3});await b;resolve['/quality']({findings:['evidence']});await a;
          return {quality:h.quality,report:h.report};
        """)
        self.assertEqual(out["quality"], {"findings": ["evidence"]})
        self.assertEqual(out["report"], {"total": 3})

    def test_batch_execution_uses_reviewed_targets_and_options_after_ui_changes(self):
        out = run_node(r"""
          const a={name:'one',scope:'codex',path:'/skills/one',physical_path:'/skills/one',addressable:true};
          const b={name:'two',scope:'codex',path:'/skills/two',physical_path:'/skills/two',addressable:true};
          const h=mount(ctx.components['library-tools'],{records:[a,b],names:['one','two'],scopes:[{id:'codex',writable:true}]});
          h.selected=[h.key(a)];h.operation='sync';h.frozen=[{name:a.name,scope:a.scope,path:a.path,physical_path:a.physical_path}];h.targets=['claude-code'];h.force=false;
          handler=async url=>url.endsWith('/preview')?{plan_id:'reviewed',target_count:1}:{ok:true,results:[]};
          await h.preview();h.selected=[h.key(b)];h.targets=['other-scope'];h.force=true;await h.execute();
          return calls.map(c=>JSON.parse(c.opts.body));
        """)
        self.assertEqual(len(out), 2)
        self.assertEqual(out[1], {**out[0], "plan_id": "reviewed"})
        self.assertEqual(out[1]["targets"][0]["name"], "one")
        self.assertEqual(out[1]["to_scopes"], ["claude-code"])
        self.assertFalse(out[1]["force"])

    def test_failed_workspace_lookup_clears_previous_project_evidence(self):
        out = run_node(r"""
          const h=mount(ctx.components['tool-center'],{project:'/new-project',workspace:{project:{path:'/old-project'}}});
          handler=async()=>{throw Error('Project unavailable')};h.loadWorkspace();await tick();
          return {workspace:h.workspace,error:h.error};
        """)
        self.assertIsNone(out["workspace"])
        self.assertEqual(out["error"], "Project unavailable")

    def test_quality_project_query_is_encoded_and_clear_restores_no_project(self):
        out = run_node(r"""
          handler=async()=>({hygiene:{findings:[]}});
          const h=mount(ctx.components['tool-center'],{page:'quality'});
          h.changeProject('/allowed/project & one');await h.loadQuality();
          const report=h.quality;
          h.changeProject('');const cleared=h.quality;await h.loadQuality();
          return {urls:calls.map(c=>c.url),report,cleared};
        """)
        self.assertIn('&project=%2Fallowed%2Fproject%20%26%20one', out['urls'][0])
        self.assertEqual(out['urls'][1], '/api/doctor?scope=all&hygiene=1&signals_grouped=1')
        self.assertEqual(out['report'], {'findings': []})
        self.assertIsNone(out['cleared'])

    def test_project_change_retires_in_flight_reports_and_errors(self):
        out = run_node(r"""
          const pending=[];handler=url=>new Promise((resolve,reject)=>pending.push({resolve,reject}));
          const h=mount(ctx.components['tool-center'],{page:'quality',project:'/old',consumer:'codex',
            quality:{old:true},workspace:{old:true},report:{old:true}});
          const a=h.loadQuality(),b=h.loadWorkspace(),c=h.explain();
          h.changeProject('/new');
          pending[0].resolve({hygiene:{stale:true}});pending[1].resolve({project:{path:'/old'}});pending[2].reject(Error('old error'));
          await Promise.all([a,b,c]);
          return {quality:h.quality,workspace:h.workspace,report:h.report,error:h.error,loading:h.loading};
        """)
        for field in ('quality', 'workspace', 'report'):
            self.assertIsNone(out[field])
        self.assertEqual(out['error'], '')
        self.assertEqual(out['loading'], {})

    def test_late_quality_read_never_replaces_newer_evidence(self):
        # Retry while a slow scan is still running: the first answer arrives
        # last and must not overwrite, fail or un-load the newer one.
        out = run_node(r"""
          const pending=[];handler=()=>new Promise((resolve,reject)=>pending.push({resolve,reject}));
          const h=mount(ctx.components['tool-center'],{page:'quality'});
          const first=h.loadQuality(),second=h.loadQuality();
          pending[1].resolve({hygiene:{findings:[{id:'new'}]}});await second;
          const settled={quality:h.quality,loading:h.loading.qualityEnvelope};
          pending[0].resolve({hygiene:{findings:[{id:'old'}]}});await first;
          const afterLate=h.quality;
          const third=h.loadQuality(),fourth=h.loadQuality();
          pending[3].resolve({hygiene:{findings:[{id:'newest'}]}});await fourth;
          pending[2].reject(Error('old scan failed'));await third;
          return {settled,afterLate,quality:h.quality,error:h.error,loading:h.loading.qualityEnvelope};
        """)
        self.assertEqual(out['settled'], {'quality': {'findings': [{'id': 'new'}]}, 'loading': False})
        self.assertEqual(out['afterLate'], {'findings': [{'id': 'new'}]})
        self.assertEqual(out['quality'], {'findings': [{'id': 'newest'}]})
        self.assertEqual(out['error'], '')
        self.assertFalse(out['loading'])

    def test_workspace_roots_remain_available_after_a_refused_project(self):
        out = run_node(r"""
          const h=mount(ctx.components['tool-center']);
          handler=async()=>({managed_roots:['/allowed'],project:{status:'not-requested'}});
          await h.loadWorkspace();
          h.changeProject('/outside');handler=async()=>{throw Error('Outside allowed folders')};
          await h.loadWorkspace();
          return {roots:h.projectRoots,workspace:h.workspace,error:h.error};
        """)
        self.assertEqual(out['roots'], ['/allowed'])
        self.assertIsNone(out['workspace'])
        self.assertEqual(out['error'], 'Outside allowed folders')

    def test_workspace_tone_warns_only_for_a_refused_project(self):
        out = run_node(r"""
          return ['accepted','not-requested','outside-managed-roots',undefined].map(status=>
            mount(ctx.components['tool-center'],{workspace:{project:{status}}}).projectTone);
        """)
        self.assertEqual(out, ['ok', 'off', 'warn', 'warn'])

    def test_failed_validation_cannot_relabel_old_statistics_as_validation(self):
        out = run_node(r"""
          const h=mount(ctx.components['tool-center'],{validationName:'one',report:{all_total:4},reportKind:'stats'});
          handler=async()=>{throw Error('Validation unavailable')};await h.validateNamed();
          return {report:h.report,kind:h.reportKind,error:h.error};
        """)
        self.assertIsNone(out["report"])
        self.assertEqual(out["kind"], "validate")
        self.assertEqual(out["error"], "Validation unavailable")

    def test_runner_failure_requests_refresh_without_claiming_completed_refresh(self):
        out = run_node(r"""
          const h=mount(ctx.components['tool-center'],{source:'owner/repository'});h.runnerPreview=h.runnerSignature;
          handler=async()=>{throw Error('Runner timed out')};await h.runRunner(true);
          return {events,error:h.error,preview:h.runnerPreview,calls:calls.length};
        """)
        self.assertEqual(out["calls"], 1)
        self.assertIn(["changed"], out["events"])
        self.assertIn("refresh was requested", out["error"])
        self.assertNotIn("has been refreshed", out["error"])
        self.assertEqual(out["preview"], "")

    def test_review_completing_after_target_change_is_cancelled(self):
        out = run_node(r"""
          let resolveReview;handler=(url)=>url.endsWith('/reviews')?new Promise(r=>resolveReview=r):Promise.resolve({cancelled:true});
          const a={name:'one',scope:'codex',physical_path:'/skills/one'};
          const h=mount(ctx.components['tool-center'],{page:'source-update',target:a,files:[{name:'SKILL.md'}]});
          const pending=h.prepareSource();await tick();h.target={name:'two',scope:'codex',physical_path:'/skills/two'};
          resolveReview({review_id:'private-review',review_state:'pending'});await pending;
          return {review:h.sourceReview,calls:calls.map(c=>[c.url,c.opts.method]),error:h.error};
        """)
        self.assertIsNone(out["review"])
        self.assertIn(["/api/source-updates/reviews/private-review", "DELETE"], out["calls"])
        self.assertIn("Target changed", out["error"])

    def test_folder_import_requires_review_and_informed_confirmation(self):
        out = run_node(r"""
          const file={name:'SKILL.md',webkitRelativePath:'new-skill/SKILL.md',size:10,text:async()=> '# Instructions'};
          const h=mount(ctx.components['tool-center'],{files:[file]});handler=async()=>({imported:['new-skill'],skipped:[]});
          await h.uploadFolder();const before=calls.length;await h.reviewFolder();await h.uploadFolder();const unconfirmed=calls.length;
          h.folderTrust=true;await h.uploadFolder();
          return {before,unconfirmed,after:calls.length,url:calls[0]?.url,reviewed:h.folderDocuments[0].previewed};
        """)
        self.assertEqual((out["before"], out["unconfirmed"], out["after"]), (0, 0, 1))
        self.assertEqual(out["url"], "/api/import")
        self.assertTrue(out["reviewed"])

    def test_folder_selection_change_cannot_reuse_pending_or_completed_review(self):
        out = run_node(r"""
          let resolveText;const old={name:'SKILL.md',webkitRelativePath:'old/SKILL.md',size:10,text:()=>new Promise(r=>resolveText=r)};
          const next={name:'SKILL.md',webkitRelativePath:'new/SKILL.md',size:10,text:async()=> '# New'};
          const h=mount(ctx.components['tool-center'],{files:[old]});
          const pending=h.reviewFolder();await tick();h.files=[next];resolveText('# Old');await pending;
          h.folderTrust=true;await h.uploadFolder();const staleCalls=calls.length,staleApproved=h.folderReviewed;
          await h.reviewFolder();h.folderTrust=true;h.files=[old];await h.uploadFolder();
          return {staleCalls,staleApproved,after:calls.length};
        """)
        self.assertFalse(out["staleApproved"])
        self.assertEqual(out["staleCalls"], 0)
        self.assertEqual(out["after"], 0)

    def test_exact_copy_editor_uses_its_description_and_only_its_scope(self):
        out = run_node(r"""
          let component;
          ctx.location={hash:''};ctx.Vue={createApp:c=>{component=c;return {component(){},mount(){}}},markRaw:v=>v};
          ctx.window.SkillsV2Model={...ctx.window.SkillsV2Model,stripFrontmatter:v=>v};
          Object.assign(ctx.window.SkillManagerDomain,{formatCompat:v=>v||'',formatTools:v=>v||''});
          loadSneck(ctx, V2+'/app.js');
          const refCopy={name:'divergent',scope:'codex',path:'/codex/divergent',hash:'h1',description:'Selected copy description',body:'# Selected',bodyLoaded:true,record:{}};
          const h={...component.methods,skill:{name:'divergent',description:'Primary description'},toasts:[],live:'',screenVisit:0,
            route:{page:'skill',name:'divergent',href:'#/skills/divergent?scope=codex&copy=%2Fcodex%2Fdivergent',copyScope:'codex',copyPath:refCopy.path},
            refCopy,editTargets:[refCopy,{scope:'claude-code',hash:'h1'}],$nextTick:()=>{},bodies:{},bodyErrors:{},ensureBodies:async()=>{},toast:()=>{}};
          h.editPlaces=new Map(h.editTargets.map(copy=>[copy.scope,{scope:copy.scope,copy,evidence:h.bodyKey(copy)}]));
          h.updatePageTitle=()=>{};
          await component.methods.startEdit.call(h);return h.edit;
        """)
        self.assertEqual(out["desc"], "Selected copy description")
        self.assertEqual(out["baseDesc"], "Selected copy description")
        self.assertEqual(out["targets"], ["codex"])

    def test_body_only_editor_save_omits_unchanged_optional_metadata(self):
        out = run_node(r"""
          let component;
          ctx.location={hash:''};ctx.Vue={createApp:c=>{component=c;return {component(){},mount(){}}},markRaw:v=>v};
          ctx.window.SkillsV2Model={...ctx.window.SkillsV2Model,plural:(n,s)=>s};
          loadSneck(ctx, V2+'/app.js');
          const metadata={category:'',version:'',license:'',compatibility:'',allowed_tools:''};
          const copy={scope:'global',name:'one',path:'/skills/one',hash:'a'.repeat(64)};
          handler=async(url,opts)=>opts.method==='PATCH'?{changed:true}:{path:copy.path,content_hash:copy.hash};
          const h={...component.methods,edit:{name:'one',desc:'Unchanged',baseDesc:'Unchanged',body:'# Changed',baseBody:'# Original',metadata,
            baseMetadata:{...metadata},targets:['global'],copy,initialTargets:{global:component.methods.bodyKey(copy)}},editTargets:[copy],
            editPlaces:new Map([['global',{scope:'global',copy}]]),
            editError:'',busy:false,editDirty:true,refresh:async()=>{},showSkillView:()=>{},toast:()=>{}};
          await component.methods.saveEdit.call(h);return JSON.parse(calls.find(call=>call.opts.method==='PATCH').opts.body);
        """)
        self.assertEqual(out, {"body": "# Changed", "expected": {"path": "/skills/one", "content_hash": "a" * 64}})

    def test_source_apply_requires_positive_validation_evidence(self):
        out = run_node(r"""
          const counts=[];
          for(const validation of [{},{valid:false},{valid:true}]){
            calls=[];
            const h=mount(ctx.components['tool-center'],{trust:true,sourceTarget:{name:'one',scope:'codex',path:'/skills/one'},sourceReview:{review_id:'r',review_state:'pending',validation,comparison:{changed_files:[{path:'SKILL.md'}]}}});
            await h.applySource();counts.push(calls.length);
          }
          return counts;
        """)
        self.assertEqual(out, [0, 0, 1])

    def test_profile_enable_preserves_exact_divergent_copies_without_syncing(self):
        out = run_node(r"""
          const h=mount(ctx.components['tool-center'],{profilePreview:{members:[{name:'one',state:'divergent',instances:[{scope:'codex',physical_path:'/c/one'},{scope:'claude-code',physical_path:'/a/one'}]},{name:'missing',state:'missing',instances:[]}]}});
          handler=async()=>({plan_id:'p'});await h.previewPlan();return JSON.parse(calls[0].opts.body);
        """)
        self.assertEqual(out["operation"], "enable")
        self.assertEqual(len(out["targets"]), 2)
        self.assertEqual(out["to_scopes"], [])
        self.assertFalse(out["force"])


@unittest.skipUnless(shutil.which("node"), "Node is required for frontend behavior checks")
class ClaudeListingCardTests(unittest.TestCase):
    """The Quality page's "What Claude Code sees" card is read-only evidence."""

    def test_verdict_is_a_worded_pill_for_each_status(self):
        out = run_node(r"""
          const h=mount(ctx.components['tool-center']);
          return ['within_budget','over_budget_estimate','unknown','surprising'].map(s=>h.listingVerdict({status:s}));
        """)
        self.assertEqual(out[0], {"text": "Incomplete: bundled skills are not counted", "tone": "off"})
        self.assertEqual(out[1], {"text": "Over the listing budget (estimate)", "tone": "warn"})
        self.assertEqual(out[2], {"text": "Can't tell — a settings file couldn't be read", "tone": "off"})
        # An unrecognised status must never read as a green "fits".
        self.assertEqual(out[3], {"text": "Budget status not recognised", "tone": "off"})

    def test_incomplete_listing_and_sources_are_shown_honestly(self):
        out = run_node(r"""
          const h=mount(ctx.components['tool-center']);
          return {
            verdict:h.listingVerdict({status:'incomplete'}),
            sources:h.listingSources({sources:{
              personal:{observed:2,listed:1},
              plugins:{observed:3,listed:0,state:'observed'},
              synced_plugins:{observed:16,listed:16,state:'observed'},
              synced_skills:{observed:15,listed:15,state:'observed'},
              project:{state:'unavailable'},
              bundled:{counted:false}}}),
            excluded:h.listingExcludedLabel('duplicate_name')
          };
        """)
        self.assertEqual(out["verdict"], {"text": "Incomplete: bundled skills are not counted", "tone": "off"})
        self.assertIn("personal 1 listed (2 observed)", out["sources"])
        self.assertIn("synced plugins 16 listed (16 observed)", out["sources"])
        self.assertIn("synced skills 15 listed (15 observed)", out["sources"])
        self.assertIn("bundled not counted", out["sources"])
        self.assertEqual(out["excluded"], "Duplicate name")

    def test_the_settings_fragment_is_valid_json_for_any_skill_name(self):
        out = run_node(r"""
          const h=mount(ctx.components['tool-center']);
          return {plain:h.listingSnippet('alpha-skill'),odd:JSON.parse('{'+h.listingSnippet('we"ird\\name')+'}')};
        """)
        self.assertEqual(out["plain"], '"skillOverrides": { "alpha-skill": "name-only" }')
        self.assertEqual(out["odd"], {"skillOverrides": {'we"ird\\name': "name-only"}})

    def test_meter_measures_the_listing_against_its_budget(self):
        out = run_node(r"""
          const h=mount(ctx.components['tool-center']);
          const over={status:'over_budget_estimate',listing_chars:77516,budget:{budget_chars_estimate:40000}};
          const fits={status:'within_budget',listing_chars:10000,budget:{budget_chars_estimate:40000}};
          const none={status:'within_budget',listing_chars:10,budget:{budget_chars_estimate:0}};
          return {over:{pct:h.listingPct(over),fill:h.listingFill(over),over:h.listingOver(over)},
                  fits:{pct:h.listingPct(fits),fill:h.listingFill(fits),over:h.listingOver(fits)},
                  none:{pct:h.listingPct(none),fill:h.listingFill(none)}};
        """)
        self.assertEqual(out["over"]["pct"], 193.8)
        self.assertEqual(out["over"]["fill"], "100%")
        self.assertTrue(out["over"]["over"])
        self.assertEqual(out["fits"]["pct"], 25.0)
        self.assertEqual(out["fits"]["fill"], "25%")
        self.assertFalse(out["fits"]["over"])
        self.assertEqual(out["none"]["pct"], 0)
        self.assertEqual(out["none"]["fill"], "1.5%")

    def test_a_missing_section_or_no_instances_shows_no_card(self):
        out = run_node(r"""
          const missing=mount(ctx.components['tool-center'],{quality:{}});
          const zero=mount(ctx.components['tool-center'],{quality:{claude_listing:{instances_observed:0}}});
          const present=mount(ctx.components['tool-center'],{quality:{claude_listing:{instances_observed:2,status:'within_budget'}}});
          return {missing:missing.claudeListing,zero:zero.claudeListing,present:!!present.claudeListing};
        """)
        self.assertIsNone(out["missing"])
        self.assertIsNone(out["zero"])
        self.assertTrue(out["present"])

    def test_excluded_keys_read_as_words_not_api_slugs(self):
        out = run_node(r"""
          const h=mount(ctx.components['tool-center']);
          return ['disabled','skillOverrides_off','unreadable','name_only','skillOverrides_user_invocable_only','disable_model_invocation','something_new']
            .map(k=>h.listingExcludedLabel(k));
        """)
        self.assertEqual(out, ["Turned off on disk", "Off in settings", "Could not be read",
                               "Name only", "User-invocable only", "Model invocation disabled",
                               "Something new"])

    def test_quality_findings_search_reuses_one_haystack_per_data_refresh(self):
        out = run_node(r"""
          const rows=[
            {id:'a',severity:'warning',title:'Alpha Needle',evidence:{detail:'First'}},
            {id:'b',severity:'info',title:'Beta',evidence:{detail:'second NEEDLE'}},
            {id:'c',severity:'warning',title:'Gamma',evidence:{detail:'no match'}}];
          vm.runInContext('globalThis.__calls=0;globalThis.__realStringify=JSON.stringify;'
            +'JSON.stringify=(...a)=>{globalThis.__calls++;return globalThis.__realStringify(...a)};',ctx);
          const h=mount(ctx.components['tool-center'],{quality:{findings:rows},search:'needle',severity:'all'});
          let result;
          try{
            const first=h.findings.map(f=>f.id);
            h.search='BETA';const second=h.findings.map(f=>f.id);
            h.search='';const third=h.findings.map(f=>f.id);
            h.severity='warning';h.search='needle';const fourth=h.findings.map(f=>f.id);
            h.quality={findings:[{id:'d',severity:'info',title:'New Needle'}]};
            h.severity='all';const fifth=h.findings.map(f=>f.id);
            result={first,second,third,fourth,fifth,calls:ctx.__calls};
          } finally {vm.runInContext('JSON.stringify=globalThis.__realStringify;',ctx);}
          return result;
        """)
        self.assertEqual(out['first'], ['a', 'b'])
        self.assertEqual(out['second'], ['b'])
        self.assertEqual(out['third'], ['a', 'b', 'c'])
        self.assertEqual(out['fourth'], ['a'])
        self.assertEqual(out['fifth'], ['d'])
        self.assertEqual(out['calls'], 4)  # three rows + one new row after refresh

    def test_unavailable_signals_read_grouped_rows_and_still_count_legacy_rows(self):
        out = run_node(r"""
          const compact=mount(ctx.components['tool-center'],{quality:{
            unavailable_signal_groups:[{signal:'source-lock',explanation:'no sidecar',count:5000},
                                       {signal:'remote-freshness',explanation:'not scanned',count:2}],
            lockfiles:{unavailable_signals:[{signal:'remote-freshness',explanation:'not scanned',path:'/x'},
                                            {signal:'apm-lock',explanation:'present; no parser',path:'/p/apm.lock.yaml'}]}}});
          const legacy=mount(ctx.components['tool-center'],{quality:{
            unavailable_signals:[{signal:'source-lock',explanation:'no sidecar',name:'a'},
                                 {signal:'source-lock',explanation:'no sidecar',name:'b'},
                                 {signal:'claude-listing-scope',explanation:'none',name:'c'}],
            lockfiles:{unavailable_signals:[]}}});
          const empty=mount(ctx.components['tool-center'],{quality:{}});
          const none=mount(ctx.components['tool-center'],{});
          return {compact:compact.unavailableSignals,apm:compact.hasApmSignals,
                  legacy:legacy.unavailableSignals,empty:empty.unavailableSignals,none:none.unavailableSignals};
        """)
        self.assertEqual(out['compact'], [
            {'signal': 'source-lock', 'explanation': 'no sidecar', 'count': 5000},
            {'signal': 'remote-freshness', 'explanation': 'not scanned', 'count': 3},
            {'signal': 'apm-lock', 'explanation': 'present; no parser', 'count': 1, 'path': '/p/apm.lock.yaml'},
        ])
        self.assertTrue(out['apm'])
        self.assertEqual(out['legacy'], [
            {'signal': 'source-lock', 'explanation': 'no sidecar', 'name': 'a', 'count': 2},
            {'signal': 'claude-listing-scope', 'explanation': 'none', 'name': 'c', 'count': 1},
        ])
        self.assertEqual(out['empty'], [])
        self.assertEqual(out['none'], [])
