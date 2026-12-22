# Docs Index — Sneck

**Version 0.4.10**

**AI manifest**: Entry point to the project docs. Every doc **in this tree** follows HADS: H1 title, version line, AI manifest, then `[SPEC]`/`[NOTE]`/`[?]` block markers on their own bold lines — and `check_docs.py` now enforces those three header facts for every `docs/*.md`, plus valid local links/anchors, table integrity, and the surface-parity checks below. Project files that live at the repository root (`README.md`, `CONTRIBUTING.md`, `CHANGELOG.md`, `SECURITY.md`, `TODO.md`, `PLAN.md`, the threat model, the security report) carry their own header conventions and are deliberately outside the HADS contract. `docs/archive/` is outside the HADS header contract (`check_docs.py` globs `docs/*.md` non-recursively) but is still held to link, anchor, table and trailing-newline integrity, and carries the header facts by hand. The index was refreshed on 2026-10-05; flag stale facts in `06-progress-log.md`.

## Document map

| Doc | Covers | Load when |
|---|---|---|
| @docs/69-launch-research-and-roadmap-2026-12-21.md | Two loops of public research on user needs, rivals and launch readiness, ten feature ideas tested against the code, and a ranked feature list | Before choosing the next feature or preparing a launch |
| @docs/67-code-scanning-triage-2026-12-17.md | What each of the 131 code scanning alerts of 2026-12-17 turned out to be, what was fixed and what was not checked | Before triaging or dismissing a code scanning alert |
| @docs/67-automatic-skill-selection-research-2026-12-17.md | Why installed skills go unused, what has been measured about fixing it, open-source routers, and a measurement on this machine | Before designing skill routing, a prompt hook or a listing-budget change |
| @docs/66-grok-build-and-antigravity-2026-12-13.md | Where Grok Build (formerly Cursor), Antigravity and Gemini CLI load skills now, which copy wins, what is unknown, and the proposed app changes | Before changing the `cursor`, `gemini` or `antigravity` agent rows |
| @docs/65-feature-audit-2026-12-11.md | Feature audit, recovery regressions, browser and package checks, and remaining acceptance | Before using the audit as acceptance evidence |
| @docs/62-redesign-review-2026-11-28.md | In-depth review of the Paper build at Phase 5: design fidelity, UX, frontend, backend data safety, process; ranked fix-now and before-launch findings | Before Phase 5–8 fix work or the acceptance `/ux-review` |
| @docs/61-redesign-build-spec-2026-11-27.md | Build spec for the approved redesign (design system v13, one Skills table, four places): sources, tokens, components, architecture, screens, API mapping, phases 0–8, tests, open questions (detail in `docs/redesign-build/`) | Before any redesign build work in `skillsmgr/webui/` |
| [Redesign build and acceptance records](redesign-build/README.md#build-and-acceptance-records) | Build progress by phase, verification receipts and the Paper UX walkthrough | Before resuming acceptance or reviewing build status |
| [V2 parity design and migration](superpowers/specs/2026-11-06-v2-feature-parity-design.md) | Source inventory, visual contract, research and linked implementation/acceptance plan | Understanding the completed v2 migration and default switch |
| @docs/38-worktree-cleanup-2026-11-09.md | Audited merged-only branch/worktree cleanup, preservation decisions and recovery records | Before deleting remaining branches or recovering archived checkouts |
| @docs/37-codebase-untangling-2026-11-09.md | Structural refactor decisions, compatibility boundaries and current-tree evidence | Before changing shared workflows or continuing the untangle pass |
| @docs/35-open-decisions-resolved-2026-11-07.md | Resolved/deferred decisions for Codex TOML, sidecars, agent recovery, peer links and product direction | Before reopening a decision or implementing deferred work |
| @docs/31-combined-e2e-verification-2026-11-06.md | Combined frontend/backend verification, D1–D14 dispositions and accessibility limits | Before claiming UI or combined integration coverage |
| @docs/01-architecture.md | Data model, data-dir layout, FS vs SQLite roles | Any task touching data or paths |
| @docs/02-modules.md | Module-by-module inventory, constants, key behavior | Any edit to `skillsmgr/` internals |
| @docs/03-cli-surface.md | Every command, alias, flag, exit code | Web UI work (must mirror CLI) or CLI QA |
| @docs/04-store-api.md | `Store` public API + SQLite schema | Any UI/store integration |
| @docs/08-web-ui.md | Web UI architecture, REST API, frontend map | Any web UI build or testing |
| @docs/09-baseline-evidence-2026-09-07.md | Dated baseline checks and P0 reproductions | Before P0 hardening or branch integration |
| @docs/10-worktree-integration-comparison-2026-09-08.md | File-by-file comparison of unmerged worktrees and replay order | Before integrating candidate branches |
| @docs/11-integration-status-2026-09-08.md | Selective replay map, first-ten task status, artifact decision, and acceptance evidence | Before merging roadmap work |
| @docs/PRE-MERGE-CHECKLIST.md | Source, provenance, security, verification, and documentation gates | Before committing or merging changes |
| @docs/ADR-001-localhost-mutation-token.md | Decision not to add a per-process mutation token | Any localhost request-boundary change |
| @docs/12-agent-root-discovery-2026-09-08.md | Official discovery-root inventory, precedence/reload notes, and explicit uncertainties | Before changing supported consumer roots |
| @docs/13-audit-remediation-status-2026-09-11.md | Per-finding disposition (`FIXED`/`PARTIAL`/`OPEN`) for every ID in `DEEP-AUDIT-2026-09-11.md`, plus the remaining-work grouping and provenance | Before starting or resuming any deep-audit remediation work |
| @docs/14-competitive-product-business-strategy-2026-09-15.md | Dated competitor research, positioning, customer segments, monetization, GTM, metrics, and strategic decisions | Before changing product positioning, packaging, or business model |
| @docs/15-product-ux-delivery-plan-2026-09-15.md | Target IA and UX, phased workstreams, acceptance criteria, experiments, dependencies, and approval gates | Before cutting a product/UX/business roadmap milestone |
| @docs/16-product-baseline-2026-09-18.md | Synthetic DEL-01 fixtures, 100/1,000/10,000 full-inventory REST timings, and consent-safe measurement status | Before changing UI loading/grouping behavior |
| @docs/17-adoption-and-distribution.md | DEL-11 positioning, migration, proof-story, release claims, and design-partner protocol | Before publishing product or adoption claims |
| @docs/18-project-improvement-audit-2026-09-22.md | Dated whole-project audit, competitor review, community demand, scenarios, and prioritized improvement roadmap | Before selecting the next product, adoption, or maintenance milestone |
| @docs/19-safe-local-source-update-implementation-plan.md | Implementation-ready Luna Max handoff for exact-target local update review, apply, snapshots, and previewed rollback | Before implementing or reviewing the safe local source-update feature |
| @docs/20-skill-hygiene-report-implementation-plan.md | Implementation-ready handoff for deterministic, read-only hygiene evidence across observed skill instances | Before implementing or reviewing the Skill Hygiene Report |
| @docs/21-p0-trust-gate-and-release-metadata-hardening-plan.md | Implementation-ready handoff for rollback diagnostics, narrow static gates, deterministic docs discovery, Bandit review, and PEP 639 artifact metadata | Before implementing or reviewing P0 trust/release hardening |
| @docs/22-next-five-task-execution-plan-2026-09-23.md | Reconciled next-five queue: dependency PR triage, corrected release, full-inventory benchmarks, first-run guidance, and an opt-in agent management skill | Before selecting or executing the next audit-derived task |
| @docs/23-github-actions-dependency-pr-review-2026-09-23.md | Dated, evidence-backed verdicts for the five open GitHub Actions dependency PRs | Before updating or integrating those action pins |
| @docs/24-verified-findings-and-competitive-recommendations-2026-10-04.md | Verified defect findings plus a dated competitive/positioning review of the AI-agent skills-tooling market | Before planning release, positioning, onboarding, architecture, or UI work |
| @docs/25-design-partner-pilot-kit.md | Recruitment-ready pilot artifacts: session protocol, written consent form, de-identified note template | Before running or reporting any design-partner usability session |
| @docs/STATIC-ANALYSIS.md | Reviewed Ruff/Bandit scope, named dispositions, invariants, and rerun policy | Before changing security-sensitive process, archive, SQL, or optional-enrichment code |
| @docs/ADR-002-root-consumer-effective-state.md | Proposed root/consumer/instance/effective-state vocabulary and approval boundary | Any scope architecture or discovery-model change |
| @docs/ADR-003-registry-bridge-and-eval-harness.md | Offline registry bridge + file-based eval harness: decisions, surfaces, deferred halves | Any registry, install-preview, or eval-harness change |
| @docs/ADR-005-registry-network-and-provenance.md | Registry API browsing/fetching, cache/auth boundaries, snapshot integrity, and filesystem provenance | Any network registry or provenance change |
| @docs/ADR-006-catalog-metadata-and-batch-plans.md | Filesystem-owned tags/profiles, full-archive metadata, and exact-target batch plans | Any catalog or multi-selection change |
| @docs/ADR-007-adapter-catalog-and-project-workspaces.md | Read-only consumer adapters, precedence evidence, and contained project observations | Any workspace, adapter, or deployment-preview change |
| @docs/ADR-008-source-lock-and-update-preview.md | Read-only source identity, whole-tree candidate comparison, and review gating | Any provenance, source-lock, or update-preview change |
| @docs/ADR-009-backup-sync-dry-run-planner.md | Bounded manifests, dry-run deltas, three-way conflicts, and recovery evidence | Any backup, Git, or sync-planner change |
| @docs/ADR-004-team-sharing-signed-bundles.md | Team sharing design plus offline HMAC manifest evidence; crypto/distribution/metadata policy resolved, archive workflow unimplemented | Any bundle-signing, team-distribution, or review-workflow change |
| @docs/06-progress-log.md | Dated log of changes, decisions, bugs — **current receipts + bounded resident window** | Before/after any session; keep updated |
| @docs/archive/README.md | Index of `docs/archive/`: the resident-window rule, progress slices and completed task history | When current receipts and the live queue are not enough |
| @docs/archive/task-history-through-2026-11-17.md | Verbatim historical task milestones; open checkboxes there are not the live queue | Only for earlier task context |
| @docs/archive/06-progress-log-through-2026-11-17.md | Verbatim progress entries moved in the second archival pass | Only for earlier delivery context |
| @docs/49-read-only-compatibility-followups-2026-11-17.md | Grouped folders, project declarations, plugin intent and lockfile ambiguity boundaries | Before changing the read-only diagnostics |
| @docs/50-rust-size-and-performance-assessment-2026-11-17.md | Measured size/performance, Rust/native/hybrid tradeoffs and migration gates | Before changing language, runtime or UI stack |
| @docs/52-list-request-performance-2026-11-19.md | Profile and measured speed-ups of the all-scope list request, rejected options, equivalence pins | Before touching the list route, path containment helpers or response serialization |
| @docs/53-apm-and-interface-decisions-2026-11-20.md | APM audit handoff, v2 type-scale comparison and contrast measurements | Before extending APM support or changing the v2 type scale or palette |
| @docs/58-ai-authoring-and-skill-lifecycle-research-2026-11-22.md | User reports, comparable products, shipped AI inventory, and ranked authoring, evaluation and maintenance proposals | Before selecting the next AI feature or changing the skill authoring flow |
| @docs/59-ai-everywhere-research-2026-11-22.md | Per-surface AI coverage map and ranked post-authoring proposals: library health, model-upgrade recheck, honest test statistics, per-hunk accept, grounded drafting | Before choosing AI work beyond the shipped authoring flow |
| @docs/60-ai-features-research-loop-2026-11-22.md | Three-round multi-platform research loop (Reddit, X, YouTube, GitHub, HN, Bilibili, products, literature) with a fact-check, consolidated G1–G15 catalogue and proposed slice 2; raw reports in @docs/research/2026-11-22-ai-loop/README.md | Before choosing AI work after slice 1 |
| @docs/64-business-model-and-customer-2026-12-07.md | Who the product is for, what it is for, revenue models compared, prices to test, revenue-ranked changes and 30/90-day kill rules | Before pricing, positioning or choosing work for revenue |
| @docs/63-codebase-untangling-2026-12-04.md | Refactor decisions, Claude continuation, behavior fixes and deferred decisions | Before extending the storage, AI or frontend refactor |
| @docs/57-v2-mobbin-and-comparison-references-2026-11-21.md | Public Mobbin community references, narrow-screen diff walkthroughs and supporting-file evidence | Before revising selected-copy details, Sync map, Inbox or Recovery |
| @docs/56-v2-reference-selection-loop-2026-11-21.md | Cross-product shortlist, exact workflow comparisons, and the GitHub source review | Before revising v2 Skills, Install, Quality, Sync map or Recovery |
| @docs/55-v2-ui-reference-study-2026-11-21.md | Earlier reference selection and local v2 measurements | When comparing against the original discovery and recovery baseline |
| @docs/archive/06-progress-log-2026-09.md | Verbatim archived entries, 2026-09-04 … 2026-09-22 (160 entries) | Only when the resident log's pointer is not enough |
| @docs/archive/06-progress-log-2026-08.md | Verbatim archived entries, 2026-08-13 … 2026-08-16 (+2 undated) | Only for the pre-web-UI GTK4 era |
| @docs/07-context-strategy.md | Hot/warm/cold loading model, compaction anchors | Long sessions, context management |
| @docs/SESSION-CONTEXT.md | Fast re-anchor cache: current state, common tasks, gotchas | Start of any session (preferred over re-reading source) |

## Reading order

AI continuation records: @docs/41-ai-fidelity-study-2026-11-09.md (bounded
native-agent evidence) and @docs/42-ai-cli-ci-2026-11-09.md (approved CLI/CI
contract, recipe and verification). Repeatable local/CI checks:
@docs/43-ai-verification-automation-2026-11-10.md.

Latest whole-project review and ranked proposals (nothing approved):
@docs/45-project-review-and-suggestions-2026-11-13.md.
Primary-source verification of its vendor claims:
@docs/46-vendor-compatibility-verification-2026-11-17.md.
GOAT API setup and the real HTTP routing experiment:
@docs/47-commandcode-goat-api-2026-11-17.md and
@docs/48-ai-http-study-2026-11-17.md.

1. `AGENTS.md` (root, hot cache — 5 min).
2. `docs/README.md` (this file).
3. Topic docs just-in-time per the map above — never all at once.
4. `docs/06-progress-log.md` to sync on recent changes, then update it when done.
   It carries a digest plus entries dated **2026-09-23 onward**; older history is
   in `docs/archive/` — load it only when the digest's pointers are not enough.

## HADS conventions used here

- Version line within first 20 lines of each doc.
- AI manifest block before the first content section.
- `[SPEC]` = authoritative contract; `[NOTE]` = context/history; `[?]` = open question — resolve or remove it, never leave silently.
- Machine-checked by `check_docs.py`: header facts, links and anchors, table cell
  counts, CLI/REST/`Store` surface parity, and the session-context file inventory.

## Open questions

- `[?]` None for this index. Product, pricing, persistence, hosted-service, and
  distribution questions are owned by
  @docs/14-competitive-product-business-strategy-2026-09-15.md and
  @docs/15-product-ux-delivery-plan-2026-09-15.md. Architecture-specific
  questions remain in their ADRs. Resolved questions are recorded in
  06-progress-log.md.

Continuation implementation, triage and integration: @docs/30-backend-continuation-2026-11-06.md.
