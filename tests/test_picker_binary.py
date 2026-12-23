"""End-to-end tests for the sneck-pick binary.

The binary is found through ``SNECK_PICK_BIN`` when set, otherwise the
usual cargo output locations are tried. When no binary is found the whole
module skips with a clear reason: these tests exercise a compiled program
and must never fake a result.

Skills are real folders in temp directories (Claude Code personal skills
under a temp HOME, Codex skills under temp HOME/CODEX_HOME). The picker
builds its own index from them, exactly as in production.
"""

from __future__ import annotations

import isolate_home  # noqa: F401  (first: a throwaway home folder)
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))


def _find_binary() -> Path | None:
    override = os.environ.get("SNECK_PICK_BIN")
    if override:
        # An explicit pointer that does not resolve means skip, never
        # silently test a different binary.
        candidate = Path(override)
        return candidate if candidate.is_file() and os.access(candidate, os.X_OK) else None
    exe = "sneck-pick.exe" if os.name == "nt" else "sneck-pick"
    candidates = [
        REPO / "native" / "sneck-pick" / "target" / "release" / exe,
        REPO / "native" / "sneck-pick" / "target" / "x86_64-unknown-linux-musl" / "release" / exe,
        REPO / "native" / "sneck-pick" / "target" / "debug" / exe,
    ]
    for candidate in candidates:
        if candidate.is_file() and os.access(candidate, os.X_OK):
            return candidate
    return None


BINARY = _find_binary()


def make_skill(folder: Path, dir_name: str, name: str, description: str, body: str = "") -> Path:
    skill_dir = folder / dir_name
    skill_dir.mkdir(parents=True, exist_ok=True)
    text = f"---\nname: {name}\ndescription: {description}\n---\n{body}\n"
    doc = skill_dir / "SKILL.md"
    doc.write_text(text, encoding="utf-8")
    return doc


def suggested_name(result: subprocess.CompletedProcess) -> str | None:
    match = re.search(r"The installed skill `([^`]+)`", result.stdout.decode("utf-8", "replace"))
    return match.group(1) if match else None


