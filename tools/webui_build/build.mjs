/* Compile the web UI ahead of time (developer tool; users never run it).
 *
 *   npm ci --ignore-scripts --prefix tools/webui_build
 *   node tools/webui_build/build.mjs            write skillsmgr/webui/compiled/
 *   node tools/webui_build/build.mjs --check    fail when that folder is out of date
 *
 * The sources in skillsmgr/webui/ stay the only thing anyone edits. The output
 * holds the same scripts with every Vue template already turned into its render
 * function, so the browser neither compiles templates on each load nor needs
 * the `unsafe-eval` permission. manifest.json records the exact inputs; the
 * server (compiled_ui.py) serves the sources whenever they no longer match. */
process.env.NODE_ENV = "production"; // before Vue's compiler is loaded
import crypto from "node:crypto";
import fs from "node:fs";
import { createRequire } from "node:module";
import path from "node:path";
import { fileURLToPath } from "node:url";
import vm from "node:vm";

const require = createRequire(import.meta.url);
const { parse } = require("@babel/parser");
const { compile } = require("@vue/compiler-dom");
const esbuild = require("esbuild");

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "../..");
const SRC = path.join(ROOT, "skillsmgr/webui");
const OUT = path.join(SRC, "compiled");
const HEAD_SCRIPT = "preferences.js"; // sets the theme before first paint; stays separate
const VENDORED_VUE = "static/vendor/vue.global.prod.js";

const fail = (message) => { console.error("webui build: " + message); process.exit(1); };
const read = (file) => fs.readFileSync(path.join(SRC, file), "utf8").replaceAll("\r\n", "\n");
const sha256 = (text) => crypto.createHash("sha256").update(text).digest("hex");

const inputs = {};
const source = (file) => { const text = read(file); inputs[file] = sha256(text); return text; };

/* ---- What the page loads ------------------------------------------------ */
const html = source("index.html");
const eager = [...html.matchAll(/^<script src="([^"]+)"><\/script>$/gm)].map((m) => m[1]);
const own = eager.filter((file) => !file.startsWith("static/"));
const vendored = eager.filter((file) => file.startsWith("static/") && file !== VENDORED_VUE);
if (eager[0] !== VENDORED_VUE || own.at(-1) !== "app.js") fail("index.html loads its scripts in an unexpected order");

const code = Object.fromEntries(own.map((file) => [file, source(file)]));

const vueVersion = /vue v([\d.]+)/.exec(source(VENDORED_VUE))?.[1];
const runtimeFile = path.join(path.dirname(require.resolve("vue/package.json")), "dist/vue.runtime.global.prod.js");
for (const name of ["vue", "@vue/compiler-dom"]) {
  const installed = require(name + "/package.json").version;
  if (installed !== vueVersion) fail(`${name} ${installed} is installed but the page uses Vue ${vueVersion}`);
}

