"""History loads on its own and never holds up, or overwrites, the Skills table."""

from __future__ import annotations

import isolate_home  # noqa: F401  (first: a throwaway home folder)
import json
import shutil
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
V2 = ROOT / "sneck" / "webui"
NODE = shutil.which("node")

HARNESS = r"""
const fs=require('fs'),vm=require('vm');
const loadSneck=require('./tests/fixtures/load_sneck.cjs');
let calls=[],handler=async()=>({});
const api=async(url,opts={})=>{calls.push({url,opts});return handler(url,opts)};
const components={};
const ctx={components,console,window:{},localStorage:{getItem:()=>null,setItem:()=>{}},
 matchMedia:()=>({matches:false}),URLSearchParams,FormData:class{constructor(){this.parts=[]}append(...p){this.parts.push(p)}},
 document:{title:'',body:{},activeElement:null,getElementById:()=>null,querySelector:()=>null,addEventListener:()=>{},removeEventListener:()=>{}},
 navigator:{clipboard:{writeText:async()=>{}},locks:{request:async(name,options,fn)=>fn()}},location:{hash:''},
 Vue:{createApp(def){ctx.appDef=def;return {component(){return this},mount(){}}},markRaw:v=>v}};
vm.createContext(ctx);
ctx.fetch=async()=>({ok:true,status:200,headers:{get:()=>'application/json'},json:async()=>({})});
vm.runInContext(fs.readFileSync(V2+'/domain.js','utf8'),ctx);
const domain=ctx.window.SkillManagerDomain;
vm.runInContext(fs.readFileSync(V2+'/model.js','utf8'),ctx);
ctx.window.SkillManagerDomain=Object.assign({},domain,{api,post:(u,b)=>api(u,{method:'POST',body:b===undefined?undefined:JSON.stringify(b)})});
const rec=(name,over)=>Object.assign({name,scope:'codex',scope_label:'Codex',description:'d',category:'uncategorized',
 body:'b',tokens:100,content_hash:'h1',physical_path:'/p/codex/'+name,path:'/p/codex/'+name,
 instance_states:['active'],disabled:0,malformed:false,addressable:true,decode_error:''},over||{});
const scopes=[{id:'global',label:'Your library',kind:'global',exists:true,writable:true,path:'/h/skills'}];
function mount(component,props={}){
  const h=Object.assign(component.data(),{route:{page:'skills'},records:[],scopes:[],busy:false,screenVisit:0},props);
  h.$emit=(...args)=>{};h.$nextTick=fn=>Promise.resolve().then(fn);
  h.$refs={};
  for(const [name,fn] of Object.entries(component.methods||{}))h[name]=fn.bind(h);
  for(const [name,fn] of Object.entries(component.computed||{}))Object.defineProperty(h,name,{get:()=>fn.call(h),configurable:true});
  return h;
}
const settle=async()=>{await new Promise(r=>setTimeout(r,0));await new Promise(r=>setTimeout(r,0));};
function loadApp(){
  const before=calls.length;
  loadSneck(ctx, V2+'/app.js');
  return mount(ctx.appDef);
}
"""


def run_node(body: str):
    script = (
        "const V2=" + json.dumps(str(V2)) + ";" + HARNESS +
        "\n(async()=>{" + body + "})().then(v=>console.log(JSON.stringify(v))).catch(e=>{console.error(e&&e.stack||e);process.exit(1)});"
    )
    result = subprocess.run(["node", "-e", script], cwd=ROOT, encoding="utf-8", capture_output=True)
    if result.returncode:
        raise AssertionError(f"Node helper failed:\n{result.stderr}\n{result.stdout}")
    return json.loads(result.stdout)