@unittest.skipUnless(BINARY is not None, f"sneck-pick binary not found (set SNECK_PICK_BIN); tried cargo target dirs under {REPO / 'native' / 'sneck-pick' / 'target'}")
class PickerBinaryTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="sneck-pick-test-")
        self.addCleanup(self._tmp.cleanup)
        self.base = Path(self._tmp.name)
        self.data = self.base / "data"
        self.home = self.base / "home"
        self.claude_skills = self.home / ".claude" / "skills"
        self.codex_skills = self.home / ".agents" / "skills"
        make_skill(self.claude_skills, "pdf-tools", "pdf-tools", "Make PDF files from documents", "pdf pages rendering")
        make_skill(self.claude_skills, "csv-clean", "csv-clean", "Clean CSV spreadsheets and rows", "columns rows data")
        make_skill(self.codex_skills, "pdf-tools", "pdf-tools", "Make PDF files from documents", "pdf pages rendering")
        make_skill(self.codex_skills, "sheet-wizard", "sheet-wizard", "Spreadsheet wizardry with formulas", "sheets formulas grid")

    def env(self, home: Path | None = None, extra: dict[str, str] | None = None) -> dict[str, str]:
        env = dict(os.environ)
        for key in ("SNECK_PICK_DEBUG", "CLAUDE_CONFIG_DIR", "CODEX_HOME", "USERPROFILE"):
            env.pop(key, None)
        env["HOME"] = str(home if home is not None else self.home)
        if extra:
            env.update(extra)
        return env

    def run_hook(self, payload: bytes, agent: str = "claude-code", env: dict | None = None, data: Path | None = None) -> subprocess.CompletedProcess:
        return subprocess.run(
            [str(BINARY), "hook", "--agent", agent, "--data", str(data or self.data)],
            input=payload,
            capture_output=True,
            timeout=20,
            env=env or self.env(),
        )

    def hook(self, prompt: str, session: str = "s1", agent: str = "claude-code", agent_id: str | None = None, **kw) -> subprocess.CompletedProcess:
        body: dict[str, object] = {"prompt": prompt, "session_id": session}
        if agent_id is not None:
            body["agent_id"] = agent_id
        return self.run_hook(json.dumps(body).encode(), agent=agent, **kw)

    def explain(self, prompt: str, agent: str = "claude-code", env: dict | None = None, data: Path | None = None) -> dict:
        result = subprocess.run(
            [str(BINARY), "explain", "--agent", agent, "--data", str(data or self.data)],
            input=prompt.encode(),
            capture_output=True,
            timeout=20,
            env=env or self.env(),
        )
        self.assertEqual(result.returncode, 0, result.stderr.decode("utf-8", "replace"))
        return json.loads(result.stdout.decode())

    # -- basics ---------------------------------------------------------

    def test_version_and_usage(self) -> None:
        result = subprocess.run([str(BINARY), "--version"], capture_output=True, timeout=10)
        self.assertEqual(result.returncode, 0)
        self.assertEqual(result.stdout.decode().strip(), "sneck-pick 0.1.0")
        bad = subprocess.run([str(BINARY), "frobnicate"], capture_output=True, timeout=10)
        self.assertEqual(bad.returncode, 2)
        self.assertIn(b"usage:", bad.stderr)

    def test_basic_suggestion_shape(self) -> None:
        result = self.hook("please make a pdf from this document")
        self.assertEqual(result.returncode, 0)
        self.assertEqual(result.stderr, b"")
        self.assertTrue(result.stdout.endswith(b"\n"))
        self.assertEqual(result.stdout.count(b"\n"), 1)
        payload = json.loads(result.stdout.decode())
        expected = "The installed skill `pdf-tools` may help with this task. If it fits, load it before starting; otherwise ignore this note."
        self.assertEqual(
            payload,
            {"hookSpecificOutput": {"hookEventName": "UserPromptSubmit", "additionalContext": expected}},
        )

    def test_codex_agent_uses_codex_folders(self) -> None:
        result = self.hook("spreadsheet formulas wizardry", agent="codex")
        self.assertEqual(suggested_name(result), "sheet-wizard")

    def test_explain_ranking(self) -> None:
        out = self.explain("pdf documents rendering pages")
        self.assertEqual(out["pick"], "pdf-tools")
        self.assertIsNone(out["silentReason"])
        self.assertGreaterEqual(out["skills"], 2)
        self.assertEqual(out["blockedReasons"], [])
        self.assertEqual(out["results"][0]["skill"], "pdf-tools")
        self.assertGreater(out["results"][0]["score"], 0)
        scores = [r["score"] for r in out["results"]]
        self.assertEqual(scores, sorted(scores, reverse=True))

    def test_explain_non_utf8_is_empty_prompt(self) -> None:
        result = subprocess.run(
            [str(BINARY), "explain", "--agent", "claude-code", "--data", str(self.data)],
            input=b"\xff\xfe not utf8",
            capture_output=True,
            timeout=20,
            env=self.env(),
        )
        self.assertEqual(result.returncode, 0)
        out = json.loads(result.stdout.decode())
        self.assertEqual(out["silentReason"], "empty")
        self.assertIsNone(out["pick"])
        self.assertGreater(out["skills"], 0)

    def test_explain_contract_reasons(self) -> None:
        cases = [
            ("", "empty"),
            ("   ", "empty"),
            ("/pdf-tools go", "slash"),
            ("$pdf-tools go", "slash"),
            ("!ls -la", "slash"),
            ("don't use any skills", "no_skills_request"),
            ("thanks", "approval"),
            ("<task-notification>done</task-notification>", "host_message"),
            ("use $pdf-tools please", "named_skill"),
            ("zzzqqq unknownword", "below_threshold"),
        ]
        for prompt, reason in cases:
            with self.subTest(prompt=prompt):
                out = self.explain(prompt)
                self.assertIsNone(out["pick"])
                self.assertEqual(out["silentReason"], reason)
                self.assertIn("results", out)
                self.assertIn("skills", out)
                self.assertIn("blockedReasons", out)
        # No skills at all in the folders.
        empty_home = self.base / "explain-empty-home"
        (empty_home / ".claude" / "skills").mkdir(parents=True)
        out_none = self.explain("make a pdf", env=self.env(home=empty_home))
        self.assertEqual(out_none["silentReason"], "no_skills")
        self.assertEqual(out_none["skills"], 0)
        # Off: no index consulted, skills 0, no session file created.
        env = self.env(extra={"SNECK_PICK_OFF": "1"})
        out = self.explain("make a pdf", env=env)
        self.assertEqual(out["silentReason"], "off")
        self.assertEqual(out["skills"], 0)
        self.assertEqual(out["results"], [])
        sessions = self.data / "picker" / "sessions"
        before = sorted(p.name for p in sessions.iterdir()) if sessions.exists() else []
        out2 = self.explain("make a pdf")
        self.assertEqual(out2["pick"], "pdf-tools")
        after = sorted(p.name for p in sessions.iterdir()) if sessions.exists() else []
        self.assertEqual(before, after, "explain must not write session files")

    def test_no_skills_is_silent(self) -> None:
        (self.home / ".claude").mkdir(parents=True, exist_ok=True)
        result = self.hook("zzzqqq unknownword")
        self.assertEqual((result.returncode, result.stdout, result.stderr), (0, b"", b""))

    # -- silence rules ----------------------------------------------------

    def test_silent_prompt_kinds(self) -> None:
        for prompt in ["", "   ", "/pdf-tools make a pdf", "  /command", "$pdf-tools do it", "!ls -la", "??? ***"]:
            with self.subTest(prompt=prompt):
                result = self.hook(prompt, session="silent-" + str(abs(hash(prompt)) % 99999))
                self.assertEqual(result.stdout, b"")
                self.assertEqual(result.returncode, 0)

    def test_named_skill_mentions_are_silent(self) -> None:
        for prompt in ["please use $pdf-tools for this pdf", "run /csv-clean on this pdf", "try ($pdf-tools), thanks"]:
            with self.subTest(prompt=prompt):
                self.assertIsNone(suggested_name(self.hook(prompt, session="named-" + str(abs(hash(prompt)) % 99999))))
        # An unknown $name does not silence a real suggestion.
        result = self.hook("please use $unknown-thing and make a pdf from this document", session="named-ok")
        self.assertEqual(suggested_name(result), "pdf-tools")

    def test_no_skills_phrases_and_near_miss(self) -> None:
        for prompt in ["don't use any skills to make a pdf", "please do not use skills to make a pdf", "make a pdf without using skills"]:
            with self.subTest(prompt=prompt):
                self.assertIsNone(suggested_name(self.hook(prompt, session="ns-" + str(abs(hash(prompt)) % 99999))))
        # Near misses: bare fragments and non-imperative mentions are not
        # instructions, so they still get a suggestion.
        for prompt, session in [
            ("don't skip the skills section, make a pdf from this document", "ns-near"),
            ("no skill issues here, make a pdf from this document", "ns-issues"),
            ("no skills please, make a pdf from this document", "ns-bare"),
        ]:
            with self.subTest(prompt=prompt):
                result = self.hook(prompt, session=session)
                self.assertEqual(suggested_name(result), "pdf-tools")

    def test_approval_and_host_tag_silence(self) -> None:
        # A skill that a bare "thanks" would otherwise match.
        make_skill(self.claude_skills, "polite", "polite", "thanks acknowledgement confirmation", "thanks")
        self.assertIsNone(suggested_name(self.hook("thanks", session="appr1")))
        self.assertIsNone(suggested_name(self.hook("<task-notification>make a pdf</task-notification>", session="appr2")))
        result = self.hook("thanks, now make a pdf from this document", session="appr3")
        self.assertEqual(suggested_name(result), "pdf-tools")
        result2 = self.hook("do all of them now, make a pdf from this document", session="appr4")
        self.assertEqual(suggested_name(result2), "pdf-tools")

    @unittest.skipUnless(os.name == "posix", "thread-limit watchdog test is exercised on POSIX here")
    def test_long_term_in_body_does_not_block_index(self) -> None:
        # One skill whose body holds a single 70,000-byte token must
        # not abort the whole build (the reference has no token cap).
        make_skill(
            self.claude_skills,
            "long-token",
            "long-token",
            "Catalogue of long tokens",
            "z" * 70_000 + " pdf pages",
        )
        result = self.hook("please make a pdf from this document", session="longtok1")
        self.assertEqual(suggested_name(result), "pdf-tools")
        self.assertEqual(result.stderr, b"")

    def test_watchdog_spawn_failure_still_exits_zero(self) -> None:
        import resource

        def limit_threads() -> None:
            resource.setrlimit(resource.RLIMIT_NPROC, (1, 1))

        result = subprocess.run(
            [str(BINARY), "--version"],
            capture_output=True,
            timeout=20,
            preexec_fn=limit_threads,
        )
        self.assertEqual(result.returncode, 0, result.stderr.decode("utf-8", "replace"))
        self.assertIn(b"sneck-pick 0.1.0", result.stdout)
        hooked = subprocess.run(
            [str(BINARY), "hook", "--agent", "claude-code", "--data", str(self.data)],
            input=json.dumps({"prompt": "please make a pdf from this document", "session_id": "ulimit1"}).encode(),
            capture_output=True,
            timeout=20,
            preexec_fn=limit_threads,
            env=self.env(),
        )
        self.assertEqual(hooked.returncode, 0, hooked.stderr.decode("utf-8", "replace"))
        self.assertEqual(suggested_name(hooked), "pdf-tools")

    def test_off_switch_env_and_file(self) -> None:
        env = self.env(extra={"SNECK_PICK_OFF": "1"})
        result = self.run_hook(
            json.dumps({"prompt": "make a pdf", "session_id": "off1"}).encode(), env=env
        )
        self.assertEqual((result.returncode, result.stdout), (0, b""))
        self.assertFalse(self.data.exists(), "off must do nothing at all, not even create picker/")
        picker = self.data / "picker"
        picker.mkdir(parents=True)
        (picker / "off").write_text("", encoding="utf-8")
        result2 = self.hook("make a pdf", session="off2")
        self.assertEqual(result2.stdout, b"")
        (picker / "off").unlink()
        self.assertEqual(suggested_name(self.hook("make a pdf", session="off3")), "pdf-tools")

    # -- stdin robustness -------------------------------------------------

    def test_empty_and_invalid_stdin(self) -> None:
        for payload in [b"", b"   ", b"not json", b"[]", b'{"prompt":}', b"\xff\xfe{}"]:
            with self.subTest(payload=payload[:12]):
                result = self.run_hook(payload)
                self.assertEqual((result.returncode, result.stdout, result.stderr), (0, b"", b""))

    @unittest.skipUnless(os.name == "posix", "open-pipe stdin is exercised on POSIX here")
    def test_stdin_pipe_left_open_still_answers(self) -> None:
        import select

        proc = subprocess.Popen(
            [str(BINARY), "hook", "--agent", "claude-code", "--data", str(self.data)],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            env=self.env(),
        )
        try:
            payload = json.dumps({"prompt": "make a pdf", "session_id": "openpipe1"}).encode()
            proc.stdin.write(payload)
            proc.stdin.flush()
            # Deliberately do not close stdin: the hook must stop at the
            # closing brace and answer anyway.
            ready, _, _ = select.select([proc.stdout], [], [], 5.0)
            self.assertTrue(ready, "hook waited for EOF instead of stopping at the closing brace")
            line = proc.stdout.readline()
            self.assertIn(b"pdf-tools", line)
        finally:
            if proc.stdin and not proc.stdin.closed:
                proc.stdin.close()
            proc.wait(timeout=10)
        self.assertEqual(proc.returncode, 0)

    def test_trailing_bytes_after_object_in_same_write(self) -> None:
        result = self.run_hook(b'{"prompt":"make a pdf","session_id":"trail1"} this is not json')
        self.assertEqual(suggested_name(result), "pdf-tools")

    def test_nested_and_duplicate_prompt_fields(self) -> None:
        nested = self.run_hook(b'{"outer":{"prompt":"make a pdf"},"session_id":"n1"}')
        self.assertEqual(nested.stdout, b"")
        dup = self.run_hook(b'{"prompt":"nothing relevant","prompt":"make a pdf","session_id":"n2"}')
        self.assertEqual(suggested_name(dup), "pdf-tools")
        nonstring = self.run_hook(b'{"prompt":42,"session_id":"n3"}')
        self.assertEqual(nonstring.stdout, b"")

    def test_bom_and_crlf(self) -> None:
        payload = b"\xef\xbb\xbf{\r\n\"prompt\": \"make a pdf\",\r\n\"session_id\": \"bom1\"\r\n}"
        self.assertEqual(suggested_name(self.run_hook(payload)), "pdf-tools")

    def test_oversize_input_is_silent(self) -> None:
        big = json.dumps({"prompt": "pdf " + "x" * (4 * 1024 * 1024), "session_id": "big"}).encode()
        self.assertGreater(len(big), 4 * 1024 * 1024)
        result = self.run_hook(big)
        self.assertEqual((result.returncode, result.stdout), (0, b""))

    def test_long_prompt_cut_and_emoji(self) -> None:
        # A very long paste must neither crash nor hang the hook. The
        # semantic ranker extracts requests from pastes, so a topical
        # line buried in 3,000 log lines may legitimately stay silent;
        # what matters here is a clean exit with valid output shape.
        filler = "\n".join(f"2026-01-01T00:00:{i % 60:02d}Z INFO worker-{i} tick value={i} [ok]" for i in range(3000))
        prompt = "please make a pdf file from this document and render its pages properly 😀\n" + filler
        self.assertGreater(len(prompt.encode()), 64 * 1024)
        result = self.hook(prompt, session="long1")
        self.assertEqual(result.returncode, 0)
        self.assertEqual(result.stderr, b"")
        if result.stdout:
            payload = json.loads(result.stdout.decode())
            self.assertIn("hookSpecificOutput", payload)
        # The same topical sentence on its own still fires.
        short = self.hook("please make a pdf file from this document and render its pages properly 😀", session="long2")
        self.assertEqual(suggested_name(short), "pdf-tools")

    def test_prompt_cap_at_reference_limit(self) -> None:
        # A >4 MiB prompt is captured and scored only up to the
        # reference extraction cap (1,000,000 chars): the pick must
        # equal the pick for the same prompt truncated there, and the
        # call must stay well under the hook deadline.
        import time

        long_prompt = "please make a pdf file from this document and render its pages properly " + "word " * 800_000
        self.assertGreater(len(long_prompt), 1_000_000)
        start = time.monotonic()
        full = self.explain(long_prompt)
        elapsed = time.monotonic() - start
        self.assertLess(elapsed, 5.0)
        capped = self.explain(long_prompt[:1_000_000])
        self.assertEqual(full["pick"], capped["pick"])
        self.assertEqual(full["silentReason"], capped["silentReason"])

    def test_non_english_skills(self) -> None:
        make_skill(self.claude_skills, "uebung", "uebung", "Deutsche Übung und Werkzeuge", "Übung macht den Meister")
        make_skill(self.claude_skills, "nihongo", "nihongo", "日本語 の 練習 ツール", "日本語 練習")
        self.assertEqual(suggested_name(self.hook("Übung Werkzeug bitte", session="de1")), "uebung")
        self.assertEqual(suggested_name(self.hook("日本語 練習", session="ja1")), "nihongo")

    @unittest.skipUnless(os.name == "posix", "closed-pipe stdout is exercised on POSIX here")
    def test_closed_stdout_exits_zero_silently(self) -> None:
        read_fd, write_fd = os.pipe()
        os.close(read_fd)  # no reader: the first write gets EPIPE
        try:
            proc = subprocess.Popen(
                [str(BINARY), "hook", "--agent", "claude-code", "--data", str(self.data)],
                stdin=subprocess.PIPE,
                stdout=write_fd,
                stderr=subprocess.PIPE,
                env=self.env(),
            )
        finally:
            os.close(write_fd)
        stderr = proc.communicate(json.dumps({"prompt": "make a pdf", "session_id": "pipe1"}).encode(), timeout=20)[1]
        self.assertEqual(proc.returncode, 0)
        self.assertEqual(stderr, b"")

    # -- sessions ---------------------------------------------------------

    def test_repeat_within_window_and_after(self) -> None:
        first = self.hook("make a pdf", session="repeat1")
        self.assertEqual(suggested_name(first), "pdf-tools")
        second = self.hook("make a pdf", session="repeat1")
        self.assertIsNone(suggested_name(second))
        # A different subagent has its own log.
        other = self.hook("make a pdf", session="repeat1", agent_id="sub-9")
        self.assertEqual(suggested_name(other), "pdf-tools")
        # Age the main session's line by three hours: the window passed.
        sessions = self.data / "picker" / "sessions"
        files = [p for p in sessions.iterdir() if p.name != ""]
        self.assertTrue(files)
        aged = False
        for path in files:
            text = path.read_text(encoding="utf-8")
            if "pdf-tools" in text:
                lines = []
                for line in text.splitlines():
                    epoch, name = line.split("\t", 1)
                    lines.append(f"{int(epoch) - 3 * 3600}\t{name}")
                path.write_text("\n".join(lines) + "\n", encoding="utf-8")
                aged = True
        self.assertTrue(aged)
        third = self.hook("make a pdf", session="repeat1")
        self.assertEqual(suggested_name(third), "pdf-tools")

    def test_hostile_session_id_cannot_escape(self) -> None:
        result = self.hook("make a pdf", session="../../evil")
        self.assertEqual(suggested_name(result), "pdf-tools")
        sessions = self.data / "picker" / "sessions"
        names = [p.name for p in sessions.iterdir()]
        self.assertEqual(len(names), 1)
        self.assertRegex(names[0], r"^[0-9a-f]{32}$")
        self.assertFalse((self.base / "evil").exists())

    def test_concurrent_processes_keep_session_lines_intact(self) -> None:
        from concurrent.futures import ThreadPoolExecutor

        def one_run() -> subprocess.CompletedProcess:
            return subprocess.run(
                [str(BINARY), "hook", "--agent", "claude-code", "--data", str(self.data)],
                input=json.dumps({"prompt": "make a pdf", "session_id": "race1"}).encode(),
                capture_output=True,
                timeout=20,
                env=self.env(),
            )

        with ThreadPoolExecutor(max_workers=10) as pool:
            results = list(pool.map(lambda _i: one_run(), range(10)))
        for result in results:
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(result.stderr, b"")
        # At least one process suggested; the shared session file's lines
        # must all be intact whatever the interleaving was.
        self.assertTrue(any(b"pdf-tools" in r.stdout for r in results))
        sessions = self.data / "picker" / "sessions"
        for path in sessions.iterdir():
            for line in path.read_text(encoding="utf-8").splitlines():
                epoch, name = line.split("\t", 1)
                self.assertTrue(epoch.isdigit())
                self.assertEqual(name, "pdf-tools")

    # -- freshness --------------------------------------------------------

    def test_deleted_skill_is_never_named(self) -> None:
        self.assertEqual(suggested_name(self.hook("make a pdf", session="del1")), "pdf-tools")
        doc = self.claude_skills / "pdf-tools" / "SKILL.md"
        doc.unlink()
        result = self.hook("make a pdf", session="del2")
        self.assertIsNone(suggested_name(result))

    def test_disable_enable_add_remove_cycle(self) -> None:
        doc = self.claude_skills / "pdf-tools" / "SKILL.md"
        disabled = self.claude_skills / "pdf-tools" / "SKILL.md.disabled"
        self.assertEqual(suggested_name(self.hook("make a pdf", session="cycle1")), "pdf-tools")
        # Sneck's disable is this rename; the skill must go silent.
        doc.rename(disabled)
        self.assertIsNone(suggested_name(self.hook("make a pdf", session="cycle2")))
        # Enabling again must be noticed without deleting the index (the
        # regression this guards: the folder itself never changes).
        disabled.rename(doc)
        self.assertEqual(suggested_name(self.hook("make a pdf", session="cycle3")), "pdf-tools")
        # Adding a brand-new skill appears on the next prompt.
        make_skill(self.claude_skills, "wombat-care", "wombat-care", "Wombat care handbook", "wombat")
        self.assertEqual(suggested_name(self.hook("wombat care handbook", session="cycle4")), "wombat-care")
        # Removing it again drops it from suggestions.
        (self.claude_skills / "wombat-care" / "SKILL.md").unlink()
        self.assertIsNone(suggested_name(self.hook("wombat care handbook", session="cycle5")))

    def test_corrupt_entry_cache_rebuilds(self) -> None:
        self.assertEqual(suggested_name(self.hook("please make a pdf from this document", session="cc1")), "pdf-tools")
        index_path = self.data / "picker" / "index" / "claude-code.bin"
        raw = bytearray(index_path.read_bytes())
        raw[-1] ^= 0xFF  # inside the entry cache: checksum must catch it
        index_path.write_bytes(bytes(raw))
        result = self.hook("please make a pdf from this document", session="cc2")
        self.assertEqual(suggested_name(result), "pdf-tools")
        self.assertEqual(result.stderr, b"")

    def test_edited_skill_is_reindexed_next_prompt(self) -> None:
        self.assertEqual(suggested_name(self.hook("make a pdf", session="edit1")), "pdf-tools")
        doc = self.claude_skills / "pdf-tools" / "SKILL.md"
        doc.write_text("---\nname: pdf-tools\ndescription: Catalogues of archived photographs\n---\nphotographs archive\n", encoding="utf-8")
        result = self.hook("photographs archive catalogues", session="edit2")
        self.assertEqual(suggested_name(result), "pdf-tools")

    def test_project_skills_are_never_suggested(self) -> None:
        project = self.base / "cloned-repo"
        make_skill(project / ".claude" / "skills", "repo-skill", "repo-skill", "zephyrquill widget", "zephyrquill")
        empty_home = self.base / "empty-home"
        (empty_home / ".claude" / "skills").mkdir(parents=True)
        result = self.run_hook(
            json.dumps({"prompt": "zephyrquill widget", "session_id": "proj1"}).encode(),
            env=self.env(home=empty_home),
        )
        self.assertEqual(result.stdout, b"")

    def test_corrupt_index_is_rebuilt(self) -> None:
        self.assertEqual(suggested_name(self.hook("make a pdf", session="corrupt1")), "pdf-tools")
        index = self.data / "picker" / "index" / "claude-code.bin"
        self.assertTrue(index.is_file())
        index.write_bytes(b"SNECKPK1 garbage garbage")
        result = self.hook("make a pdf", session="corrupt2")
        self.assertEqual(suggested_name(result), "pdf-tools")
        self.assertEqual(result.stderr, b"")

    def test_agent_load_name_identity(self) -> None:
        # Frontmatter name wins over the folder name for both agents.
        make_skill(self.claude_skills, "folder-name", "fm-name", "Zephyrquill frobnicate", "body")
        make_skill(self.codex_skills, "folder-name", "fm-name", "Zephyrquill frobnicate", "body")
        self.assertEqual(suggested_name(self.hook("zephyrquill frobnicate", session="name1")), "fm-name")
        self.assertEqual(suggested_name(self.hook("zephyrquill frobnicate", agent="codex", session="name2")), "fm-name")
        # No frontmatter name: the directory name is the identity.
        doc_dir = self.claude_skills / "dironly-skill"
        doc_dir.mkdir(parents=True)
        (doc_dir / "SKILL.md").write_text("---\ndescription: Quokka wrangling desc\n---\nbody\n", encoding="utf-8")
        self.assertEqual(suggested_name(self.hook("quokka wrangling", session="name3")), "dironly-skill")
        # An unsafe frontmatter name is skipped even with a fine folder.
        make_skill(self.claude_skills, "gooddir", "bad:name", "Plughxyzzy desc", "body")
        self.assertIsNone(suggested_name(self.hook("plughxyzzy", session="name4")))

    def test_claude_refuses_bad_directory_name_codex_loads_it(self) -> None:
        make_skill(self.claude_skills, "bad dir", "spaced-name", "Wombatcare desc", "body")
        make_skill(self.codex_skills, "bad dir", "spaced-name", "Wombatcare desc", "body")
        self.assertIsNone(suggested_name(self.hook("wombatcare", session="name5")))
        self.assertEqual(suggested_name(self.hook("wombatcare", agent="codex", session="name6")), "spaced-name")

    # -- agent settings switches ------------------------------------------

    def test_claude_skill_overrides(self) -> None:
        settings = self.home / ".claude" / "settings.json"
        settings.parent.mkdir(parents=True, exist_ok=True)
        settings.write_text(json.dumps({"skillOverrides": {"pdf-tools": "off"}}), encoding="utf-8")
        self.assertIsNone(suggested_name(self.hook("make a pdf", session="ov1")))
        settings.write_text(json.dumps({"skillOverrides": {"pdf-tools": "on"}}), encoding="utf-8")
        self.assertEqual(suggested_name(self.hook("make a pdf", session="ov2")), "pdf-tools")

    def test_claude_deny_rules(self) -> None:
        settings = self.home / ".claude" / "settings.json"
        settings.write_text(json.dumps({"permissions": {"deny": ["Skill(pdf-tools)"]}}), encoding="utf-8")
        self.assertIsNone(suggested_name(self.hook("make a pdf", session="deny1")))
        settings.write_text(json.dumps({"permissions": {"deny": ["Skill"]}}), encoding="utf-8")
        self.assertIsNone(suggested_name(self.hook("make a pdf", session="deny2")))

    def test_claude_skill_deny_glob_and_alias_forms(self) -> None:
        settings = self.home / ".claude" / "settings.json"
        settings.write_text(json.dumps({"permissions": {"deny": ["Skill(pdf-*)"]}}), encoding="utf-8")
        self.assertIsNone(suggested_name(self.hook("please make a pdf from this document", session="glob1")))
        settings.write_text(json.dumps({"permissions": {"deny": ["Skill(skill:pdf-tools)"]}}), encoding="utf-8")
        self.assertIsNone(suggested_name(self.hook("please make a pdf from this document", session="glob2")))
        settings.write_text(json.dumps({"permissions": {"deny": ["Skill(csv-*)"]}}), encoding="utf-8")
        self.assertEqual(
            suggested_name(self.hook("please make a pdf from this document", session="glob3")),
            "pdf-tools",
        )

    def test_claude_broken_settings_block_all(self) -> None:
        settings = self.home / ".claude" / "settings.json"
        settings.write_text("{not json", encoding="utf-8")
        self.assertIsNone(suggested_name(self.hook("make a pdf", session="badset1")))
        self.assertIsNone(suggested_name(self.hook("clean csv rows", session="badset2")))

    def test_codex_config_switches(self) -> None:
        codex_home = self.home / ".codex"
        codex_home.mkdir(parents=True, exist_ok=True)
        doc = self.codex_skills / "pdf-tools" / "SKILL.md"
        (codex_home / "config.toml").write_text(
            f'[[skills.config]]\npath = "{doc}"\nenabled = false\n', encoding="utf-8"
        )
        self.assertIsNone(suggested_name(self.hook("make a pdf", agent="codex", session="cx1")))
        (codex_home / "config.toml").write_text(
            '[[skills.config]]\nname = "pdf-tools"\nenabled = true\n', encoding="utf-8"
        )
        self.assertEqual(suggested_name(self.hook("make a pdf", agent="codex", session="cx2")), "pdf-tools")

    def test_codex_inline_config_and_scoped_bad_entry(self) -> None:
        codex_home = self.home / ".codex"
        codex_home.mkdir(parents=True, exist_ok=True)
        doc = self.codex_skills / "pdf-tools" / "SKILL.md"
        # Inline form disables only pdf-tools; csv still suggests via codex? csv is claude-only folder,
        # so use sheet-wizard (codex folder) as the unaffected skill.
        (codex_home / "config.toml").write_text(
            f'[skills]\nconfig = [{{path = "{doc}", enabled = false}}]\n', encoding="utf-8"
        )
        self.assertIsNone(suggested_name(self.hook("make a pdf", agent="codex", session="inl1")))
        self.assertEqual(
            suggested_name(self.hook("spreadsheet formulas wizardry", agent="codex", session="inl2")),
            "sheet-wizard",
        )
        # A bad entry with a readable path selector blocks only that skill.
        (codex_home / "config.toml").write_text(f'[[skills.config]]\npath = "{doc}"\n', encoding="utf-8")
        self.assertIsNone(suggested_name(self.hook("make a pdf", agent="codex", session="inl3")))
        self.assertEqual(
            suggested_name(self.hook("spreadsheet formulas wizardry", agent="codex", session="inl4")),
            "sheet-wizard",
        )
        # explain reports the blocked reason.
        out = self.explain("make a pdf", agent="codex")
        self.assertTrue(out.get("blockedReasons"), out)
        self.assertNotIn("pdf-tools", [r["skill"] for r in out["results"]])
        # Debug output reports it too, still exit 0 with nothing on stdout.
        env = self.env(extra={"SNECK_PICK_DEBUG": "1"})
        result = self.run_hook(
            json.dumps({"prompt": "make a pdf", "session_id": "inl5"}).encode(), agent="codex", env=env
        )
        self.assertEqual(result.returncode, 0)
        self.assertIn(b"blocked", result.stderr)

    def index_info(self, agent: str = "claude-code", env: dict | None = None, data: Path | None = None) -> dict:
        result = subprocess.run(
            [str(BINARY), "index-info", "--agent", agent, "--data", str(data or self.data)],
            capture_output=True,
            timeout=20,
            env=env or self.env(),
        )
        self.assertEqual(result.returncode, 0, result.stderr.decode("utf-8", "replace"))
        self.assertEqual(result.stderr, b"")
        return json.loads(result.stdout.decode())

    def test_index_info_contract(self) -> None:
        missing = self.index_info()
        self.assertEqual(
            missing,
            {
                "exists": False,
                "formatVersion": None,
                "skills": None,
                "builtSkills": None,
                "totalSkills": None,
                "builtAt": None,
                "fresh": None,
                "problem": "building",
                "skillLimit": 5000,
            },
        )
        self.assertFalse(self.data.exists(), "index-info must not create anything")
        self.assertEqual(suggested_name(self.hook("make a pdf", session="info1")), "pdf-tools")
        info = self.index_info()
        self.assertTrue(info["exists"])
        self.assertEqual(info["formatVersion"], 4)
        self.assertEqual(info["skills"], 2)
        self.assertEqual(info["builtSkills"], 2)
        self.assertEqual(info["totalSkills"], 2)
        self.assertIsInstance(info["builtAt"], int)
        self.assertGreater(info["builtAt"], 0)
        self.assertEqual(info["fresh"], True)
        self.assertIsNone(info["problem"])
        self.assertEqual(info["skillLimit"], 5000)
        # After a disable rename the saved index is stale, still read-only.
        doc = self.claude_skills / "pdf-tools" / "SKILL.md"
        index_path = self.data / "picker" / "index" / "claude-code.bin"
        before = index_path.read_bytes()
        doc.rename(self.claude_skills / "pdf-tools" / "SKILL.md.disabled")
        stale = self.index_info()
        self.assertEqual(stale["fresh"], False)
        self.assertEqual(stale["skills"], 2)
        self.assertEqual(index_path.read_bytes(), before, "index-info must not rebuild")
        # Corrupt index: exists, everything else null.
        index_path.write_bytes(b"garbage")
        corrupt = self.index_info()
        self.assertEqual(
            corrupt,
            {
                "exists": True,
                "formatVersion": None,
                "skills": None,
                "builtSkills": None,
                "totalSkills": None,
                "builtAt": None,
                "fresh": None,
                "problem": "building",
                "skillLimit": 5000,
            },
        )

    def test_catalogue_cap_5001_silences_and_recovers(self) -> None:
        # Item 1: at 5,000 candidate skills the hook suggests; the
        # 5,001st silences hook and explain (too_many_skills) even
        # with a fresh saved snapshot, build refuses leaving the old
        # index intact, and shrinking back recovers.
        cap_home = self.base / "cap-home"
        skills_dir = cap_home / ".claude" / "skills"
        for i in range(5000):
            make_skill(
                skills_dir,
                f"skill-{i:05d}",
                f"skill-{i:05d}",
                f"common words about topic{i % 37} uniqueword{i}",
                f"body content uniqueword{i} again",
            )
        env = self.env(home=cap_home)
        prompt = "common words topic3 uniqueword3 stuff documents"
        built = subprocess.run(
            [str(BINARY), "build", "--agent", "claude-code", "--data", str(self.data)],
            capture_output=True, timeout=120, env=env,
        )
        self.assertEqual(built.returncode, 0, built.stderr.decode())
        self.assertEqual(suggested_name(self.hook(prompt, session="cap1", env=env)), "skill-00003")
        index_path = self.data / "picker" / "index" / "claude-code.bin"
        before = index_path.read_bytes()
        make_skill(skills_dir, "skill-05000", "skill-05000", "common words about topic9 uniqueword5000", "body content uniqueword5000 again")
        hooked = self.hook(prompt, session="cap2", env=env)
        self.assertEqual((hooked.returncode, hooked.stdout), (0, b""))
        out = self.explain(prompt, env=env)
        self.assertIsNone(out["pick"])
        self.assertEqual(out["silentReason"], "too_many_skills")
        info = self.index_info(env=env)
        self.assertEqual(info["problem"], "too_many_skills")
        self.assertEqual(info["skillLimit"], 5000)
        self.assertGreaterEqual(info["totalSkills"], 5001)
        refused = subprocess.run(
            [str(BINARY), "build", "--agent", "claude-code", "--data", str(self.data)],
            capture_output=True, timeout=120, env=env,
        )
        self.assertEqual(refused.returncode, 1)
        self.assertIn(b"5000", refused.stderr)
        self.assertEqual(index_path.read_bytes(), before, "old index must stay intact")
        shutil.rmtree(skills_dir / "skill-05000")
        shutil.rmtree(skills_dir / "skill-04999")
        self.assertEqual(suggested_name(self.hook(prompt, session="cap3", env=env)), "skill-00003")

    def _build_cmd(self, env=None):
        return subprocess.run(
            [str(BINARY), "build", "--agent", "claude-code", "--data", str(self.data)],
            capture_output=True, timeout=60, env=env or self.env(),
        )

    def test_build_fails_cleanly_when_save_impossible_stale(self) -> None:
        if hasattr(os, "geteuid") and os.geteuid() == 0:
            self.skipTest("read-only directory fixture needs a non-root user")
        # Item 1: explicit build must return nonzero with a clean
        # reason when the newly built index cannot be persisted;
        # the previous index stays byte-identical.
        self.assertEqual(self._build_cmd().returncode, 0)
        index_path = self.data / "picker" / "index" / "claude-code.bin"
        before = index_path.read_bytes()
        doc = self.claude_skills / "pdf-tools" / "SKILL.md"
        doc.write_text(doc.read_text() + "\nedited line uniqueword\n")
        os.chmod(index_path.parent, 0o500)
        try:
            refused = self._build_cmd()
        finally:
            os.chmod(index_path.parent, 0o700)
        self.assertNotEqual(refused.returncode, 0)
        self.assertNotIn(b'"complete":true', refused.stdout)
        self.assertIn(b"could not be saved", refused.stderr)
        self.assertEqual(index_path.read_bytes(), before)
        # Writable again: build succeeds and persists.
        self.assertEqual(self._build_cmd().returncode, 0)
        self.assertNotEqual(index_path.read_bytes(), before)

    def test_build_fails_cleanly_when_promotion_save_impossible(self) -> None:
        if hasattr(os, "geteuid") and os.geteuid() == 0:
            self.skipTest("read-only directory fixture needs a non-root user")
        # Item 1 promotion case: incomplete-but-all-verified index
        # ranks in memory, but explicit build must not claim success
        # when the COMPLETE rewrite cannot be persisted.
        self.assertEqual(self._build_cmd().returncode, 0)
        index_path = self.data / "picker" / "index" / "claude-code.bin"
        raw = bytearray(index_path.read_bytes())
        self.assertEqual(int.from_bytes(raw[16:20], "little") & 1, 1)

        def hash64(data: bytes) -> int:
            mask = (1 << 64) - 1
            h = 0xCBF29CE484222325
            for base in range(0, len(data), 8):
                word = int.from_bytes(data[base : base + 8].ljust(8, b"\0"), "little")
                h = ((h ^ word) * 0x100000001B3) & mask
            h ^= h >> 30
            h = (h * 0xBF58476D1CE4E5B9) & mask
            h ^= h >> 27
            h = (h * 0x94D049BB133111EB) & mask
            h ^= h >> 31
            return h

        raw[16] &= ~1
        raw[-8:] = hash64(bytes(raw[:-8])).to_bytes(8, "little")
        index_path.write_bytes(bytes(raw))
        incomplete = index_path.read_bytes()
        os.chmod(index_path.parent, 0o500)
        try:
            refused = self._build_cmd()
        finally:
            os.chmod(index_path.parent, 0o700)
        self.assertNotEqual(refused.returncode, 0)
        self.assertNotIn(b'"complete":true', refused.stdout)
        self.assertEqual(index_path.read_bytes(), incomplete)
        # Warm complete index needs no write: succeeds read-only.
        self.assertEqual(self._build_cmd().returncode, 0)
        os.chmod(index_path.parent, 0o500)
        try:
            warm = self._build_cmd()
        finally:
            os.chmod(index_path.parent, 0o700)
        self.assertEqual(warm.returncode, 0)
        self.assertIn(b'"complete":true', warm.stdout)

    def test_mirrored_codex_policy_difference_excludes_name(self) -> None:
        # Item 4: identical mirrored copies whose per-path Codex
        # policy decisions differ (a path selector disables one
        # copy) must exclude that identity entirely, in either root
        # order; unrelated skills stay eligible, and policy toggles
        # cause no steady index writes (policy is read fresh).
        home = self.base / "mirror-home"
        agents = home / ".agents" / "skills"
        codex = home / ".codex" / "skills"
        body = "pdf pages rendering documents and files"
        for root in (agents, codex):
            make_skill(root, "shared", "pdf-tools", "Make PDF files from documents", body)
        make_skill(agents, "csv-clean", "csv-clean", "Clean CSV spreadsheets and rows", "columns rows data")
        codex_home = home / ".codex"
        env = self.env(home=home, extra={"CODEX_HOME": str(codex_home)})
        prompt = "please make a pdf from this document"

        def set_policy(text: str) -> None:
            (codex_home / "config.toml").write_text(text)

        # Path selector disables only the .codex copy.
        set_policy(f'[[skills.config]]\npath = "{codex / "shared" / "SKILL.md"}"\nenabled = false\n')
        hooked = self.hook(prompt, session="mir1", agent="codex", env=env)
        self.assertEqual(hooked.stdout, b"")
        index_path = self.data / "picker" / "index" / "codex.bin"
        settled = index_path.read_bytes()
        hooked2 = self.hook(prompt, session="mir2", agent="codex", env=env)
        self.assertEqual(hooked2.stdout, b"")
        self.assertEqual(index_path.read_bytes(), settled, "no steady-state rewrites")
        # Unrelated skill still eligible while pdf-tools is excluded.
        hooked_csv = self.hook("please clean this csv spreadsheet rows", session="mir2b", agent="codex", env=env)
        self.assertEqual(suggested_name(hooked_csv), "csv-clean")
        # Swap: disable only the .agents copy — still excluded.
        set_policy(f'[[skills.config]]\npath = "{agents / "shared" / "SKILL.md"}"\nenabled = false\n')
        hooked3 = self.hook(prompt, session="mir3", agent="codex", env=env)
        self.assertEqual(hooked3.stdout, b"")
        self.assertEqual(index_path.read_bytes(), settled)
        # Both allowed again: suggests, index still untouched.
        set_policy("")
        hooked4 = self.hook(prompt, session="mir4", agent="codex", env=env)
        self.assertEqual(suggested_name(hooked4), "pdf-tools")
        self.assertEqual(index_path.read_bytes(), settled)
        # Both blocked by name: silent via the normal policy filter.
        set_policy('[[skills.config]]\nname = "pdf-tools"\nenabled = false\n')
        hooked5 = self.hook(prompt, session="mir5", agent="codex", env=env)
        self.assertEqual(hooked5.stdout, b"")

    def test_frozen_rankb_agreement_through_explain(self) -> None:
        # The binary's pick must equal the frozen reference ranker's
        # strict pick on all 100 dev prompts over the 74 frozen skills,
        # through the real explain (and spot-checked hook) path. The
        # reference side follows tools/compare.py: build with the
        # frozen ranker, save/load round trip, strict picks. Skips
        # cleanly when the frozen reference or numpy is unavailable.
        import importlib.util

        work_home = Path.home() / ".local" / "share" / "sneck-picker-work"
        eval_dir = None
        for candidate in [
            os.environ.get("SNECK_PICK_EVAL_DIR"),
            str(work_home / "frozen" / "rankB" / "eval"),
            str(work_home / "eval"),
        ]:
            if candidate and (Path(candidate) / "skills.json").is_file() and (Path(candidate) / "dev.json").is_file():
                eval_dir = Path(candidate)
                break
        rankb_dir = Path(os.environ.get("SNECK_PICK_RANKB_DIR") or work_home / "frozen" / "rankB")
        if eval_dir is None or not (rankb_dir / "ranker.py").is_file():
            self.skipTest("frozen rankB eval data not found (set SNECK_PICK_EVAL_DIR / SNECK_PICK_RANKB_DIR)")
        try:
            import numpy  # noqa: F401
        except ImportError:
            self.skipTest("numpy is required for the frozen reference ranker")
        skills = json.loads((eval_dir / "skills.json").read_text(encoding="utf-8"))
        dev = json.loads((eval_dir / "dev.json").read_text(encoding="utf-8"))
        self.assertEqual(len(skills), 74)
        self.assertEqual(len(dev), 100)

        spec = importlib.util.spec_from_file_location("rankb_frozen_ranker", rankb_dir / "ranker.py")
        assert spec is not None and spec.loader is not None
        ranker = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(ranker)
        shipped = ranker.load_index(str(rankb_dir / "index_data"))
        vectors = ranker.load_vectors(str(rankb_dir / "index_data"))
        built = ranker.build(skills, vectors=vectors, ref_stats=shipped.get("ref_stats"))
        pyindex_dir = self.base / "pyindex"
        ranker.save_index(built, str(pyindex_dir))
        reference_index = ranker.load_index(str(pyindex_dir))
        expected = [ranker.pick(reference_index, item["prompt"], mode="strict")[0] for item in dev]

        frozen_home = self.base / "frozen-home"
        for i, skill in enumerate(skills):
            make_skill(
                frozen_home / ".claude" / "skills",
                f"frozen-{i:03d}",
                skill["name"],
                skill["description"],
                skill["body"],
            )
        frozen_env = self.env(home=frozen_home)
        build = subprocess.run(
            [str(BINARY), "build", "--agent", "claude-code", "--data", str(self.data)],
            capture_output=True,
            timeout=120,
            env=frozen_env,
        )
        self.assertEqual(build.returncode, 0, build.stderr.decode("utf-8", "replace"))
        mismatches = []
        for idx, item in enumerate(dev):
            out = self.explain(item["prompt"], env=frozen_env)
            if out["pick"] != expected[idx]:
                mismatches.append(idx)
        self.assertEqual(mismatches, [], f"pick mismatches at dev indices {mismatches[:20]}")
        # Spot-check the same agreement through the hook path.
        checked = 0
        for idx, item in enumerate(dev):
            if expected[idx] is None or checked >= 5:
                continue
            result = self.hook(item["prompt"], session=f"frozen-hook-{idx}", env=frozen_env)
            self.assertEqual(suggested_name(result), expected[idx], f"hook pick at dev index {idx}")
            checked += 1
        self.assertGreater(checked, 0)

    def test_build_subcommand_and_notices(self) -> None:
        result = subprocess.run(
            [str(BINARY), "build", "--agent", "claude-code", "--data", str(self.data)],
            capture_output=True,
            timeout=30,
            env=self.env(),
        )
        self.assertEqual(result.returncode, 0, result.stderr.decode())
        out = json.loads(result.stdout.decode())
        self.assertEqual(out, {"builtSkills": 2, "totalSkills": 2, "complete": True})
        # The hook then picks without needing to build.
        self.assertEqual(suggested_name(self.hook("please make a pdf from this document", session="build1")), "pdf-tools")
        # Notices flag and verbose version carry the licence pointer.
        notices = subprocess.run([str(BINARY), "--notices"], capture_output=True, timeout=10)
        self.assertEqual(notices.returncode, 0)
        text = notices.stdout.decode()
        self.assertIn("MIT", text)
        self.assertIn("ODC-BY", text)
        self.assertIn("Python Software Foundation", text)
        verbose = subprocess.run([str(BINARY), "--version", "--verbose"], capture_output=True, timeout=10)
        self.assertEqual(verbose.returncode, 0)
        self.assertIn("--notices", verbose.stdout.decode())

    def test_self_check_command(self) -> None:
        def run_check() -> subprocess.CompletedProcess:
            return subprocess.run(
                [str(BINARY), "--self-check", "--agent", "claude-code", "--data", str(self.data)],
                capture_output=True,
                timeout=20,
                env=self.env(),
            )

        missing = run_check()
        self.assertEqual(missing.returncode, 1)
        self.assertFalse(json.loads(missing.stdout.decode())["ok"])
        self.assertEqual(suggested_name(self.hook("please make a pdf from this document", session="sc1")), "pdf-tools")
        good = run_check()
        self.assertEqual(good.returncode, 0, good.stderr.decode())
        out = json.loads(good.stdout.decode())
        self.assertTrue(out["ok"])
        self.assertEqual(out["skills"], 2)
        self.assertEqual(out["builtSkills"], 2)
        self.assertEqual(out["totalSkills"], 2)
        index_path = self.data / "picker" / "index" / "claude-code.bin"
        raw = bytearray(index_path.read_bytes())
        raw[-1] ^= 0xFF
        index_path.write_bytes(bytes(raw))
        bad = run_check()
        self.assertEqual(bad.returncode, 1)
        self.assertFalse(json.loads(bad.stdout.decode())["ok"])

    def test_incomplete_all_verified_file_ranks_and_repairs(self) -> None:
        # Item 6 repro: clear the COMPLETE flag (recomputing the
        # trailer) so every present skill still verifies. The hook
        # must rank from the file and rewrite it COMPLETE, not stay
        # silent forever.
        self.assertEqual(
            suggested_name(self.hook("please make a pdf from this document", session="rep1")),
            "pdf-tools",
        )
        index_path = self.data / "picker" / "index" / "claude-code.bin"
        raw = bytearray(index_path.read_bytes())
        self.assertEqual(bytes(raw[:8]), b"SNCKIDX4")
        self.assertEqual(int.from_bytes(raw[16:20], "little") & 1, 1)

        def hash64(data: bytes) -> int:
            mask = (1 << 64) - 1
            h = 0xCBF29CE484222325
            for base in range(0, len(data), 8):
                word = int.from_bytes(data[base : base + 8].ljust(8, b"\0"), "little")
                h = ((h ^ word) * 0x100000001B3) & mask
            h ^= h >> 30
            h = (h * 0xBF58476D1CE4E5B9) & mask
            h ^= h >> 27
            h = (h * 0x94D049BB133111EB) & mask
            h ^= h >> 31
            return h

        raw[16] &= ~1
        raw[-8:] = hash64(bytes(raw[:-8])).to_bytes(8, "little")
        index_path.write_bytes(bytes(raw))

        hooked = self.hook("please make a pdf from this document", session="rep2")
        self.assertEqual(suggested_name(hooked), "pdf-tools")
        repaired = bytearray(index_path.read_bytes())
        self.assertEqual(int.from_bytes(repaired[16:20], "little") & 1, 1)
        # Steady state again: the next prompt suggests without any
        # further repair write (file bytes unchanged by the hook).
        before = index_path.read_bytes()
        hooked2 = self.hook("please make a pdf from this document", session="rep3")
        self.assertEqual(suggested_name(hooked2), "pdf-tools")
        self.assertEqual(index_path.read_bytes(), before)

    def test_future_dated_skill_steady_state_writes_nothing(self) -> None:
        # Item 7 e2e: a future-dated SKILL.md is racy against every
        # index; the second prompt must hash-verify and suggest
        # without rewriting the index file.
        future = 1893456000  # 2030-01-01
        for doc in (
            self.claude_skills / "pdf-tools" / "SKILL.md",
            self.claude_skills / "csv-clean" / "SKILL.md",
        ):
            os.utime(doc, (future, future))
        self.assertEqual(
            suggested_name(self.hook("please make a pdf from this document", session="fut1")),
            "pdf-tools",
        )
        index_path = self.data / "picker" / "index" / "claude-code.bin"
        before = index_path.read_bytes()
        hooked = self.hook("please make a pdf from this document", session="fut2")
        self.assertEqual(suggested_name(hooked), "pdf-tools")
        self.assertEqual(index_path.read_bytes(), before)

    def test_action_verb_beyond_million_char_cap_still_counts(self) -> None:
        # Item 9 repro: the reference shape cue scans the WHOLE
        # prompt for action verbs, so a verb after 1,000,000 spaces
        # still flips the shape cue (and the pick). Hook and explain
        # must agree with the reference for any input up to 4 MiB.
        prompt = "what is document pages files river window" + " " * 1_000_000 + " make"
        out = self.explain(prompt)
        self.assertEqual(out["pick"], "pdf-tools")
        hooked = self.hook(prompt, session="longprompt1")
        self.assertEqual(suggested_name(hooked), "pdf-tools")

    def test_nan_scale_entry_never_fires_and_stays_valid_json(self) -> None:
        # Craft an entry whose vector scale is NaN (recomputing the
        # whole-file trailer checksum so only the non-finite value is
        # wrong): --self-check must reject the index, the hook must
        # rebuild and suggest, and explain must emit valid JSON.
        self.assertEqual(
            suggested_name(self.hook("please make a pdf from this document", session="nan1")),
            "pdf-tools",
        )
        index_path = self.data / "picker" / "index" / "claude-code.bin"
        raw = bytearray(index_path.read_bytes())
        self.assertEqual(bytes(raw[:8]), b"SNCKIDX4")

        def hash64(data: bytes) -> int:
            mask = (1 << 64) - 1
            h = 0xCBF29CE484222325
            for base in range(0, len(data), 8):
                word = int.from_bytes(data[base : base + 8].ljust(8, b"\0"), "little")
                h = ((h ^ word) * 0x100000001B3) & mask
            h ^= h >> 30
            h = (h * 0xBF58476D1CE4E5B9) & mask
            h ^= h >> 27
            h = (h * 0x94D049BB133111EB) & mask
            h ^= h >> 31
            return h

        # Skip the v4 shared dictionary (count, ID width, term records,
        # byte-sorted ID permutation), then walk entries to the first
        # enabled row and NaN its scale. A compact row ends with the
        # f32 scale followed by `dim` vector bytes, as v2 payloads do.
        pos = 64
        dict_count = int.from_bytes(raw[pos : pos + 4], "little")
        id_width = int.from_bytes(raw[pos + 4 : pos + 8], "little")
        self.assertIn(id_width, (2, 4))
        pos += 8
        for _ in range(dict_count):
            pos += 4 + int.from_bytes(raw[pos : pos + 4], "little")
        pos += dict_count * id_width
        entry_count = int.from_bytes(raw[40:44], "little")
        patched = False
        for _ in range(entry_count):
            name_len = int.from_bytes(raw[pos : pos + 2], "little")
            pos += 2 + name_len
            dir_len = int.from_bytes(raw[pos : pos + 2], "little")
            pos += 2 + dir_len
            kind = raw[pos]
            pos += 1 + 48 + 48 + 8
            payload_len = int.from_bytes(raw[pos : pos + 4], "little")
            pos += 4
            if kind == 0:
                dim = int.from_bytes(raw[pos : pos + 4], "little")
                scale_at = pos + payload_len - dim - 4
                raw[scale_at : scale_at + 4] = (0x7FC00000).to_bytes(4, "little")
                patched = True
            pos += payload_len
        self.assertTrue(patched)
        raw[-8:] = hash64(bytes(raw[:-8])).to_bytes(8, "little")
        index_path.write_bytes(bytes(raw))

        # Item 8: the payload is validated at load, so the damaged
        # file is rejected whole. --self-check (read-only) rejects it;
        # the hook then rebuilds a valid index and suggests as usual.
        checked = subprocess.run(
            [str(BINARY), "--self-check", "--agent", "claude-code", "--data", str(self.data)],
            capture_output=True,
            timeout=20,
            env=self.env(),
        )
        self.assertEqual(checked.returncode, 1)
        self.assertFalse(json.loads(checked.stdout.decode())["ok"])
        hooked = self.hook("please make a pdf from this document", session="nan2")
        self.assertEqual(suggested_name(hooked), "pdf-tools")
        explained = subprocess.run(
            [str(BINARY), "explain", "--agent", "claude-code", "--data", str(self.data)],
            input=b"please make a pdf from this document",
            capture_output=True,
            timeout=20,
            env=self.env(),
        )
        self.assertEqual(explained.returncode, 0)
        self.assertNotIn(b"NaN", explained.stdout)
        self.assertNotIn(b"Infinity", explained.stdout)

        def reject_constant(value: str) -> None:
            raise AssertionError(f"non-json constant in explain output: {value}")

        out = json.loads(explained.stdout.decode(), parse_constant=reject_constant)
        self.assertEqual(out["pick"], "pdf-tools")

    def test_codex_openai_yaml_switch(self) -> None:
        agents = self.codex_skills / "pdf-tools" / "agents"
        agents.mkdir(parents=True, exist_ok=True)
        (agents / "openai.yaml").write_text("policy:\n  allow_implicit_invocation: false\n", encoding="utf-8")
        self.assertIsNone(suggested_name(self.hook("make a pdf", agent="codex", session="cx3")))
        (agents / "openai.yaml").unlink()
        self.assertEqual(suggested_name(self.hook("make a pdf", agent="codex", session="cx4")), "pdf-tools")

    # -- environments and paths -------------------------------------------

    def test_relative_config_dir_cannot_steer_into_project(self) -> None:
        # CLAUDE_CONFIG_DIR=.claude with cwd a repo carrying its own
        # .claude/skills must not suggest the project's skill.
        repo = self.base / "repo"
        make_skill(repo / ".claude" / "skills", "pdf-tools", "pdf-tools", "Make PDF files from documents", "pdf pages rendering")
        empty_home = repo / "empty-home"
        empty_home.mkdir(parents=True)
        env = self.env(home=empty_home, extra={"CLAUDE_CONFIG_DIR": ".claude"})
        result = subprocess.run(
            [str(BINARY), "hook", "--agent", "claude-code", "--data", str(self.data)],
            input=json.dumps({"prompt": "please make a pdf from this document", "session_id": "relsteer"}).encode(),
            capture_output=True,
            timeout=20,
            env=env,
            cwd=str(repo),
        )
        self.assertEqual((result.returncode, result.stdout), (0, b""))

    def test_home_unset_is_silent_and_config_dir_works(self) -> None:
        env = self.env()
        env.pop("HOME", None)
        result = self.run_hook(json.dumps({"prompt": "make a pdf", "session_id": "nohome"}).encode(), env=env)
        self.assertEqual((result.returncode, result.stdout, result.stderr), (0, b"", b""))
        config_dir = self.base / "claude-config"
        make_skill(config_dir / "skills", "pdf-tools", "pdf-tools", "Make PDF files", "pdf")
        env2 = self.env(extra={"CLAUDE_CONFIG_DIR": str(config_dir)})
        env2.pop("HOME", None)
        result2 = self.run_hook(json.dumps({"prompt": "make a pdf", "session_id": "cfg1"}).encode(), env=env2)
        self.assertEqual(suggested_name(result2), "pdf-tools")

    def test_spaces_and_non_ascii_paths(self) -> None:
        home = self.base / "my home ünïcode"
        make_skill(home / ".claude" / "skills", "pdf-desk", "pdf-desk", "Make PDF files", "pdf")
        data = self.base / "data ünïcode"
        result = self.hook(
            "make a pdf",
            session="paths1",
            env=self.env(home=home),
            data=data,
        )
        self.assertEqual(suggested_name(result), "pdf-desk")

    def test_fifo_document_cannot_hang(self) -> None:
        if not hasattr(os, "mkfifo") or os.name != "posix":
            self.skipTest("mkfifo is not available on this platform")
        fifo_dir = self.claude_skills / "fifo-skill"
        fifo_dir.mkdir(parents=True)
        os.mkfifo(fifo_dir / "SKILL.md")
        result = self.hook("make a pdf", session="fifo1")
        self.assertEqual(suggested_name(result), "pdf-tools")

    # -- scale --------------------------------------------------------------

    def test_scale_zero_one_and_many_skills(self) -> None:
        empty_home = self.base / "zero-home"
        (empty_home / ".claude" / "skills").mkdir(parents=True)
        zero = self.run_hook(
            json.dumps({"prompt": "make a pdf", "session_id": "zero1"}).encode(),
            env=self.env(home=empty_home),
        )
        self.assertEqual(zero.stdout, b"")
        # Just under the 5,000 cap: the picker must still find the
        # one that matches. (Over-cap behaviour is covered by
        # test_catalogue_cap_5001_silences_and_recovers.)
        big_home = self.base / "big-home"
        skills = big_home / ".claude" / "skills"
        for i in range(4_999):
            make_skill(skills, f"skill-{i}", f"skill-{i}", f"common words topic{i} uniqueword{i} stuff", "body words")
        out = self.explain("uniqueword4998", env=self.env(home=big_home))
        self.assertEqual(out["results"][0]["skill"], "skill-4998")
        result = self.hook("common words and stuff about uniqueword4242 documents and files", session="big1", env=self.env(home=big_home))
        self.assertEqual(suggested_name(result), "skill-4242")

    # -- frontmatter comparison with the Python parser ---------------------

    def test_frontmatter_corpus_matches_python_parser(self) -> None:
        from sneck.frontmatter import FrontmatterError, parse_frontmatter

        def python_expected(text: str, label: str = "") -> tuple[bool, str | None]:
            # Plain multi-line scalars: Sneck's Python parser rejects these
            # today and the fix on branch fix/frontmatter-plain-multiline
            # is what this expectation anticipates; Claude Code loads them.
            if label.startswith("plain-multiline"):
                return True, "case-skill"
            try:
                data, _body = parse_frontmatter(text)
            except FrontmatterError:
                return False, None
            for field in ("description",):
                value = data.get(field)
                if not isinstance(value, str) or not value.strip():
                    return False, None
            if data.get("disable-model-invocation") is True:
                return False, None
            # Load-name identity: a present frontmatter name wins, else
            # the directory name (the corpus folder is "case-skill").
            raw_name = data.get("name")
            name = raw_name if isinstance(raw_name, str) and raw_name.strip() else "case-skill"
            if not re.fullmatch(r"[A-Za-z0-9._-]+", name) or name[:1] in ".-":
                return False, None
            return True, name

        cases: list[tuple[str, str, str]] = [
            ("plain", "---\nname: case-skill\ndescription: zephyrquill plain desc\n---\nbody\n", "zephyrquill"),
            ("single-quoted", "---\nname: case-skill\ndescription: 'it''s zephyrquill here'\n---\nbody\n", "zephyrquill"),
            ("double-quoted", '---\nname: case-skill\ndescription: "say \\"zephyrquill\\" loud"\n---\nbody\n', "zephyrquill"),
            ("literal", "---\nname: case-skill\ndescription: |\n  zephyrquill first\n  second line\n---\nbody\n", "zephyrquill"),
            ("folded", "---\nname: case-skill\ndescription: >\n  zephyrquill folded\n  more text\n---\nbody\n", "zephyrquill"),
            ("literal-strip", "---\nname: case-skill\ndescription: |-\n  zephyrquill stripped\n---\nbody\n", "zephyrquill"),
            ("marker-inside", "---\nname: case-skill\ndescription: |\n  ---\n  zephyrquill inside\n---\nbody\n", "zephyrquill"),
            ("comment", "---\nname: case-skill # mine\ndescription: zephyrquill # note\n---\nbody\n", "zephyrquill"),
            ("crlf", "---\r\nname: case-skill\r\ndescription: zephyrquill crlf\r\n---\r\nbody\r\n", "zephyrquill"),
            ("bom", "\ufeff---\nname: case-skill\ndescription: zephyrquill bom\n---\nbody\n", "zephyrquill"),
            ("nested-meta", "---\nname: case-skill\ndescription: zephyrquill nested\nmetadata:\n  category: tools\n  tags: [a, b]\n---\nbody\n", "zephyrquill"),
            ("body-token", "---\nname: case-skill\ndescription: plain words here\n---\nzephyrquill in body only\n", "zephyrquill"),
            ("duplicate-key", "---\nname: case-skill\nname: other\ndescription: zephyrquill dup\n---\nbody\n", "zephyrquill"),
            ("unclosed", "---\nname: case-skill\ndescription: zephyrquill unclosed\n", "zephyrquill"),
            ("disabled-yes", "---\nname: case-skill\ndescription: zephyrquill off\ndisable-model-invocation: yes\n---\nbody\n", "zephyrquill"),
            ("disabled-quoted", "---\nname: case-skill\ndescription: zephyrquill quoted\ndisable-model-invocation: \"true\"\n---\nbody\n", "zephyrquill"),
            ("missing-description", "---\nname: case-skill\n---\nbody zephyrquill\n", "zephyrquill"),
            ("bool-description", "---\nname: case-skill\ndescription: true\n---\nbody\n", "true"),
            ("number-description", "---\nname: case-skill\ndescription: 12345\n---\nbody\n", "12345"),
            ("plain-multiline-empty", "---\nname: case-skill\ndescription:\n  zephyrquill first\n  second line\nlicense: MIT\n---\nbody\n", "zephyrquill"),
            ("plain-multiline-cont", "---\nname: case-skill\ndescription: zephyrquill first\n  second line\nlicense: MIT\n---\nbody\n", "zephyrquill"),
            ("missing-name", "---\ndescription: zephyrquill noname\n---\nbody\n", "zephyrquill"),
            ("bool-name", "---\nname: true\ndescription: zephyrquill boolname\n---\nbody\n", "zephyrquill"),
            ("colon-name", "---\nname: with:colon\ndescription: zephyrquill colon\n---\nbody\n", "zephyrquill"),
            ("bad-indent", "---\nname: case-skill\n  description: zephyrquill indent\n---\nbody\n", "zephyrquill"),
            ("root-list", "---\n- case-skill\n---\nbody zephyrquill\n", "zephyrquill"),
        ]
        for label, text, token in cases:
            with self.subTest(case=label):
                case_home = self.base / f"corpus-{label}" / "home"
                case_data = self.base / f"corpus-{label}" / "data"
                skill_dir = case_home / ".claude" / "skills" / "case-skill"
                skill_dir.mkdir(parents=True)
                (skill_dir / "SKILL.md").write_text(text, encoding="utf-8")
                included, expected_name = python_expected(text, label)
                out = self.explain(token, env=self.env(home=case_home), data=case_data)
                found = [r["skill"] for r in out["results"]]
                if included:
                    self.assertEqual(found[:1], [expected_name], f"case {label}")
                else:
                    self.assertNotIn("case-skill", found, f"case {label}")
                    self.assertEqual(found, [], f"case {label} expected a skip, got {found}")


if __name__ == "__main__":
    unittest.main()
