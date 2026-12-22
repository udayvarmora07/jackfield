# Skill picker: design (2026-12-18)

**Version 0.9.0 (draft)**

**AI manifest**: The contract of `sneck-pick`, the Rust program an agent's
prompt hook runs, and of the `sneck picker` command that installs it. Evidence
is in @docs/67-automatic-skill-selection-research-2026-12-17.md. Read before
changing the hook, its index, its session files or the installer.

## Approved by the maintainer

**[SPEC]** 2026-12-17: build the local picker; add one command, `sneck picker`
(preview, install, remove, status, test); write the hook program in Rust only,
with no Python fallback. The rest of Sneck stays stdlib Python. The picker is
off until the user installs it.

## Parts

| Part | Language | Does |
|---|---|---|
| `sneck-pick` (`native/sneck-pick/`) | Rust, no crates, `forbid(unsafe_code)` | scans the skill folders, keeps its own index, reads hook JSON, prints one suggestion or nothing |
| `sneck picker` | Python | previews and applies the agent config change, removes it, reports status, tries a prompt |

## Hook contract

**[SPEC]** `sneck-pick hook --agent claude-code|codex --data DIR`

1. Reads at most 4 MiB of stdin: one JSON object, up to its closing brace. It
   does not wait for end of file, because some hosts leave stdin open. Uses `prompt`, `session_id`
   and `agent_id`, nothing else. Unknown fields are ignored.
