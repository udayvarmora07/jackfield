"""Human-readable text for the report modules; presentation only."""

from __future__ import annotations

from . import colors
from .cli_output import home_display as _home_display, sanitize_text as _display
from .hygiene_base import THIN_DESCRIPTION_CHARS


def render_lockfile_text(lockfiles: dict | None) -> None:
    lockfiles = lockfiles or {}
    summary = lockfiles.get("summary") or {}
    if summary:
        print(
            "  lockfiles: declared {declared}; present {present}; missing {missing}; "
            "hash match {match}, differs {differs}, unverifiable {unverifiable}, "
            "not recorded {not_recorded}".format(**summary)
        )
    for key in ("global", "project"):
        lock = lockfiles.get(key) or {}
        render_lock_collisions_text(lock, key)
        if lock.get("state") and lock.get("state") != "ok":
            print(
                f"    {_display(str(key))} lock: {_display(str(lock.get('state')))} "
                f"({_home_display(str(lock.get('reason', '')))})"
            )
    if lockfiles.get("undeclared", {}).get("names"):
        print(f"    undeclared installed skills: {len(lockfiles['undeclared']['names'])}")
    for signal in lockfiles.get("unavailable_signals", []):
        print(f"    unavailable {_display(str(signal.get('signal', '')))}: {_home_display(str(signal.get('explanation', '')))}")

def render_lock_collisions_text(lock, kind):
    for collision in lock.get('name_collisions', [])[:5]:
        names = ', '.join(_display(str(name)) for name in collision['names'][:5])
        print(f"    {_display(str(kind))} lock shared folder: {names}; "
              f"{_home_display(str(collision['installed_path']))}")

def render_claude_listing_text(section: dict | None) -> None:
    if not section:
        return
    if not _render_claude_listing_summary(section):
        return
    render_claude_source_counts(section)
    render_cut_descriptions(section)


def _render_claude_listing_summary(section: dict) -> bool:
    chars = int(section.get("listing_chars", 0) or 0)
    budget = (section.get("budget") or {}).get("budget_chars_estimate") or 0
    candidates = (section.get("name_only_candidates") or {}).get("total", 0)
    if section.get("status") == "unknown":
        print(
            f"  Claude Code listing: {chars:,} chars; budget unknown "
            "(partial settings evidence)"
        )
        return False
    advice = _claude_candidate_advice(chars, budget, candidates)
    status = section.get("status")
    if status == "incomplete":
        print(
            f"  Claude Code listing: {chars:,} chars vs ~{budget:,} budget (estimate); "
            f"incomplete (observed sources only, real listing may be larger){advice}"
        )
    else:
        print(
            f"  Claude Code listing: {chars:,} chars vs ~{budget:,} budget (estimate){advice}"
        )
    return True


def render_claude_source_counts(section: dict) -> None:
    sources = section.get("sources")
    if not isinstance(sources, dict):
        return
    parts = []
    labels = {"personal": "personal", "plugins": "plugins",
              "synced_plugins": "synced plugins", "synced_skills": "synced skills",
              "project": "project"}
    for key, label in labels.items():
        info = sources.get(key)
        if not isinstance(info, dict):
            continue
        if info.get("state") == "unavailable":
            parts.append(f"{label} not observed")
            continue
        if info.get("state") == "disabled":
            parts.append(f"{label} not counted (disabled)")
            continue
        parts.append(
            f"{label} {int(info.get('listed', 0) or 0)} listed "
            f"({int(info.get('observed', 0) or 0)} observed)"
        )
    bundled = sources.get("bundled")
    if isinstance(bundled, dict) and bundled.get("counted") is False:
        parts.append("bundled not counted (real listing is larger)")
    if parts:
        print("  Listing sources: " + ", ".join(parts))

def render_cut_descriptions(section: dict) -> None:
    rows = [entry for entry in section.get("largest_cuts") or section.get("entries") or []
            if isinstance(entry, dict) and int(entry.get("cut_chars") or 0) > 0]
    rows.sort(key=lambda entry: (-int(entry["cut_chars"]), str(entry.get("name"))))
    for entry in rows[:5]:
        print(f"    cut: {_display(str(entry.get('name')))} loses {int(entry['cut_chars']):,} of "
              f"{int(entry.get('description_chars') or 0):,} description chars")
    if len(rows) > 5:
        print(f"    cut: {len(rows) - 5} more (see --json)")
    thin = sorted(_display(str(entry.get("name"))) for entry in section.get("entries") or []
                  if isinstance(entry, dict) and entry.get("thin"))
    if thin:
        more = f" and {len(thin) - 5} more" if len(thin) > 5 else ""
        print(f"    thin: {', '.join(thin[:5])}{more} (description under {THIN_DESCRIPTION_CHARS} chars)")

