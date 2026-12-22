/* Search data and close-name matching for the shared palette and Not found. */
"use strict";

(function () {
  const jack = window.Jackfield;
  const { routeHref, skillHref, toolHref } = jack.router;
  const places = [
    { label: "Skills", path: "#/skills", text: "Find your skills and see where they live", icon: "list", tabIcon: "grid" },
    { label: "Needs attention", path: "#/attention", text: "Review differences and unreadable copies", icon: "warn" },
    { label: "Trash & backups", path: "#/trash", text: "Restore removed skills and manage backups", icon: "trash" },
    { label: "Advanced", path: "#/advanced", text: "Install, Quality, AI assist and more", icon: "tools", tabIcon: "menu" },
  ];
  const pages = [...places,
    { label: "Settings", path: "#/settings", text: "Theme, text size and maintenance", icon: "tools" },
    { label: "What to track", path: "#/settings/tracking", text: "Manage agents and project folders", icon: "tools" },
    { label: "Help", path: "#/help", text: "Shortcuts, what the words in the table mean, where Sneck keeps things", icon: "help" },
  ];
  const actions = [
    { label: "New skill", path: "#/new", text: "Create a skill in one or more places", icon: "plus" },
    { label: "Fix problems one by one", path: "#/attention", text: "Review skills that need attention", icon: "warn" },
    { label: "Show only skills with problems", path: "#/skills?only=problems", text: "Filter the Skills list", icon: "list" },
    { label: "Download a backup", action: "backup", text: "Save your skills in one file", icon: "arrow" },
    { label: "Switch theme", action: "theme", text: "Choose light, dark or match your computer", icon: "moon" },
    { label: "Refresh files", action: "refresh", text: "Read the skill folders again", icon: "arrow" },
    { label: "Add other agent", path: "#/settings/tracking/add-agent", text: "Track another agent's skills", icon: "plus" },
    { label: "Add project folder", path: "#/settings/tracking/add-project", text: "Track skills in a project", icon: "plus" },
  ];

  const normalize = (text) => String(text || "").trim().toLowerCase();
  const matches = (text, words) => words.every((word) => text.includes(word));
  const wordsOf = (query) => normalize(query).split(/\s+/).filter(Boolean);
  const namesOfAgents = (skill, agentName) => skill.tools.map((copy) => agentName(copy.scope)).join(", ");
  const skillMatches = (skill, words, agents) =>
    matches(normalize([skill.name, skill.description, skill.category, agents].join(" ")), words);

  /* A row's searchable text is normalized once and reused while the row's four
   * searched fields are unchanged (compared on every use, as candidateNames
   * does), so an in-place edit or a replaced row is never matched on old text. */
  const ROW_HAYSTACKS = new WeakMap();
  function haystackOf(row) {
    const { name, description, category, presentIn } = row;
    let cached = ROW_HAYSTACKS.get(row);
    if (!cached || cached.name !== name || cached.description !== description ||
        cached.category !== category || cached.presentIn !== presentIn) {
      cached = { name, description, category, presentIn,
        text: normalize([name, description, category, presentIn].join(" ")) };
      ROW_HAYSTACKS.set(row, cached);
    }
    return cached.text;
  }
  function filterRows(rows, query, options = {}) {
    const words = wordsOf(query), order = options.order || null;
    const onlyAttention = options.onlyAttention === true;
    const count = order ? order.length : rows.length;
    const result = [];
    for (let position = 0; position < count; position++) {
      const row = rows[order ? order[position] : position];
      if (row === null || typeof row !== "object") continue; // stale or out-of-range order index
      if (onlyAttention && !row.attention) continue;
      if (matches(haystackOf(row), words)) result.push(row);
    }
    return result;
  }

  const NAME_PARTS = new WeakMap();
  function candidateNames(skill) {
    if (skill === null || typeof skill !== "object") return [skill.name, ...skill.name.split("-")];
    let cached = NAME_PARTS.get(skill);
    if (!cached || cached.name !== skill.name) {
      cached = { name: skill.name, parts: [skill.name, ...skill.name.split("-")] };
      NAME_PARTS.set(skill, cached);
    }
    return cached.parts;
  }

  function closeName(value, skills) {
    const query = normalize(value);
    if (!query || query.length > 100) return null;
    const limit = query.length < 5 ? 1 : query.length < 10 ? 2 : 3;
    let best = limit + 1, guess = null;
    for (const skill of skills) {
      const candidates = query.includes("-") ? [skill.name] : candidateNames(skill);
      for (const candidate of candidates) {
        if (Math.abs(candidate.length - query.length) >= best) continue;
        const distance = editDistance(query, candidate, best - 1);
        if (distance < best) { best = distance; guess = skill; }
      }
      if (best === 0) break;
    }
    return guess;
  }

  function editDistance(left, right, limit) {
    const leftLength = left.length, rightLength = right.length;
    if (Math.abs(leftLength - rightLength) > limit) return limit + 1;
    if (limit === 0) return left === right ? 0 : 1;
    let start = 0;
    while (start < leftLength && start < rightLength && left.charCodeAt(start) === right.charCodeAt(start)) start++;
    let leftEnd = leftLength, rightEnd = rightLength;
    while (leftEnd > start && rightEnd > start &&
      left.charCodeAt(leftEnd - 1) === right.charCodeAt(rightEnd - 1)) { leftEnd--; rightEnd--; }
    const rows = leftEnd - start, columns = rightEnd - start;
    if (rows === 0) return columns <= limit ? columns : limit + 1;
    if (columns === 0) return rows <= limit ? rows : limit + 1;
    if (rows === 1) {
      for (let j = 0; j < columns; j++) if (left.charCodeAt(start) === right.charCodeAt(start + j)) return columns - 1;
      return columns <= limit ? columns : limit + 1;
    }
    const row = Array.from({length: columns + 1}, (_, n) => n);
    for (let i = 1; i <= rows; i++) {
      let diagonal = row[0];
      row[0] = i;
      let min = i;
      const leftCode = left.charCodeAt(start + i - 1);
      for (let n = 1; n <= columns; n++) {
        const above = row[n];
        const cost = leftCode === right.charCodeAt(start + n - 1) ? 0 : 1;
        const value = Math.min(above + 1, row[n - 1] + 1, diagonal + cost);
        row[n] = value;
        diagonal = above;
        if (value < min) min = value;
      }
      if (min > limit) return limit + 1;
    }
    return row[columns] <= limit ? row[columns] : limit + 1;
  }

  function skillMatch(skill, words, agentName) {
    const agents = namesOfAgents(skill, agentName);
    if (!skillMatches(skill, words, agents)) return null;
    return { label: skill.name, path: skillHref(skill.name), text: [skill.description, agents].filter(Boolean).join(" · "), icon: "grid" };
  }

  function search(value, skills, agentName, tools, toolEnabled) {
    const query = normalize(value).slice(0, 200);
    const words = wordsOf(query);
    const found = skills.map((skill, index) => {
      const item = skillMatch(skill, words, agentName);
      if (!item) return null;
      const rank = normalize(skill.name).startsWith(query) ? 0
        : matches(normalize([skill.name, skill.description].join(" ")), words) ? 1 : 2;
      return { item, rank, index };
    }).filter(Boolean).sort((left, right) => left.rank - right.rank || left.index - right.index)
      .map((match) => match.item);
    const toolActions = tools.filter((tool) => tool.commandLabel && toolEnabled(tool.id)).map((tool) => ({
      label: tool.commandLabel, text: tool.name + " · " + tool.text, path: toolHref(tool.id), icon: "tools",
    }));
    const hit = (item) => matches(normalize(item.label + " " + item.text), words);
    const actionsFound = [...actions, ...toolActions].filter(hit).slice(0, query ? 12 : 5);
    const pageHits = pages.filter(hit);
    if (query && found.length) {
      const text = String(value || "").trim().slice(0, 200);
      actionsFound.unshift({
        label: found.length === 1 ? "Show 1 match in Skills" : "Show all " + found.length + " matches in Skills",
        text: "Filter the Skills table by these words", path: routeHref("skills", { q: text }), icon: "bolt",
      });
    }
    const groups = [
      { title: "Skills", items: found.slice(0, 5) },
      { title: "Actions", items: actionsFound },
      { title: "Pages", items: pageHits },
    ];
    return groups.filter((group) => group.items.length);
  }

  jack.palette = { places, search, closeName, wordsOf, filterRows, matches: (text, words) => matches(normalize(text), words) };
})();
