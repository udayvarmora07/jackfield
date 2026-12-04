# Trigger simulation fidelity harness

This development-only script compares an existing saved-prompt trigger-test result
with Claude Code `Skill` tool events. It reuses a saved simulator result; explicit
agent execution may call the maintainer's configured provider and spend its account.
Those calls do not use the Jackfield AI usage ledger or caps. The prompt set and run must both be for `claude-code`, match exactly by prompt
text and expected skill, and contain a complete, untied simulation. All joins are
validated before the first N prompts are selected in saved order; this convenience
sample is not random. Default execution is a dry run and starts
no child process:

```sh
python3 tools/ai_fidelity/run.py --prompt-set /path/to/prompt-set.json \
  --simulation /path/to/trigger-test-run.json
```

Only a maintainer who is present should explicitly start the agent. The following
is an example, not an instruction to run it automatically:

```sh
python3 tools/ai_fidelity/run.py --prompt-set /path/to/prompt-set.json \
  --simulation /path/to/trigger-test-run.json --cwd /path/to/working-directory \
  --limit 5 --timeout 30 --max-budget-usd 0.10 --run-agent --maintainer-present
```

Each invocation has at most two turns and an approximate per-call spend limit.
The agent's client-side budget estimate can overshoot and can differ from the
bill. The script sends the original prompt through stdin and uses stream JSON;
it restricts built-in tools to `Skill`, requires an empty strict MCP configuration,
denies MCP tools, and does not persist sessions. It does not use bare mode, which
would disable skill discovery. Its timeout and output limits use POSIX process
groups; execution is unavailable on other platforms.

