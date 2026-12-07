// Client-side state. The role lives in localStorage (CONTRACT.md "Role"). The open Ask thread is remembered per user in
// localStorage, so it comes back after a refresh or a closed tab; the thread itself lives on the server.
const ROLE_KEY = 'ks.role';
const THREAD_KEY = 'ks.thread';
const ROLE_OTHER_KEY = 'ks.roleOther';
const CAME_FROM_KEY = 'ks.cameFrom';

export const state = { me: null, config: null, feed: null, route: null, prevRoute: null };

function read(store, key) { try { return store.getItem(key); } catch { return null; } }
function write(store, key, v) { try { v === null ? store.removeItem(key) : store.setItem(key, v); } catch { /* private mode */ } }

export function getRole() {
  const r = read(localStorage, ROLE_KEY);
  return state.config && state.config.roles.some((x) => x.id === r) ? r : null;
}
// Before /api/config arrives: is any role saved at all?
export function savedRole() { return read(localStorage, ROLE_KEY); }
export function setRole(id, other = null) {
  write(localStorage, ROLE_KEY, id);
  write(localStorage, ROLE_OTHER_KEY, id === 'other' && other ? other : null);
}
export function getRoleOther() { return getRole() === 'other' ? read(localStorage, ROLE_OTHER_KEY) : null; }
// "Other" shows the tester's own words once they've typed them (only for their own role, not an agent's owner_role).
export function roleLabel(id) {
  if (id === 'other' && id === getRole() && getRoleOther()) return getRoleOther();
  const r = state.config && state.config.roles.find((x) => x.id === id);
  return r ? r.label : null;
}
// What every write sends about the tester's role.
export function roleFields() { return { user_role: getRole(), role_other: getRoleOther() }; }

const threadKey = () => `${THREAD_KEY}:${(state.me && state.me.upn) || ''}`;
export function getThread() { return read(localStorage, threadKey()); }
export function setThread(id) { write(localStorage, threadKey(), id); }

export function setCameFrom(id) { write(sessionStorage, CAME_FROM_KEY, id); }
export function takeCameFrom() { const v = read(sessionStorage, CAME_FROM_KEY); write(sessionStorage, CAME_FROM_KEY, null); return v; }

export function dispositionLabel(id) {
  const d = state.config && state.config.dispositions.find((x) => x.id === id);
  return d ? d.label : null;
}

// Easy Auth names can be bare aliases ("abc123"). Show a real name when there is one, else the full sign-in address.
export function displayName(me) {
  const n = (me && me.name ? String(me.name) : '').trim();
  if (n && /\s/.test(n)) return n;
  return (me && me.upn) || n || 'Signed in';
}
