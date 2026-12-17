/* Waits for the API reads a page starts, without waiting for the page before it. */
const SETTLE_LIMIT_MS = 30000;

// Firefox never reports an outcome for some routed requests that a navigation
// cuts off: `request.response()` then waits for ever. Those requests belong to
// the document being left, so forget them once the new document's response
// arrives; nothing in the new document can have made a request before that.
function trackRequests(target, prefix) {
  const pending = new Set();
  const start = request => { if (request.url().startsWith(prefix)) pending.add(request); };
  const finish = request => pending.delete(request);
  const arrive = response => {
    const request = response.request();
    if (request.isNavigationRequest() && request.frame() === target.mainFrame()) pending.clear();
  };
  const events = {request:start, requestfinished:finish, requestfailed:finish, response:arrive};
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
