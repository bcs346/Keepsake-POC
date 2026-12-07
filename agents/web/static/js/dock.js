// The Ask dock: docked at 900 px and up, a sheet below. Two modes: Ask and App feedback.
// Below 900 px, aria-expanded follows whichever control opened the sheet.
import { h, icon, clear } from './dom.js';

const narrow = window.matchMedia('(max-width: 899px)');
let dock, toggle, scrim = null, opener = null, mode = 'ask', askEnabled = true, onBackFromFeedback = null;
// Phone Back closes the sheet: opening it pushes a same-URL entry (state.ksSheet) that Back pops.
let sheetHref = null, popping = false, pendingHref = null;
const panes = {};
const heads = {};
const openers = new Set();

export function initDock({ askPane, feedbackPane, onBack }) {
  dock = document.getElementById('dock');
  toggle = document.getElementById('ask-toggle');
  onBackFromFeedback = onBack;
  clear(dock);
  heads.ask = head('Ask');
  heads.feedback = head('App feedback', h('p', { class: 'meta', text: 'Goes to the pilot team. To judge a discovery, use “Give your verdict” on it.' }),
    h('button', { class: 'linkbtn small', type: 'button', id: 'fb-back', onclick: () => (onBackFromFeedback ? onBackFromFeedback() : setMode('ask', { focus: true })) }, icon('i-left'), 'Back to Ask'));
  panes.ask = askPane; panes.feedback = feedbackPane;
  dock.append(heads.ask, askPane, heads.feedback, feedbackPane);
  setMode('ask');
  registerOpener(toggle);
  toggle.addEventListener('click', () => (isOpen() && mode === 'ask' ? closeSheet(true) : reveal('ask', toggle)));
  document.addEventListener('keydown', (e) => {
    if (e.key !== 'Escape') return;
    if (isOpen()) closeSheet(true);
    else if (isExpanded() && !e.defaultPrevented && !document.querySelector('dialog[open]')) setExpanded(false);
  });
  narrow.addEventListener('change', (m) => { if (!m.matches) closeSheet(false); else setExpanded(false); syncExpanded(); });
  // Any route change (an "Open the discovery" link in the thread, Back) puts the page back beside the chat.
  window.addEventListener('hashchange', () => { if (location.hash.startsWith('#/')) setExpanded(false); });
  // So does the wordmark, even when the feed is already the route (no hashchange then).
  document.querySelector('.wordmark')?.addEventListener('click', () => setExpanded(false));
  // A link inside the open sheet navigates only after the sheet's history entry is gone, so that entry never sits
  // between the page and the new one (Back from the new page returns here in one press; Forward still works).
  dock.addEventListener('click', (e) => {
    const a = e.target.closest && e.target.closest('a[href^="#/"]');
    // A route link in the expanded chat (even to the page already open, which fires no hashchange) shows the page.
    if (a && isExpanded()) setExpanded(false);
    if (!a || e.defaultPrevented || !(popping || isOpen())) return;
    e.preventDefault();
    const to = a.getAttribute('href');
    if (isOpen()) closeSheet(false);
    if (popping) pendingHref = to; else location.hash = to;
  });
  // A reload drops the open sheet but keeps its history entry.
  if (history.state && history.state.ksSheet) { popping = true; history.back(); }
}

function head(title, ...rest) {
  const id = title === 'Ask' ? 'dock-title' : 'dock-title-fb';
  const expand = title === 'Ask' ? h('button', { class: 'btn quiet sm dock-expand', type: 'button', onclick: () => setExpanded(!isExpanded()) },
    h('span', { text: 'Expand' })) : null;
  return h('div', { class: 'dock-head' },
    h('div', null, h('h2', { id, tabindex: '-1', text: title }), rest),
    expand,
    h('button', { class: 'btn quiet icon dock-close', type: 'button', 'aria-label': `Close ${title}`, onclick: () => closeSheet(true) }, icon('i-x')));
}

// Expanded Ask (desktop): the same thread, draft and running answer take the whole width. Nothing reloads.
export function isExpanded() { return document.getElementById('app').classList.contains('ask-full'); }
export function setExpanded(on) {
  const app = document.getElementById('app');
  if (on && (isNarrow() || dock.hidden || mode !== 'ask')) return;
  if (on === isExpanded()) return;
  // The verdict panel sits over the page; it can't stay open over the full-width chat.
  const vp = document.getElementById('v-panel');
  if (on && vp && vp.open) vp.dispatchEvent(new CustomEvent('ks-dismiss'));
  app.classList.toggle('ask-full', on);
  document.getElementById('view').inert = on;
  const b = dock.querySelector('.dock-expand');
  if (b) b.firstChild.textContent = on ? 'Side by side' : 'Expand';
  const input = document.getElementById('ask-input');
  if (on && input && !input.closest('[hidden]')) input.focus({ preventScroll: true });
  else if (!on && b && dock.contains(document.activeElement)) b.focus({ preventScroll: true });
}