/* ---- Find every component template -------------------------------------- */
const looksLikeTemplate = (value) => value.type === "TemplateLiteral" || value.type === "BinaryExpression" ||
  (value.type === "StringLiteral" && /^#|</.test(value.value));

function templatesIn(text) {
  const found = [];
  (function walk(node) {
    if (!node || typeof node !== "object") return;
    if (Array.isArray(node)) { node.forEach(walk); return; }
    if (node.type === "ObjectProperty" && !node.computed && !node.shorthand &&
        node.key.name === "template" && looksLikeTemplate(node.value)) {
      found.push({ from: node.key.start, start: node.value.start, end: node.value.end });
    }
    for (const key in node) if (key !== "loc" && key !== "extra") walk(node[key]);
  })(parse(text, { sourceType: "script" }).program);
  return found.reverse(); // edit from the end so earlier offsets stay valid
}

/* Templates are joined from constants, so the scripts run once against inert
 * browser stand-ins and hand over the finished strings. */
const inert = () => new Proxy(function () {}, {
  get: (_, key) => (key === Symbol.toPrimitive ? () => "" : key === "then" ? undefined : inert()),
  apply: () => inert(), construct: () => inert(), set: () => true,
});
const strings = [];
const app = { component: () => app, directive: () => app, use: () => app, provide: () => app, mount() {}, config: { globalProperties: {} } };
const page = {
  __template: (id, value) => (strings[id] = value),
  console, setTimeout, clearTimeout, URL, URLSearchParams, TextEncoder, TextDecoder, Intl,
  document: inert(), history: inert(), navigator: { platform: "", userAgent: "", language: "en" },
  location: { hash: "#/skills", href: "http://127.0.0.1/", search: "", origin: "http://127.0.0.1" },
  localStorage: inert(), sessionStorage: inert(), addEventListener() {},
  matchMedia: () => ({ matches: false, addEventListener() {} }),
  Vue: { createApp: () => app, markRaw: (v) => v, h() {}, reactive: (v) => v, ref: (value) => ({ value }), computed: (v) => v },
};
page.window = page.self = page;
vm.createContext(page);

const marks = {};
function evaluate(file) {
  let text = code[file];
  marks[file] = templatesIn(text).map((mark) => {
    const id = strings.push(undefined) - 1;
    text = text.slice(0, mark.start) + `__template(${id}, (${text.slice(mark.start, mark.end)}))` + text.slice(mark.end);
    return { ...mark, id };
  });
  vm.runInContext(text, page, { filename: file });
}
vm.runInContext(source(HEAD_SCRIPT), page, { filename: HEAD_SCRIPT });
own.forEach(evaluate);
const deferred = Object.keys(page.Jackfield.lazy.scripts);
for (const file of deferred) { code[file] = source(file); evaluate(file); }

/* ---- Compile ------------------------------------------------------------ */
const byId = Object.fromEntries([...html.matchAll(/<template id="([^"]+)">([\s\S]*?)\n<\/template>\n/g)].map((m) => ["#" + m[1], m[2]]));
const rootOpen = html.indexOf(">", html.indexOf('<div id="app"')) + 1;
const rootClose = html.lastIndexOf("</div>", html.indexOf("<template id="));

function renderFunction(template, where) {
  const { code: out } = compile(template, {
    mode: "function", prefixIdentifiers: true, hoistStatic: true, comments: false,
    onError: (error) => fail(`${where}: ${error.message}`),
  });
  return `(function () {${out}\n})()`;
}

function compiled(file) {
  let text = code[file];
  for (const { from, end, id } of marks[file]) {
    let template = strings[id];
    if (typeof template !== "string") fail(`${file}: a template was never reached`);
    if (template.startsWith("#")) template = byId[template] ?? fail(`${file}: ${template} is not in index.html`);
    text = text.slice(0, from) + "render: " + renderFunction(template, file) + text.slice(end);
  }
  if (file === "app.js") {
    const mount = "Vue.createApp(Jack.compose())";
    if (text.split(mount).length !== 2) fail("app.js creates the app in an unexpected way");
    text = text.replace(mount, () =>
      `Vue.createApp(Object.assign(Jack.compose(), { render: ${renderFunction(html.slice(rootOpen, rootClose), "index.html")} }))`);
  }
  // Names stay readable so an error report still points somewhere useful.
  return esbuild.transformSync(text, {
    loader: "js", minifyWhitespace: true, minifySyntax: true, target: "es2022", charset: "utf8", sourcefile: file,
  }).code;
}

const output = {};
output["app.js"] = [
  'window.JackfieldScriptBase="compiled/";',
  fs.readFileSync(runtimeFile, "utf8"), ...vendored.map(source), ...own.map(compiled),
].map((part) => part.trimEnd()).join("\n;\n") + "\n";
for (const file of deferred) output[file] = compiled(file);
output["index.html"] = (html.slice(0, rootOpen) + html.slice(rootClose))
  .replace(/<template id="[^"]+">[\s\S]*?\n<\/template>\n/g, "")
  .replace(/^<script src="[^"]+"><\/script>\n/gm, "")
  .replace("</body>", '<script src="compiled/app.js"></script>\n</body>');

const sorted = (record) => Object.fromEntries(Object.entries(record).sort(([a], [b]) => (a < b ? -1 : 1)));
output["manifest.json"] = JSON.stringify({
  version: 1, vue: vueVersion, inputs: sorted(inputs),
  outputs: sorted(Object.fromEntries(Object.entries(output).map(([file, text]) => [file, sha256(text)]))),
}, null, 1) + "\n";

/* ---- Write or compare --------------------------------------------------- */
if (process.argv.includes("--check")) {
  const present = fs.existsSync(OUT) ? fs.readdirSync(OUT) : [];
  const stale = [...new Set([...present, ...Object.keys(output)])]
    .filter((file) => !present.includes(file) || read("compiled/" + file) !== output[file]);
  if (stale.length) fail(`out of date: ${stale.sort().join(", ")}. Run node tools/webui_build/build.mjs`);
} else {
  fs.rmSync(OUT, { recursive: true, force: true });
  fs.mkdirSync(OUT);
  for (const [file, text] of Object.entries(output)) fs.writeFileSync(path.join(OUT, file), text);
}
console.log(`webui build: ${strings.length + 1} templates, ${own.length} scripts in one file, ${deferred.length} loaded on demand`);
