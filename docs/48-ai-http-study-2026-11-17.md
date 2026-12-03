# GOAT HTTP Routing Study — 2026-11-17

**Version 0.2.0**

**AI manifest**: Dated synthetic experiment using the product's actual provider
HTTP transport, with a reproduced reasoning-budget defect and its correction.
The 36/36 result is agreement with authored labels, not native-agent fidelity.
Inputs, results, metadata and hashes are retained in
@tools/ai_fidelity/evidence/2026-11-17/. Vendor setup and constraints:
@docs/47-commandcode-goat-api-2026-11-17.md.

## Method and result

**[SPEC]** The maintainer authorized the Command Code GOAT key from their CLI
configuration, then limited subsequent live model testing to DeepSeek V4.1
Flash or Muse Ember. The final run used `deepseek/deepseek-v4.1-flash` via the
OpenAI-compatible endpoint, configured with the existing `openai` provider and
base `https://api.commandcode.ai/provider/v1`. The key stayed in the study's
process environment; no new settings file or evidence artifact contains it.
Personal skill data was not used.

A private temporary HOME/data fixture contained four handwritten, non-executable
skills: haiku, rhyming couplet, measurement conversion and ISO date formatting.
Eight positive prompts and four near misses were saved through
`ai_skills.save_prompt_set`. The actual `ai_skills.trigger_test` path scanned
that library, captured its listing, ran its normal no-send preflight and sent
the routing requests through `AiRun`. There was no CLI simulator adapter and
no fake provider in this run. Three passes used seed 20261117 and successive
listing permutations; two batches per pass made six HTTP requests.

| Observed quantity | Result |
|---|---|
| Prompts / passes / observations | 12 / 3 / 36 |
| Matches to authored labels | 36 / 36 |
| Missing / invalid answers | 0 / 0 |
| Provider-reported input / output tokens | 3,087 / 1,815 |
| Cache-read tokens (included in input total) | 256 |
| Planned allowance including reasoning | 28,863 tokens |
| Configured run / day caps | 50,000 / 80,000 tokens |
| Native fidelity rate | Unavailable |

**[NOTE]** These token counts cover the final successful DeepSeek experiment.
They exclude earlier canaries and failed attempts. Actual plan-credit charges
were not independently checked in Command Code Studio. The product's existing
day admission policy counts completed input usage plus in-flight reservations;
the reservation now includes the full output allowance, including thinking.
No claim about a cash bill or total study cost follows from these counts.

## Defect reproduced and corrected

**[SPEC]** Before the correction, the first 10-prompt DeepSeek batch allowed
510 completion tokens. Captured response metadata showed `finish_reason:
length`, zero answer text and all 510 completion tokens attributed to
reasoning. A tiny Muse Ember canary likewise reported 174 reasoning tokens
within 188 completion tokens for an 11-character JSON answer. The retained
metadata contains lengths and counts, not reasoning text.

`skillsmgr.ai` now gives these two exact model IDs, when configured through
the `openai` provider, an additional 4,096-token allowance. No undocumented
effort setting is sent for them. One shared calculation supplies both the
wire limit and preflight/run/day-reservation estimates, also correcting the
existing GPT/Claude headroom admission gap. Thinking-only failures now record
the provider's usage before raising the clear error and releasing the
reservation, so that failure path does not erase recorded input usage.
Unknown model/provider combinations keep their prior request behavior.

Regressions cover the wire allowance, no-send estimate, refusal before a
request when caps are too small, usage retained on thinking-only failure,
subsequent day-cap admission and reservation cleanup. The current-tree
verification receipt is in @docs/06-progress-log.md.

## Native comparison and limits

**[NOTE]** Before the maintainer's model restriction, an initial Haiku HTTP
simulation completed with the same synthetic corpus. Its native Claude CLI
comparison produced 24 inconclusive cases and no agreement denominator.
A separate canary with each CLI version, 2.1.325 and 2.1.319, observed GOAT's
message-role schema rejection. The first direct HTTP attempt also used an
extra `/v1` and returned 404; its base URL was corrected before successful
simulation. These are setup/compatibility outcomes, not routing results.

