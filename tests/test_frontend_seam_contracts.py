"""``domain.js`` owns transport (``api``, request coalescing, non-JSON transfers)
and the observed-state vocabulary. Every check runs the checked-in sources.
"""

from __future__ import annotations

import isolate_home  # noqa: F401  (first: a throwaway home folder)
import json
import re
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DOMAIN_JS = ROOT / "sneck" / "webui" / "domain.js"


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def _node(script: str) -> dict:
    """Run a Node script against the real sources and return parsed JSON."""
    result = subprocess.run(
        ["node", "-e", script],
        capture_output=True, encoding="utf-8", check=True, cwd=str(ROOT),
    )
    return json.loads(result.stdout)


class DomainSeamOwnershipTests(unittest.TestCase):
    """Transport belongs to the domain seam, not the screens."""

    def test_every_script_loads_in_dependency_order_and_only_the_seam_fetches(self):
        webui = DOMAIN_JS.parent
        scripts = [name for name in re.findall(r'<script src="([^"]+)"', _read(webui / "index.html"))
                   if not name.startswith("static/")]
        lazy = re.findall(r'"([^"]+\.js)"\s*:',
                          _read(webui / "lazy.js").split("const SCRIPTS = {", 1)[1].split("};", 1)[0])
        self.assertEqual(scripts[:5], ["preferences.js", "domain.js", "model.js", "state.js", "router.js"])
        self.assertEqual(scripts[-1], "app.js")
        self.assertIn("lazy.js", scripts)
        self.assertTrue(lazy, "lazy.js lists the deferred scripts")
        self.assertFalse(set(scripts) & set(lazy), "a script is either static or deferred, never both")
        self.assertEqual(sorted(scripts + lazy), sorted(path.name for path in webui.glob("*.js")),
                         "every script is loaded by index.html or lazy.js, and every listed script exists")
        for name in scripts + lazy:
            if name != "domain.js":
                self.assertNotRegex(_read(webui / name), r"\bfetch\s*\(", name)


class ObservedStateTests(unittest.TestCase):
    def test_each_record_shape_is_classified_into_one_state(self):
        script = r"""
const fs = require('fs'), vm = require('vm');
const sandbox = { window: {}, document: {} };
vm.runInNewContext(fs.readFileSync('sneck/webui/domain.js', 'utf8'), sandbox);
const D = sandbox.window.SkillManagerDomain;
const records = [
  {name:'a'}, {name:'b', disabled:true}, {name:'c', malformed:true},
  {name:'d', instance_states:['invalid']}, {name:'e', addressable:false},
  {name:'f', instance_states:['unaddressable']}, {name:'g', decode_error:'x'},
];
console.log(JSON.stringify(Object.fromEntries(records.map(r => [r.name, D.observedStateFor(r)]))));
"""
        self.assertEqual(_node(script), {
            "a": "active", "b": "disabled", "c": "malformed", "d": "invalid",
            "e": "unaddressable", "f": "unaddressable", "g": "malformed",
        })


