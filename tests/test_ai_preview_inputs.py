"""Configured-model previews must match the inputs that will be sent."""
import isolate_home  # noqa: F401  (first: a throwaway home folder)
import shutil
import subprocess
import unittest
from pathlib import Path

SCRIPT = r"""
const fs=require('fs'),vm=require('vm'),assert=require('assert');
let calls=[], release;
const components={},ctx={components,window:{Sneck:{register:(fn)=>fn({component:(name,def)=>{components[name]=def}})},SkillManagerDomain:{api:(url,opts)=>{calls.push({url,body:JSON.parse(opts.body)});return new Promise(r=>release=r);}}},console};
vm.createContext(ctx);{const d=ctx.window.SkillManagerDomain;d.enc=encodeURIComponent;d.post=(u,b)=>d.api(u,{method:'POST',body:b===undefined?undefined:JSON.stringify(b)});}vm.runInContext(fs.readFileSync(require('path').join(require('path').dirname(process.argv[1]),'preferences.js'),'utf8'),ctx);vm.runInContext(fs.readFileSync(require('path').join(require('path').dirname(process.argv[1]),'ai-request.js'),'utf8'),ctx);vm.runInContext(fs.readFileSync(process.argv[1],'utf8'),ctx);
const c=ctx.components['ai-center'];
const h=Object.assign(c.data(),{settings:{provider:'stub',model:'fixture',base_url:'fixture'},scope:'codex',evalName:'one',improveName:'one',chosen:['one']});
for(const [n,f] of Object.entries(c.methods))h[n]=f.bind(h);
for(const [n,f] of Object.entries(c.computed))Object.defineProperty(h,n,{get:f.bind(h)});
h.load=()=>{};
h.records=[{scope:'codex',name:'valid'},{scope:'codex',name:'.system',addressable:false},{scope:'codex',name:'broken',malformed:true},{scope:'codex',name:'manual',frontmatter_extensions:{'disable-model-invocation':true}},{scope:'other',name:'elsewhere'},{scope:'codex',name:'valid'}];
assert.deepStrictEqual(Array.from(h.pickable),['valid']);
(async()=>{
 for(const [page,id,field,change] of [
  ['ai-trigger','trigger','estimate',()=>h.chosen.push('two')],
  ['ai-evals','evals','evalEstimate',()=>h.evalMax++],
  ['ai-budget','budget','budgetEstimate',()=>h.budgetMax++],
  ['ai-overlap','overlap','overlapEstimate',()=>h.pairs.push(['one','two'])],
  ['ai-improve','improve','improveEstimate',()=>h.improveName=h.improveName==='one'?'two':'one'],
  ['ai-conflicts','conflicts','conflictsEstimate',()=>h.conflictsVotes++],
 ]) {
  h.page=page; let pending=h.preview(id); assert.strictEqual(calls.at(-1).body.estimate,true);
  release({run:{},egress:[]}); await pending; assert(h.previewCurrent(id));
  const count=calls.length; change(); assert(!h.previewCurrent(id));
  await h.send(id); assert.strictEqual(calls.length,count);
  pending=h.preview(id); change(); release({run:{},egress:[]}); await pending;
  assert.strictEqual(h[field],null, page+' accepted a stale preview response');
 }
})().then(() => console.log('Assertions completed')).catch(e=>{console.error(e);process.exitCode=1});
"""

@unittest.skipUnless(shutil.which("node"), "node is required")
class AiPreviewInputTests(unittest.TestCase):
    def test_changed_inputs_cannot_use_a_stale_preview(self):
        script = Path(__file__).resolve().parent.parent / "sneck/webui/ai-center.js"
        result = subprocess.run(["node", "-e", SCRIPT, str(script)], check=True,
                                capture_output=True, text=True, timeout=20)
        self.assertIn("Assertions completed", result.stdout.splitlines())
