"""AI risk-finding explainer for an installed skill (docs/39 A6).

The findings come first and without AI: ``risk.risk_scan`` over the skill's
document and its bounded file listing, exactly as a review would scan it.
The model then gives a second opinion per finding.

Evidence rules:

* **Demote-only.** An opinion is shown beside the finding it is about.  It
  never changes the finding's severity and never hides it.
* An opinion that a finding is a false positive must quote text that occurs
  in the file it names.  An uncited or mis-cited one becomes ``unclear`` and is
  counted, so the explainer can withhold judgement but not invent a reason.
* With no findings no model call is made; estimate mode sends nothing.
* Read-only: the skill is not touched.
"""
from __future__ import annotations

from pathlib import Path

from .ai import AiRun, untrusted_block
from .ai_runs import save_run
from .ai_listing import skill_record
from .ai_parse import OPINIONS, estimate_flag, items, opinion_row, quote_in, squash
from .risk import risk_file_listing, risk_scan

MAX_FINDINGS = 30
MAX_BODY_CHARS = 20_000
MAX_FILE_CHARS = 6_000
MAX_FILES = 15
_DOCUMENT = "SKILL.md"

_SYSTEM = (
    "You give a second opinion on advisory findings from a pattern scanner that "
    "flagged text in an AI coding-agent skill. For each finding say whether it is "
    "likely a real concern or likely a false positive (for example, a warning that "
    "tells the reader not to do the flagged thing). Back a false-positive opinion "
    "with an exact quote from the named file. Return only JSON."
)


def _files(record: dict) -> list[dict]:
    path = record.get("path")
    return risk_file_listing(path) if isinstance(path, str) and path else []


def _texts(record: dict, files: list[dict]) -> dict[str, str]:
    """The quotable text the model sees: the document body and script files."""
    texts = {_DOCUMENT: str(record.get("body") or "")[:MAX_BODY_CHARS]}
    for entry in files:
        if len(texts) > MAX_FILES:
            break
        if isinstance(entry.get("contents"), str):
            texts[str(entry["path"])] = entry["contents"][:MAX_FILE_CHARS]
    return texts


def _prompt(record: dict, findings: list[dict], texts: dict[str, str]) -> str:
    listed = "\n".join(
        f"[{i}] {f.get('severity', '?')} {f.get('kind', '')}: "
        f"{f.get('why') or ''} | matched: {f.get('evidence') or ''}"[:500]
        for i, f in enumerate(findings))
    parts = [untrusted_block(f"file {path}", text) for path, text in texts.items()]
    return (f"Skill: {record.get('name', '')}\nDescription: {record.get('description') or '(none)'}\n\n"
            + "\n\n".join(parts)
            + "\n\nScanner findings:\n" + untrusted_block("findings", listed)
            + '\n\nAnswer as JSON: {"opinions":[{"index":0,"opinion":"likely-real|likely-false-positive|unclear",'
              '"why":"<one sentence>","file":"<path>","quote":"<exact text from that file>"}]}')


def _opinion(item: dict, findings: list[dict], texts: dict[str, str]) -> tuple[dict | None, bool]:
    """One checked opinion, and whether a false-positive claim was demoted."""
    index = item.get("index")
    if not isinstance(index, int) or not 0 <= index < len(findings) or item.get("opinion") not in OPINIONS:
        return None, False
    opinion, path, quote = item["opinion"], item.get("file"), squash(item.get("quote"))
    cited = path in texts and quote_in(quote, squash(texts[path]), 6)
    demoted = opinion == "likely-false-positive" and not cited
    row = opinion_row(index, findings[index], "unclear" if demoted else opinion, item.get("why"))
    if cited:
        row.update(file=path, quote=str(item.get("quote"))[:300])
    return row, demoted


def _opinions(answer, findings: list[dict], texts: dict[str, str]) -> dict:
    out, seen, demoted, dropped = [], set(), 0, 0
    for item in items(answer, "opinions"):
        row, was_demoted = _opinion(item, findings, texts)
        if row is None or row["index"] in seen:
            dropped += 1
            continue
        seen.add(row["index"])
        demoted += was_demoted
        out.append(row)
    return {"opinions": sorted(out, key=lambda r: r["index"]),
            "uncited_demoted": demoted, "dropped_opinions": dropped}


def explain_findings(data_dir: Path, payload: dict) -> dict:
    """Scan one installed skill, then ask the model for demote-only opinions."""
    payload = payload if isinstance(payload, dict) else {}
    scope_id, name = payload.get("scope"), payload.get("name")
    record = skill_record(scope_id, name)
    files = _files(record)
    findings = risk_scan({**record, "files": files})
    total = len(findings)
    findings = findings[:MAX_FINDINGS]
    result = {"kind": "explain-findings", "scope": scope_id, "name": name,
              "findings": findings, "findings_total": total, "findings_shown": len(findings),
              "policy": "Opinions are advice beside each finding; no severity is changed and no finding is hidden."}
    if payload.get("local_only") is True:
        return {**result, "clean": not bool(findings), "local_only": True}
    if not findings:
        return {**result, "clean": True, "opinions": []}
    texts = _texts(record, files)
    run = AiRun(data_dir, "explain-findings", estimate_only=estimate_flag(payload))
    request = _prompt(record, findings, texts)
    plan = run.review_plan(payload, [scope_id, name, _SYSTEM, request]) if payload.get("reviewed") is True else {}
    answer = run.ask_json(_SYSTEM, request, max_output=2_000)
    result.update(plan)
    result.update({"clean": False, "files_sent": sorted(texts), "run": run.label(),
                   "egress": [f"{name}'s document and {len(texts) - 1} script file(s) (bounded) and "
                              f"{len(findings)} finding(s) go to the configured model."]})
    if answer is not None:
        result.update(_opinions(answer, findings, texts))
        result["run_id"] = save_run(data_dir, result)
    return result
