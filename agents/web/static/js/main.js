// Boot and routing. Routes: #/feed[/<group>], #/insights/<id>, #/threads/<id> (an Ask thread over the feed), #/role.
import { apiWait, isAuthError, waitMessage } from './api.js';
import { h, currentTitle } from './dom.js';
import { displayName } from './store.js';
import { state, getRole, savedRole, roleLabel } from './store.js';
import { renderFeed, prefetchFeed, GROUPS } from './feed.js';
import { renderDetail } from './detail.js';
import { renderRole } from './role.js';
import { initDock, showDock, dockShown, reveal, closeSheet, setMode, registerOpener } from './dock.js';
import { openTarget } from './land.js';
import { buildAskPane, setRouteScope, restoreConversation, openThread } from './ask.js';
import { buildFeedbackPane, syncFeedbackPage, focusFeedback } from './appfeedback.js';
import { errorBlock, pageNotice } from './views.js';

const view = document.getElementById('view');
const $ = (id) => document.getElementById(id);
let booted = false;

// A link like /#/threads/<id> opened before signing in comes back from sign-in as /?ks_route=%23%2Fthreads%2F<id>
// (api/access.py: the fragment can't survive Entra's form POST). Put the route back before anything reads the hash.
(function restoreRoute() {
  const q = new URLSearchParams(location.search);
  const r = q.get('ks_route');
  if (r === null) return;
  q.delete('ks_route');
  const rest = q.toString();
  const hash = !location.hash && /^#\/[A-Za-z0-9\-_/.~%]{0,300}$/.test(r) ? r : location.hash;
  history.replaceState(history.state, '', location.pathname + (rest ? `?${rest}` : '') + hash);
})();

