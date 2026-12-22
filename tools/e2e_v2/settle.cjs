/* Waits for the API reads a page starts, without waiting for the page before it. */
const SETTLE_LIMIT_MS = 30000;

// Neither Firefox nor Chrome always reports an outcome for a request that a
// navigation cuts off: `request.response()` then waits for ever. Those requests
// belong to the document being left, so forget them when the new document's
// response arrives, and once more when the browser switches to it: the old page
// keeps running between the two and can start reads there. Nothing in the new
// document can have made a request before the switch.
function trackRequests(target, prefix) {
  const pending = new Set();
  let arriving = null;  // address of the document whose response has arrived
  const address = url => url.split('#')[0];
  const start = request => { if (request.url().startsWith(prefix)) pending.add(request); };
  const finish = request => pending.delete(request);
  const arrive = response => {
    const request = response.request();
    if (request.isNavigationRequest() && request.frame() === target.mainFrame()) {
      pending.clear();
      arriving = address(request.url());
    }
  };
  // Also fires for hash changes inside a page, so only the switch to the
  // arriving document counts, and only once.
  const commit = frame => {
    if (arriving === null || frame !== target.mainFrame() || address(frame.url()) !== arriving) return;
    pending.clear();
    arriving = null;
  };
  const events = {request:start, requestfinished:finish, requestfailed:finish, response:arrive, framenavigated:commit};
  for (const [name, listener] of Object.entries(events)) target.on(name, listener);
  return {
    pending,
    stop() { for (const [name, listener] of Object.entries(events)) target.off(name, listener); },
    async settled(limit = SETTLE_LIMIT_MS) {
      let timer;
      const late = new Promise((_, reject) => {
        timer = setTimeout(() => reject(Error(`Still waiting after ${limit} ms for ` +
          [...pending].map(request => `${request.method()} ${request.url()}`).join(', '))), limit);
      });
      try {
        await Promise.race([late, Promise.all([...pending].map(async request => (await request.response())?.finished()))]);
      } finally { clearTimeout(timer); }
    },
  };
}

module.exports = {trackRequests};