@unittest.skipUnless(NODE, "node is required")
class HistoryNotBlockingTests(unittest.TestCase):
    def test_table_appears_while_history_is_pending_forever(self):
        out = run_node(r"""
          let resolveHistory;
          handler=url=>{
            if(url==='/api/history?limit=8')return new Promise(r=>{resolveHistory=r;});
            if(url==='/api/scopes')return scopes;
            if(url.startsWith('/api/skills?'))return [rec('alpha')];
            return [];
          };
          const h=loadApp();
          let finished=false;
          const request=h.refresh().then(value=>{finished=true;return value;});
          await settle();
          const before={finished,loading:h.loading,loaded:!!h.m,names:h.m?h.m.skills.map(s=>s.name):[],
            checked:h.checkedAt>0,historyLoading:h.historyLoading,history:h.history,historyError:h.historyError,
            historyRequested:calls.some(c=>c.url==='/api/history?limit=8')};
          resolveHistory([]);await settle();const value=await request;
          return {before,value,after:{loading:h.loading,loaded:!!h.m,historyLoading:h.historyLoading}};
        """)
        self.assertTrue(out["before"]["finished"], "refresh still waits for History")
        self.assertFalse(out["before"]["loading"])
        self.assertTrue(out["before"]["loaded"])
        self.assertEqual(out["before"]["names"], ["alpha"])
        self.assertTrue(out["before"]["checked"])
        self.assertTrue(out["before"]["historyLoading"])
        self.assertEqual(out["before"]["history"], [])
        self.assertEqual(out["before"]["historyError"], "")
        self.assertTrue(out["before"]["historyRequested"])
        self.assertTrue(out["value"])
        self.assertFalse(out["after"]["historyLoading"])

    def test_slow_history_fills_in_after_the_table_is_ready(self):
        out = run_node(r"""
          let resolveHistory;
          handler=url=>{
            if(url==='/api/history?limit=8')return new Promise(r=>{resolveHistory=r;});
            if(url==='/api/scopes')return scopes;
            if(url.startsWith('/api/skills?'))return [rec('alpha')];
            return [];
          };
          const h=loadApp();
          const request=h.refresh();
          await settle();
          const table={loaded:!!h.m,names:h.m.skills.map(s=>s.name),checked:h.checkedAt};
          const before={history:h.history,historyLoading:h.historyLoading,historyError:h.historyError};
          const row={id:7,name:'alpha',action:'edit',at:new Date().toISOString()};
          resolveHistory([row]);
          await request;await settle();
          return {table,before,after:{history:h.history,historyLoading:h.historyLoading,historyError:h.historyError,
            names:h.m.skills.map(s=>s.name),checkedSame:h.checkedAt===table.checked}};
        """)
        self.assertEqual(out["table"]["names"], ["alpha"])
        self.assertEqual(out["before"], {"history": [], "historyLoading": True, "historyError": ""})
        self.assertEqual(out["after"]["history"], [
            {"id": 7, "name": "alpha", "action": "edit", "at": out["after"]["history"][0]["at"]}
        ])
        self.assertFalse(out["after"]["historyLoading"])
        self.assertEqual(out["after"]["historyError"], "")
        self.assertEqual(out["after"]["names"], ["alpha"])
        self.assertTrue(out["after"]["checkedSame"])

    def test_history_failure_shows_error_and_retry_recovers(self):
        out = run_node(r"""
          let mode='fail';
          let historyCalls=0;
          handler=url=>{
            if(url==='/api/history?limit=8'){
              historyCalls++;
              if(mode==='fail')return Promise.reject(new Error('History read failed'));
              return Promise.resolve([{id:9,name:'beta',action:'edit',at:'2026-12-21T10:00:00Z'}]);
            }
            if(url==='/api/scopes')return scopes;
            if(url.startsWith('/api/skills?'))return [rec('alpha')];
            return [];
          };
          const h=loadApp();
          await h.refresh();await settle();
          const failed={error:h.historyError,history:h.history,historyLoading:h.historyLoading,
            loaded:!!h.m,names:h.m?h.m.skills.map(s=>s.name):[],loadError:h.loadError};
          mode='ok';
          await h.refresh();await settle();
          return {failed,retried:{error:h.historyError,history:h.history,historyLoading:h.historyLoading,
            loaded:!!h.m,names:h.m?h.m.skills.map(s=>s.name):[]},historyCalls};
        """)
        self.assertEqual(out["failed"]["error"], "History read failed")
        self.assertEqual(out["failed"]["history"], [])
        self.assertFalse(out["failed"]["historyLoading"])
        self.assertTrue(out["failed"]["loaded"])
        self.assertEqual(out["failed"]["names"], ["alpha"])
        self.assertEqual(out["failed"]["loadError"], "")
        self.assertEqual(out["retried"]["error"], "")
        self.assertEqual(out["retried"]["history"], [{
            "id": 9, "name": "beta", "action": "edit", "at": "2026-12-21T10:00:00Z"
        }])
        self.assertFalse(out["retried"]["historyLoading"])
        self.assertEqual(out["retried"]["names"], ["alpha"])
        self.assertEqual(out["historyCalls"], 2)

    def test_overlapping_refreshes_answer_in_the_wrong_order(self):
        out = run_node(r"""
          const pending=[];
          handler=url=>{
            if(url==='/api/history?limit=8')return new Promise((resolve,reject)=>pending.push({resolve,reject}));
            if(url==='/api/scopes')return scopes;
            if(url.startsWith('/api/skills?'))return [rec('alpha')];
            return [];
          };
          const h=loadApp();
          const first=h.refresh();await settle();
          const second=h.refresh();await settle();
          const whileBothPending={historyLoading:h.historyLoading,history:h.history,error:h.historyError,requests:pending.length};
          pending[0].resolve([{id:'old',name:'stale',action:'edit',at:'2026-12-21T09:00:00Z'}]);
          await settle();
          const afterOld={history:h.history,error:h.historyError,historyLoading:h.historyLoading};
          pending[1].resolve([{id:'new',name:'fresh',action:'edit',at:'2026-12-21T10:00:00Z'}]);
          await settle();await Promise.all([first,second]);
          const afterNew={history:h.history,error:h.historyError,historyLoading:h.historyLoading};
          return {whileBothPending,afterOld,afterNew};
        """)
        self.assertEqual(out["whileBothPending"], {"historyLoading": True, "history": [], "error": "", "requests": 2})
        self.assertEqual(out["afterOld"],
                         {"history": [], "error": "", "historyLoading": True})
        self.assertEqual(out["afterNew"]["history"][0]["name"], "fresh")
        self.assertEqual(out["afterNew"]["error"], "")
        self.assertFalse(out["afterNew"]["historyLoading"])

    def test_late_history_error_from_an_older_refresh_is_ignored(self):
        out = run_node(r"""
          const pending=[];
          handler=url=>{
            if(url==='/api/history?limit=8')return new Promise((resolve,reject)=>pending.push({resolve,reject}));
            if(url==='/api/scopes')return scopes;
            if(url.startsWith('/api/skills?'))return [rec('alpha')];
            return [];
          };
          const h=loadApp();
          const first=h.refresh();const second=h.refresh();await settle();
          pending[1].resolve([{id:'current',name:'current',action:'edit',at:'2026-12-21T10:00:00Z'}]);
          await settle();await second;
          pending[0].reject(new Error('history old failure'));
          await settle();await first;
          return {history:h.history,error:h.historyError,historyLoading:h.historyLoading};
        """)
        self.assertEqual(out["history"][0]["name"], "current")
        self.assertEqual(out["error"], "")
        self.assertFalse(out["historyLoading"])

    def test_history_is_requested_in_parallel_with_the_table_reads(self):
        out = run_node(r"""
          const pending={};
          handler=url=>new Promise((resolve,reject)=>{pending[url]={resolve,reject};});
          const h=loadApp();
          const request=h.refresh();
          const immediately=calls.map(c=>c.url);
          pending['/api/scopes'].resolve(scopes);
          pending['/api/skills?scope=all&body=0&slim=1'].resolve([rec('alpha')]);
          await settle();
          const tableReady={loaded:!!h.m,names:h.m?h.m.skills.map(s=>s.name):[],loading:h.loading,
            historyLoading:h.historyLoading};
          pending['/api/history?limit=8'].resolve([]);
          await request;
          return {immediately,tableReady};
        """)
        self.assertIn("/api/history?limit=8", out["immediately"])
        self.assertIn("/api/scopes", out["immediately"])
        self.assertIn("/api/skills?scope=all&body=0&slim=1", out["immediately"])
        self.assertEqual(out["tableReady"], {
            "loaded": True, "names": ["alpha"], "loading": False, "historyLoading": True
        })

    def test_observe_early_return_keeps_old_state_and_does_not_apply_history(self):
        out = run_node(r"""
          let mode='setup';
          let pendingHistory=null;
          handler=url=>{
            if(url==='/api/history?limit=8'){
              if(mode==='setup')return [{id:'prior',name:'alpha',action:'edit',at:'2026-12-21T08:00:00Z'}];
              return new Promise((resolve,reject)=>{pendingHistory={resolve,reject};});
            }
            if(url==='/api/scopes')return scopes;
            if(url.startsWith('/api/skills?')){
              if(mode==='setup')return [rec('alpha',{content_hash:'h1'})];
              return [rec('alpha',{content_hash:'h2'})];
            }
            return [];
          };
          const h=loadApp();
          await h.refresh();await settle();
          const before={history:h.history.slice(),checked:h.checkedAt,hash:h.records[0].content_hash};
          mode='observe';calls.length=0;
          const result=await h.refresh({observe:true});
          await settle();
          const early={result:result===undefined?'undefined':result,diskChanges:h.diskChanges.slice(),checkedSame:h.checkedAt===before.checked,
            hashSame:h.records[0].content_hash===before.hash,history:h.history,
            historyLoading:h.historyLoading,historyRequested:calls.some(c=>c.url==='/api/history?limit=8')};
          pendingHistory.resolve([{id:'late',name:'alpha',action:'edit',at:'2026-12-21T12:00:00Z'}]);
          await settle();
          return {before,early,after:{history:h.history,historyError:h.historyError,historyLoading:h.historyLoading}};
        """)
        self.assertEqual(out["early"]["result"], "undefined")
        self.assertEqual(out["early"]["diskChanges"], ["alpha"])
        self.assertTrue(out["early"]["checkedSame"])
        self.assertTrue(out["early"]["hashSame"])
        self.assertEqual(out["early"]["history"], out["before"]["history"])
        self.assertFalse(out["early"]["historyLoading"])
        self.assertTrue(out["early"]["historyRequested"])
        self.assertEqual(out["after"]["history"], out["before"]["history"])
        self.assertEqual(out["after"]["historyError"], "")
        self.assertFalse(out["after"]["historyLoading"])

    def test_recent_changes_card_reports_loading_before_empty(self):
        out = run_node(r"""
          loadApp();
          const computed=ctx.appDef.computed.recoveryRecent;
          const call=state=>computed.call(Object.assign({formatLocale:'en-US',history:[],historyError:'',historyLoading:false},state));
          const recent={id:'r1',name:'a',action:'edit',at:new Date().toISOString()};
          const old={id:'r2',name:'a',action:'edit',at:'2020-01-01T00:00:00Z'};
          return {
            loading:call({historyLoading:true}),
            empty:call({}),
            failed:call({historyLoading:true,historyError:'History read failed'}),
            oldWhileLoading:call({historyLoading:true,history:[old]}),
            recentWhileLoading:call({historyLoading:true,history:[recent]}).map(row=>row.text),
            recentLoaded:call({history:[recent]}).map(row=>row.text),
          };
        """)
        self.assertEqual(out["loading"], [{"id": "history-loading", "text": "Reading recent changes…", "when": ""}])
        self.assertEqual(out["empty"], [])
        self.assertEqual(out["failed"], [])
        self.assertEqual(out["oldWhileLoading"], [{"id": "history-loading", "text": "Reading recent changes…", "when": ""}])
        self.assertEqual(out["recentWhileLoading"], ["Edited · a"])
        self.assertEqual(out["recentLoaded"], ["Edited · a"])


if __name__ == "__main__":
    unittest.main()