**This is not a sandbox.** Native configuration, hooks, project settings and
dynamic skill behavior may have side effects, including running code. Use only a
working directory, settings and skills the maintainer has inspected and trusts.
See the [Claude Code CLI reference](https://code.claude.com/docs/en/cli-reference)
for flag and version behavior. The observed agent's configuration and restricted
tool context may differ from a normal interactive session.

A conclusive case requires a successful terminal event and a matching successful
`tool_result` for every observed `Skill` invocation. A successful run with no
Skill call counts as none. Failed, missing, malformed, timed-out or oversized
streams are inconclusive and excluded from agreement; multiple calls are shown in
order. Agreement compares the first successful Skill call, not the full set of loaded skills.
The report counts multiple-call cases separately. Model prose is never evidence.
Legacy saved simulations do not contain a listing snapshot. A14 snapshots are
fingerprint-checked and reported when present; the native agent's listing and
configuration are still not captured for equality checks. These comparisons alone do
not establish fidelity under normal use.

The JSON report contains hashes rather than prompt text, and does not retain raw
transcripts or stderr. Hashes of predictable prompts are not anonymous. Reports
still contain skill names and model labels; treat them as potentially sensitive.

## Offline OpenCode compatibility probe

From the repository root, on Linux with unprivileged user and network namespaces
enabled, use a trusted OpenCode 2.3.2 executable:

```sh
unshare --user --map-root-user --net /bin/sh -c '
  ip link set lo up && exec python3 -m tools.ai_fidelity.opencode_probe --opencode "$1"
' probe /absolute/path/to/opencode
```

The probe requires a loopback-only network namespace. The loopback binding is the
fake provider's only security boundary. The probe uses a temporary home and
project and passes the CLI a synthetic credential. It limits provider requests
and CLI output, checks the model-facing listing and the completed skill event,
and prints counts plus a listing fingerprint. It retains no request bodies or
raw CLI streams. Use the exact version because the CLI event shape may change.

Rehearse the 12 saved prompts using the same isolation:

```sh
unshare --user --map-root-user --net /bin/sh -c '
  ip link set lo up && exec python3 -m tools.ai_fidelity.opencode_probe \
    --opencode "$1" --replay-published-study
' probe /absolute/path/to/opencode
```

The replay verifies the saved input checksums, the exact user prompt in
tool-capable requests, and the names and descriptions in OpenCode's
model-facing listing against the saved simulation. Each case starts with
a fresh home and project. Reports contain prompt hashes, scripted choices,
the observed listing hash and counts of completed tool calls and follow-up
requests. The replay also emits sanitized per-request observations and the
terminal stream outcome under `evidence`, with `source: loopback-stub` and
`usage_source: scripted`.

The stub scripts the authored outcome, including no-call cases. These
results establish observation and listing compatibility for the fixture.
Same-model agreement still needs an attended run with the permitted
provider. See @docs/48-ai-http-study-2026-11-17.md.

The probe runs all requests through `opencode_capture.CaptureBudget`. The
guard checks prompt and listing hashes on skill-capable requests, counts
bootstrap requests, and reserves estimated input plus the output cap before
the transport callback runs. It requests streamed usage, checks the returned
model and token counts, and retains the reservation if the transport fails.
An incomplete or over-limit response stops further sends through that guard.
The replay uses one guard across all 12 cases.

The response parser accepts usage on the terminal choice or in a separate
usage chunk before `[DONE]`. It keeps the model and token counts and ignores
billing metadata. [OpenRouter streaming example](https://learn.openrouter.ai/courses/first-request/stream-it)

The scripted provider uses a synthetic input estimate and usage. Its
`synthetic_charged_tokens` total verifies accounting in the replay. A future
attended transport needs a route-specific estimator, its own bounded reads,
and coordination with other usage on the provider account. The guard uses a
caller-supplied count of usage already recorded for the day and enforces
limits within one process.
The response parser verifies the returned metadata and cannot cap what a
provider bills. [OpenCode Chat Completions adapter at v2.3.2](https://github.com/anomalyco/opencode/blob/v2.3.2/packages/ai/src/protocols/openai-chat.ts#L3785-L3814)

## Offline comparison of attended OpenCode evidence

Run the verifier from the repository root after collecting observations for
an attended study:

```sh
python3 -m tools.ai_fidelity.opencode_compare \
  --prompt-set /path/to/opencode-prompts.json \
  --simulation /path/to/opencode-simulation.json \
  --native /path/to/sanitized-native-evidence.json
```

Use a complete saved-prompt simulation for the `opencode` scope and one of
the study models (`deepseek/deepseek-v4.1-flash` or `meta/muse-ember`). The
verifier reads three JSON files and prints a comparison to stdout. It rejects
the synthetic probe's report. Obtaining live evidence and enforcing request
and token limits during capture are separate steps. The verifier checks the
supplied records and cannot establish their authenticity or completeness at
the provider.

The native JSON has `schema: 1`, `kind: opencode-native-evidence`,
`source: attended`, and `opencode: opencode v2.3.2`. Its `provider`, `model`
and `endpoint_sha256` match the saved simulation. Match the endpoint digest
against SHA-256 of the UTF-8 JSON-encoded base URL, including JSON quotes.
Set `prompt_set_sha256` and `simulation_sha256` to SHA-256 of the exact
input file bytes. Supply `repeats` (1–5) and a `limits` object with
`requests_per_case` (1–6), `run_tokens` (1–50,000), `day_tokens`
(1–80,000), and `prior_day_tokens` from the day's existing usage.
New OpenRouter captures also record `prior_run_tokens` from the paired
simulation. This amount is included in `prior_day_tokens` and counts against
the combined run limit.

For OpenRouter, the saved simulation's `provenance.openrouter_route` and
the native evidence's `openrouter_route` must contain matching
`backend_slug` and `backend_name` values. Each request also carries
`observed_backend` from the response. A missing or different backend makes
the case inconclusive.

Include one record in `cases` for every saved prompt and repeat. Each record
has `prompt_sha256` (SHA-256 of the exact UTF-8 prompt), `expected` (skill
name or null), `trial` (one-based), `terminal` (`stop` or `incomplete`),
`completed_skills` in call order, and `requests` in send order. Each request
has `requested_model`, `observed_model` from the provider response,
`listing_sha256`, `prompt_sha256`, `tool_result_count` for the request's
cumulative context, `reserved_tokens` and `usage_tokens`. Requests without a
skill tool have null listing and prompt hashes. Record unavailable response
models or usage as null. The local extractor in `opencode_evidence.py`
derives the request hashes and stream outcome from OpenCode 2.3.2 data.

A conclusive case has a successful terminal event, the matching listing and
prompt in a skill-capable request, the expected model and known usage on
every request, and follow-up evidence for all completed calls. Include
incomplete trials so they appear in coverage. The comparison uses the first
completed call or a confirmed no-call and compares that with the simulator's
choice. The authored labels group the results. The report uses the larger of
reserved and observed tokens for each request when checking the recorded
limits. Treat the hashes and skill names as potentially sensitive.

## OpenRouter route binding for the paired study

`opencode_route.route_simulation` uses the product simulator and verifies
its saved prompt and listing snapshots against the retained study fixture.
It defaults to an estimate. Live execution requires explicit maintainer
presence, the selected model, and the default OpenRouter endpoint. The
private study context selects one backend slug, disables fallback, and
checks the observed backend, model, and usage on every response. Ordinary
Jackfield calls use their existing route policy. [OpenRouter provider routing](https://openrouter.ai/docs/guides/routing/provider-selection)

`OpenRouterStudyBudget` takes the route, a conservative estimator for the
serialized request, the verified usage already incurred that day, and the
run and day caps. Pass the same object to the live `route_simulation` call
and `opencode_route.RoutedCapture`. The capture also takes the original saved
simulation, the same provider key, and an output cap. The one-use budget
binds the saved simulation digest and credential in memory.

Both paths reserve estimated input and capped output before sending, then
keep the charge after settlement. An unverified response retains the
reservation and stops further admission. The budget covers one process.
Provider activity outside that process and any restart require separate
accounting. The native transport bounds request and response size and ends
the TLS subprocess after 30 seconds, including DNS and HTTP headers.

## Isolated OpenCode replay

On Linux with Bubblewrap at `/usr/bin/bwrap` and user namespaces enabled,
run the archived scripted replay with a trusted OpenCode 2.3.2 executable.

```sh
python3 -m tools.ai_fidelity.opencode_isolated --opencode /absolute/path/to/opencode
```

Bubblewrap gives each case a scratch directory and a network namespace
with loopback as its only interface. The relay checks a fresh per-case
bearer and uses a private Unix socket pair to reach the host guard. The CLI
receives only the relay bearer. The host guard keeps the OpenRouter key
and the case directory is removed after use. The configuration mounts
trusted system executables, libraries and checkout code read-only.
[Bubblewrap sandbox configuration](https://github.com/containers/bubblewrap#sandboxing)

The command emits `source: loopback-stub` and `usage_source: scripted`.
The paired integration also uses scripted responses to check the saved
simulator, guarded native requests and observed backend. An attended
study needs a verified input estimator and prior day usage for its route.

## Contradiction judge review

Use a saved contradiction-check run to prepare a packet for independent review.
The packet contains the two stored quotes and their layers for each pair sent
to the judge. It omits model verdicts, reasons and candidate ranking. Share
only reviewed quotes with people authorized to see them.

```sh
python3 -m tools.ai_fidelity.conflict_calibration \
  --run /path/to/saved-conflicts-run.json > /path/to/private-review.json
```

Have reviewers read the packet before seeing the saved run. Label a pair
`conflict` when the instructions cannot both be followed in the same
situation, `compatible` when they can both be followed or apply in different
situations, and `unclear` when the quotes are insufficient. Resolve any
reviewer disagreement independently of the model output, or record `unclear`.
Save a JSON object with `schema: 1`, `kind: conflict-judge-labels`, the
packet's exact `run_sha256`, and `labels` containing one `{id, verdict}` per
reviewed pair. A missing ID means that pair has no label. Preserve the
original saved run bytes for the join.

```sh
python3 -m tools.ai_fidelity.conflict_calibration \
  --run /path/to/saved-conflicts-run.json --labels /path/to/labels.json
```

The score reports counts only. Positive predictive value is the fraction of
the judge's `conflict` verdicts that the independent review also labeled
`conflict`. It is `null` for a partial run, a run without positive verdicts,
or a positive verdict with a missing or unclear label. The statistic
describes the heuristically selected candidate batch. A broader estimate
needs an appropriate sample of the intended candidate population.
[Positive predictive value definition](https://www.fda.gov/media/71147/download)
[AAPOR sampling disclosure standards](https://aapor.org/standards-and-ethics/disclosure-standards/)
