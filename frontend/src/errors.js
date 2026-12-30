// Turns a failed request into something a person can act on.
export const LOST = 'Aamin could not reach its server. Check that it is still running, then try again.';
export const OLD_SERVER = 'The Aamin server is running an older version than this page. Close its window, start it again with start.bat, then reload this page.';
// Bare texts that web servers send when an address or method does not exist. They mean nothing to a user.
const BARE = new Set(['Method Not Allowed', 'Not Found', 'Internal Server Error']);

export function errorText(status, detail, fallback = 'The request could not be completed. Try again.') {
  if (typeof detail === 'string' && detail && !BARE.has(detail)) return detail;
  if (status === 404 || status === 405) return OLD_SERVER;
  if (status >= 500) return 'The Aamin server had a problem. Try again. If it keeps happening, restart the server.';
  return fallback;
}
