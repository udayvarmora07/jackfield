"""Routing UI preserves the simulation boundary before and after a run."""
import isolate_home  # noqa: F401  (first: a throwaway home folder)
import shutil
import unittest

from tests.test_v2_tool_behaviors import run_node


@unittest.skipUnless(shutil.which('node'), 'Node is required')
class SimulationLabelTests(unittest.TestCase):
    def test_trigger_and_budget_views_keep_native_runtime_limit_visible(self):
        result = run_node(r"""
          vm.runInContext(fs.readFileSync(V2+'/ai-request.js','utf8'),ctx);vm.runInContext(fs.readFileSync(V2+'/ai-center.js','utf8'),ctx);
          const component=ctx.components['ai-center'];
          const h=mount(component);
          const template=component.template;
          const trigger=template.split("page==='ai-trigger'")[1].split("page==='ai-")[0];
          const budget=template.split("page==='ai-budget'")[1].split("page==='ai-")[0];
          return {notice:h.routingNotice,trigger,budget,
            verdict:h.verdictLabel('fires'),never:h.verdictLabel('never-fires'),
            descriptions:ctx.window.SkillsV2Model.toolItems.filter(t=>['ai-trigger','ai-budget'].includes(t.id)).map(t=>t.text)};
        """)
        self.assertIn('Model simulation only', result['notice'])
        self.assertIn('does not run', result['notice'])
        for view in ('trigger', 'budget'):
            # Once beside the preview and once beside the result.
            self.assertGreaterEqual(result[view].count('{{routingNotice}}'), 2)
        self.assertIn('simulation', result['verdict'])
        self.assertIn('simulation', result['never'])
        self.assertTrue(all('simulat' in value.lower() for value in result['descriptions']))
