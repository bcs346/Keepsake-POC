// Same-origin JSON client for the BFF (agents/web/api/CONTRACT.md). Errors carry the API's code and message.
export class ApiError extends Error {
  constructor(status, code, message) { super(message); this.status = status; this.code = code; }
}

export async function api(path, { method = 'GET', body, signal } = {}) {
  let res;
  try {
    res = await fetch(path, {
      method, signal, credentials: 'same-origin',
      headers: body ? { 'Content-Type': 'application/json', Accept: 'application/json' } : { Accept: 'application/json' },
      body: body ? JSON.stringify(body) : undefined,
    });
  } catch (e) {
    if (e.name === 'AbortError') throw e;
    throw new ApiError(0, 'network', 'The app couldn’t reach the server. Check your connection.');
  }
  let data = null;
  const text = await res.text();
  if (text) { try { data = JSON.parse(text); } catch { data = null; } }
  if (!res.ok) {
    const d = data && data.detail;
    // Entra session ended (Easy Auth cookie expired): go back through sign-in, returning to the same screen.
    if (res.status === 401 && d && d.code === 'not_signed_in' && d.login && !sessionStorage.getItem('ks-relogin')) {
      sessionStorage.setItem('ks-relogin', '1');
      location.assign(`/.auth/login/aad?post_login_redirect_uri=${encodeURIComponent('/' + location.hash)}`);
    }
    const code = d && typeof d === 'object' && !Array.isArray(d) ? d.code : `http_${res.status}`;
    const msg = d && typeof d === 'object' && !Array.isArray(d) && d.message ? d.message
      : res.status >= 500 ? `The server didn’t answer (HTTP ${res.status}).` : `The request failed (HTTP ${res.status}).`;
    throw new ApiError(res.status, code, msg);
  }
  if (res.ok) sessionStorage.removeItem('ks-relogin');
  return data;
}

export function isAuthError(e) { return e instanceof ApiError && (e.status === 401 || e.status === 403); }

// Worth retrying: the DB waking (503 db_waking), the platform starting a replica (502/503/504) or a dropped connection.
export function isWaking(e) { return e instanceof ApiError && (e.status === 0 || e.status === 502 || e.status === 503 || e.status === 504); }

// What to tell someone waiting, true to the cause: the server's own words for db_waking, else plain facts.
// Called with no error when a load is just slow (nothing failed yet).
export function waitMessage(e) {
  if (!e) return 'Still loading…';
  if (e.code === 'db_waking') return e.message;
  if (e.code === 'db_busy') return 'The server is busy. Trying again…';
  if (e.status === 0) return 'Can’t reach the server. Trying again…';
  return 'The server didn’t answer. Trying again…';
}

// GET that rides out a cold start: retries while isWaking, for up to budgetMs, calling onWait(error) before each retry.
// Only for reads (a retried POST could run twice).
export async function apiWait(path, { signal, onWait, budgetMs = 150000 } = {}) {
  const until = Date.now() + budgetMs;
  for (let delay = 2000; ; delay = Math.min(delay * 1.5, 6000)) {
    try { return await api(path, { signal }); } catch (e) {
      if (!isWaking(e) || Date.now() + delay > until) throw e;
      if (onWait) onWait(e);
      await new Promise((r) => setTimeout(r, delay));
      if (signal && signal.aborted) throw e;
    }
  }
}
