/* Jackfield wireframe: what the demo shows.
 * A view is one screen of the app. Its states are boards on the canvas (designs/final/light),
 * each with the props its `data-props` tweaks accept. A Round 9 state (TA-34…45) is tagged
 * 'ai' and is hidden when the "AI actions" switch is off; its "AI off" state is tagged 'off'.
 * Notes are [text, anchor]: the anchor is visible text in the board, where a numbered pin goes. */
'use strict';

/* states of one board: st('TA-34', 'state', ['page', 'shorten · check']) */
function st(board, prop, list, flag) {
  return list.map((v) => {
    const f = flag !== undefined ? flag : (/^AI off/.test(v) ? 'off' : (/^TA-3[4-9]|^TA-4/.test(board) ? 'ai' : ''));
    return { label: v, board, props: prop ? { [prop]: v } : {}, flag: f };
  });
}
const one = (board, label, props, flag) => ({ label, board, props: props || {}, flag: flag || '' });

const VIEWS = [
  /* ---------------------------------------------------------------- Start */
  { id: 'first-launch', g: 'Start', t: 'First launch', refs: 'A16',
    states: [one('A16', 'Looking (plays)', { step: 'play' }), one('A16', 'Scanning', { step: 'scanning' }), one('A16', 'Found', { step: 'found' })],
    notes: [['Shown once, while Jackfield reads each agent’s usual skill folder. Only reading; nothing on disk changes.', 'Welcome to Jackfield'],
      ['Each place fills in as it is read. Agents that aren’t on this computer say so and are left out.', 'Claude Code'],
      ['The card sits above a faded placeholder of the table, which fills in when you continue.', '']],
    data: 'Reads each agent’s documented skill folder from disk (GET /api/skills after the first scan).' },

  /* ---------------------------------------------------------------- Everyday */
  { id: 'skills', g: 'Everyday', t: 'Skills table', refs: 'ATA-01 · TA-37 · ATA-02 (phone)',
    states: [...st('ATA-01', 'state', ['found-gemini', 'returning', 'last-agent', 'no-agents', 'broken-file', 'project-missing', 'no-project-folders'], ''),
      ...st('TA-37', 'state', ['no match', 'ask · check', 'ask · result', 'ask · nothing fits', 'AI off · no match'])],
    phone: { board: 'ATA-02' },
    notes: [['The attention banner counts only places you track. “Fix one by one” opens Needs attention.', '3 skills need your attention'],
      ['A newly found agent is offered once: Track or Not now.', 'Found Gemini'],
      ['One row per skill, one column per tracked place, plus the chosen project. Each column header has its own menu.', 'Skill'],
      ['Each square opens the side panel, which says what will change before it changes.', 'Codex can use this skill'],
      ['When the filter finds nothing and AI actions are on, the empty result offers “Ask AI which skill fits” (TA-37).', '']],
    data: 'GET /api/skills (every scope); agent columns from the tracking settings; the project from the toolbar.' },

  { id: 'skills-states', g: 'Everyday', t: 'Skills table: more states', refs: 'A03',
    states: [one('A03', 'All four states')],
    notes: [['First launch summary, loading, no agents found and files changed on disk, drawn on one board.', '1 · First launch'],
      ['No agents found lists where Jackfield looked and offers to add a folder.', 'No agent skills found yet']],
    data: 'Same as the Skills table.' },

  { id: 'side-panel', g: 'Everyday', t: 'Side panel states', refs: 'A15',
    states: [one('A15', 'Evenly split', { start: 'split', outcome: 'done' }), one('A15', 'Unknown', { start: 'unknown', outcome: 'done' }),
      one('A15', 'Working', { start: 'working', outcome: 'done' }), one('A15', 'Failed', { start: 'failed', outcome: 'failed' })],
    notes: [['Two versions in two places each: nothing is preselected; you choose.', 'Two versions'],
      ['“Unknown” means Jackfield can’t tell whether the agent uses it; the panel says how to find out.', 'Can’t tell'],
      ['A change in progress keeps the panel open; a failure says what happened and that nothing changed.', '']],
    data: 'The square’s copy and its siblings from GET /api/skills/<name>.' },

  { id: 'skill', g: 'Everyday', t: 'Skill page', refs: 'A04 · TA-34',
    states: [one('A04', 'Page'), ...st('TA-34', 'state', ['page', 'page · result up to date', 'page · no similar skills', 'page · no test cases',
      'shorten · not connected', 'shorten · check', 'shorten · sending', 'shorten · result', 'shorten · no change', 'shorten · blocked', 'shorten · error', 'shorten · over limit',
      'trigger · check', 'trigger · result', 'evals · result', 'ablate · check', 'ablate · result', 'similar · result', 'improve · result', 'AI off'])],
    notes: [['Copies in every place, the same squares as the table. “Compare the copies” when they differ.', 'OpenCode has a different copy'],
      ['Edit, Edit with AI, Why isn’t it running? and the More menu (Add to agent, Move to Trash, Delete permanently) open their dialogs.', 'Edit'],
      ['Round 9 (TA-34): AI sits next to what it helps: Improve under the description, Shorten beside Size, a Testing section, Similar skills.', 'Round 9:'],
      ['Every AI action opens the same side panel: what will be sent, sending, result, error, over the limit.', '']],
    data: 'Copies and checks from GET /api/skills/<name>; size from the skill text; similar skills from GET /api/doctor?scope=all&hygiene=1; the last test result from POST /api/validate’s eval answer.' },

  { id: 'editor', g: 'Everyday', t: 'Editor', refs: 'A05 · TA-35',
    states: [one('A05', 'Editing'), ...st('TA-35', 'state', ['page', 'improve · check', 'improve · sending', 'improve · result', 'improve · unsaved changes', 'page · rewrite used', 'AI off'])],
    notes: [['Save to: every ticked place gets this exact version. A place with its own version says what replacing it means.', 'Save to'],
      ['Saving says how many copies change and that you can undo it.', 'Saving updates 3 copies'],
      ['Round 9 (TA-35): “Edit with AI” in the toolbar and “Improve with AI” under Description.', 'Round 9:']],
    data: 'GET /api/skills/<name> for every copy; saves through the same write path as the skill page.' },

  { id: 'new-skill', g: 'Everyday', t: 'New skill', refs: 'A06 · TA-36',
    states: [one('A06', 'Form'), ...st('TA-36', 'state', ['write', 'describe', 'draft · not connected', 'draft · check', 'draft · sending', 'draft · result', 'draft · error', 'draft · over limit', 'AI off'])],
    notes: [['The name is checked as you type, against each place.', 'Name'],
      ['Pick one or more places; each folder gets its own copy.', 'Add it to'],
      ['“What will be created” previews the row and the files. Nothing is written until Create.', 'What will be created'],
      ['Round 9 (TA-36): “Describe it, and AI drafts it” is an equal first choice; the draft lands in the same form.', '']],
    data: 'Templates from GET /api/templates; name checks against GET /api/skills; the AI draft from POST /api/ai/draft-skill.' },

  { id: 'why', g: 'Everyday', t: 'Why isn’t it running?', refs: 'A07',
    states: [one('A07', 'Checks')],
    notes: [['The first failed step is named at the top with what to do about it.', 'Claude Code’s own settings turn this skill off'],
      ['Each place is checked top to bottom: found, readable, switched on, settings allow it, actually loaded.', 'Found'],
      ['“Actually loaded” stays Unknown: agents don’t tell other programs. The note says how to ask the agent.', 'Why “Actually loaded” says Unknown']],
    data: 'Files and settings read from disk for each place.' },

  { id: 'attention', g: 'Everyday', t: 'Needs attention', refs: 'A08 · TA-38',
    states: [one('A08', 'List and detail'), ...st('TA-38', 'state', ['page', 'budget · check', 'budget · result', 'overlap · check', 'overlap · result', 'AI off'])],
    notes: [['A list on the left, one item at a time on the right. J and K move, F fixes.', 'To fix'],
      ['Nothing is preselected: you decide which version wins. The other copy goes to Trash, and you can undo.', 'Which version should every place use?'],
      ['Round 9 (TA-38): budget and near-duplicate items, each with an AI next step.', '']],
    data: 'Items from the skills list plus the hygiene report (budget and near-duplicate findings).' },

  { id: 'trash', g: 'Everyday', t: 'Trash & backups', refs: 'A09',
    states: [one('A09', 'Page')],
    notes: [['Trash lists removed skills with where they came from. Restore asks first (TA-29).', 'Trash'],
      ['Recent changes: today and yesterday.', 'Recent changes'],
      ['A backup holds your library only; agent folders need their own backup. Loading shows what changes first (TA-24).', 'Backups']],
    data: 'GET /api/trash (library and agents’ trash folders); recent changes from GET /api/history; backups are the library only.' },

  { id: 'backups', g: 'Everyday', t: 'Backups', refs: 'TA-24',
    states: st('TA-24', 'state', ['choose', 'review', 'changed since review', 'loaded'], ''),
    notes: [['Two downloads: your skills, or everything (never your AI key).', 'Download a backup'],
      ['Loading always shows what would be added and replaced before anything is written.', 'Load a backup']],
    data: 'Downloads from GET /api/export; loading previews through POST /api/import before anything is written.' },

  { id: 'search', g: 'Everyday', t: 'Search', refs: 'A13',
    states: [one('A13', 'Palette')],
    notes: [['Opens anywhere with / or Ctrl K. Skills first, then actions.', 'Skills'],
      ['Enter opens; arrows move; Esc closes.', 'Actions']],
    data: 'Searches the skills list already loaded, plus the action list.' },

  { id: 'not-found', g: 'Everyday', t: 'Not found', refs: 'A14',
    states: [one('A14', 'Skill name', { kind: 'skill name' }), one('A14', 'Any page', { kind: 'any page' })],
    notes: [['Says what was looked for and where. “Did you mean” offers the nearest name.', 'Did you mean'],
      ['Removed skills stay in Trash until you empty it.', 'Look in Trash']],
    data: 'Skill names from GET /api/skills.' },

  { id: 'help', g: 'Everyday', t: 'Help and shortcuts', refs: 'TA-23',
    states: st('TA-23', 'state', ['page', 'shortcuts sheet'], ''),
    notes: [['Shortcuts never fire while you type in a field. ? shows the sheet anywhere.', 'Keyboard shortcuts']],
    data: 'Static text, plus the version.' },

  /* ---------------------------------------------------------------- Advanced */
  { id: 'advanced', g: 'Advanced', t: 'Advanced', refs: 'TA-40 · ATA-03',
    states: [...st('TA-40', 'state', ['default', 'AI off']), one('ATA-03', 'AI assist group off', { groups: 'AI assist off' }), one('ATA-03', 'All groups off', { groups: 'all off' })],
    notes: [['Tools you need now and then, grouped by what you want to do. Type to find one.', 'Find a tool'],
      ['No AI group: each AI action sits next to the feature it helps; search still finds it by name.', 'Search also finds each AI action by name'],
      ['ATA-03 shows how a tool group switched off in What to track disappears.', '']],
    data: 'Static list; tool groups from the tracking settings.' },

  { id: 'install', g: 'Advanced', t: 'Install', refs: 'TA-01',
    states: st('TA-01', 'state', ['choose', 'offline', 'review', 'risky', 'added'], ''),
    notes: [['Every tool page has the same sidebar of all tools.', 'All tools'],
      ['Three sources: the skills.sh registry, a package command, or a folder on this computer.', 'Where from'],
      ['You read the skill and its checks before anything is added.', '']],
    data: 'skills.sh search; POST /api/install with a review step that runs the checks on the files first.' },

  { id: 'templates', g: 'Advanced', t: 'Templates', refs: 'TA-02',
    states: st('TA-02', 'state', ['built-in', 'yours', 'new', 'saved', 'no templates of yours'], ''),
    notes: [['The built-in default can’t be changed; yours can.', 'Built in'], ['{name} becomes the new skill’s name.', '']],
    data: 'GET /api/templates.' },

  { id: 'profiles', g: 'Advanced', t: 'Profiles', refs: 'TA-03',
    states: st('TA-03', 'state', ['view', 'preview', 'turned on', 'no profiles'], ''),
    notes: [['A profile only turns skills on. It never installs, deletes or changes their text.', 'Frontend work'], ['Turning one on previews every change first.', '']],
    data: 'GET /api/catalog/profiles.' },

  { id: 'update', g: 'Advanced', t: 'Update from folder', refs: 'TA-04 · TA-44',
    states: [...st('TA-04', 'state', ['choose', 'review', 'changed on disk', 'applied'], ''),
      ...st('TA-44', 'state', ['page', 'brief · check', 'brief · result', 'brief · error', 'compare · check', 'compare · sending', 'compare · result', 'compare · over limit', 'AI off'])],
    notes: [['Choose the copy, then the folder with the newer version.', 'Which copy to update'],
      ['Every file that changes is shown; a full copy of the folder is kept first, so you can roll back.', ''],
      ['Round 9 (TA-44): two optional AI steps in the review: explain the change, test old against new.', '']],
    data: 'The review and the full copy kept first from /api/source-updates/reviews and /api/source-updates/snapshots; AI steps from POST /api/ai/review-briefing and /api/ai/compare-edit.' },

  { id: 'copies', g: 'Advanced', t: 'Skill copies', refs: 'TA-05 · TA-45 · TA-05P (phone)',
    states: [...st('TA-05', 'state', ['browse', 'selected', 'preview', 'done', 'partly done'], ''),
      ...st('TA-45', 'state', ['page', 'diff · not connected', 'diff · check', 'diff · result', 'diff · error', 'AI off'])],
    phone: { board: 'TA-05P', prop: 'state', from: 'TA-05' },
    notes: [['One row per folder on disk. Counts at the top filter the list.', 'All'],
      ['Select several to turn them on or off, copy, tag or move them to Trash in one go, with one preview and one Undo.', ''],
      ['Round 9 (TA-45): compare two copies, and AI can explain what differs before you choose.', '']],
    data: 'GET /api/skills for every scope, one row per copy; batch actions through POST /api/batch/preview and /api/batch/execute; AI from POST /api/ai/copy-diff.' },

  { id: 'quality', g: 'Advanced', t: 'Quality', refs: 'TA-06 · TA-41 · TA-06P (phone)',
    states: [...st('TA-06', 'state', ['findings', 'problems only', 'partial', 'all clear'], ''),
      ...st('TA-41', 'state', ['page', 'budget · result', 'risk · check', 'risk · result', 'AI off'])],
    phone: { board: 'TA-06P', prop: 'state', from: 'TA-06' },
    notes: [['Everything that could stop a skill working well, in one list: problems, warnings and tips.', 'Findings'],
      ['Each finding says where it is and what to do.', ''],
      ['Round 9 (TA-41): Fit with AI on the budget bar, and a second opinion beside each risk finding.', '']],
    data: 'GET /api/doctor?scope=all&hygiene=1 (the hygiene report).' },

  { id: 'where', g: 'Advanced', t: 'Where agents look', refs: 'TA-07 · TA-42',
    states: [...st('TA-07', 'state', ['with project api', 'no project folder'], ''), ...st('TA-42', 'state', ['page', 'conflicts · check', 'conflicts · result', 'AI off'])],
    notes: [['Every folder each agent reads skills from, for you and for one project at a time. This page only reads.', 'Project folder'],
      ['Round 9 (TA-42): instruction files too, and lines in them that tell the agent opposite things.', '']],
    data: 'Agent folders and instruction files read from disk; candidate pairs found locally.' },

  { id: 'doctor', g: 'Advanced', t: 'Doctor', refs: 'TA-08',
    states: st('TA-08', 'state', ['not run yet', 'running', 'results', 'all fine'], ''),
    notes: [['Checks the index, Jackfield’s own data and every tracked folder. It changes nothing.', ''],
      ['To rebuild the index, it points to Settings → Index maintenance.', '']],
    data: 'GET /api/doctor?scope=all.' },

  /* ---------------------------------------------------------------- Settings */
  { id: 'settings', g: 'Settings', t: 'Settings', refs: 'TA-39',
    states: st('TA-39', 'state', ['connected', 'not set up', 'test failed', 'AI off']).map((s) => (s.flag === 'ai' ? Object.assign(s, { flag: '' }) : s)),
    notes: [['What to track sits at the top, with a one-line summary.', 'What to track'],
      ['Appearance (System, Light or Dark; Standard or Large; Regional format) is stored in this browser only.', 'Appearance'],
      ['AI service: provider, endpoint, key, caps per run and per day, test, and past runs. “Show AI actions” is the one switch that hides every AI action.', '']],
    data: 'Appearance in this browser; AI settings and today’s usage from GET /api/ai/settings.' },

  { id: 'tracking', g: 'Settings', t: 'What to track', refs: 'ATA-05 · ATA-06 (phone)',
    states: st('ATA-05', 'mode', ['returning', 'first-time', 'broken-file', 'loading', 'save-failed', 'changed-elsewhere'], ''),
    phone: { board: 'ATA-06', prop: 'mode', from: 'ATA-05' },
    notes: [['Choose what Jackfield shows. This only changes what you see here; nothing on disk changes.', 'Choose what Jackfield shows'],
      ['“Only here” counts skills that no other tracked agent has.', 'Only here'],
      ['Add other agent and Add project folder open their own pages.', '']],
    data: 'GET /api/tracking; skill counts from GET /api/skills.' },

  { id: 'add-agent', g: 'Settings', t: 'Add other agent', refs: 'ATA-07',
    states: st('ATA-07', 'state', ['filled', 'empty', 'errors', 'failed', 'edit'], ''),
    notes: [['Start with the folder it keeps its skills in; it must be inside your home folder.', 'Folder'], ['The name is filled in from the folder.', 'Name']],
    data: 'POST /api/tracking/check-folder reads the folder; saved through /api/tracking.' },

  { id: 'add-project', g: 'Settings', t: 'Add project folder', refs: 'ATA-08',
    states: st('ATA-08', 'state', ['filled', 'empty', 'no-skills', 'errors'], ''),
    notes: [['The Skills table shows one project at a time.', 'Project folder'], ['Nothing changes until you press Add.', 'What will be added']],
    data: 'POST /api/tracking/check-folder reads the folder; saved through /api/tracking.' },

  /* ---------------------------------------------------------------- Dialogs */
  { id: 'dlg-add', g: 'Dialogs', t: 'Add to another agent', refs: 'TA-26 · TA-43',
    states: [...st('TA-26', 'state', ['choose', 'ticked', 'added', 'partly added', 'closed'], ''),
      ...st('TA-43', 'state', ['page', 'port · not connected', 'port · check', 'port · sending', 'port · result', 'port · error', 'port · over limit', 'AI off'])],
    notes: [['Nothing is ticked when there are several places; the copy comes from the reference copy.', 'Choose where to copy it'],
      ['A partial result says how many copies changed and that Undo isn’t available.', ''],
      ['TA-43: ticking an agent shows what changes there, from each agent’s documentation, with “Explain with AI” drawn in place.', '']],
    data: 'Copies from GET /api/skills/<name>; porting facts from each agent’s documented rules.' },
  { id: 'dlg-trash', g: 'Dialogs', t: 'Move to trash', refs: 'TA-27', states: st('TA-27', 'state', ['choose', 'moved', 'one failed', 'closed'], ''),
    notes: [['Choose places; every copy can be restored from Trash & backups or with Undo.', 'Choose the places']], data: 'The skill’s copies.' },
  { id: 'dlg-delete', g: 'Dialogs', t: 'Delete permanently', refs: 'TA-28', states: st('TA-28', 'state', ['choose', 'deleted', 'one failed', 'closed'], ''),
    notes: [['Folded away under “Permanent removal”. No Undo and no trash restore; nothing is ticked.', 'Permanent removal']], data: 'The skill’s copies.' },
  { id: 'dlg-restore', g: 'Dialogs', t: 'Restore from trash', refs: 'TA-29', states: st('TA-29', 'state', ['confirm', 'working', 'destination taken', 'restored', 'trash'], ''),
    notes: [['Restore keeps supporting files and on/off state. If the destination is taken, both copies stay where they are.', 'Restore keeps']], data: 'The trash entry.' },
  { id: 'dlg-match', g: 'Dialogs', t: 'Make these match', refs: 'TA-30', states: st('TA-30', 'state', ['confirm', 'matched', 'partly matched', 'closed'], ''),
    notes: [['Copies come from each skill’s reference version. Existing folders that get replaced go to Trash.', '5 copies will match']], data: 'The ticked rows.' },
  { id: 'dlg-edit-ai', g: 'Dialogs', t: 'Edit with AI', refs: 'TA-31', ai: true,
    states: st('TA-31', 'state', ['describe', 'preview request', 'working', 'review', 'keep some', 'no change', 'problems', 'error', 'saved'], 'ai'),
    notes: [['Describe the change; the request is previewed before anything is sent.', 'What should'], ['Review the diff and keep some changes; a proposal that fails validation can’t be saved.', '']], data: 'The skill text; POST /api/ai/edit-skill (or /api/ai/edit-select for a selection).' },
  { id: 'dlg-why-run', g: 'Dialogs', t: 'Why didn’t this skill run?', refs: 'TA-32',
    states: st('TA-32', 'state', ['start', 'discovery checked', 'preview simulation', 'simulated', 'error', 'closed'], ''),
    notes: [['Discovery on disk, by each agent’s documented rules: which copy wins in a project.', 'Discovery on disk'], ['Simulate a request with your model (AI); nothing is sent until you press Send.', '']], data: 'Folders on disk; the simulation through the AI service.' },
  { id: 'dlg-broken', g: 'Dialogs', t: 'Broken copy help', refs: 'TA-33', states: st('TA-33', 'state', ['not readable text', 'can’t be read', 'unusual folder name', 'closed'], ''),
    notes: [['Opens only when Jackfield can’t fix it for you. Says what to do by hand.', 'What to do']], data: 'The broken file’s path and the parser’s error.' },
  { id: 'dlg-empty', g: 'Dialogs', t: 'Empty library trash', refs: 'TA-25', states: st('TA-25', 'state', ['confirm', 'trash', 'emptied'], ''),
    notes: [['Empties the library trash only; agents’ own trash folders are left alone. No Undo.', 'Empty library trash?']], data: 'The library trash.' },
];