def _claude_candidate_advice(chars: int, budget: int, candidates: int) -> str:
    if budget <= 0 or chars < budget * 0.9 or not candidates:
        return ""
    noun = "candidate" if candidates == 1 else "candidates"
    return f"; {candidates} name-only {noun} (by size only)"

def render_agents_bridge_text(section: dict | None) -> None:
    """docs/29 H2."""
    if not section or section.get("state") != "observed":
        return
    total = int(section.get("missing_total", 0) or 0)
    if not total:
        return
    noun = "skill that is" if total == 1 else "skills that are"
    copy = next((r.get("command") for r in section.get("remedies", []) if r.get("kind") == "copy"), "")
    print(
        f"  Claude Code cannot see {total} {noun} only in ~/.agents/skills "
        f"(copy it with: {_display(str(copy))})"
    )

def render_cloud_reach_text(section: dict | None) -> None:
    if not section or section.get("state") not in {"observed", "partial"} or not section.get("total"):
        return
    counts = section["counts"]
    parts = [f"{int(counts['reaches'])} of {int(section['total'])} skills reach cloud sessions"]
    for status, wording in (("local_only", "only on this computer"), ("not_pushed", "committed but not pushed"),
                            ("unknown", "can't tell")):
        if counts[status]:
            names = ", ".join(_display(str(name)) for name in section["names"][status][:3])
            parts.append(f"{int(counts[status])} {wording} ({names}{', ...' if counts[status] > 3 else ''})")
    print(f"  Claude cloud check: {'; '.join(parts)}")
    if not section.get("account_sync_seen"):
        print("    No complete claude.ai sync was found here, so your account may have more skills")


def render_codex_config_text(section: dict | None) -> None:
    """codex#51044."""
    if not section or not section.get("total"):
        return
    total = int(section["total"])
    verb = "entry matches" if total == 1 else "entries match"
    print(f"  Codex config: {total} path {verb} no skill, so the on/off setting never applies")
    for entry in section.get("entries", []):
        hint = f" -> use {_home_display(str(entry['suggested_path']))}" if entry.get("suggested_path") else ""
        print(f"    {_display(str(entry.get('problem', '')))}: {_home_display(str(entry.get('path', '')))}{hint}")

def _codex_sources_suffix(section: dict) -> str:
    sources = section.get("sources")
    if not isinstance(sources, list) or not sources:
        return " from ~/.agents/skills"
    parts = []
    for row in sources:
        if not isinstance(row, dict):
            continue
        path = _display(str(row.get("path") or row.get("id") or "source"))
        state = row.get("state")
        if state == "unavailable":
            parts.append(f"{path} not counted")
        elif state == "disabled":
            parts.append(f"{path} 0 (disabled)")
        elif state == "partial":
            parts.append(f"{path} {int(row.get('listed', 0) or 0)} (partial)")
        else:
            parts.append(f"{path} {int(row.get('listed', 0) or 0)}")
    return f" ({', '.join(parts)})" if parts else ""


def _codex_listing_summary_line(section: dict) -> str:
    budget_info = section.get("budget") or {}
    budget = budget_info.get("budget_tokens")
    used = int(section.get("listing_tokens_estimate", 0) or 0)
    comparison = "budget unknown" if budget is None else f"vs {int(budget):,} budget"
    basis = _display(str(budget_info.get("basis") or "2% rule"))
    skills = int(section.get("listed_skills", 0) or 0)
    unknown = int((section.get("unknown_metadata") or {}).get("total", 0) or 0)
    suffix = _codex_sources_suffix(section)
    if unknown:
        return (f"  Codex listing: unknown ({unknown} unread metadata); known subtotal "
                f"~{used:,} tokens {comparison} ({basis}, estimate); "
                f"{skills} known skills{suffix}")
    return (f"  Codex listing: ~{used:,} tokens {comparison} ({basis}, estimate); "
            f"{skills} skills{suffix}")

