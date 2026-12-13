/* Help: shortcuts, what the words in the Skills table mean, and where Sneck keeps things. */
"use strict";

window.Jackfield.helpKeys = [
  [["/"], "Search skills, actions and pages"], [["Ctrl", "K"], "Search, from anywhere (⌘ K on a Mac)"],
  [["?"], "Show these shortcuts"], [["Esc"], "Close search, a panel or a dialog; cancel a confirm"],
  [["↑", "↓"], "Move through search results"], [["Enter"], "Open the highlighted result"],
  [["Ctrl", "S"], "Save while editing (⌘ S on a Mac)"], [["J", "K"], "Needs attention: next and previous item"],
  [["F"], "Needs attention: fix the reviewed item"],
];

window.Jackfield.register((app) => {
  app.component("jf-help-screen", {
    data: () => ({
      about: null, failed: false, keys: window.Jackfield.helpKeys,
      words: [
        ["ok", "On", "The agent has this skill and it is switched on."],
        ["off", "Off", "The skill is there but switched off. Its files are kept."],
        ["off", "Off in agent settings", "The agent’s own settings switch it off. Change it there, or from the side panel."],
        ["warn", "Different", "This copy’s text differs from the other agents’ copies."],
        ["warn", "Version 1 / Version 2", "Copies are split evenly between two versions. You choose which wins."],
        ["bad", "Can’t read", "The file is damaged or can’t be opened."],
        ["info", "Linked elsewhere", "A link to a folder Sneck won’t follow. The agent may still read it."],
        ["off", "Not a skill", "A file or hidden folder that isn’t a skill, such as README.md."],
        ["unk", "Unknown", "Sneck can’t see this, for example whether an agent loaded a skill in a session."],
        ["off", "–", "This agent doesn’t have the skill."],
      ],
    }),
    async mounted() {
      try {
        const body = await window.SkillManagerDomain.api("/api/stats");
        if (body && body.about) this.about = body.about; else this.failed = true;
      } catch { this.failed = true; }
    },
    template: "#jf-help-template",
  });
});