After the model restriction, neither permitted model advertises Anthropic
Messages in the observed GOAT catalog. The existing native Claude harness
therefore cannot produce a same-model comparison through that service.
Command Code's documented JSON tool events do not themselves prove skill
activation. No further Claude/Haiku model request was made, and no model's
prose was used as native-invocation evidence.

The sample is small, authored and synthetic. It does not measure ordinary
interactive sessions, real libraries, other models, larger distractor sets,
body compliance or participant outcomes. Native listing/configuration equality
was not established. The broader fidelity task remains open for a supported,
observable native comparison; the product HTTP simulation portion is complete.

## 2026-11-18 — OpenCode observation feasibility

**[NOTE]** OpenCode 2.3.2 emitted a completed `tool_use` record with
`part.tool=skill` and `part.state.input.id=unit-fixture` when a fake
Chat Completions provider deliberately requested a synthetic skill. The next
request to the stub contained the skill's synthetic instruction marker.
There were three stub requests in total, including an initial request without
tools or a skill listing. The probe used `--standalone --format json`, a
private project and home, and a Linux network namespace with only loopback.
The script and sanitized summary are in
`/tmp/skillsmgr-remaining-20261118/opencode-probe.py` and
`/tmp/skillsmgr-remaining-20261118/opencode.vq650vre/summary.json`.