class RequestCoalescingTests(unittest.TestCase):
    """Identical in-flight reads fan in; completed reads are never cached."""

    def test_identical_concurrent_gets_share_one_request(self):
        script = r"""
const fs = require('fs'), vm = require('vm');
let calls = 0;
const sandbox = {
  window: {},
  document: {},
  fetch: async () => { calls += 1; return {ok:true, status:200, headers:{get:()=>'application/json'}, json: async()=>({v: calls})}; },
  setTimeout, clearTimeout,
};
vm.createContext(sandbox);
vm.runInContext(fs.readFileSync('sneck/webui/domain.js', 'utf8'), sandbox);
const api = sandbox.window.SkillManagerDomain.api;
(async () => {
  const [a, b, c] = await Promise.all([api('/api/skills?scope=all'), api('/api/skills?scope=all'), api('/api/skills?scope=all')]);
  const afterFanIn = calls;
  // A later read must re-read: the filesystem stays the source of truth.
  const d = await api('/api/skills?scope=all');
  console.log(JSON.stringify({afterFanIn, afterSequential: calls, sameObject: a === b && b === c, laterValue: d.v}));
})();
"""
        out = _node(script)
        self.assertEqual(out["afterFanIn"], 1, "concurrent identical GETs were not coalesced")
        self.assertEqual(out["afterSequential"], 2, "a completed read must not be cached")
        self.assertTrue(out["sameObject"])

    def test_a_fresh_read_replaces_the_in_flight_one_and_is_not_evicted_by_it(self):
        """An explicit Retry passes ``fresh``: it must not join an earlier read,
        later identical reads join it, and the earlier read's completion must
        not drop it from the table."""
        script = r"""
const fs = require('fs'), vm = require('vm');
const gates = [];
const sandbox = {window:{}, document:{}, setTimeout, clearTimeout,
  fetch: (url, init) => new Promise(res => gates.push({init, res: v => res({ok:true, status:200,
    headers:{get:()=>'application/json'}, json: async()=>({v})})}))};
vm.createContext(sandbox);
vm.runInContext(fs.readFileSync('sneck/webui/domain.js', 'utf8'), sandbox);
const api = sandbox.window.SkillManagerDomain.api;
const tick = () => new Promise(r => setTimeout(r, 0));
(async () => {
  const stale = api('/api/skills/a?scope=codex');
  const fresh = api('/api/skills/a?scope=codex', {fresh: true});
  const joined = api('/api/skills/a?scope=codex');
  await tick();
  const afterRetry = gates.length;
  gates[0].res('stale');
  const staleValue = (await stale).v;
  const lateJoin = api('/api/skills/a?scope=codex');
  await tick();
  const afterStaleSettled = gates.length;
  gates[1].res('fresh');
  const values = [(await fresh).v, (await joined).v, (await lateJoin).v];
  console.log(JSON.stringify({afterRetry, afterStaleSettled, staleValue, values,
    initKeys: gates.map(g => Object.keys(g.init || {}))}));
})();
"""
        out = _node(script)
        self.assertEqual(out["afterRetry"], 2, "a fresh read joined the earlier in-flight read")
        self.assertEqual(out["afterStaleSettled"], 2, "the earlier read's completion evicted the fresh read")
        self.assertEqual(out["staleValue"], "stale")
        self.assertEqual(out["values"], ["fresh", "fresh", "fresh"])
        self.assertTrue(all("fresh" not in keys for keys in out["initKeys"]), "fresh leaked into fetch()")

    def test_different_urls_are_not_coalesced(self):
        script = r"""
const fs = require('fs'), vm = require('vm');
let calls = 0;
const sandbox = {window:{}, document:{}, setTimeout, clearTimeout,
  fetch: async () => { calls += 1; return {ok:true, status:200, headers:{get:()=>'application/json'}, json: async()=>({v:calls})}; }};
vm.createContext(sandbox);
vm.runInContext(fs.readFileSync('sneck/webui/domain.js', 'utf8'), sandbox);
const api = sandbox.window.SkillManagerDomain.api;
(async () => {
  await Promise.all([api('/api/skills?scope=all'), api('/api/skills?scope=agents'), api('/api/trash')]);
  console.log(JSON.stringify({calls}));
})();
"""
        self.assertEqual(_node(script)["calls"], 3)

    def test_mutations_are_never_coalesced(self):
        """Two POSTs are two mutations; sharing one would drop an operation."""
        script = r"""
const fs = require('fs'), vm = require('vm');
let calls = 0;
const sandbox = {window:{}, document:{}, setTimeout, clearTimeout,
  fetch: async () => { calls += 1; return {ok:true, status:200, headers:{get:()=>'application/json'}, json: async()=>({v:calls})}; }};
vm.createContext(sandbox);
vm.runInContext(fs.readFileSync('sneck/webui/domain.js', 'utf8'), sandbox);
const api = sandbox.window.SkillManagerDomain.api;
(async () => {
  const opts = {method: 'POST', headers: {'Content-Type': 'application/json'}, body: '{}'};
  await Promise.all([api('/api/skills/x/disable', opts), api('/api/skills/x/disable', opts)]);
  console.log(JSON.stringify({calls}));
})();
"""
        self.assertEqual(_node(script)["calls"], 2)

    def test_a_failed_read_is_not_left_in_the_in_flight_table(self):
        """A rejected read must not poison the next attempt."""
        script = r"""
const fs = require('fs'), vm = require('vm');
let calls = 0;
const sandbox = {window:{}, document:{}, setTimeout, clearTimeout,
  fetch: async () => { calls += 1; const n = calls;
    return {ok:false, status:500, headers:{get:()=>'application/json'}, json: async()=>({error:'boom '+n})}; }};
vm.createContext(sandbox);
vm.runInContext(fs.readFileSync('sneck/webui/domain.js', 'utf8'), sandbox);
const api = sandbox.window.SkillManagerDomain.api;
(async () => {
  const errs = [];
  for (let i = 0; i < 2; i += 1) {
    try { await api('/api/skills?scope=all'); } catch (e) { errs.push(e.message); }
  }
  console.log(JSON.stringify({calls, errs}));
})();
"""
        out = _node(script)
        self.assertEqual(out["calls"], 2, "the failed read was cached and reused")
        self.assertEqual(out["errs"], ["boom 1", "boom 2"])



