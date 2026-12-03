const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

module.exports = function loadJackfield(context, entry) {
  context.URLSearchParams ??= URLSearchParams;
  context.history ??= {
    state: null,
    replaceState(_state, _title, href) { context.location.hash = href; },
  };
  // Everything index.html loads after the libraries and first-paint script the tests supply or skip.
  const webui = path.dirname(entry);
  const html = fs.readFileSync(path.join(webui, 'index.html'), 'utf8');
  const files = [...html.matchAll(/<script src="([^"]+)"/g)].map((match) => match[1])
    .filter((file) => !file.startsWith('static/') && !['preferences.js', 'domain.js', 'model.js'].includes(file));
  for (const file of files) {
    const source = path.join(webui, file);
    vm.runInContext(fs.readFileSync(source, 'utf8'), context, { filename: source });
  }
};