/* Links on a board to a replaced board land on its replacement (each replaced board names it). */
const REPLACED = { 'A01': 'ATA-01', 'A02': 'ATA-02', 'A10': 'TA-40', 'TA-00': 'TA-40', 'A11': 'TA-34', 'A12': 'TA-39', 'ATA-04': 'TA-39', 'ATA-09': 'TA-34',
  'TA-09': 'TA-39', 'TA-10': 'TA-36', 'TA-11': 'TA-35', 'TA-12': 'TA-03', 'TA-13': 'TA-43', 'TA-14': 'TA-37', 'TA-15': 'TA-34', 'TA-16': 'TA-34',
  'TA-17': 'TA-34', 'TA-18': 'TA-34', 'TA-19': 'TA-41', 'TA-20': 'TA-42', 'TA-21': 'TA-38', 'TA-22': 'TA-41' };

/* Site map section for the AI side panel: one entry per AI action, opening its "what will be sent" step. */
const AI_ENTRIES = [
  ['Shorten a skill', 'skill', 'shorten · check'], ['Which requests pick it?', 'skill', 'trigger · check'], ['Does it help?', 'skill', 'evals · result'],
  ['Does every section earn its place?', 'skill', 'ablate · check'], ['Similar skills', 'skill', 'similar · result'], ['Improve a description', 'editor', 'improve · check'],
  ['Draft a new skill', 'new-skill', 'draft · check'], ['Which skill fits?', 'skills', 'ask · check'], ['Fit the listing budget', 'attention', 'budget · check'],
  ['Overlap check', 'attention', 'overlap · check'], ['Explain a risk finding', 'quality', 'risk · check'], ['Contradictions', 'where', 'conflicts · check'],
  ['Explain the differences', 'copies', 'diff · check'], ['Explain an update', 'update', 'brief · check'], ['Test old against new', 'update', 'compare · check'],
  ['What changes in another agent', 'dlg-add', 'port · check'], ['Edit with AI', 'dlg-edit-ai', 'describe'],
];

