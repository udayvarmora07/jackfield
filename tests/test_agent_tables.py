"""Every consumer in ``effective.CONSUMERS`` appears in each per-agent table or is exempt.

The tables differ on purpose (documented keys, transcript formats, writable
settings); what must not happen is a new consumer silently missing from one.
An exemption that is no longer needed fails too, so the lists stay honest.
"""

import unittest

from skillsmgr import agents, effective, key_support, native_profiles, usage

SHARED_ROOT_ONLY = {"amp", "cline", "copilot", "devin", "kiro", "roo", "zed"}


class AgentTableTests(unittest.TestCase):
    def assert_covered(self, table, exempt):
        missing = set(effective.CONSUMERS) - set(table)
        self.assertEqual(missing, set(exempt))

    def test_per_agent_facts(self):
        self.assert_covered(agents.AGENTS, SHARED_ROOT_ONLY)

    def test_documented_frontmatter_keys(self):
        self.assert_covered(key_support.DOCUMENTED_KEYS,
                            {"commandcode", "copilot", "cursor", "devin"})

    def test_transcript_usage_readers(self):
        self.assert_covered(usage._AGENTS, {"amp", "antigravity", "cline", "copilot", "cursor",
                                            "devin", "kiro", "roo", "zed"})

    def test_writable_native_profiles(self):
        self.assert_covered(native_profiles._TARGETS, effective.CONSUMERS.keys() - {
            "claude-code", "gemini", "opencode"})

    def test_agent_rows_name_known_consumers(self):
        self.assertEqual(set(agents.AGENTS) - set(effective.CONSUMERS), {"shared-agent-skills"})


if __name__ == "__main__":
    unittest.main()
