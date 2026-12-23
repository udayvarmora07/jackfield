"""Every consumer in ``effective.CONSUMERS`` appears in each per-agent table or is exempt.

The tables differ on purpose (documented keys, transcript formats, writable
settings); what must not happen is a new consumer silently missing from one.
An exemption that is no longer needed fails too, so the lists stay honest.
"""

import isolate_home  # noqa: F401  (first: a throwaway home folder)
import unittest
from pathlib import Path

from sneck import agents, effective, key_support, native_profiles, usage
from sneck.errors import StoreError

SHARED_ROOT_ONLY = {"amp", "cline", "copilot", "devin", "kiro", "roo", "zed"}


class AgentTableTests(unittest.TestCase):
    def assert_covered(self, table, exempt):
        missing = set(effective.CONSUMERS) - set(table)
        self.assertEqual(missing, set(exempt))

    def test_per_agent_facts(self):
        self.assert_covered(agents.AGENTS, SHARED_ROOT_ONLY)

    def test_documented_frontmatter_keys(self):
        self.assert_covered(key_support.DOCUMENTED_KEYS,
                            {"commandcode", "copilot", "devin"})

    def test_transcript_usage_readers(self):
        self.assert_covered(usage._AGENTS, {"amp", "antigravity", "cline", "copilot", "cursor",
                                            "devin", "kiro", "roo", "zed"})

    def test_writable_native_profiles(self):
        self.assert_covered(native_profiles._TARGETS, effective.CONSUMERS.keys() - {
            "claude-code", "gemini", "opencode"})

    def test_agent_rows_name_known_consumers(self):
        self.assertEqual(set(agents.AGENTS) - set(effective.CONSUMERS), {"shared-agent-skills"})

    def test_config_root_refuses_agent_without_one(self):
        with self.assertRaises(StoreError) as caught:
            agents.config_root("cursor", Path("home"))
        self.assertIn("has no config root", str(caught.exception))
        with self.assertRaises(StoreError) as caught:
            agents.config_root("no-such-agent", Path("home"))
        self.assertIn("unknown agent", str(caught.exception))


if __name__ == "__main__":
    unittest.main()
