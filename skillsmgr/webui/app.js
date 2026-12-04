/* Jackfield — Vue 3 application (no build step): composes the feature files
 * and the registered components into one app. Every read and write goes through
 * the documented REST API. */
"use strict";

const Domain = window.SkillManagerDomain;
const Model = window.SkillsV2Model;
const Jack = window.Jackfield;
if (!Domain || !Model || !Jack?.router) {
  const failure = document.createElement("div");
  failure.setAttribute("role", "alert");
  failure.style.cssText = "margin:2rem;padding:1rem;border:1px solid #b42318;border-radius:8px;font:15px/1.5 system-ui,sans-serif;color:#b42318;background:#fff;";
  failure.textContent = "Jackfield could not start: a script did not load. Reload the page; if it persists, the installed files are incomplete.";
  document.body.appendChild(failure);
  throw new Error("v2 scripts missing");
}

const app = Vue.createApp(Jack.compose());
Jack.install(app);
app.mount("#app");
