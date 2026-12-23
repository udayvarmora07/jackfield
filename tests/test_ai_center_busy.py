"""AI Center keeps paid model calls disabled until every guarded request finishes."""

from __future__ import annotations

import isolate_home  # noqa: F401  (first: a throwaway home folder)
import json
import shutil
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
V2 = ROOT / "sneck" / "webui"

SCRIPT = r"""
const fs=require('fs'),vm=require('vm');
const components={},ctx={components,window:{Sneck:{register:(fn)=>fn({component:(name,def)=>{components[name]=def}})},SkillManagerDomain:{api:async()=>({})}},console};
vm.createContext(ctx);{const d=ctx.window.SkillManagerDomain;d.enc=encodeURIComponent;d.post=(u,b)=>d.api(u,{method:'POST',body:b===undefined?undefined:JSON.stringify(b)});}
vm.runInContext(fs.readFileSync(require('path').join(require('path').dirname(process.argv[1]),'preferences.js'),'utf8'),ctx);vm.runInContext(fs.readFileSync(require('path').join(require('path').dirname(process.argv[1]),'ai-request.js'),'utf8'),ctx);
vm.runInContext(fs.readFileSync(process.argv[1],'utf8'),ctx);
const c=ctx.components['ai-center'];
const h=Object.assign(c.data(),{});
for(const [n,f] of Object.entries(c.methods))h[n]=f.bind(h);
(async()=>{
  const seen=[];let releaseA,releaseB;
  const a=h.guard(()=>new Promise(r=>releaseA=r));
  const b=h.guard(()=>new Promise(r=>releaseB=r));
  seen.push(h.busy);
  releaseA('a');await a;seen.push(h.busy);
  releaseB('b');await b;seen.push(h.busy);
  console.log(JSON.stringify(seen));
})();
"""


@unittest.skipUnless(shutil.which("node"), "node is required for frontend behaviour tests")
class AiCenterBusyTests(unittest.TestCase):
    def test_busy_stays_true_until_every_guarded_request_finishes(self):
        out = subprocess.run(["node", "-e", SCRIPT, str(V2 / "ai-center.js")],
                             capture_output=True, text=True, check=True).stdout
        self.assertEqual(json.loads(out), [True, True, False])

    def test_budget_save_requires_and_sends_observed_file_version(self):
        script = SCRIPT[:SCRIPT.index("(async()=>{")] + r'''
let calls=[];
ctx.confirm=()=>true;
ctx.window.SkillManagerDomain.api=async (url, opts)=>{calls.push({url,body:JSON.parse(opts.body)});return {changed:true}};
// ai-center captures api at load time, so load it again with the recording function.
vm.runInContext(fs.readFileSync(process.argv[1],'utf8'),ctx);
const component=ctx.components['ai-center'], view=Object.assign(component.data(),{budget:{scope:'claude-code'},$emit:()=>{}});
for(const [n,f] of Object.entries(component.methods))view[n]=f.bind(view);
(async()=>{
  await view.applyShort({name:'example',proposed:'short'});
  const expected={path:'/tmp/example',content_hash:'a'.repeat(64)};
  await view.applyShort({name:'example',proposed:'short',expected});
  console.log(JSON.stringify({calls,applied:view.appliedNames}));
})();
'''
        out = subprocess.run(["node", "-e", script, str(V2 / "ai-center.js")],
                             capture_output=True, text=True, check=True).stdout
        result = json.loads(out)
        self.assertEqual(len(result["calls"]), 1)
        self.assertEqual(result["calls"][0]["body"], {
            "description": "short", "expected": {"path": "/tmp/example", "content_hash": "a" * 64}})
        self.assertEqual(result["applied"], ["example"])


if __name__ == "__main__":
    unittest.main()
