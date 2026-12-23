"""Behavioral regressions for frontend performance changes."""

from __future__ import annotations

import isolate_home  # noqa: F401  (first: a throwaway home folder)
import json
import subprocess
import unittest


def run_frontend(script: str) -> dict:
    capture_error = "process.on('uncaughtException',e=>{console.error('CAUGHT '+e.name+': '+e.message);process.exitCode=1}); process.on('unhandledRejection',e=>{console.error('CAUGHT '+e.name+': '+e.message);process.exitCode=1});\n"
    result = subprocess.run(["node", "-e", capture_error + script], capture_output=True, encoding="utf-8", timeout=30)
    if result.returncode:
        lines = [line for line in result.stderr.splitlines() if len(line) < 1000]
        raise AssertionError("\n".join(lines[-8:]))
    return json.loads(result.stdout)


class FrontendPerformanceBehaviorTests(unittest.TestCase):

    def test_square_evidence_is_computed_once_per_row_at_large_inventory(self):
        result = run_frontend(r'''
const fs = require('node:fs'), vm = require('node:vm');
const context = vm.createContext({window:{}});
vm.runInContext(fs.readFileSync('sneck/webui/model.js','utf8'), context);
const model = context.window.SkillsV2Model;
const agents = ['claude-code','codex','opencode','agents'].map(id => ({id,name:id}));
let copyReads = 0;
const rows = Array.from({length:10000}, (_, i) => {
  const name = `skill-${i}`;
  const copies = agents.map(({id}, index) => ({scope:id, path:`/${id}/${name}`,
    hash:index === 1 ? 'different' : 'same', state:'on'}));
  return {name, get squareCopies() { copyReads++; return copies; }};
});
const states = new Map(rows.map(row => [row, model.squareStatuses(row, agents)]));
const before = copyReads;
const problems = model.attentionItems(rows, agents, null, states);
const verdicts = rows.map(row => model.rowVerdict(row, agents, null, states.get(row)));
console.log(JSON.stringify({before, after:copyReads, problems:problems.length,
  matching:verdicts.every(verdict => verdict === 'codex has a different copy')}));
''')
        self.assertLessEqual(result["before"], 120_000)
        self.assertEqual(result["after"], result["before"])
        self.assertEqual(result["problems"], 10_000)
        self.assertTrue(result["matching"])

    def test_formatters_are_reused_per_locale_and_options_in_a_bounded_cache(self):
        result = run_frontend(r'''
const fs = require('fs'), vm = require('vm');
const NativeNumber = Intl.NumberFormat, NativeDate = Intl.DateTimeFormat;
let numberBuilds = 0, dateBuilds = 0;
class CountedNumber extends NativeNumber { constructor(...args){ super(...args); numberBuilds++; } }
class CountedDate extends NativeDate { constructor(...args){ super(...args); dateBuilds++; } }
const sandbox = {window:{}, Intl:{NumberFormat:CountedNumber,DateTimeFormat:CountedDate}};
const context=vm.createContext(sandbox);
vm.runInContext(fs.readFileSync('sneck/webui/domain.js','utf8'), context);
const d = sandbox.window.SkillManagerDomain;
const first = d.numberFormatter('en-IN').format(1234567);
const second = d.numberFormatter('en-IN').format(1234567);
const reusedAfterRepeat = numberBuilds;
const usDefault = d.numberFormatter('en-US').format(1234567);
const usFixed = d.numberFormatter('en-US',{minimumFractionDigits:2}).format(1234567);
const date1 = d.dateFormatter('en-GB',{dateStyle:'medium',timeStyle:'short'}).format(new Date('2026-09-22T13:45:00Z'));
const date2 = d.dateFormatter('en-GB',{dateStyle:'medium',timeStyle:'short'}).format(new Date('2026-09-22T13:45:00Z'));
const reusedDate = dateBuilds;
// Far more distinct option sets than the cache keeps, then the oldest again.
for (let i=0;i<500;i++) d.numberFormatter('en-US',{
  minimumIntegerDigits:1+i%21,
  minimumFractionDigits:Math.floor(i/21)%6,
  signDisplay:['auto','never','always','exceptZero'][Math.floor(i/126)]
}).format(7);
const beforeOldest = numberBuilds;
d.numberFormatter('en-IN').format(7);
const oldestRebuilt = numberBuilds - beforeOldest;
console.log(JSON.stringify({first,second,usDefault,usFixed,date1,date2,reusedAfterRepeat,reusedDate,dateBuilds,oldestRebuilt}));
''')
        self.assertEqual(result["first"], "12,34,567")
        self.assertEqual(result["second"], result["first"])
        self.assertEqual(result["reusedAfterRepeat"], 1)
        self.assertEqual(result["usDefault"], "1,234,567")
        self.assertEqual(result["usFixed"], "1,234,567.00")
        self.assertEqual(result["date2"], result["date1"])
        self.assertEqual(result["reusedDate"], 1)
        self.assertEqual(result["dateBuilds"], 1)
        self.assertEqual(result["oldestRebuilt"], 1, "the cache grew without bound")


if __name__ == "__main__":
    unittest.main()
