"""Deferred (lazy) frontend scripts: the Skills table starts without them."""

from __future__ import annotations

import isolate_home  # noqa: F401  (first: a throwaway home folder)
import json
import re
import shutil
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WEBUI = ROOT / "sneck" / "webui"
NODE = shutil.which("node") is not None


def _node(body: str):
    script = (
        "const fs=require('fs'),vm=require('vm');"
        "const webui=" + json.dumps(str(WEBUI)) + ";"
        "const ctx={window:{},Vue:{markRaw:x=>x},console};"
        "ctx.window.SkillManagerDomain={api:async()=>[],post:async()=>{},batchPlan:async()=>{}};"
        "ctx.window.SkillsV2Model={};"
        "vm.createContext(ctx);"
        "for(const file of ['state.js','lazy.js'])"
        "  vm.runInContext(fs.readFileSync(webui+'/'+file,'utf8'),ctx,{filename:file});"
        "const out=(function(){" + body + "})();"
        "Promise.resolve(out).then(value=>console.log(JSON.stringify(value)))"
        ".catch(error=>{console.error(error);process.exit(1);});"
    )
    res = subprocess.run(["node", "-e", script], capture_output=True, encoding="utf-8", cwd=str(ROOT))
    if res.returncode:
        raise AssertionError(f"Node helper failed: {res.stderr}")
    return json.loads(res.stdout)


class DeferredScriptManifestTests(unittest.TestCase):
    @unittest.skipUnless(NODE, "node is required")
    def test_manifest_is_complete_and_orders_dependencies_first(self):
        out = _node("""
        const lazy=ctx.window.Sneck.lazy;
        const registered=[];
        ctx.window.Sneck.install({component:(name)=>registered.push(name)});
        return {
          scripts:Object.keys(lazy.scripts).sort(),
          components:lazy.components,
          registered:registered.sort(),
          late:(()=>{let ran=false;ctx.window.Sneck.register(()=>{ran=true;});return ran;})(),
        };
        """)
        static = {path.name for path in WEBUI.glob("*.js")} - {
            name for name in re.findall(r'<script src="([^"]+)"', (WEBUI / "index.html").read_text(encoding="utf-8"))
            if not name.startswith("static/")
        }
        self.assertEqual(sorted(out["scripts"]), sorted(static))
        # Every component a deferred file registers is listed and starts as a shell.
        self.assertEqual(sorted(out["registered"]), sorted(out["components"]))
        for name, files in out["components"].items():
            self.assertIn(name, out["registered"])
            self.assertTrue(files and files[-1].endswith(".js"))
        # Dependencies come first, and a component's own file is last.
        self.assertEqual(out["components"]["jf-ai-panel"],
                         ["ai-request.js", "ai-review-tools.js", "ai-center.js", "ai-panel.js"])
        self.assertEqual(out["components"]["ai-center"],
                         ["ai-request.js", "ai-review-tools.js", "ai-center.js"])
        self.assertEqual(out["components"]["ai-diagnostic"], ["ai-request.js", "ai-diagnostic.js"])
        self.assertEqual(out["components"]["tool-center"], ["tool-center.js"])
        self.assertTrue(out["late"], "scripts loaded after install register on the running app")

    @unittest.skipUnless(NODE, "node is required")
    def test_late_registration_keeps_the_stable_shell(self):
        # The shell must stay in the app registry: replacing it with the real
        # component would remount (and reset) it when a parent re-renders.
        out = _node("""
        const registry={};
        const app={component(name, definition){
          if(definition===undefined) return registry[name];
          registry[name]=definition; return app;
        }};
        ctx.window.Sneck.install(app);
        const shell=registry['ai-center'];
        let real;
        ctx.window.Sneck.register(a=>a.component('ai-center', real={template:'<div>real</div>'}));
        return {same:registry['ai-center']===shell, hasRealShell:!!shell, other:!!registry['tool-center'], real:!!real};
        """)
        self.assertTrue(out["same"], "a deferred component's shell stays in the global registry")
        self.assertEqual((out["hasRealShell"], out["other"], out["real"]), (True, True, True))

    @unittest.skipUnless(NODE, "node is required")
    def test_every_deferred_component_matches_the_real_registration(self):
        out = _node("""
        const lazy=ctx.window.Sneck.lazy;
        const fs=require('fs');
        const real={};
        for(const [file,names] of Object.entries(lazy.scripts)) {
          const source=fs.readFileSync(webui+'/'+file,'utf8');
          real[file]=[...source.matchAll(/app\\.component\\("([^"]+)"/g)].map(m=>m[1]);
        }
        return {real,scripts:lazy.scripts};
        """)
        for file, names in out["scripts"].items():
            self.assertEqual(sorted(out["real"][file]), sorted(names),
                             f"{file} registers exactly the components lazy.js waits for")
            self.assertTrue((WEBUI / file).is_file(), file)

    def test_skills_screen_templates_do_not_use_deferred_components(self):
        source = (WEBUI / "screen-skills.js").read_text(encoding="utf-8")
        for tag in ("tool-center", "ai-center", "ai-confirm", "ai-copy-brief", "trial-stats",
                    "ai-compare", "ai-briefing", "ai-diagnostic", "library-tools",
                    "jf-ai-panel", "jf-advanced-screen"):
            self.assertNotRegex(source, rf"<{tag}\b", tag)