def render_codex_explicit_only_text(section: dict) -> None:
    explicit = section.get("explicit_only") or {}
    if explicit.get("total"):
        names = ", ".join(_display(str(name)) for name in explicit.get("names", [])[:5])
        more = int(explicit["total"]) - min(5, len(explicit.get("names", [])))
        print(f"  Codex explicit-only (not shown to the model, invoke with $name): "
              f"{names}{f' and {more} more' if more > 0 else ''}")

def render_codex_description_mode_text(section: dict) -> None:
    info = section.get("description_listing")
    if not isinstance(info, dict):
        return
    mode = info.get("mode")
    if mode == "descriptions":
        print("  Codex listing descriptions: descriptions included "
              "(features.omit_skill_descriptions = false in user config)")
    elif mode == "names-only":
        configured = info.get("configured") is True
        reason = ("features.omit_skill_descriptions = true in user config"
                  if configured else
                  "default since 0.176.0, version dependent; set "
                  "[features] omit_skill_descriptions = false to include them")
        print(f"  Codex listing descriptions: names only ({reason})")
    else:
        print("  Codex listing descriptions: unknown "
              "(features.omit_skill_descriptions is unreadable or not a boolean)")


def render_codex_listing_text(section: dict | None) -> None:
    """codex#19679."""
    if not section:
        return
    if section.get("status") != "no_instances":
        print(_codex_listing_summary_line(section))
        render_cut_descriptions(section)
    render_codex_description_mode_text(section)
    render_codex_explicit_only_text(section)

def render_antigravity_listing_text(section: dict | None) -> None:
    if not section or section.get("status") == "no_instances":
        return
    used = int(section.get("listing_tokens_estimate", 0) or 0)
    budget = int(section.get("budget_tokens", 0) or 0)
    if section.get("status") == "over_budget_estimate":
        print(f"  Antigravity listing: ~{used:,} tokens vs {budget:,} shared budget "
              "(estimate); custom subagents, workflows and MCP tools not counted")
    else:
        print(f"  Antigravity listing: ~{used:,} tokens of a {budget:,} shared budget "
              "(estimate); custom subagents, workflows and MCP tools not counted, "
              "so the remainder is unknown")

def render_skills_dir_plugins_text(section: dict | None) -> None:
    """skills#2609."""
    if not section or not section.get("total"):
        return
    total = int(section["total"])
    bare = sum(1 for item in section.get("plugins", []) if not item.get("root_document"))
    plural = "" if total == 1 else "s"
    print(f"  Claude Code: {total} skills-dir plugin{plural} in ~/.claude/skills "
          f"({bare} without a root SKILL.md; copy each as a whole folder)")

def render_grouped_personal_text(section):
    section = section or {}
    for group in section.get('groups', [])[:5]:
        names = ', '.join(_display(str(name)) for name in group['skills'][:5])
        print(f"  Claude personal group {_display(str(group['name']))}: {names} "
              '(bounded folder observation; native discovery unknown)')

def render_codex_project_text(section):
    section = section or {}
    if section.get('state') == 'observed':
        value = section.get('include_instructions')
        declared = 'unobserved' if value is None else str(value).lower()
        print(f"  Codex project: include_instructions={declared}; "
              f"{int(section.get('total', 0))} rules declared (session effect unknown)")

def render_installed_code_text(section: dict | None) -> None:
    if not section or not section.get("skills"):
        return
    partly, skipped = (int((section.get(key) or {}).get("total", 0)) for key in ("partly_checked", "not_checked"))
    print(f"  Hidden code check: {int(section['checked'])} of {int(section['skills'])} skills read, "
          f"{int(section['flagged'])} to review; {partly} only partly read, {skipped} not read "
          "(finding nothing does not mean safe)")


def _render_signals(finding: dict) -> None:
    if finding.get("category") != "installed-hidden-code":
        return
    for signal in (finding.get("evidence") or {}).get("signals", []):
        print(f"    [{_display(str(signal.get('severity', '')))}] {_display(str(signal.get('kind', '')))}: "
              f"{_home_display(str(signal.get('evidence', '')))}")


