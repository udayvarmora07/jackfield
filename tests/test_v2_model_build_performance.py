"""Node equivalence checks for the faster Skills model build.

The browser first frame now avoids a second observation pass over every
record, five scans per agent in the summary, per-cell objects for rows that
are not on screen, and a re-sort of an already sorted list. These tests load
the shipped model next to a verbatim copy of the old build (in
``fixtures/model_legacy_build.cjs``) and require the two to describe the same
library, including the square statuses the table shows.
"""

import isolate_home  # noqa: F401  (first: a throwaway home folder)
import json
from pathlib import Path
import shutil
import subprocess
import unittest


ROOT = Path(__file__).resolve().parent.parent
V2 = ROOT / "sneck" / "webui"
LEGACY = ROOT / "tests" / "fixtures" / "model_legacy_build.cjs"

HARNESS = r"""
const fs = require('fs'), vm = require('vm');
const ctx = vm.createContext({ window: {}, console, Intl, URLSearchParams, setTimeout, clearTimeout, module: { exports: {} } });
ctx.globalThis = ctx;
vm.runInContext(fs.readFileSync(V2 + '/domain.js', 'utf8'), ctx);
ctx.__legacyDomain = ctx.window.SkillManagerDomain;
vm.runInContext(fs.readFileSync(LEGACY, 'utf8'), ctx);
const legacy = ctx.module.exports;
vm.runInContext(fs.readFileSync(V2 + '/model.js', 'utf8'), ctx);
const model = ctx.window.SkillsV2Model;
/* Deterministic generator: global + agent + project scopes, mirrors, disabled
 * and damaged documents, duplicate physical paths and non-ASCII names. */
function fixture(n) {
  const scopes = [
    { id: 'global', kind: 'global', label: 'Your library', path: '/data/skills', writable: true },
    { id: 'claude-code', kind: 'agent', label: 'Claude Code', path: '/home/u/.claude/skills', writable: true },
    { id: 'codex', kind: 'agent', label: 'Codex', path: '/home/u/.codex/skills', writable: true },
    { id: 'opencode', kind: 'agent', label: 'OpenCode', path: '/home/u/.config/opencode/skills', writable: true },
    { id: 'agents', kind: 'agent', label: 'Shared folder', path: '/home/u/.agents/skills', writable: false },
    { id: 'project', kind: 'project', label: 'Project', path: '/work/skills', writable: true },
    { id: 'project-claude', kind: 'project', label: 'Project Claude', path: '/work/.claude/skills', writable: true },
    { id: 'custom-bot', kind: 'agent', label: 'Bot', path: '/home/u/.bot/skills', writable: true, availability: 'read-only' },
  ];
  const scopeIds = scopes.map((s) => s.id);
  const special = ['café-résumé', '東京-ワークフロー', 'Über-skill', '.system', 'README.md',
    'duplicate-name', 'duplicate-name', 'broken-skill', 'disabled-skill', 'linked-skill'];
  const records = [];
  for (let i = 0; i < n; i++) {
    const name = i < special.length ? special[i] : 'bench-' + String(i).padStart(5, '0');
    const scope = scopeIds[i % scopeIds.length];
    const hash = 'h' + (i % 7);
    const record = { name, scope, scope_label: scopes[i % scopes.length].label,
      physical_path: '/data/' + scope + '/' + name, path: '/data/' + scope + '/' + name,
      content_hash: hash, tokens: 100 + (i % 500), description: 'Skill ' + i + ' — naïve café 日本語',
      category: i % 3 ? 'bench' : 'uncategorized' };
    if (i % 11 === 0) record.disabled = true;
    if (i % 13 === 0) record.instance_states = ['invalid'];
    if (i % 17 === 0) record.states = ['unaddressable'];
    if (i % 19 === 0) record.decode_error = 'invalid utf-8 codec';
    if (i % 23 === 0) { record.link_followed = true; record.link_target_root = '/other'; record.linked_to = '/other/' + name; }
    if (i % 29 === 0) record.native_state = { consumer: 'opencode', observed_setting: 'deny', sources: [] };
    if (i % 31 === 0) record.physical_path = '/data/shared/' + name;  // duplicate physical path, two scopes
    if (i % 37 === 0) record.body = '---\nname: ' + name + '\n---\nbody';
    records.push(record);
  }
  return { records, scopes };
}
function canonical(value) {
  return JSON.stringify(value, (_key, item) => item instanceof Map ? { __map: [...item.entries()] } : item);
}
function snapshot(m, M, input) {
  const columns = M.tableAgents(m.agents);
  return {
    agents: m.agents, skills: m.skills, infos: m.infos, rooms: m.rooms, problems: m.problems,
    suggested: m.suggested, byName: m.byName,
    agentLookup: m.agents.map((a) => m.agent(a.id)?.id), infoLookup: m.infos.map((a) => m.info(a.id)?.id),
    columns, statuses: m.skills.map((row) => M.squareStatuses(row, columns, null)),
    camps: m.skills.map((row) => M.squareCamps(row, columns).map((group) => group.map((copy) => copy.scope))),
  };
}
"""


def run_node(body):
    script = (
        "const V2=" + json.dumps(str(V2)) + ";const LEGACY=" + json.dumps(str(LEGACY)) + ";"
        + HARNESS + "\n(async()=>{" + body + "})().then(v=>console.log(JSON.stringify(v)))"
        ".catch(e=>{console.error(e);process.exit(1)});"
    )
    result = subprocess.run(["node", "-e", script], cwd=ROOT, encoding="utf-8",
                            capture_output=True, check=True)
    return json.loads(result.stdout)


@unittest.skipUnless(shutil.which("node"), "Node is required for frontend model checks")
class ModelBuildEquivalenceTests(unittest.TestCase):
    def test_build_matches_legacy_on_generated_library(self):
        out = run_node(r"""
          const input = fixture(900);
          const before = legacy.build(input.records, input.scopes, { suggested: 100 });
          const after = model.build(input.records, input.scopes, { suggested: 100 });
          const a = canonical(snapshot(before, legacy, input));
          const b = canonical(snapshot(after, model, input));
          return { records: input.records.length, skills: after.skills.length,
            names: [after.skills[0].name, after.skills.at(-1).name],
            equal: a === b, lenA: a.length, lenB: b.length,
            firstDiff: a === b ? null : (() => { let i = 0; while (a[i] === b[i]) i++; return [a.slice(i, i + 140), b.slice(i, i + 140)]; })() };
        """)
        self.assertTrue(out["equal"], out)
        self.assertEqual(out["records"], 900)
        self.assertGreater(out["skills"], 100)

    def test_build_matches_legacy_at_zero_one_and_damaged_edges(self):
        out = run_node(r"""
          return [0, 1, 2, 9, 40].map((n) => {
            const input = fixture(n);
            const before = legacy.build(input.records, input.scopes, { suggested: 100 });
            const after = model.build(input.records, input.scopes, { suggested: 100 });
            return { n, equal: canonical(snapshot(before, legacy, input)) === canonical(snapshot(after, model, input)),
              skills: after.skills.length };
          });
        """)
        self.assertEqual([row["n"] for row in out], [0, 1, 2, 9, 40])
        for row in out:
            self.assertTrue(row["equal"], row)


if __name__ == "__main__":
    unittest.main()