export function registerOpener(btn) { if (btn) { openers.add(btn); btn.setAttribute('aria-controls', 'dock'); syncExpanded(); } }

function syncExpanded() {
  for (const b of openers) {
    if (narrow.matches) b.setAttribute('aria-expanded', String(isOpen() && b === opener));
    else b.removeAttribute('aria-expanded');
  }
}

export function setMode(m, { focus } = {}) {
  if (m === 'ask' && !askEnabled) m = 'feedback';
  mode = m;
  if (m !== 'ask' && isExpanded()) setExpanded(false);
  for (const k of ['ask', 'feedback']) { heads[k].hidden = k !== m; panes[k].hidden = k !== m; }
  dock.setAttribute('aria-labelledby', m === 'ask' ? 'dock-title' : 'dock-title-fb');
  document.getElementById('fb-back').lastChild.textContent = askEnabled ? 'Back to Ask' : 'Close';
  if (focus) heads[m].querySelector('h2').focus();
}
export function getMode() { return mode; }

// on: show the dock at all. ask: false keeps it to App feedback only (before a role is picked).
export function showDock(on, { ask = true } = {}) {
  const gainedAsk = ask && !askEnabled;
  askEnabled = ask;
  dock.hidden = !on;
  if (!on) setExpanded(false);
  document.getElementById('app').classList.toggle('no-dock', !on);
  toggle.hidden = !on || !ask;
  if (!on) closeSheet(false);
  if (on) setMode(!ask ? 'feedback' : gainedAsk ? 'ask' : mode);
}
export function dockShown() { return !dock.hidden; }

export function isNarrow() { return narrow.matches; }
export function isOpen() { return dock.classList.contains('open'); }

// Shows the dock in the given mode. Docked: focus moves into it. Narrow: it opens as a sheet over a scrim.
export function reveal(m, btn) {
  setMode(m);
  if (isNarrow()) {
    if (!isOpen()) openSheet(btn || toggle);
    else { opener = btn || opener; syncExpanded(); heads[mode].querySelector('h2').focus(); }
  } else heads[mode].querySelector('h2').focus();
}

function openSheet(btn) {
  opener = btn || toggle;
  dock.classList.add('open');
  scrim = h('div', { class: 'scrim', onclick: () => closeSheet(true) });
  document.body.append(scrim);
  for (const n of document.querySelectorAll('.bar, #view, .skip, .menu-pop')) n.inert = true;
  // Phone Back closes the sheet and stays on the page: an entry with the same URL that popstate consumes.
  if (!(history.state && history.state.ksSheet)) history.pushState({ ...(history.state || {}), ksSheet: true }, '');
  sheetHref = location.href;
  pendingHref = null;
  syncExpanded();
  heads[mode].querySelector('h2').focus();
}

window.addEventListener('popstate', () => {
  if (popping) {  // our own history.back() dropping the sheet's entry
    popping = false;
    if (pendingHref) { const to = pendingHref; pendingHref = null; location.hash = to; return; }
    // The sheet reopened before the drop landed (a reload into a thread, or close-reopen): give it its entry back.
    if (dock && isOpen()) { history.pushState({ ...(history.state || {}), ksSheet: true }, ''); sheetHref = location.href; }
    return;
  }
  if (dock && isOpen()) closeSheet(true, { fromBack: true });
  else if (dock && history.state && history.state.ksSheet) {
    // Forward onto the sheet's entry (it was closed by Back or X) reopens it, as the browser would expect; where there's
    // no sheet (docked width, Ask hidden), step off the entry so Back isn't a dead press.
    if (isNarrow() && dockShown()) reveal(askEnabled ? 'ask' : 'feedback');
    else { popping = true; history.back(); }
  }
});

// The sheet's history entry goes whenever the sheet closes on the same URL (X, Escape, scrim, an in-page evidence link,
// a resize to docked). If the URL already changed (a route change), the entry is behind the new page and stays.
function dropSheetEntry() {
  if (popping || !(history.state && history.state.ksSheet) || location.href !== sheetHref) return;
  popping = true;
  history.back();
}

// refocus=false when a link inside the sheet takes the user somewhere else.
export function closeSheet(refocus, { fromBack = false } = {}) {
  if (!dock || !isOpen()) return;
  dock.classList.remove('open');
  if (scrim) { scrim.remove(); scrim = null; }
  for (const n of document.querySelectorAll('[inert]')) n.inert = false;
  if (!fromBack) dropSheetEntry();
  const back = opener;
  opener = null;
  syncExpanded();
  if (refocus !== false && back) {
    // An opener inside the account menu may be hidden by now; fall back to the menu button.
    (back.offsetParent ? back : document.getElementById('menu-btn') || toggle).focus();
  }
}
