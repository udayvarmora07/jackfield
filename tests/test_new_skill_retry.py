"""Behavior checks for recovering a failed New skill destination."""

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
  Jackfield: {register(fn) { fn({component(name, value) { component = value; }}); }},
  SkillManagerDomain: {enc: encodeURIComponent, api: async (url, opts) => { calls.push({url, opts}); return reply; }},
  SkillsV2Model: {validName: () => true, shortPath: v => v, stripFrontmatter: v => v},
}, document: {activeElement: null}, console};
vm.runInNewContext(fs.readFileSync('skillsmgr/webui/screen-new.js', 'utf8'), ctx);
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