def _render_hygiene_findings(findings: list) -> None:
    groups: dict[tuple[str, str], list] = {}
    order: list[tuple[str, str]] = []
    for item in findings:
        if not isinstance(item, dict) or item.get("category") != "validation":
            continue
        key = (str(item.get("severity", "error")), str(item.get("explanation", "")))
        if key not in groups:
            groups[key] = []
            order.append(key)
        groups[key].append(item)
    collapsed = {id(item) for items in groups.values() for item in items}
    for severity, explanation in order:
        count = len(groups[(severity, explanation)])
        noun = "finding" if count == 1 else "findings"
        print(f"  [{_display(severity)}] validation: {count} validation {noun}; "
              f"{_display(explanation)}")
    for finding in findings:
        if id(finding) in collapsed:
            continue
        print(
            f"  [{_display(str(finding.get('severity', 'info')))}] "
            f"{_display(str(finding.get('category', '')))}: "
            f"{_display(str(finding.get('title', '')))}"
        )
        print(f"    {_home_display(str(finding.get('explanation', '')))}")
        _render_signals(finding)
        for instance in finding.get("instances", []):
            location = instance.get("physical_path") or instance.get("path") or "path unavailable"
            print(
                f"    - {_display(str(instance.get('scope', '')))} / "
                f"{_display(str(instance.get('name', '')))}: {_home_display(str(location))}"
            )
        print(f"    follow-up: {_home_display(str(finding.get('recommendation', '')))}")


def render_hygiene_text(report: dict) -> None:
    summary = report.get("summary", {})
    print(colors.COLORS.bold("Skill Hygiene Report"))
    print(f"  scope: {_display(str(report.get('scope', '-')))}")
    print(
        "  observed records: {observed_records}; physical instances: {physical_instances}; "
        "logical names: {logical_names}".format(**summary)
    )
    print(
        "  findings: {finding_count} (errors {errors}, warnings {warnings}, info {informational}, "
        "unavailable {unavailable})".format(**summary)
    )
    render_installed_code_text(report.get("installed_code"))
    render_lockfile_text(report.get("lockfiles"))
    render_claude_listing_text(report.get("claude_listing"))
    render_agents_bridge_text(report.get("agents_bridge"))
    render_cloud_reach_text(report.get("cloud_reach"))
    render_codex_config_text(report.get("codex_config"))
    render_codex_listing_text(report.get("codex_listing"))
    render_antigravity_listing_text(report.get("antigravity_listing"))
    render_skills_dir_plugins_text(report.get("skills_dir_plugins"))
    render_grouped_personal_text(report.get('claude_grouped_folders'))
    render_codex_project_text(report.get('codex_project_config'))
    if summary.get("findings_truncated"):
        print("  findings returned are bounded; inspect the JSON limits/degraded evidence")
    _render_hygiene_findings(report.get("findings", []))
    if report.get("largest_instances"):
        print("  context hotspots:")
        for item in report["largest_instances"]:
            location = item.get("physical_path") or item.get("path") or "path unavailable"
            print(
                f"    {_display(str(item.get('name', '')))}: {item.get('tokens', 0)} tokens "
                f"({_home_display(str(location))})"
            )
    if report.get("degraded"):
        print("  degraded evidence:")
        for item in report["degraded"]:
            print(f"    {_display(str(item.get('section', 'scan')))}: {_home_display(str(item.get('reason', '')))}")
    if report.get("unavailable_signals"):
        print("  unavailable evidence:")
        for item in report["unavailable_signals"]:
            print(
                f"    {_display(str(item.get('signal', 'signal')))}: "
                f"{_home_display(str(item.get('explanation', 'not observed')))}"
            )

def _render_bundled_skills_text(report: dict) -> None:
    info = report.get("bundled_skills")
    if not isinstance(info, dict):
        return
    if info.get("state") == "disabled":
        print("  Codex bundled skills: disabled "
              "([skills.bundled] enabled = false in the Codex config read)")
    elif info.get("state") == "enabled":
        print("  Codex bundled skills: enabled "
              "([skills.bundled] enabled = true in the Codex config read)")
    else:
        print("  Codex bundled skills: unknown "
              "(a Codex config read is invalid or unreadable)")