class TransportSeamBehaviourTests(unittest.TestCase):
    """The non-JSON transfers keep the seam's error contract."""

    def test_api_blob_carries_the_server_filename(self):
        script = r"""
const fs = require('fs'), vm = require('vm');
const sandbox = {window:{}, document:{}, setTimeout, clearTimeout,
  fetch: async () => ({ok:true, status:200, headers:{get:(h)=> h === 'Content-Disposition' ? 'attachment; filename="export.tar.gz"' : null}, blob: async()=>({bytes:7})})};
vm.createContext(sandbox);
vm.runInContext(fs.readFileSync('sneck/webui/domain.js', 'utf8'), sandbox);
sandbox.window.SkillManagerDomain.apiBlob('/api/export').then(r => console.log(JSON.stringify(r)));
"""
        out = _node(script)
        self.assertEqual(out["filename"], "export.tar.gz")
        self.assertEqual(out["blob"], {"bytes": 7})

    def test_api_blob_falls_back_when_no_disposition_is_sent(self):
        script = r"""
const fs = require('fs'), vm = require('vm');
const sandbox = {window:{}, document:{}, setTimeout, clearTimeout,
  fetch: async () => ({ok:true, status:200, headers:{get:()=>null}, blob: async()=>({bytes:1})})};
vm.createContext(sandbox);
vm.runInContext(fs.readFileSync('sneck/webui/domain.js', 'utf8'), sandbox);
sandbox.window.SkillManagerDomain.apiBlob('/api/export').then(r => console.log(JSON.stringify(r)));
"""
        self.assertEqual(_node(script)["filename"], "")

    def test_backup_download_errors_keep_the_coded_retry_message_and_ignore_malformed_json(self):
        script = r"""
const fs = require('fs'), vm = require('vm');
let broken = false;
const sandbox = {window:{}, document:{}, setTimeout, clearTimeout, fetch: async () => ({
  ok:false, status:409, headers:{get:()=>'application/json'},
  json: async()=>{ if (broken) throw new SyntaxError('not JSON'); return {code:'backup_source_changed',error:'/private/path'}; },
  blob: async()=>{ throw new Error('error response must not be read as a file'); },
})};
vm.createContext(sandbox);
vm.runInContext(fs.readFileSync('sneck/webui/domain.js', 'utf8'), sandbox);
const domain = sandbox.window.SkillManagerDomain;
async function failure() {
  try { await domain.apiBlob('/api/export'); }
  catch (error) { return [error.message, domain.archiveDownloadError(error)]; }
}
(async () => {
  const conflict = await failure();
  broken = true;
  console.log(JSON.stringify({conflict, malformed:await failure()}));
})();
"""
        result = _node(script)
        self.assertEqual(result["conflict"][0], "HTTP 409")
        self.assertIn("Wait for changes to finish", result["conflict"][1])
        self.assertNotIn("/private/path", result["conflict"][1])
        self.assertEqual(result["malformed"], ["HTTP 409", "The backup could not be downloaded."])


if __name__ == "__main__":
    unittest.main()
