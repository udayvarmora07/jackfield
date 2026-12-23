"""The browser suite waits for the new page's reads, never for the page it left.

Firefox gives no outcome for some requests that a navigation cut off. Waiting
for one of those used the whole fifteen-minute run (2026-12-16). Chrome does the
same for reads the old page starts after the new page's response has arrived but
before the browser switches documents (2026-12-22).
"""
import isolate_home  # noqa: F401  (first: a throwaway home folder)
import json
from pathlib import Path
import shutil
import subprocess
import unittest

SETTLE = Path(__file__).resolve().parents[1] / "tools" / "e2e_v2" / "settle.cjs"
DRIVER = r"""
const {EventEmitter} = require('node:events');
const {trackRequests} = require(process.argv[1]);
const never = new Promise(() => {});
let address = 'http://x/old#/a';
const frame = {url: () => address}, other = {url: () => 'http://x/'};
const page = Object.assign(new EventEmitter(), {mainFrame: () => frame});
const request = (path, {outcome = never, navigation = false, from = frame} = {}) => ({
  url: () => 'http://x' + path, method: () => 'GET', frame: () => from,
  isNavigationRequest: () => navigation, response: () => outcome});
const respond = made => page.emit('response', {request: () => made});
const done = Promise.resolve({finished: async () => null});
(async () => {
  const seen = {}, requests = trackRequests(page, 'http://x/api/');
  const outcome = promise => promise.then(() => 'settled', error => error.message);
  page.emit('request', request('/api/left-behind'));
  respond(request('/api/read'));
  respond(request('/frame', {navigation: true, from: other}));
  seen.before = requests.pending.size;
  respond(request('/', {navigation: true}));
  seen.afterNavigation = requests.pending.size;
  // The old page is still running: it changes its own hash and starts a read.
  page.emit('framenavigated', frame);
  page.emit('request', request('/api/late-from-old-page'));
  page.emit('framenavigated', other);
  seen.beforeCommit = requests.pending.size;
  address = 'http://x/#/b';
  page.emit('framenavigated', frame);
  seen.afterCommit = requests.pending.size;
  page.emit('request', request('/style.css'));
  const answered = request('/api/answered', {outcome: done});
  page.emit('request', answered);
  // A later hash change in the new page must not forget its own reads.
  address = 'http://x/#/c';
  page.emit('framenavigated', frame);
  seen.afterHashChange = requests.pending.size;
  seen.answered = await outcome(requests.settled(2000));
  page.emit('requestfinished', answered);
  seen.afterFinish = requests.pending.size;
  page.emit('request', request('/api/stuck'));
  seen.stuck = await outcome(requests.settled(20));
  requests.stop();
  seen.listeners = page.eventNames().length;
  console.log(JSON.stringify(seen));
})();
"""


@unittest.skipUnless(shutil.which("node"), "Node is required")
class BrowserSuiteSettleTests(unittest.TestCase):
    def test_only_the_new_pages_reads_are_waited_for_and_the_wait_ends(self):
        done = subprocess.run(["node", "-e", DRIVER, str(SETTLE)],
                              capture_output=True, text=True, timeout=30)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(json.loads(done.stdout), {
            "before": 1, "afterNavigation": 0, "beforeCommit": 1, "afterCommit": 0,
            "afterHashChange": 1, "answered": "settled", "afterFinish": 0,
            "stuck": "Still waiting after 20 ms for GET http://x/api/stuck", "listeners": 0,
        })


if __name__ == "__main__":
    unittest.main()