2. Prints nothing, or exactly one JSON object and a newline:
   `{"hookSpecificOutput":{"hookEventName":"UserPromptSubmit","additionalContext":"..."}}`.
   Never plain text and never a top-level `additionalContext`: Claude Code
   drops the second silently (anthropics/claude-code#96193).
3. Always exits 0 and writes nothing to stderr, including for bad JSON, a
   missing, old or damaged index, a full disk, a closed pipe and a panic.
   `SNECK_PICK_DEBUG=1` is the only way to get a reason, on stderr.
4. Never runs a program, opens a network connection, or writes outside
   `DIR/picker`.
5. Stays silent for an empty prompt, a prompt that starts with `/`, `$` or `!`,
   a prompt that already names an installed skill as `/name` or `$name`, a
   prompt that asks for no skills, a prompt that is only an approval or
   acknowledgement (whole-prompt match on a short word list, so "do all of them
   now" still counts), a host message such as `<task-notification>`, and a skill suggested to the same session
   and subagent in the last two hours. The limit is time-based because a
   compacted session can lose the earlier suggestion.
6. Before it names a skill, checks that the skill's `SKILL.md` still exists. A
   skill disabled or removed is never named.
7. Does nothing when `SNECK_PICK_OFF=1` is set or `DIR/picker/off` exists.
8. Gives up silently after one second, whatever it is doing. The installed hook
   timeout is 5 seconds, as a second line of defence.

**[SPEC]** The sentence: "The installed skill `NAME` may help with this task. If
it fits, load it before starting; otherwise ignore this note."

**[NOTE]** Chosen by the live benchmark on Claude Haiku, 24 prompts where the
suggested skill was wrong and 24 where it was right: this wording loaded the
wrong skill 0 of 24 times and the right one 20 of 24. The earlier sentence
("matches this request ... then follow it") loaded the right one 24 of 24 but
the wrong one 5 of 24; a more cautious "clearly fits" wording loaded the right
one only 17 of 24. A pushy wording made Haiku load a wrong skill 11 of 12 times.
With 24 prompts per group this is a screen, not proof that wrong loads never
happen (the 95% upper bound is about 14%). On Claude Sonnet the same wording
loaded a wrong skill 0 of 12 times and the right one 6 of 8 (the earlier
wordings: 0 of 12 and 8 of 8). Across both models it is 0 of 36 wrong and 26 of
32 right, against 25 of 32 for the "clearly fits" wording, so its edge on right
loads is not proven. Some runs stopped at the test's turn limit before loading
any skill and count as misses, more often for the cautious wordings; the
real-project benchmark before release must allow enough turns. NAME is the name the agent itself loads
the skill by, which can differ from the document's `name` field. It comes only
from the index, and
the scanner rejects a name with any character outside
ASCII letters, digits, `.`, `_` and `-`, or that starts with `.` or `-`. No description or body text is ever
put in the output, so a skill cannot use the picker to inject instructions.

**[SPEC]** `sneck-pick --version` prints `sneck-pick VERSION`.
`sneck-pick explain --data DIR` reads a plain prompt on stdin and prints JSON
with the ranking, for `sneck picker test` and the test suite.

## Files

**[SPEC]** Under the manager root, `picker/` (0700), files 0600:

- `bin/sneck-pick` (`.exe` on Windows): a copy of the program made by install.
  Agent settings point here, so upgrading, moving or uninstalling Sneck never
  leaves a hook that points at nothing, and the Codex command never changes.
  `status` compares its version with the installed one; install refreshes it.
- `index/AGENT.bin`: one file per agent, holding each skill's ranking entry
  and the file stamps it was built from. Never a source of truth: deleting it
  costs one rebuild. It ends with a checksum of the whole file, checked before
  anything in it is read, and is parsed all or nothing: counts and lengths are
  capped before memory is taken, names must be sorted and unique, numbers must
  be finite, and nothing may be left over. On any doubt the whole file is
  thrown away and rebuilt from the skill files, never partly salvaged. Written
  to a temporary file with a unique name, flushed and renamed, so a reader sees
  the old file or the new one; no lock file. A version field changes with the
  format, the ranking model or the scanning rules, and any other version is
  rebuilt. The file holds content only: which skills the agent's settings
  switch off is read fresh on every prompt.
- `sessions/HASH`: HASH is of agent, session id and subagent id, so any id is
  accepted and none becomes a path. One line per suggestion,
  `epoch<TAB>skill`. It exists to stop repeats and holds no prompt text. Files
  older than 30 days are removed when a new session starts. The install
  preview says that this record is kept, where, and for how long.

## Skill folders and freshness

**[SPEC]** Sneck has no single place that sees every skill change, and people
edit skill files directly, so the program keeps its own index fresh. Indexing
and prompt reading share one tokenizer, so they cannot drift apart.

- Personal skills only. Claude Code: `$CLAUDE_CONFIG_DIR/skills` or
  `~/.claude/skills`. Codex: `~/.agents/skills`, then `$CODEX_HOME/skills` or
  `~/.codex/skills`.
- **Project skills are never suggested.** A cloned repository can ship skills
  written to win every prompt, and Claude Code lets a project skill approve its
  own tools. Offering them needs a decision per repository, later.
- Left out: `SKILL.md.disabled`, `disable-model-invocation: true`, unreadable or
  malformed documents, unsafe names, and every skill the agent's own settings
  switch off for automatic use: Claude Code `skillOverrides` (`off`,
  `user-invocable-only`) and denied `Skill(name)` rules; Codex
  `[[skills.config]]` with `enabled = false` and `allow_implicit_invocation:
  false`. If such a setting is present and cannot be understood, the picker
  stays silent for the skills it could concern.
- Every prompt stats every `SKILL.md` (or `SKILL.md.disabled`) and each skill's
  `agents/openai.yaml`, and compares device, inode, size, modification time
  and inode change time on Linux and macOS; on Windows stable Rust offers only
  size, last-write time and creation time. A skill whose stamp differs is read
  again and only that skill's entry is rebuilt. As in git's index, a file whose
  modification time is not older than the index file's own is checked against
  a stored hash of its content, so an edit in the same instant as a save is not
  missed. An edit counts from the next prompt.
- The picker can save an incomplete rebuild and resume it on a later prompt.
  It does not rank an incomplete catalogue. An index save must fit the hook's
  deadline; on slow storage, a prompt may finish without saving any progress.
  Steady-state prompts do not write the index.
- A skill folder may be a link, because installers make them. `SKILL.md` must
  be a regular file. Folders, entries and bytes read are capped.
- When multiple folders declare the same skill name, exclude the name unless
  the copies can be shown to have equivalent files and invocation policy.
  Check for changes to sibling files as well as `SKILL.md` before making a
  suggestion from a mirrored skill. Keep the other skills eligible even if
  equivalence cannot be established.

**[?]** Plugin skills come next, from Claude Code's own record of enabled
plugins. Until then `sneck picker status` says that they are not covered.

## Accepted risks

**[SPEC]** These are known and accepted, and the install preview or docs say so:

- A process running as the same user can rewrite the index and make the hook
  name any skill whose name passes the name rule. It cannot put any other text
  into the agent's context. Such a process can already edit the agents' own
  settings, so this adds no new reach.
- A skill installed by a third party can be written to win common prompts. The
  picker then names it, and the agent loads its body. This risk comes with
  automatic suggestion itself; keeping project skills out removes the easiest
  route.
- On Windows, an edit that keeps the size and restores the last-write time is
  not seen until something else changes, because stable Rust cannot read the
  file's change time there.
- `CLAUDE_CONFIG_DIR`, `CODEX_HOME` and `HOME` are used only when absolute; a
  relative value would resolve inside the project and is ignored.

## Limits

**[SPEC]** Each agent can have up to 5,000 candidate personal skill folders.
Count each distinct folder with a `SKILL.md` or `SKILL.md.disabled` before
policy filtering or resolving duplicate skill names. Empty folders do not
count. Above 5,000, the hook stays silent, `sneck picker status` explains the
limit, and an explicit index build refuses it. A previous index does not
permit suggestions from a subset. The serialized index also has a 128 MiB
size limit; unusually large skill files can reach it below 5,000 folders.

**[NOTE]** Use 50–200 candidates as a product-focused benchmark range and
5,000 as an edge stress case. Neither is an observed user percentile.
[Codex telemetry](https://arxiv.org/html/2606.26959v1) measures whether a
user invokes any skill; [skills.sh install totals](https://vercel.com/blog/state-of-agent-skills)
measure install events, including installs from bundles. Neither gives a
per-user count of currently installed or enabled personal skills.
[Claude Code](https://code.claude.com/docs/en/skills) and
[Codex](https://developers.openai.com/codex/skills) also cap how much skill
metadata the model can see at once. Those context budgets are distinct from
the number of skill folders on disk.

**[SPEC]** The hook has a one-second deadline. It accepts at most 4 MiB of hook
input and keeps the full accepted prompt for the ranker's action-verb check.
Request extraction gets at most the first 1,000,000 characters, as in the
reference ranker. `sneck picker install` builds the whole index before writing
agent settings. If an existing hook cannot finish rebuilding within its
deadline, `status` points to a fresh `preview` and `install` for the same
agent. This rebuild can run beyond the hook deadline and leaves unchanged
agent settings alone.

**[NOTE]** A build with no valid index and no hook deadline can prepare
independent skill entries on up to four workers. It assembles and validates
the same index in enumeration order. Hooks and work resumed from a partial
index keep the sequential path.
**[NOTE]** Hook and explain share the same prompt checks. They normalize the
prompt once for the no-skills and approval rules, and look up explicit
mentions in the sorted index without collecting a second name list. The
tokenizer reuses slices of folded text and folds ASCII directly. When the
index has no mirror entries, the picker can skip assembling mirror groups:
enabled names are unique and the other entry kinds cannot be mirror copies.
Live stamp, duplicate, and policy checks still govern suggestions. The
existing model-version rule triggers a one-time cache rebuild for the changed
tokenizer source; the index format stays the same.
**[NOTE]** Ranking only builds the request prefix it will consume. It may stop
classifying later lines once the prefix is full and the retained text has
already met the threshold for avoiding the noisy-paste fallback. The action
cue still sees the full accepted prompt.
**[NOTE]** BM25 scoring reads term records with a checked slice cursor.
After the final query term is passed, the remaining records still get their
length checks. A truncated record still discards that skill's BM25 matches.
Score accumulation and the strict operating point are unchanged.
**[NOTE]** The index is format 4 (`native/sneck-pick/FORMAT.md`). Each term
is stored once in a shared dictionary; each skill's row holds fixed-width
term IDs. A partial save copies unchanged rows byte for byte and appends
only new terms, and a full build compacts the dictionary. The reader
still accepts format 2, and the writer falls back to it if the compact form
of a catalogue would exceed the file cap. An index written by an earlier
release is rebuilt once after upgrade, because its model version covers the
scoring and build sources.
Ranking from a compact row gives bit-identical scores to the format 2
payload; the golden tests check this. The all-or-nothing load, the whole-file
checksum and the freshness rules are unchanged.
**[NOTE]** With 256 or more skill folders, the per-folder `stat` calls run
on up to four threads before the usual in-order pass, which still decides
claims, the deadline and the 5,000 limit; below that they stay sequential.
Every folder is still checked on every prompt. After its output and every
file write are done, the hook exits without freeing memory it no longer
needs.

**[NOTE]** The fourth review measured median prompt times of 4.3 ms at 74
skills and 18.5 ms at 1,000, with realistic skill bodies on the reference
laptop. The review of the 5,000-skill limit measured 87 ms median and 99 ms
p99, with a 32.3 MB index. That fixture recovered from damage on its tenth
prompt on normal storage; an explicit build took about 12 seconds when
writes were limited to 4 MiB/s. Older tests above the supported limit could
stall indefinitely. The measurements describe those fixtures, and are not
recovery guarantees.

## Ranking

**[SPEC]** Maintainer decision 2026-12-18: ship entry B at its strict operating
point. B scores each skill by BM25 over name, description and body, with word
frequencies from a fixed reference table (Python source and documentation, PSF
licence), plus cosine similarity of averaged static word vectors
(potion-base-8M, MIT, trained from C4, ODC-BY), and names a skill only when the
fire score passes one fixed threshold. The port must give the same pick as the
frozen Python reference on every evaluation prompt.

**[NOTE]** Chosen by a rule written before scoring, on 558 locked prompts in four
sets (this machine's 74 skills; six catalogues of 3 to 300 public skills; the MIT
sets of holstered and skill-router). B strict against the keyword entry at its
default point: right 134 vs 127, wrong 9 vs 8, needless 1 vs 1 of 222; primary
utility 0.243 vs 0.180, paired bootstrap 99.9% in B's favour. Without the
46-prompt holstered set the two are close (0.215 vs 0.204). The word data is
4,882,661 bytes. It ships in the source archive and embedded in the platform
wheel executables; it is not in the pure wheel.

## Agents

**[SPEC]** Claude Code: `UserPromptSubmit` in `~/.claude/settings.json`, exec
form (`command` plus `args`), so no shell parses the path, `timeout` 5. Codex:
`~/.codex/hooks.json`, a quoted shell string; Codex stores a hash of the
definition and skips a changed one until the user trusts it in `/hooks`, so
the string must not change between releases.

**[SPEC]** Install follows the native-profile rules in
@docs/54-usage-lifecycle-lock-native-profiles-2026-11-20.md: CLI only, never a
REST route; a read-only preview with a plan token that install must match; a
private backup; remove takes out only Sneck's own entry. `status` runs
the installed hook once with a made-up prompt and reports whether it answered,
whether the entry appears twice, and for Codex whether it is trusted. If a settings file
does not round-trip byte for byte, Sneck prints the lines to add and changes
nothing.

**[NOTE]** OpenCode needs an in-process plugin, and a plugin that throws loses
the user's prompt; it comes after the first two are measured. Gemini CLI is
not installed on the reference machine, so its hook is unverified and is not
offered.

## Open

- **[?]** Comparing suggested with used skills needs transcripts. It must follow
  the existing `usage` consent (@docs/54-usage-lifecycle-lock-native-profiles-2026-11-20.md), and is not in
  the first version.
- **[?]** Staying silent when the top two skills are nearly tied (ocean does
  this): kept only if it helps on the labelled sets.
- **[?]** One suggestion per prompt: a prompt that needs two skills gets one.

## Before it ships

**[SPEC]** Both labelled sets pass (one person's 74 skills; other people's 3 to
300), and a live benchmark in a real project, with follow-up turns and with no
picker as the control, shows more right skills loaded and no drop in finished
tasks. Claude Code and Codex are measured separately, and results are never
claimed for an agent that was not measured.

## Review record

**[NOTE]** 0.3.0 follows a hostile review of 0.2.0. It removed project skills
(a cloned repository could have had its skill loaded), added the agents' own
off switches, the stable program copy, the one-second limit, the check on every
prompt and the time-based repeat rule.

**[NOTE]** 0.4.0 takes lessons from other projects' source and bug reports, ideas
only, no code: host notifications arriving as prompts
([meta-router #71](https://github.com/dmmdea/meta-router/pull/71)), index files torn by
a shared temporary name ([#80](https://github.com/dmmdea/meta-router/pull/80)), names
that the agent does not know and switched-off skills being suggested
([skill-advisor #9](https://github.com/DEEP-CONTENT/skill-advisor/pull/9)), and hooks
blocked by an open stdin ([skill-router #1](https://github.com/hussi9/skill-router/issues/1)).
