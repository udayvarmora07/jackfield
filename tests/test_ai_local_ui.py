"""Local scans and the optional model preview reject stale UI responses."""
import isolate_home  # noqa: F401  (first: a throwaway home folder)
import shutil
import subprocess
import unittest
from pathlib import Path

SCRIPT = r"""
const fs=require('fs'),vm=require('vm'),assert=require('assert');
let calls=[],resolve;
const components={},ctx={components,sessionStorage:{getItem:()=>null,removeItem:()=>{}},window:{Sneck:{register:(fn)=>fn({component:(name,def)=>{components[name]=def}})},SkillManagerDomain:{api:(url,opts)=>{calls.push(JSON.parse(opts.body));return new Promise(r=>resolve=r);}}},console};
vm.createContext(ctx);{const d=ctx.window.SkillManagerDomain;d.enc=encodeURIComponent;d.post=(u,b)=>d.api(u,{method:'POST',body:b===undefined?undefined:JSON.stringify(b)});}vm.runInContext(fs.readFileSync(require('path').join(require('path').dirname(process.argv[1]),'preferences.js'),'utf8'),ctx);vm.runInContext(fs.readFileSync(require('path').join(require('path').dirname(process.argv[1]),'ai-request.js'),'utf8'),ctx);vm.runInContext(fs.readFileSync(process.argv[1],'utf8'),ctx);
const c=ctx.components['ai-center'],h=Object.assign(c.data(),{page:'ai-port',scope:'codex',portName:'example',portTarget:'codex',configured:false});
for(const [n,f] of Object.entries(c.methods))h[n]=f.bind(h);
(async()=>{
 let ticks=[]; h.$nextTick=fn=>ticks.push(fn); h.target={scope:'claude-code',name:'handoff'}; h.takeHandoff(); h.portName=''; ticks.shift()(); assert.strictEqual(h.portName,'handoff'); h.scope='codex'; h.portName='example'; h.target=null;
 let p=h.preview('port',true); assert.strictEqual(calls[0].local_only,true);
 h.portTarget='gemini'; resolve({name:'example',target:'codex',facts:[{}]}); await p; assert.strictEqual(h.ported,null);
 p=h.preview('port',true); resolve({name:'example',target:'gemini',facts:[{}]}); await p; assert.ok(h.ported);
 await h.preview('port'); assert.strictEqual(calls.length,2);
 h.configured=true; p=h.preview('port'); assert.strictEqual(calls[2].estimate,true); assert.strictEqual(calls[2].reviewed,true);
 resolve({scope:'codex',name:'example',target:'gemini',run:{}}); await p; assert.ok(h.portEstimate);
 h.portTarget='codex'; await h.send('port'); assert.strictEqual(calls.length,3);
 h.page='ai-explain'; h.explainName='example'; p=h.preview('explain',true); assert.strictEqual(calls[3].local_only,true);
 h.page='ai-port'; h.clear('explain'); resolve({name:'example',findings:[]}); await p; assert.strictEqual(h.explained,null);
})().then(() => console.log('Assertions completed')).catch(e=>{console.error(e);process.exitCode=1});
"""

@unittest.skipUnless(shutil.which("node"), "node is required")
class LocalUiTests(unittest.TestCase):
    def test_local_and_stale_responses(self):
        path = Path(__file__).resolve().parent.parent / "sneck/webui/ai-center.js"
        result = subprocess.run(["node", "-e", SCRIPT, str(path)], check=True,
                                capture_output=True, text=True, timeout=20)
        self.assertIn("Assertions completed", result.stdout.splitlines())