def _render_configured_skills_text(report: dict) -> None:
    info = report.get("configured_skills")
    if not isinstance(info, dict):
        return
    shown = 0
    total = 0
    for source in info.get("sources") or []:
        if not isinstance(source, dict):
            continue
        label = _display(str(source.get("source") or "config"))
        if source.get("status") != "ok":
            print(f"  OpenCode skills config ({label}): {_display(str(source.get('status')))}")
            continue
        for entry in source.get("skills") or []:
            if not isinstance(entry, dict):
                continue
            total += 1
            if shown >= 10:
                continue
            shown += 1
            if entry.get("kind") == "http-catalog":
                print(f"  OpenCode HTTP catalog ({label}): "
                      f"{_home_display(str(entry.get('url') or ''))} (not observed; never fetched)")
            else:
                print(f"  OpenCode configured skill path ({label}): "
                      f"{_home_display(str(entry.get('path') or ''))}")
    if total > shown:
        print(f"  OpenCode configured skill sources: and {total - shown} more not shown")


def _render_config_observations(report: dict) -> None:
    _render_bundled_skills_text(report)
    _render_configured_skills_text(report)


def _render_skill_checks(checks: list | None) -> None:
    if not checks:
        return
    from .skill_checks import text_lines
    for line in text_lines(checks):
        print(_home_display(line))


def render_explain(report: dict) -> None:
    print(
        f"effective resolution for consumer {colors.COLORS.green(report['label'])} "
        f"({report['consumer']}) in {_home_display(report['project'] or '-')}"
    )
    print(f"  policy: {report['policy']}  resolution: {report['resolution']}")
    print(f"  source: {report['source']}")
    for name, entry in sorted(report["skills"].items()):
        winner = entry.get("winner")
        if winner:
            print(
                f"  {name}: {entry['resolution']} -> {winner['tier']} "
                f"({_home_display(winner['path'])})"
            )
        else:
            print(f"  {name}: {entry['resolution']} - {_home_display(entry['reason'])}")
        for shadowed in entry.get("shadowed", []):
            print(f"      shadowed by {entry['winner_tier']}: {_home_display(shadowed['path'])}")
        for loaded in entry.get("also_loads", []):
            print(
                f"      also loads ({entry.get('also_loads_reason')}): "
                f"{_home_display(loaded['path'])}"
            )
    for note in report.get("notes", []):
        print(f"  note: {_home_display(note)}")
    _render_skill_checks(report.get("checks"))
    _render_config_observations(report)
    for warning in report.get("warnings", []):
        print(f"  {colors.COLORS.yellow('warning:')} {_home_display(warning)}")


def _local_list(value: object) -> list:
    return value if isinstance(value, list) else []


def _render_local_edit_files(files: list, total: object) -> None:
    for item in files:
        if isinstance(item, dict):
            change = _display(str(item.get("change", "edited")))
            path = _display(str(item.get("path", "-")))
            print(f"  {change}: {path}")
    if isinstance(total, int) and total > len(files):
        print(f"  {total - len(files)} more files not listed")


def _render_local_edit_lists(files: list, replaced: list, kept: list,
                             replaced_total: object) -> None:
    if not files:
        for path in replaced:
            print(f"  replaced: {_display(str(path))}")
    else:
        if replaced:
            print("  replaced by this update: " + ", ".join(_display(str(path)) for path in replaced))
        if kept:
            print("  kept by this update: " + ", ".join(_display(str(path)) for path in kept))
    if isinstance(replaced_total, int) and replaced_total > len(replaced):
        print(f"  {replaced_total - len(replaced)} more replaced files not listed")


def _render_local_edit_snapshot(snapshot: object) -> None:
    if not isinstance(snapshot, dict) or not snapshot.get("will_be_saved"):
        return
    if snapshot.get("where"):
        print(f"  snapshot: a new folder inside {_display(str(snapshot['where']))}")
    if snapshot.get("how_to_restore"):
        print(f"  restore: {_display(str(snapshot['how_to_restore']))}")


def _render_local_edits(value: object) -> None:
    if not isinstance(value, dict):
        return
    print(f"local edits: {_display(str(value.get('state', 'unknown')))}")
    if value.get("sentence"):
        print(f"  {_display(str(value['sentence']))}")
    files = _local_list(value.get("files"))
    replaced = _local_list(value.get("replaced"))
    kept = _local_list(value.get("kept"))
    _render_local_edit_files(files, value.get("files_total"))
    _render_local_edit_lists(files, replaced, kept, value.get("replaced_total"))
    _render_local_edit_snapshot(value.get("snapshot"))