function parse(hash) {
  const parts = (hash || '').replace(/^#\/?/, '').split('/').filter(Boolean).map(decodeURIComponent);
  if (parts[0] === 'insights' && parts[1]) return { name: 'detail', id: parts[1], land: parts[2] === 'verdict' ? 'verdict' : null };
  if (parts[0] === 'role') return { name: 'role' };
  if (parts[0] === 'threads' && parts[1]) return { name: 'feed', group: 'discoveries', thread: parts[1] };
  // #/feed/group/<id> opens a same-money group; #/feed/already_known opens the folded Already known list.
  if (parts[1] === 'group' && parts[2]) return { name: 'feed', group: 'discoveries', open: { group: parts[2] } };
  const g = GROUPS.find((x) => x.id === parts[1]);
  return { name: 'feed', group: g ? g.id : 'discoveries', open: g && g.id === 'already_known' ? { known: true } : null };
}

function chrome() {
  const role = getRole();
  const name = displayName(state.me);
  const who = $('who');
  who.hidden = !role;
  if (role) {
    who.replaceChildren(h('span', null, h('strong', { text: name }), h('span', { text: `, ${roleLabel(role)}` })));
    who.setAttribute('aria-label', `Signed in as ${name}, ${roleLabel(role)}. Change your role`);
  }
  $('fb-open').hidden = false;
  $('menu-btn').hidden = false;
  $('menu-who').replaceChildren('Signed in as ', h('strong', { text: name }), role ? `, ${roleLabel(role)}.` : '.');
  $('menu-role').hidden = !role;
}

async function route() {
  const r = parse(location.hash);
  state.prevRoute = state.route;
  state.route = r;
  closeMenu(false);
  closeSheet(false);
  syncFeedbackPage(currentTitle);

  if (!getRole() || r.name === 'role') {
    const first = !getRole();
    chrome();
    showDock(!first, { ask: !first });
    renderRole(view, { first, onDone: () => { chrome(); showDock(true, { ask: true }); setMode('ask'); if (location.hash === '#/role' || !location.hash.startsWith('#/')) location.hash = '#/feed'; else route(); } });
    syncFeedbackPage(currentTitle);
    focusView();
    return;
  }
  chrome();
  showDock(true, { ask: true });
  if (r.name === 'detail') {
    setRouteScope(null);
    const d = await renderDetail(view, r.id);
    if (d && state.route === r) setRouteScope(d);
    // #/insights/<id>/verdict (the feed's verdict button) lands on the sign-off box.
    if (d && state.route === r && r.land) { syncFeedbackPage(currentTitle); openTarget(r.land); return; }
  } else {
    setRouteScope(null);
    const returning = state.prevRoute && state.prevRoute.name === 'detail';
    const tabSwitch = state.prevRoute && state.prevRoute.name === 'feed' && booted;
    renderFeed(view, r.group, { returning, open: r.open });
    syncFeedbackPage(currentTitle);
    if (r.thread) { booted = true; openThread(r.thread, { focus: true }); return; }
    if (returning || tabSwitch) { booted = true; return; }
  }
  syncFeedbackPage(currentTitle);
  focusView();
}

function focusView() {
  if (!booted) { booted = true; return; }
  view.scrollTop = 0;
  const target = view.querySelector('.view-h');
  (target || view).focus({ preventScroll: true });
}

// ---------- App feedback: from the bar, the account menu, or the role page ----------
function openFeedback(btn) {
  if (!dockShown()) showDock(true, { ask: !!getRole() });
  syncFeedbackPage(currentTitle);
  reveal('feedback', btn);
  focusFeedback();
}
function backFromFeedback() {
  if (!getRole()) { closeSheet(false); showDock(false, { ask: false }); ($('fb-open').offsetParent ? $('fb-open') : $('menu-btn')).focus(); return; }
  setMode('ask', { focus: true });
}

// ---------- account menu (below 640 px) ----------
function openMenu() {
  const pop = $('menu-pop');
  pop.hidden = false;
  $('menu-btn').setAttribute('aria-expanded', 'true');
  (pop.querySelector('button:not([hidden])')).focus();
}
function closeMenu(refocus) {
  const pop = $('menu-pop');
  if (pop.hidden) return;
  pop.hidden = true;
  $('menu-btn').setAttribute('aria-expanded', 'false');
  if (refocus) $('menu-btn').focus();
}

function wireChrome() {
  $('fb-open').addEventListener('click', (e) => openFeedback(e.currentTarget));
  $('who').addEventListener('click', () => { location.hash = '#/role'; });
  $('menu-btn').addEventListener('click', () => ($('menu-pop').hidden ? openMenu() : closeMenu(true)));
  $('menu-role').addEventListener('click', () => { closeMenu(false); location.hash = '#/role'; });
  $('menu-fb').addEventListener('click', () => { closeMenu(false); openFeedback($('menu-btn')); });
  $('menu-pop').addEventListener('keydown', (e) => { if (e.key === 'Escape') { e.stopPropagation(); closeMenu(true); } });
  document.addEventListener('click', (e) => {
    if (!$('menu-pop').hidden && !$('menu-pop').contains(e.target) && e.target !== $('menu-btn')) closeMenu(false);
  });
  registerOpener($('fb-open'));
  const offline = () => { $('offline').hidden = navigator.onLine; };
  window.addEventListener('online', offline);
  window.addEventListener('offline', offline);
  offline();
}

async function boot() {
  view.replaceChildren(h('p', { class: 'meta', 'aria-busy': 'true', text: 'Loading…' }));
  // Only says why when the server said why (waitMessage): a slow load alone is just "Still loading".
  const waiting = (e) => {
    if (e) clearTimeout(slow);  // the server's reason stays up; the 4 s "Still loading" mustn't replace it
    const p = view.querySelector('p[aria-busy]');
    if (p) p.textContent = waitMessage(e);
  };
  const slow = setTimeout(() => waiting(), 4000);
  // A returning tester (role saved) doesn't need /api/me's role hints, which are the only part that waits on the database.
  // Their feed starts loading now, alongside /api/me and /api/config.
  const known = !!savedRole();
  if (known && parse(location.hash).name === 'feed') prefetchFeed();
  try {
    [state.me, state.config] = await Promise.all([apiWait(known ? '/api/me?hints=0' : '/api/me', { onWait: waiting }),
      apiWait('/api/config', { onWait: waiting })]);
    if (known && !getRole()) state.me = await apiWait('/api/me', { onWait: waiting });  // saved role no longer offered
  } catch (e) {
    if (isAuthError(e)) pageNotice(view, 'Sign in to use Keepsake IQ', e.message);
    else view.replaceChildren(errorBlock(`Keepsake IQ couldn’t start. ${e.message}`, boot));
    return;
  } finally {
    clearTimeout(slow);
  }
  initDock({ askPane: buildAskPane(), feedbackPane: buildFeedbackPane(), onBack: backFromFeedback });
  wireChrome();
  // Only "#/…" hashes are routes. In-page anchors ("#view", "#d-rows") never re-render the page.
  window.addEventListener('hashchange', () => { if (!location.hash || location.hash.startsWith('#/')) route(); });
  // Skip link: move focus to the main region without touching the hash (it used to route to #view and drop drafts).
  const skip = document.querySelector('.skip');
  if (skip) skip.addEventListener('click', (e) => { e.preventDefault(); view.focus(); });
  await route();
  if (getRole()) restoreConversation();
}

boot();

export { displayName };
