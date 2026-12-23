"""Behavior checks for recovering a failed New skill destination."""

import isolate_home  # noqa: F401  (first: a throwaway home folder)
import json
from pathlib import Path
import shutil
import subprocess
import unittest


ROOT = Path(__file__).resolve().parent.parent


@unittest.skipUnless(shutil.which("node"), "Node is required")
class NewSkillRetryTests(unittest.TestCase):
    def test_changed_folder_requires_fresh_matching_absence(self):
        script = r"""
const fs = require('fs'), vm = require('vm');
let component, reply, calls = [];
const ctx = {window: {
  Sneck: {register(fn) { fn({component(name, value) { component = value; }}); }},
  SkillManagerDomain: {enc: encodeURIComponent, api: async (url, opts) => { calls.push({url, opts}); return reply; }},
  SkillsV2Model: {validName: () => true, shortPath: v => v, stripFrontmatter: v => v},
}, document: {activeElement: null}, console};
vm.runInNewContext(fs.readFileSync('sneck/webui/screen-new.js', 'utf8'), ctx);
function mount() {
  const h = Object.assign(component.data(), {agents: [{id:'codex', path:'/new'}],
    scopes: [{id:'codex', path:'/new'}], records: [], loading:false, inventoryError:'',
    refreshInventory: async () => true, friendly: s => s, $refs:{name:{}}, $nextTick: async () => {}});
  h.form.name = 'sample'; h.selected = ['codex'];
  h.outcomes.set('sample', new Map([['codex', {error:'lost response', path:'/old'}]]));
  for (const [name, fn] of Object.entries(component.methods)) h[name] = fn.bind(h);
  for (const [name, fn] of Object.entries(component.computed)) Object.defineProperty(h, name, {get: () => fn.call(h)});
  return h;
}
(async () => {
  const occupied = mount(); reply = {path:'/new', occupied:true};
  await occupied.checkFailedPlaces();
  const occupiedResult = occupied.results.get('codex');
  reply = {path:'/new', occupied:false};
  await occupied.checkFailedPlaces();
  const mismatch = mount(); reply = {path:'/old', occupied:false};
  await mismatch.checkFailedPlaces();
  return {calls, occupiedResult, selected:occupied.selected, available:occupied.targets.length,
          mismatch: mismatch.results.get('codex'), mismatchTargets:mismatch.targets.length};
})().then(value => console.log(JSON.stringify(value))).catch(error => {console.error(error); process.exit(1);});
"""
        result = subprocess.run(["node", "-e", script], cwd=ROOT, text=True,
                                capture_output=True, check=True)
        actual = json.loads(result.stdout)
        self.assertEqual(len(actual["calls"]), 3)
        self.assertTrue(all(call["opts"]["fresh"] for call in actual["calls"]))
        self.assertEqual(actual["occupiedResult"], {"occupied": True, "path": "/new"})
        self.assertEqual(actual["selected"], ["codex"])
        self.assertEqual(actual["available"], 1)
        self.assertEqual(actual["mismatch"]["path"], "/old")
        self.assertEqual(actual["mismatchTargets"], 0)

    def test_removed_failed_agent_can_be_retried_and_rechecked_if_restored(self):
        script = r"""
const fs = require('fs'), vm = require('vm');
let component, calls = [], pendingRead = null, readReply = {path:"/old", occupied:false};
const ctx = {window: {
  Sneck: {register(fn) { fn({component(name, value) { component = value; }}); }},
  SkillManagerDomain: {enc: encodeURIComponent, api: async (url, opts) => {
    calls.push({url, opts});
    return url.includes('view=create-place') ? (pendingRead || readReply) : {name:'sample'};
  }},
  SkillsV2Model: {validName: () => true, homePath: v => v, stripFrontmatter: v => v, textLength: v => v.length, MAX_DESCRIPTION:1024},
}, document: {activeElement: null}, console};
vm.runInNewContext(fs.readFileSync('sneck/webui/screen-new.js', 'utf8'), ctx);
function mount() {
  const h = Object.assign(component.data(), {agents:[{id:'gone',path:'/old'},{id:'other',path:'/other'}],
    scopes:[{id:'gone',path:'/old'},{id:'other',path:'/other'}], records:[], loading:false, inventoryError:'',
    refreshInventory:async () => { h.agents = [{id:'other',path:'/other'}]; h.scopes = [{id:'gone',path:'/old',exists:false,availability:'missing'},{id:'other',path:'/other'}]; return true; },
    friendly:s => s, $refs:{name:{}}, $nextTick:async () => {}, $emit:() => {}});
  h.form.name='sample'; h.form.description='A description'; h.selected=['gone','other'];
  h.outcomes.set('sample',new Map([['gone',{error:'lost response',path:'/old'}]]));
  for (const [name, fn] of Object.entries(component.methods)) h[name]=fn.bind(h);
  for (const [name, fn] of Object.entries(component.computed)) Object.defineProperty(h,name,{get:()=>fn.call(h)});
  h.preview={key:h.payloadKey};
  return h;
}
(async () => {
  const unavailable=mount(); unavailable.refreshInventory=async()=>false; await unavailable.checkFailedPlaces();
  const failedRefresh={blocked:unavailable.hasFailedPlaces, outcome:unavailable.results.get('gone')};
  const readonly=mount(); readonly.refreshInventory=async()=>{readonly.agents=readonly.agents.filter(a=>a.id!=='gone'); return true};
  await readonly.checkFailedPlaces(); const stillUnavailable=readonly.hasFailedPlaces && !!readonly.results.get('gone').error;
  const unknown=mount(); unknown.refreshInventory=async()=>{unknown.agents=unknown.agents.filter(a=>a.id!=='gone'); unknown.scopes[0]={id:'gone',path:'/old',exists:false}; return true};
  await unknown.checkFailedPlaces(); const unknownBlocked=unknown.hasFailedPlaces && !!unknown.results.get('gone').error;
  const h=mount(); await h.checkFailedPlaces();
  const removed={blocked:h.hasFailedPlaces, warning:h.removedPlaces, status:h.submitError, targets:h.targets.map(p=>p.id)};
  await h.create(); const finished=h.finished;
  const restored=mount(); await restored.checkFailedPlaces();
  restored.agents.push({id:'gone',path:'/old'}); restored.scopes=restored.scopes.filter(s=>s.id!=='gone'); restored.scopes.push({id:'gone',path:'/old'});
  restored.refreshInventory=async()=>true;
  const blockedOnReturn=restored.hasFailedPlaces;
  await restored.checkFailedPlaces();
  const changed=mount(); await changed.checkFailedPlaces();
  changed.agents.push({id:'gone',path:'/new'}); changed.scopes=[{id:'gone',path:'/new'}];
  changed.refreshInventory=async()=>true; await changed.checkFailedPlaces();
  const changedMismatch=changed.hasFailedPlaces;
  readReply={path:'/new',occupied:false}; await changed.checkFailedPlaces();
  const changedResult={blocked:changed.hasFailedPlaces, warning:changed.removedPlaces, outcome:changed.results.has('gone')};
  const occupied=mount(); await occupied.checkFailedPlaces();
  occupied.agents.push({id:'gone',path:'/old'}); occupied.scopes=occupied.scopes.filter(s=>s.id!=='gone'); occupied.scopes.push({id:'gone',path:'/old'}); occupied.refreshInventory=async()=>true;
  readReply={path:'/old',occupied:true}; await occupied.checkFailedPlaces();
  const occupiedResult={outcome:occupied.results.get('gone'),targets:occupied.targets.map(p=>p.id),warning:occupied.removedPlaces};
  const racing=mount(); racing.refreshInventory=async()=>true;
  let release; pendingRead=new Promise(resolve=>{release=resolve});
  const check=racing.checkFailedPlaces(); await new Promise(resolve=>setImmediate(resolve));
  racing.agents[0].path='/new'; racing.scopes[0].path='/new';
  release({path:'/old',occupied:false}); await check; pendingRead=null;
  const stale={blocked:racing.hasFailedPlaces,outcome:racing.results.get('gone'),targets:racing.targets.map(p=>p.id)};
  console.log(JSON.stringify({failedRefresh,stillUnavailable,unknownBlocked,removed,finished,blockedOnReturn,afterReturn:restored.results.has('gone'),changedMismatch,changedResult,occupiedResult,stale,calls}));
})().catch(e=>{console.error(e);process.exit(1)});
"""
        result = subprocess.run(["node", "-e", script], cwd=ROOT, text=True,
                                capture_output=True, check=True)
        actual = json.loads(result.stdout)
        self.assertTrue(actual["stillUnavailable"])
        self.assertTrue(actual["unknownBlocked"])
        self.assertTrue(actual["failedRefresh"]["blocked"])
        self.assertEqual(actual["failedRefresh"]["outcome"]["path"], "/old")
        self.assertFalse(actual["removed"]["blocked"])
        self.assertEqual(actual["removed"]["warning"][0]["path"], "/old")
        self.assertFalse(actual["removed"]["status"])
        self.assertEqual(actual["removed"]["targets"], ["other"])
        self.assertTrue(actual["finished"])
        self.assertTrue(actual["blockedOnReturn"])
        self.assertFalse(actual["afterReturn"])
        self.assertEqual(actual["changedResult"]["warning"][0]["path"], "/old")
        self.assertTrue(actual["changedMismatch"])
        self.assertFalse(actual["changedResult"]["blocked"])
        self.assertFalse(actual["changedResult"]["outcome"])
        self.assertTrue(actual["stale"]["blocked"])
        self.assertEqual(actual["stale"]["outcome"]["path"], "/old")
        self.assertNotIn("gone", actual["stale"]["targets"])
        self.assertTrue(actual["occupiedResult"]["outcome"]["occupied"])
        self.assertNotIn("gone", actual["occupiedResult"]["targets"])
        self.assertEqual(actual["occupiedResult"]["warning"][0]["path"], "/old")
