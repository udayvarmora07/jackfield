"""Every AI panel sends only what it previewed, once, and only with its plan."""
import isolate_home  # noqa: F401  (first: a throwaway home folder)
import shutil
import subprocess
import unittest
from pathlib import Path

SCRIPT = r"""
const fs=require('fs'),vm=require('vm'),assert=require('assert');
let calls=[], pending=[];
const components={},ctx={components,window:{Sneck:{register:(fn)=>fn({component:(name,def)=>{components[name]=def}})},SkillManagerDomain:{api:(url,opts)=>{calls.push({url,method:opts.method,body:opts.body&&JSON.parse(opts.body)});return new Promise(r=>pending.push(r));}}},console};
vm.createContext(ctx);{const d=ctx.window.SkillManagerDomain;d.enc=encodeURIComponent;d.post=(u,b)=>d.api(u,{method:'POST',body:b===undefined?undefined:JSON.stringify(b)});d.discardReview=id=>d.api('/api/source-updates/reviews/'+d.enc(id),{method:'DELETE'});}
vm.runInContext(fs.readFileSync(require('path').join(require('path').dirname(process.argv[1]),'preferences.js'),'utf8'),ctx);vm.runInContext(fs.readFileSync(require('path').join(require('path').dirname(process.argv[1]),'ai-request.js'),'utf8'),ctx);vm.runInContext(fs.readFileSync(process.argv[1],'utf8'),ctx);
const lines=(egress)=>ctx.components['ai-confirm'].computed.egressLines.call({estimate:{egress}});
assert.deepStrictEqual(Array.from(lines(['first','second'])), ['first','second']);
assert.deepStrictEqual(Array.from(lines('single')), ['single']);
assert.deepStrictEqual(Array.from(lines(null)), []);
const c=ctx.components['ai-center'];
const h=Object.assign(c.data(),{settings:{provider:'stub',model:'m',base_url:'u'},configured:true,scope:'codex',question:'q',askScope:'all',conciseScope:'codex',conciseName:'one',conciseTargetKey:'k',conciseTarget:{path:'/p'},conflictsScope:'global'});
for(const [n,f] of Object.entries(c.methods))h[n]=f.bind(h);
h.load=()=>{};h.loadRuns=()=>{};
const answer=async(value)=>{await Promise.resolve();pending.shift()(value);};
(async()=>{
 // plan panel: the send carries the plan and the same inputs; a preview without a plan cannot be sent
 h.page='ai-ask';
 let p=h.preview('ask'); assert.strictEqual(calls.at(-1).body.estimate,true);
 let p2=h.preview('ask'); assert.strictEqual(calls.length,1,'a second click while busy is ignored'); await p2;
 await answer({plan:'abc',egress:[]}); await p;
 p=h.send('ask'); assert.deepStrictEqual(calls.at(-1).body,{question:'q',scope:'all',reviewed:true,estimate:false,plan:'abc'});
 await answer({answer:'x'}); await p; assert.strictEqual(h.asked.answer,'x');
 // a changed question, or a changed model connection, voids the preview
 h.question='q2'; const n=calls.length; await h.send('ask'); assert.strictEqual(calls.length,n); h.question='q';
 assert.ok(h.previewCurrent('ask')); h.settings={provider:'stub',model:'other',base_url:'u'}; assert.ok(!h.previewCurrent('ask')); h.settings={provider:'stub',model:'m',base_url:'u'};
 // cancel voids the preview and a late answer is dropped
 h.asked=null; p=h.preview('ask'); h.cancel('ask'); await answer({plan:'late',egress:[]}); await p; assert.strictEqual(h.askEstimate,null);
 // panels without a plan send none
 h.page='ai-evals'; h.evalName='one'; p=h.preview('evals'); await answer({run:{},egress:[]}); await p;
 p=h.send('evals'); assert.ok(!('plan' in calls.at(-1).body)); await answer({ok:1}); await p; assert.deepStrictEqual(h.evalResult,{ok:1});
 // an answer for inputs that changed while it ran is thrown away, and its review is cancelled
 h.page='ai-concise'; p=h.preview('concise'); await answer({status:'estimate',plan:'c',egress:[]}); await p;
 p=h.send('concise'); h.conciseTarget={path:'/other'}; h.conciseTargetKey='k2';
 const before=calls.length; await answer({status:'review-required',review:{review_id:'r1',review_state:'pending'}}); await new Promise((r)=>setTimeout(r));
 assert.strictEqual(calls.length,before+1); assert.strictEqual(calls.at(-1).method,'DELETE'); await answer({}); await p;
 assert.strictEqual(h.conciseResult,null);
})().then(() => console.log('Assertions completed')).catch(e=>{console.error(e);process.exitCode=1});
"""


@unittest.skipUnless(shutil.which("node"), "node is required")
class AiPanelFlowTests(unittest.TestCase):
    def test_send_matches_preview(self):
        script = Path(__file__).resolve().parent.parent / "sneck/webui/ai-center.js"
        out = subprocess.run(["node", "-e", SCRIPT, str(script)], capture_output=True, text=True, timeout=20)
        self.assertEqual(out.returncode, 0, out.stderr)
        # Node exits 0 when an awaited promise never settles, skipping the later assertions.
        self.assertIn("Assertions completed", out.stdout.splitlines())