**[SPEC]** The tagged source shows that `run --format json` emits terminal
tool status for ordinary tool calls. The separate `session.skill.activated`
event belongs to explicit session activation and carries the skill body.
The model-facing listing filters denied, undescribed and manual-only skills.
The generic skill-list API provides registered skills. A future attended
comparison must capture the listing actually sent to the model, count and
bound all provider requests, and keep full bodies and raw streams out of its
retained evidence.
[Run event mapping](https://github.com/anomalyco/opencode/blob/v2.3.2/packages/cli/src/run/noninteractive.ts#L479-L594)
[Skill execution](https://github.com/anomalyco/opencode/blob/v2.3.2/packages/core/src/tool/plugin/skill.ts#L31-L64)
[Session activation](https://github.com/anomalyco/opencode/blob/v2.3.2/packages/core/src/session/session.ts#L233-L254)
[Model-facing listing](https://github.com/anomalyco/opencode/blob/v2.3.2/packages/core/src/skill/instructions.ts#L48-L72)

**[?]** GOAT interoperability and native routing agreement remain unmeasured.
The stub chose the tool call. An attended OpenCode study would measure
OpenCode's routing for the permitted model and listing, with Claude Code and
Command Code fidelity still unknown.

## 2026-11-20 — Saved corpus replay in OpenCode

The loopback-only `--replay-published-study` verified all 12 saved prompts
through OpenCode 2.3.2. Every tool-capable request contained the exact prompt
and the same names and descriptions for all four skills. The eight scripted
skill-call cases produced eight completed calls and eight follow-up requests
carrying the expected skill bodies. Four scripted no-call cases reached
successful stops with zero observed skill calls. There were 32 stub requests
and one observed ordered listing fingerprint across the corpus.

The native instructions and tool definitions still differ from the simulator
request. The stub was the decision maker in this replay, so the result supplies
no native routing agreement rate. An attended run still needs to check the
provider's current Chat Completions support for the exact permitted model,
bound its requests, and record provider and observed model identities.
The command and report fields are in @tools/ai_fidelity/README.md.

## 2026-11-20 — Repeatable offline OpenCode probe

[The development probe](../tools/ai_fidelity/opencode_probe.py) reproduces the
observation path with OpenCode 2.3.2. It checks the actual listing in the
model-facing instruction message, requires one completed skill tool event and
checks for the synthetic skill body in a subsequent provider request. The
server observed three requests, including two carrying the synthetic listing
and one carrying the completed result. The first request had no listing.
The probe retains the listing fingerprint and counts. Setup instructions are
in [the harness README](../tools/ai_fidelity/README.md#offline-opencode-compatibility-probe).

The fake provider controls the tool choice. Same-model native routing and
GOAT interoperability remain open for an attended comparison.

For that comparison, start with a fresh simulation of the permitted model
and the OpenCode fixture. Capture the OpenCode listing on the request that
offers the skill tool and check its names and descriptions against the
simulator's snapshot before comparing choices. The retained Claude-scoped
simulation documents that separate run. A request with no skill tool and
no listing still counts toward the provider budget. A failed or incomplete
native run stays out of the agreement denominator.

## 2026-11-21 — OpenCode-scoped simulator preflight

**[NOTE]** A fresh private fixture used the checksummed 12 prompts and four
skills from the original study. The product's simulator scanned the OpenCode
scope and produced the same names and descriptions as the native probe.
With three passes and seed 20261117, the DeepSeek V4.1 Flash configuration
estimated 28,863 tokens including the output allowances and made zero calls.
The separate OpenCode 2.3.2 replay reproduced eight completed skill calls
with follow-up bodies and four successful no-call cases in 32 stub requests.

**[?]** A live same-model result is still unavailable. The original GOAT route
is unavailable for this study. OpenRouter lists both permitted models as
metered offerings. A comparison through a different provider needs a new
simulation and native run using the same exact model and provider route.
[DeepSeek V4.1 Flash](https://openrouter.ai/deepseek/deepseek-v4.1-flash)
[Muse Ember](https://openrouter.ai/meta/muse-ember)

## 2026-11-30 — Offline replay recheck

**[NOTE]** All ten retained evidence hashes matched, the no-send join
validated all 12 cases and the 17 fidelity harness tests passed. A private
copy of OpenCode 2.3.2 matched the upstream release SHA-256 and ran in a
loopback-only network namespace. The replay observed eight scripted skill
calls with follow-up requests and four scripted no-call cases in 32
requests. The result verifies listing and observation compatibility for
these fixtures. Same-model native routing still needs an attended run
with a working provider. [OpenCode release](https://github.com/anomalyco/opencode/releases/tag/v2.3.2)

## 2026-11-30 — Offline comparison validation

**[NOTE]** The offline verifier requires a complete OpenCode-scoped saved
simulation, matching file and endpoint hashes, and one record for every
prompt and repeat. It uses the model returned by the provider on each
request. It excludes cases with a missing model or usage, a prompt or
listing mismatch, incomplete termination, or insufficient tool-result
evidence. Agreement measures the simulator's choice against the first
completed skill or a confirmed no-call. The report includes the number of
inconclusive and multiple-call cases.

The separate loopback replay exercised the request and stream extractor
with all 12 prompts on OpenCode 2.3.2. The stub produced eight successful
skill calls and four successful no-calls over 32 requests. Each
skill-capable request had the expected listing and prompt hashes. The
verifier rejects the replay's synthetic evidence. It checks the supplied
accounting and limits, and a future attended capture still needs to enforce
those limits as requests are sent. Native agreement remains unavailable.
See @tools/ai_fidelity/README.md.

## 2026-11-30 — Guarded OpenCode replay

**[NOTE]** The native capture guard now checks the wire request, reserves
estimated input and capped output before each send, and checks the
returned model and usage in the complete Chat Completions stream. The
request, run and day limits apply to admission in this process. An
unverified or over-limit response retains the attempt's accounting and
stops subsequent sends. Concurrent cases share the same reservations.

The loopback replay exercises the guard with the exact OpenCode 2.3.2
executable and scripted usage. All 32 requests across the 12 prompts settled
within the fixture limits. A separate one-request case refused the second
request, and a fixture with usage on the terminal choice settled three
requests. The replay remains synthetic evidence. The
attended study still needs a live transport with a verified estimator and
day accounting for the selected provider route, plus a fresh paired
simulation. See @tools/ai_fidelity/README.md.

Public OpenRouter endpoint records for both permitted IDs advertise tool
calling and an output-token parameter. Their underlying providers have
different limits. OpenRouter can route the same model and base URL to more
than one backend, so a paired study needs to constrain or record the
backend used by both sides. These records describe advertised capabilities.
Live interoperability still needs an attended check.
[DeepSeek endpoints](https://openrouter.ai/api/v1/models/deepseek/deepseek-v4.1-flash/endpoints)
[Muse Ember endpoints](https://openrouter.ai/api/v1/models/meta/muse-ember/endpoints)
[Provider routing](https://openrouter.ai/docs/guides/routing/provider-selection)

## 2026-11-30 — Paired OpenRouter route binding

**[NOTE]** The development path binds a saved OpenCode simulation and
native capture to the default OpenRouter endpoint and one backend slug.
The product simulator uses that policy only inside the private study
context. It checks observed model, backend and usage before a response
can enter the saved result. The native transport applies the same route
policy under the existing request guard. Comparison excludes missing or
different observed backends.

The mocked paired run produced the exact saved fixture through the
product simulator and passed a native exchange through the guard. A
route override was refused before transport. A live isolated OpenCode
relay, route-specific input estimates and attended provider verification
remain open. No live requests were sent for these checks.

The no-send preflight read the real synthetic skill folders and saved
prompt set under a disposable home. It estimated 28,863 tokens for three
passes. The check used the host UID with outbound calls blocked. The
remapped network-namespace attempt refused the data root because its
host-owned ancestors did not map to a trusted UID.

A separate prerequisite test passed a Unix socket pair into a child with
only the loopback interface. The child and host exchanged synthetic bytes,
and a subsequent subprocess launched with closed inherited descriptors had
no reference to that socket. This verifies the channel needed by an isolated
relay. An end-to-end relay and its confinement still need verification.

## 2026-11-30 — Isolated OpenCode relay

**[NOTE]** The pinned OpenCode 2.3.2 binary ran all 12 archived prompts
inside Bubblewrap. The development-only replay observed the expected eight
scripted skill calls and four scripted no-call outcomes across 32 requests.
A separate mocked OpenRouter run joined a saved simulation with all 12
native cases and verified the pinned backend across 24 native requests.
Both runs used scripted responses.

A local probe of the relay's launch arguments saw only the loopback
interface, no host environment marker, and no host home, config, run or var
directories. It also confirmed that a descendant launched with inherited
descriptors closed had no copy of the relay socket. The relay uses a fresh
bearer for each private listener and removes the CLI's case directory when
the case exits. Only the host guard holds the provider key. The fixed TLS
transport has a 30-second subprocess timeout. A sleeping child verified
timeout handling without a network request.

Route-specific input estimates and known day usage remain prerequisites to
attended capture. These checks supply no live same-model agreement result.
See @tools/ai_fidelity/README.md.

## 2026-11-30 — Shared paired-study accounting

**[NOTE]** The development path charges each simulator and native request
against the same study budget before sending. Each reservation includes a
caller-supplied estimate of the serialized request and the actual output
cap. The budget keeps reservations after settlement, records known overruns
and refuses further sends after an unverified exchange or an input count
above its estimate, even when the total still fits. The handoff uses
the same in-memory budget, saved simulation digest and OpenRouter key.
Native evidence includes the simulation charge for comparison against the
combined run limit. The ordinary product ledger still runs.

The checks cover one process and one study. Prior day usage is supplied by
the operator and must cover other activity using the same account. An
offline DeepSeek V4.1 renderer and tokenizer can help evaluate an estimator.
Their equivalence to a selected backend's request conversion still needs
verification. OpenRouter documents per-key spending and per-generation
usage, so an account's prior token usage needs a separate verified source.
[DeepSeek tokenizer](https://github.com/deepseek-ai/deepseek-recipe/blob/main/docs/tokenizer.md)
[OpenRouter key usage](https://openrouter.ai/docs/api/api-reference/api-keys/get-current-api-key)
[OpenRouter generation usage](https://openrouter.ai/docs/api/api-reference/generations/get-generation)

For one scripted paired pass, the hash-verified Linux x86-64
`deepseek-recipe` 0.2.0 wheel and V4.1 tokenizer ran in a separate
loopback-only namespace. The probe passed each exact request body to the
recipe, with the OpenRouter model name registered as an alias of the V4.1
Flash template. The tokenizer counted 985 input tokens over the two
simulator requests and 27,147 over the 32 OpenCode requests, including
bootstrap and scripted tool follow-ups. The simulator reserved 8,852 output
tokens. The native fixture reserved 2,048 output tokens using a 64-token
cap per send. That totals 39,032 tokens under the fixture assumptions.
This is a local feasibility estimate. The chosen backend's prompt
conversion and live usage still need verification. PyPI publishes the
wheel hash and lists no attestation for that wheel.
[Pinned tokenizer documentation](https://github.com/deepseek-ai/deepseek-recipe/blob/935817c66f5d6e64838f419692545f06787e485f/static/tokenizers/v41/README.md)
[DeepSeek recipe wheel](https://pypi.org/project/deepseek-recipe/0.2.0/#files)
