"""The browser suite waits for the new page's reads, never for the page it left.

Firefox gives no outcome for some requests that a navigation cut off. Waiting
for one of those used the whole fifteen-minute run (2026-12-16).
"""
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
const frame = {}, other = {};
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
  page.emit('request', request('/style.css'));
  const answered = request('/api/answered', {outcome: done});
  page.emit('request', answered);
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
            "before": 1, "afterNavigation": 0, "answered": "settled", "afterFinish": 0,
            "stuck": "Still waiting after 20 ms for GET http://x/api/stuck", "listeners": 0,
        })


if __name__ == "__main__":
    unittest.main()