def render_update_preview(result: dict) -> None:
    target = result.get("target") or {}
    source = result.get("source") or {}
    print(f"target: {_display(str(target.get('name', '-')))}")
    print(f"scope: {_display(str(target.get('scope', '-')))}")
    print(f"path: {_display(str(target.get('physical_path', '-')))}")
    print(f"source: {_display(str(source.get('kind', '-')))} {_display(str(source.get('value', '-')))}")
    print(f"review: {_display(str(result.get('review_state', '-')))}")
    if result.get("review_expires_at"):
        print(f"expires: {_display(str(result['review_expires_at']))}")
    print(f"current hash: {_display(str(result.get('current_hash', '-')))}")
    print(f"candidate hash: {_display(str(result.get('candidate_hash', '-')))}")
    comparison = result.get("comparison") or {}
    for key in ("added", "removed", "changed", "line_ending_only"):
        values = comparison.get(key) or []
        print(f"{key.replace('_', ' ')}: {', '.join(_display(str(value)) for value in values) or '-'}")
    _render_local_edits(result.get("local_edits"))
    validation = result.get("validation") or {}
    print(f"validation: {'valid' if validation.get('valid') else 'blocked'}")
    for item in (validation.get("errors") or []) + (validation.get("warnings") or []):
        print(f"  {_display(str(item.get('level', 'notice')))}: {_display(str(item.get('message', item)))}")
    risk = result.get("risk") or {}
    print(f"risk: {_display(str(risk.get('policy', 'advisory-only')))}")
    for finding in risk.get("findings") or []:
        print(f"  {_display(str(finding))}")
    render_external_scan(result.get("external_scan"))
    print(f"activation preserved: {'yes' if result.get('activation_preserved') else 'no'}")
    print(f"snapshot required: {'yes' if result.get('snapshot_required_before_commit') else 'no'}")
    print(f"commit allowed: {'yes' if result.get('commit_allowed') else 'no'}")
    if result.get("review_id"):
        print(f"apply with: sneck update apply {_display(str(target.get('name', 'NAME')))} {result['review_id']} --scope {_display(str(target.get('scope', 'global')))} --yes")

def render_external_scan(evidence: dict | None, indent: str = "") -> None:
    if not evidence:
        return
    status = _display(str(evidence.get("status", "-")))
    print(f"{indent}external scan: {_display(str(evidence.get('tool', '-')))} {status} ({_display(str(evidence.get('mode', '-')))})")
    print(f"{indent}  policy: {_display(str(evidence.get('policy', '-')))}")
    if evidence.get("reason"):
        print(f"{indent}  reason: {_display(str(evidence['reason']))}")
    reported = evidence.get("reported") or {}
    if reported:
        print(f"{indent}  reported by tool: score {_display(str(reported.get('score', '-')))}, {_display(str(reported.get('recommendation', '-')))}")
    for finding in evidence.get("findings") or []:
        where = f"{finding.get('file') or '-'}:{finding.get('line') or '-'}"
        print(f"{indent}  {_display(str(finding.get('severity', '-')))} {_display(str(finding.get('id', '-')))} {_display(where)} {_display(str(finding.get('finding') or finding.get('pattern') or ''))}")
    if evidence.get("omitted"):
        print(f"{indent}  ... {evidence['omitted']} more findings omitted")
    for note in evidence.get("egress") or []:
        print(f"{indent}  egress: {_display(str(note))}")


def render_install_preview(plan: dict) -> None:
    print("registry preview (offline — no registry request, no execution)")
    print(f"  spec          {plan['spec']}")
    if plan["registry_id"]:
        print(f"  registry id   {plan['registry_id']}")
    if plan["page_url"]:
        print(f"  page          {plan['page_url']}")
    for index, link in enumerate(plan["audit_links"]):
        label = "audit" if index == 0 else ""
        print(f"  {label:<13} {link['url']}")
    print(f"  target scope  {plan['target_scope']}")
    print(f"  install       {plan['install_command']}")
    print(f"  hash          {plan['content_hash'] or 'not provided (registry reads need a Vercel OIDC token; deferred)'}")
    print(f"  trust         {'confirmed' if plan['trust_confirmed'] else 'not confirmed'}")
    for index, blocker in enumerate(plan["blockers"]):
        label = "blocker" if index == 0 else ""
        print(f"  {label:<13} {blocker}")
    print(f"  policy        {plan['policy']}")