/* Six guided tours: [what to say, view, state label, text to highlight, AI on?] */
const TOURS = [
  { n: 'Fix a copy that drifted', d: 'Skills → Needs attention → compare → choose the version', steps: [
    ['Every skill and every place, in one table. The banner counts what needs a look.', 'skills', 'found-gemini', '3 skills need your attention'],
    ['A square opens the side panel: what this copy is, and exactly what would change.', 'skills', 'found-gemini', 'Turn off in Codex'],
    ['Needs attention takes one problem at a time. Nothing is preselected: you choose which version wins.', 'attention', 'List and detail', 'Which version should every place use?'],
    ['Skill copies compares the two versions side by side.', 'copies', 'page', 'Compare two copies'],
    ['AI can explain the differences first. It shows what it will send and to whom, then waits for Send.', 'copies', 'diff · check', ''],
  ] },
  { n: 'Shorten a skill with AI', d: 'Skill page → Shorten → what will be sent → result → review', steps: [
    ['The skill page shows its size. “Shorten with AI” sits right beside it.', 'skill', 'page', 'Shorten with AI'],
    ['The panel opens on the same page. First: exactly what will be sent, to whom, and the cost.', 'skill', 'shorten · check', ''],
    ['While it runs you can keep working.', 'skill', 'shorten · sending', ''],
    ['The result is a proposal with real figures. Nothing changes yet.', 'skill', 'shorten · result', 'Open the review'],
    ['Applying goes through the usual file-by-file review, with a full copy kept to roll back.', 'update', 'review', ''],
  ] },
  { n: 'Install a skill safely', d: 'Advanced → Install → review → risky → added', steps: [
    ['Advanced holds the tools you need now and then.', 'advanced', 'default', 'Install'],
    ['Pick where it comes from: the registry, a package command or a folder.', 'install', 'choose', 'Where from'],
    ['Review it: its files and checks, before anything is added.', 'install', 'review', ''],
    ['A risky finding shows its line, and you decide.', 'install', 'risky', ''],
    ['Then it goes to your library; you pick agents in the Skills table.', 'install', 'added', ''],
  ] },
  { n: 'Turn AI actions off', d: 'One switch hides every AI action everywhere', steps: [
    ['With AI actions on, each AI action sits next to the feature it helps.', 'skill', 'page', 'Shorten with AI', true],
    ['One switch: Settings → AI service → Show AI actions.', 'settings', 'connected', 'Show AI actions', true],
    ['Off: every AI action disappears. The connection and past runs stay.', 'settings', 'AI off', 'Show AI actions', false],
    ['The skill page without AI: the free facts and the usual actions.', 'skill', 'AI off', '', false],
    ['Back on.', 'skill', 'page', '', true],
  ] },
  { n: 'Remove and restore', d: 'Move to trash → delete permanently → Trash → Restore', steps: [
    ['Move to Trash lets you choose places; every copy can be restored.', 'dlg-trash', 'choose', 'Move “test-driven-development” to the trash?'],
    ['Then Undo is offered straight away.', 'dlg-trash', 'moved', ''],
    ['Permanent removal is folded away and says there is no Undo.', 'dlg-delete', 'choose', 'There is no Undo'],
    ['Trash lists removed skills with where they came from.', 'trash', 'Page', 'Trash'],
    ['Restore asks first, then says where the copy went.', 'dlg-restore', 'confirm', ''],
    ['Restored.', 'dlg-restore', 'restored', ''],
  ] },
  { n: 'First launch to first fix', d: 'Scan → table → side panel → Needs attention', steps: [
    ['On first launch Jackfield reads each agent’s usual folder. Only reading.', 'first-launch', 'Scanning', 'Welcome to Jackfield'],
    ['It reports what it found and offers the table.', 'first-launch', 'Found', ''],
    ['The table: one row per skill, one column per place.', 'skills', 'returning', ''],
    ['The banner leads to the first fix.', 'skills', 'found-gemini', 'Fix one by one'],
    ['One problem at a time, with its fix.', 'attention', 'List and detail', ''],
  ] },
];
