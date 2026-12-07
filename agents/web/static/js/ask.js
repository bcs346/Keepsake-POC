// Ask, in threads. A thread is general or about one finding; the server keeps it (GET /api/threads, /api/threads/{id}),
// so a running answer survives a refresh, a closed tab or another page. POST /api/ask, then poll GET /api/ask/{turn_id}.
// Shows only the phases the BFF reports, plus an elapsed clock. No streamed steps, no percent bar.
import { api, ApiError } from './api.js';
import { h, icon, clear, announce } from './dom.js';
import { mmss, clockTime, shortDate, plural, kindWord } from './format.js';
import { state, getRole, roleFields, getThread, setThread } from './store.js';
import { renderAnswer } from './md.js';
import { stepsList, liveSteps } from './steps.js';
import { reveal, closeSheet } from './dock.js';
import { openTarget } from './land.js';

// Labels keyed by the BFF phase id. "analyzing" only means the Analyst's run row exists, so it says
// "Analysis started" and names no check (DESIGN.md "Ask: the slow path").
const NOW = {
  sending: 'Sending your question',
  waking: 'Still sending…',
  queued: 'Waiting to start',
  thinking: 'Working on it',
  analyzing: 'Analysis started',
  retrying: 'Trying again',
};
const DONE = {
  sending: 'Sent',
  queued: 'Started',
  thinking: 'Analyst started',
  analyzing: 'Analyzed',
  retrying: 'Tried again',
};
const SLOW_S = 90;
const SLOW_SEND_MS = 4000;

// Starters. Each one was asked of the real Analyst on the Drop 1 discoveries and answered from the data before it went in.
const GENERAL = ['Which discoveries are worth the most?', 'Before we approve a 2028 quote, what should we check it against?',
  'What do similar pieces cost per paint step and per part at each factory?'];
// Finding starters follow what the finding is: only leads get "prove" prompts, only dollar estimates get "estimate" ones.
function findingPrompts(s) {
  const wrong = s.kind === 'usd' ? 'What could make this estimate wrong?' : 'What could make this number wrong?';
  const explain = 'Explain where this number comes from, step by step, in simple terms.';
  const like = 'Is this comparing like to like?';
  if (s.tag === 'lead') return [explain, 'What would prove this?', 'Which SKUs drive this number?', like, wrong];
  if (s.tag === 'rediscovery') return [explain, 'What does this cover?', 'Which SKUs carry most of it?', like, 'How should we use this for 2028?'];
  return [explain, 'Which SKUs drive this number?', 'What would it take to act on this?', like, wrong];
}

let pane, bar, scopeEl, shareEl, log, listEl, form, input, sendBtn, errEl, countEl, ideasEl, readOnlyEl;
let thread = null;        // the open thread: {thread_id, insight_id, insight_title, mine, shared, share_url, owner}; null = a new one
let draftScope = null;    // a new thread's finding: {id, title, tag, kind}
let routeFinding = null;  // the finding on screen
let dismissedFor = null;  // finding id the user chose "Ask about all findings" on
let parked = null;        // thread set aside when the user opened a different finding: {thread_id, insight_id}
let listing = false;
let gen = 0;              // bumps on every thread switch; stale responses check it
let turns = [];
let creating = null;      // the POST that creates a new thread, so a quick second question joins it

const cfg = () => (state.config && state.config.ask) || { timeout_s: 150, poll_ms: 750, max_chars: 4000 };
const scopeOf = (d) => ({ id: d.insight_id, title: d.title, tag: d.tag, kind: d.sizer ? d.sizer.kind : (d.impact_usd != null ? 'usd' : null) });
const threadFinding = () => (thread ? (thread.insight_id ? { id: thread.insight_id, title: thread.insight_title, tag: thread.tag, kind: thread.kind } : null) : draftScope);

export function buildAskPane() {
  bar = h('div', { class: 'thread-bar' });
  scopeEl = h('div', { hidden: true });
  shareEl = h('div', { class: 'share-box', id: 'share-box', hidden: true });
  log = h('div', { class: 'log', id: 'ask-log', 'aria-label': 'Conversation', role: 'log' });
  listEl = h('div', { class: 'thread-list', hidden: true });
  input = h('textarea', { id: 'ask-input', rows: '1', 'aria-describedby': 'ask-err ask-count', maxlength: String(cfg().max_chars + 500) });
  sendBtn = h('button', { class: 'btn primary', type: 'submit', text: 'Send' });
  errEl = h('p', { class: 'field-error', id: 'ask-err', hidden: true });
  countEl = h('p', { class: 'meta', id: 'ask-count', hidden: true });
  ideasEl = h('ul', { class: 'suggest-list ideas', id: 'ask-ideas', 'aria-label': 'Follow-up ideas', hidden: true });
  form = h('form', { class: 'compose', novalidate: true },
    ideasEl,
    h('div', { class: 'box' }, h('label', { class: 'sr', for: 'ask-input', id: 'ask-label', text: 'Ask a question' }), input, sendBtn),
    errEl, countEl, h('p', { class: 'meta', text: 'AI answers can be wrong. The pilot team reads the questions asked here to improve Keepsake IQ.' }));
  form.addEventListener('submit', (e) => { e.preventDefault(); submit(); });
  input.addEventListener('keydown', (e) => {
    if (e.key === 'Enter' && !e.shiftKey && !e.isComposing) { e.preventDefault(); submit(); }
  });
  input.addEventListener('input', () => { errEl.hidden = true; input.removeAttribute('aria-invalid'); counter(); grow(); });
  readOnlyEl = h('div', { class: 'compose read-only', hidden: true });
  input.addEventListener('focus', warmUp);
  document.addEventListener('visibilitychange', () => { if (document.visibilityState === 'visible') wakeApp(); });
  const toggle = document.getElementById('ask-toggle');
  if (toggle) toggle.addEventListener('click', warmUp);
  // The scope ("About: …") sits on the question box, so where you type says what you're asking about.
  pane = h('div', { class: 'ask-pane' }, bar, shareEl, log, listEl, scopeEl, form, readOnlyEl);
  render();
  return pane;
}

// The question box grows with its text up to 160 px, then scrolls.
function grow() {
  input.style.height = 'auto';
  input.style.height = `${Math.min(input.scrollHeight + 2, 160)}px`;
}

function counter() {
  const n = input.value.length, max = cfg().max_chars;
  countEl.hidden = n < max * 0.9;
  countEl.textContent = `${n.toLocaleString('en-US')} of ${max.toLocaleString('en-US')} characters`;
}

function fieldError(msg) {
  clear(errEl).append(icon('i-error'), h('span', { text: msg }));
  errEl.hidden = false;
  input.setAttribute('aria-invalid', 'true');
  input.focus();
}

function running() { return turns.some((t) => !t.settled); }

// ---------- chrome: bar, scope line, compose ----------
function render() {
  renderBar();
  renderScope();
  const readOnly = !!(thread && !thread.mine);
  log.hidden = listing;
  listEl.hidden = !listing;
  form.hidden = listing || readOnly;
  readOnlyEl.hidden = listing || !readOnly;
  if (readOnly) renderReadOnly();
  if (listing) { scopeEl.hidden = true; shareEl.hidden = true; }
  const f = threadFinding();
  input.placeholder = running() ? 'Ask a follow-up; it sends next…' : f ? `Ask about this ${kindWord(f.tag)}…` : 'Ask about the discoveries…';
  document.getElementById('ask-label') && (document.getElementById('ask-label').textContent = f ? `Ask a question about this ${kindWord(f.tag)}` : 'Ask a question');
  // Follow-up ideas stay in view after an answer: the starters for this thread not asked yet, three at most.
  const fu = !readOnly && !listing && turns.length ? followUps() : [];
  ideasEl.hidden = !fu.length;
  clear(ideasEl).append(...suggestButtons(fu));
}

const norm = (q) => String(q || '').trim().toLowerCase().replace(/[?.!\s]+$/, '');
function followUps() {
  const asked = new Set(turns.map((t) => norm(t.question)));
  return ideas().filter((q) => !asked.has(norm(q))).slice(0, 3);
}

function renderBar() {
  clear(bar);
  if (listing) {
    bar.append(h('h3', { class: 'bar-title', id: 'threads-h', tabindex: '-1', text: 'Your threads' }),
      h('button', { class: 'btn sm', type: 'button', text: 'New thread', onclick: () => newThread({ focus: true }) }));
    return;
  }
  bar.append(h('button', { class: 'linkbtn small', type: 'button', onclick: () => showList() }, icon('i-left'), 'Your threads'));
  const acts = h('div', { class: 'bar-acts' });
  if (thread && thread.mine && turns.length) {
    acts.append(h('button', { class: 'linkbtn small', type: 'button', 'aria-expanded': String(!shareEl.hidden), 'aria-controls': 'share-box',
      text: thread.shared ? 'Shared' : 'Share', onclick: (e) => toggleShare(e.currentTarget) }));
  }
  const mine = !(thread && !thread.mine);
  // A general question is the × on the "About" label by the box.
  if (turns.length && mine) acts.append(h('button', { class: 'linkbtn small', type: 'button', text: 'New thread', onclick: () => newThread({ focus: true }) }));
  bar.append(acts);
}

function renderScope() {
  clear(scopeEl);
  const f = threadFinding();
  const mine = !(thread && !thread.mine);
  // A general thread on a discovery's page: one click back to asking about the discovery (replaces the bar's "Ask about this").
  if (!f && !listing && mine && routeFinding) {
    scopeEl.hidden = false;
    scopeEl.className = 'scope';
    scopeEl.append(h('span', { class: 'scope-t', text: 'General question.' }),
      h('button', { class: 'linkbtn small', type: 'button', text: `Ask about this ${kindWord(routeFinding.tag)} instead`, onclick: () => { dismissedFor = null; newThread({ scope: routeFinding, focus: true }); } }));
    return;
  }
  scopeEl.hidden = !f || listing;
  if (!f || listing) return;
  scopeEl.className = 'scope';
  const here = routeFinding && routeFinding.id === f.id;
  const kw = kindWord(f.tag);
  scopeEl.append(...[h('span', { class: 'scope-chip' },
    h('span', { class: 'scope-t' }, 'About: ', h('strong', { text: f.title || `This ${kw}` }))),
    // A text button, not a small ×, so it reads and taps easily (S14, 12/4).
    mine ? h('button', { class: 'linkbtn small scope-gen', type: 'button', text: 'Ask a general question', onclick: () => generalThread() }) : null].filter(Boolean));
  if (!here && (thread || turns.length)) scopeEl.append(h('a', { href: `#/insights/${encodeURIComponent(f.id)}`, class: 'small', text: `Open the ${kw}`, onclick: () => closeSheet(false) }));
}

function renderReadOnly() {
  const f = thread.insight_id ? { id: thread.insight_id, title: thread.insight_title } : null;
  clear(readOnlyEl).append(
    h('p', { text: `Shared by ${thread.owner}. You can read it, but only they can ask in it.` }),
    h('button', { class: 'btn', type: 'button', text: 'Start your own thread',
      onclick: () => newThread({ scope: f, focus: true }) }));
}

// ---------- sharing ----------
function closeShare() {
  if (shareEl.hidden) return;
  shareEl.hidden = true;
  const b = bar.querySelector('[aria-controls="share-box"]');
  if (b) b.setAttribute('aria-expanded', 'false');
}

function toggleShare(btn) {
  const open = shareEl.hidden;
  shareEl.hidden = !open;
  btn.setAttribute('aria-expanded', String(open));
  if (open) renderShare();
}

function shareLink() { return `${location.origin}${location.pathname}#/threads/${encodeURIComponent(thread.thread_id)}`; }

async function copyLink(status) {
  try { await navigator.clipboard.writeText(shareLink()); status.textContent = 'Link copied.'; }
  catch { status.textContent = `Copy this link: ${shareLink()}`; }
}

function renderShare() {
  const status = h('p', { class: 'meta', role: 'status' });
  const set = async (on, b) => {
    b.setAttribute('aria-busy', 'true');
    try {
      const r = await api(`/api/threads/${encodeURIComponent(thread.thread_id)}/share`, { method: 'POST', body: { shared: on } });
      thread.shared = r.shared;
      renderBar(); renderShare();
      const s = shareEl.querySelector('[role="status"]');
      if (on) await copyLink(s); else s.textContent = 'Stopped sharing. The link no longer opens it.';
    } catch (e) { status.textContent = `Couldn’t change sharing. ${e.message}`; b.removeAttribute('aria-busy'); }
  };
  clear(shareEl);
  if (thread.shared) {
    shareEl.append(h('p', { text: 'Shared. Anyone in the pilot with the link can read it, but not ask in it.' }),
      h('div', { class: 'acts' },
        h('button', { class: 'btn sm', type: 'button', text: 'Copy link', onclick: () => copyLink(status) }),
        h('button', { class: 'linkbtn small', type: 'button', text: 'Stop sharing', onclick: (e) => set(false, e.currentTarget) })),
      status);
  } else {
    shareEl.append(h('p', { text: 'Anyone in the pilot with the link can read this thread, but not ask in it.' }),
      h('div', { class: 'acts' }, h('button', { class: 'btn sm', type: 'button', text: 'Share and copy link', onclick: (e) => set(true, e.currentTarget) })),
      status);
  }
}

// ---------- starter and follow-up questions ----------
function ideas() { const f = threadFinding(); return f ? findingPrompts(f) : GENERAL; }

function suggestButtons(list) {
  // Fills the box rather than sending, so the person can edit it or just press Send (usability test, 12/03).
  return list.map((q) => h('li', null, h('button', { class: 'btn suggest', type: 'button', text: q,
    onclick: () => {
      input.value = q; input.dispatchEvent(new Event('input'));  // same as typing: clears an earlier error, counts, grows
      input.focus(); input.setSelectionRange(q.length, q.length);
      announce('Question added. Edit it or press Send.');
    } })));
}

// ---------- empty state: starter questions only (past threads live under "All threads") ----------
function renderEmpty() {
  if (turns.length || thread) return;
  clear(log);
  const f = draftScope;
  log.append(h('div', { class: 'empty-ask' },
    h('p', { class: 'meta', text: f ? `Ask anything about this ${kindWord(f.tag)}. For example:` : 'Ask anything about the discoveries or the cost data. For example:' }),
    h('ul', { class: 'suggest-list' }, suggestButtons(f ? findingPrompts(f) : GENERAL))));
}

function when(iso) {
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return '';
  return d.toDateString() === new Date().toDateString() ? clockTime(d) : shortDate(iso);
}

function threadItem(t, { about = true } = {}) {
  const meta = [t.running ? 'Answering…' : when(t.last_at)];
  if (t.n_turns > 1) meta.push(plural(t.n_turns, 'question'));
  if (t.shared) meta.push('Shared');
  const current = thread && thread.thread_id === t.thread_id;
  return h('li', null, h('button', { class: 'thread-item', type: 'button', 'aria-current': current ? 'true' : null,
    onclick: () => openThread(t.thread_id, { focus: true }) },
  h('span', { class: 'ti-q', text: t.title }),
  about && t.insight_id ? h('span', { class: 'ti-about', text: `About: ${t.insight_title || 'a discovery'}` }) : null,
  h('span', { class: 'ti-meta', text: meta.join(' · ') })));
}

// ---------- the thread list ----------
async function showList() {
  listing = true;
  shareEl.hidden = true;
  render();
  clear(listEl).append(h('p', { class: 'meta', 'aria-busy': 'true', text: 'Loading your threads…' }));
  document.getElementById('threads-h').focus();
  let all;
  try { all = (await api('/api/threads')).threads || []; }
  catch (e) {
    clear(listEl).append(h('div', { class: 'notice error', role: 'alert' }, icon('i-error'), h('p', { text: `Couldn’t load your threads. ${e.message}` })),
      h('div', { class: 'acts' }, h('button', { class: 'btn', type: 'button', text: 'Try again', onclick: () => showList() })));
    return;
  }
  if (!listing) return;
  clear(listEl);
  if (!all.length) { listEl.append(h('p', { class: 'meta', text: 'No threads yet. Ask a question to start one.' })); return; }
  listEl.append(h('ul', { class: 'threads', 'aria-labelledby': 'threads-h' }, all.map((t) => threadItem(t))));
}

// ---------- switching threads ----------
function stopAll() {
  gen++;
  for (const t of turns) t.detach();
  turns = [];
  creating = null;
  clear(log);
}

// A new general thread, even on a discovery's page. "Ask about this discovery instead" by the box brings the scoped one back.
function generalThread() {
  dismissedFor = routeFinding ? routeFinding.id : null;
  newThread({ scope: null, focus: true });
}

// A new, empty thread: about the given finding, else the finding on screen (unless dismissed), else general.
export function newThread({ scope, focus } = {}) {
  stopAll();
  listing = false;
  shareEl.hidden = true;
  thread = null;
  parked = null;
  setThread(null);
  draftScope = scope !== undefined ? scope : (routeFinding && routeFinding.id !== dismissedFor ? routeFinding : null);
  render();
  renderEmpty();
  if (focus) { reveal('ask', document.activeElement); input.focus(); }
}

export async function openThread(id, { focus, restoring } = {}) {
  stopAll();
  const g = gen;
  listing = false;
  shareEl.hidden = true;
  thread = { thread_id: id, mine: true, loading: true };
  render();
  log.append(h('p', { class: 'meta', 'aria-busy': 'true', text: 'Opening the thread…' }));
  if (focus) reveal('ask', document.activeElement);
  let data;
  try { data = await api(`/api/threads/${encodeURIComponent(id)}`); }
  catch (e) {
    if (g !== gen) return;
    if (e instanceof ApiError && (e.status === 404 || e.status === 422)) {
      if (getThread() === id) setThread(null);
      newThread();
      if (!restoring) log.prepend(h('div', { class: 'notice warn', role: 'alert' }, icon('i-warn'),
        h('p', { text: 'That thread isn’t available. Ask whoever sent it to share it again.' })));
      return;
    }
    clear(log).append(h('div', { class: 'notice error', role: 'alert' }, icon('i-error'), h('p', { text: `Couldn’t open the thread. ${e.message}` })),
      h('div', { class: 'acts' }, h('button', { class: 'btn', type: 'button', text: 'Try again', onclick: () => openThread(id, { focus: true }) })));
    return;
  }
  if (g !== gen) return;
  // On refresh, a thread about another finding stays in the list; the finding on screen gets a new thread.
  if (restoring && routeFinding && data.insight_id !== routeFinding.id && !(data.running || []).length) { newThread(); return; }
  thread = { thread_id: data.thread_id, insight_id: data.insight_id, insight_title: data.insight_title, mine: data.mine,
    shared: data.shared, owner: data.owner, tag: data.insight_tag, kind: data.insight_kind };
  if (data.insight_id && routeFinding && routeFinding.id === data.insight_id) Object.assign(thread, { tag: routeFinding.tag, kind: routeFinding.kind });
  if (data.mine) setThread(data.thread_id);
  clear(log);
  const done = [...(data.turns || [])].sort((a, b) => String(a.created_at).localeCompare(String(b.created_at)));
  for (const t of done) Turn.finished(t, data.mine);
  for (const r of data.running || []) new Turn({ question: r.question, insightId: r.insight_id, mine: data.mine }).resume(r);
  if (!turns.length) renderEmpty();
  render();
  // Land on the latest question, so its answer reads from the top.
  const lastQ = [...log.querySelectorAll('.q-wrap')].at(-1);
  if (lastQ) log.scrollTop += lastQ.getBoundingClientRect().top - log.getBoundingClientRect().top - 8;
  if (focus && data.mine) input.focus();
}

// ---------- scope follows the page ----------
export function setRouteScope(insight) {
  routeFinding = insight ? scopeOf(insight) : null;
  if (!insight) dismissedFor = null;
  if (thread && thread.loading) return;
  if (!thread && !turns.length) {
    // A new thread follows the page. Coming back from a finding you only peeked at reopens the thread you were in.
    if (parked && (!routeFinding ? true : parked.insight_id === routeFinding.id)) { const p = parked; parked = null; openThread(p.thread_id); return; }
    draftScope = routeFinding && routeFinding.id !== dismissedFor ? routeFinding : null;
    render(); renderEmpty();
    return;
  }
  if (thread && routeFinding && thread.insight_id !== routeFinding.id && !(!thread.insight_id && routeFinding.id === dismissedFor)) {
    // A different finding gets its own thread. The one in progress keeps going on the server and is one click away.
    const p = { thread_id: thread.thread_id, insight_id: thread.insight_id };
    newThread();
    parked = p;
    return;
  }
  if (thread && routeFinding && thread.insight_id === routeFinding.id) Object.assign(thread, { tag: routeFinding.tag, kind: routeFinding.kind });
  render();
}

export function askAbout(insight) {
  dismissedFor = null;
  const s = scopeOf(insight);
  routeFinding = s;
  if (thread && thread.insight_id === s.id) { listing = false; render(); }
  else if (!thread && !turns.length) { listing = false; draftScope = s; render(); renderEmpty(); }
  else newThread({ scope: s });
  reveal('ask', document.activeElement);
  input.focus();
}

// ---------- restore after reload, or open a shared link ----------
// Starts the Analyst's sandbox before the first question (app load, dock open, focus in the box). The server throttles
// it per user; this only saves a request. Never a turn, never in a thread.
const WARM_KEY = 'ks.askWarmAt';
function warmUp() {
  wakeApp();
  const last = Number(sessionStorage.getItem(WARM_KEY) || 0);
  if (Date.now() - last < 5 * 60 * 1000) return;
  try { sessionStorage.setItem(WARM_KEY, String(Date.now())); } catch { /* private mode */ }
  api('/api/ask/warm', { method: 'POST' }).catch(() => {});
}

// The web app scales to zero after a few quiet minutes; the first request then waits ~30 s for it to start. When the
// tab comes back into view or the Ask box gets focus, a no-auth /healthz starts it while the person reads or types.
let wokeAt = 0;
function wakeApp() {
  if (Date.now() - wokeAt < 60 * 1000) return;
  wokeAt = Date.now();
  fetch('/healthz', { cache: 'no-store', credentials: 'same-origin' }).catch(() => {});
}

export async function restoreConversation() {
  warmUp();
  if (thread || turns.length) return;
  const id = getThread();
  if (id) await openThread(id, { restoring: true });
}

// ---------- sending ----------
function submit() {
  const q = input.value.trim();
  const max = cfg().max_chars;
  if (!q) return fieldError('Type a question first.');
  if (q.length > max) return fieldError(`Questions can be up to ${max.toLocaleString('en-US')} characters. This one has ${q.length.toLocaleString('en-US')}.`);
  input.value = ''; counter(); grow();
  const f = threadFinding();
  const t = new Turn({ question: q, insightId: f && f.id, mine: true });
  t.start(Date.now());
  render();
  // The new question always comes into view, even if the thread was scrolled up (S8, 12/4): otherwise Send looks broken.
  t.q.scrollIntoView({ block: 'nearest' });
}

// ---------- one question ----------
class Turn {
  constructor({ question, insightId, mine }) {
    this.question = question;
    this.insightId = insightId || null;
    this.mine = mine !== false;
    this.gen = gen;
    this.data = null;
    this.phases = [];          // [{phase, at}] in the order the server reported them
    this.settled = false;
    this.stopped = false;
    this.pollTimer = null;
    this.tick = null;
    this.base = 0; this.baseAt = performance.now();
    this.failures = 0;
    if (!turns.length) clear(log);
    turns.push(this);
    this.q = h('div', { class: 'q-wrap' }, h('p', { class: 'q', text: question }));
    this.box = h('div', { class: 'a' });
    log.append(this.q, this.box);
    this.scroll();
  }

  static finished(t, mine) {
    const turn = new Turn({ question: t.question, insightId: t.insight_id, mine });
    turn.data = { ...t, elapsed_s: t.latency_ms ? t.latency_ms / 1000 : null, logged: true, final: true };
    turn.settled = true;
    turn.renderFinal(true);
    return turn;
  }

  live() { return this.gen === gen && !this.stopped; }

  // The thread was switched away from: stop polling. The server keeps answering.
  detach() { this.stopped = true; clearTimeout(this.pollTimer); this.stopClock(); }

  scroll() {
    const nearBottom = log.scrollHeight - log.scrollTop - log.clientHeight < 160;
    if (nearBottom) log.scrollTop = log.scrollHeight;
  }

  async start(sentAt) {
    this.phases = [{ phase: 'sending', at: 0 }];
    this.base = 0; this.baseAt = performance.now();
    this.renderProgress(NOW.sending);
    this.startClock();
    const g = this.gen;
    // The app is always on, so a slow send is just slow: say it's still going, no guess at why. A real wake-up
    // comes back from the server as db_waking with its own words (below).
    const slowSend = setTimeout(() => { if (!this.data && this.live()) this.renderProgress(NOW.waking); }, SLOW_SEND_MS);
    try {
      if (!thread && creating) await creating.catch(() => {});
      if (g !== gen) return;
      const body = { question: this.question, user_role: getRole(), sent_at: sentAt || Date.now() };
      if (thread) body.thread_id = thread.thread_id; else body.insight_id = this.insightId;
      const p = api('/api/ask', { method: 'POST', body });
      if (!thread) creating = p;
      const data = await p;
      clearTimeout(slowSend);
      if (g !== gen) return;
      if (!thread) {
        const f = draftScope;
        thread = { thread_id: data.thread_id, insight_id: data.insight_id, insight_title: f && f.title, tag: f && f.tag, kind: f && f.kind, mine: true, shared: false };
        setThread(data.thread_id);
        creating = null;
        render();
      }
      this.update(data);
      this.schedule();
    } catch (e) {
      clearTimeout(slowSend);
      if (g !== gen) return;
      if (!thread) creating = null;
      this.stopClock();
      if (e instanceof ApiError && e.status === 404 && thread) {
        this.renderProblem('This thread isn’t available any more. Start a new one to ask again.', 'New thread', () => newThread({ focus: true }));
      } else if (e instanceof ApiError && e.code === 'db_waking') {
        this.renderProblem(e.message, 'Try again', () => { this.reset(); this.start(); });
      } else {
        this.renderProblem(`Couldn’t send your question. ${e.message}`, 'Try again', () => { this.reset(); this.start(); });
      }
      this.finish();
    }
  }

  resume(view) {
    this.update(view);
    if (!view.final && view.status !== 'cancelled') { this.startClock(); this.schedule(); }
  }

  schedule(delay) {
    if (!this.live()) return;
    clearTimeout(this.pollTimer);
    this.pollTimer = setTimeout(() => this.poll(), delay || cfg().poll_ms);
  }

  async poll() {
    if (!this.live() || !this.data) return;
    try {
      const data = await api(this.data.poll || `/api/ask/${encodeURIComponent(this.data.turn_id)}`);
      if (!this.live()) return;
      this.failures = 0;
      this.update(data);
      if (!data.final) this.schedule();
    } catch (e) {
      if (!this.live()) return;
      if (e instanceof ApiError && e.status === 404) {
        this.stopClock();
        this.renderProblem('This question got lost. Please ask it again.', 'Ask again', () => { this.reset(); this.start(); });
        this.finish();
        return;
      }
      this.failures++;
      if (this.elapsed() > cfg().timeout_s + 30) {
        this.stopClock();
        this.renderProblem(`Lost the connection. ${e.message}`, 'Check again', () => { this.reset(); this.startClock(); this.schedule(1); });
        this.finish();
        return;
      }
      this.schedule(Math.min(10000, cfg().poll_ms * 2 ** this.failures));
    }
  }

  reset() { this.settled = false; this.stopped = false; this.failures = 0; this.shownCancelled = false; render(); }

  update(data) {
    const prev = this.data && this.data.phase;
    this.data = { ...(this.data || {}), ...data };
    this.base = data.elapsed_s || 0; this.baseAt = performance.now();
    // A cancelled turn is over for the person as soon as the server says so; it still gets logged behind the scenes.
    if (data.final || data.status === 'cancelled') {
      this.stopClock(); this.renderFinal(false); this.finish();
      if (data.final && this.data.status === 'ok' && !this.data.steps_url && this.data.turn_id) this.lateSteps(0);
      return;
    }
    if (data.phase === 'waiting') { this.renderWaiting(); return; }
    if (prev === 'waiting') { this.phases = []; this.startClock(); }
    if (data.phase && data.phase !== (this.phases.at(-1) || {}).phase) {
      this.phases.push({ phase: data.phase, at: this.base });
    }
    const label = NOW[data.phase] || data.phase_label;
    this.renderProgress(label);
    if (data.phase !== prev && label && this.mine) announce(label);
  }

  elapsed() { return this.base + (performance.now() - this.baseAt) / 1000; }

  startClock() {
    this.stopClock();
    this.tick = setInterval(() => {
      if (this.data && this.data.phase === 'waiting') return;
      const c = this.box.querySelector('.clock');
      if (c) c.textContent = mmss(this.elapsed());
      if (this.elapsed() >= SLOW_S && !this.box.querySelector('.slow')) this.renderProgress();
    }, 1000);
  }
  stopClock() { clearInterval(this.tick); this.tick = null; }

  finish() { if (this.settled) return; this.settled = true; if (this.gen === gen) render(); }

  // Cancel the question on the server: the Analyst's response is cancelled and the turn ends as "cancelled".
  async cancel(btn) {
    if (!this.data || !this.data.turn_id) return;
    if (btn) { btn.disabled = true; btn.setAttribute('aria-busy', 'true'); }
    try {
      const data = await api(this.data.cancel || `/api/ask/${encodeURIComponent(this.data.turn_id)}/cancel`, { method: 'POST' });
      if (!this.live()) return;
      clearTimeout(this.pollTimer);
      this.update(data);
      if (!data.final && data.status === 'running') this.schedule(250);
    } catch (e) {
      if (btn) { btn.disabled = false; btn.removeAttribute('aria-busy'); }
      announce(`Couldn’t cancel. ${e.message}`);
    }
  }

  renderWaiting() {
    const stop = this.mine && this.data && this.data.turn_id
      ? h('button', { class: 'btn sm', type: 'button', text: 'Cancel', onclick: (e) => this.cancel(e.currentTarget) }) : null;
    clear(this.box).append(h('div', { class: 'row' }, h('p', { class: 'queued-note', text: 'Sends when the answer above is done.' }), stop));
  }

  renderProgress(currentLabel) {
    if (currentLabel) this.currentLabel = currentLabel;
    const hadFocus = this.box.contains(document.activeElement);
    const list = h('ol', { class: 'phases', 'aria-label': 'Progress on this question' },
      this.phases.slice(0, -1).map((p) => h('li', null, icon('i-check'), h('span', { text: DONE[p.phase] || p.phase }), h('span', { class: 't', text: mmss(p.at) }))),
      this.stepRows(),
      h('li', { class: 'now' }, h('span', { class: 'ic' }, h('span', { class: 'spin', 'aria-hidden': 'true' })),
        h('span', { text: (this.data && (this.data.steps_live || []).length ? 'Working on it' : this.currentLabel) || 'Working on it' }),
        h('span', { class: 't' }, h('span', { class: 'sr', text: 'Elapsed ' }), h('span', { class: 'clock', text: mmss(this.elapsed()) }))));
    const attempt = this.data && this.data.attempt > 1 && this.data.max_attempts ? h('p', { class: 'meta', style: 'margin:var(--s-2) 0 0', text: `Attempt ${this.data.attempt} of ${this.data.max_attempts}.` }) : null;
    const slow = this.elapsed() >= SLOW_S ? h('div', { class: 'notice warn slow' }, icon('i-warn'),
      h('p', { text: `Taking longer than usual. It will show up here by ${mmss(cfg().timeout_s)} at the latest.` })) : null;
    const stop = this.mine && this.data && this.data.turn_id
      ? h('button', { class: 'btn sm', type: 'button', text: 'Cancel', onclick: (e) => this.cancel(e.currentTarget) }) : null;
    clear(this.box).append(h('div', { class: 'progress' }, list, attempt, slow,
      h('div', { class: 'row' }, h('span', { class: 'meta', text: 'You can leave this page. The answer will be here.' }), stop)));
    if (hadFocus && stop) stop.focus({ preventScroll: true });
  }

  // What the agent has reported doing so far (real run steps only), newest last, at most 6.
  stepRows() {
    const all = liveSteps(this.data && this.data.steps_live);
    const shown = all.slice(-6);
    return [all.length > shown.length ? h('li', { class: 'more' }, h('span'), h('span', { text: `${plural(all.length - shown.length, 'earlier step')}` }), h('span')) : null,
      ...shown.map((s) => (s.note ? h('li', { class: 'step note' }, h('span'), h('span', { text: s.text }), h('span'))
        : h('li', { class: 'step' }, icon('i-check'), h('span', { text: s.text }), h('span'))))];
  }

  renderProblem(message, label, action) {
    clear(this.box).append(...[h('div', { class: 'notice error', role: 'alert' }, icon('i-error'), h('p', { text: message })),
      action && this.mine ? h('div', { class: 'acts' }, h('button', { class: 'btn', type: 'button', text: label, onclick: action })) : null].filter(Boolean));
  }

  // "How it got this answer": a toggle plus a region that loads the run's steps on first open.
  stepsButton(d) {
    const id = `how-${d.turn_id}`;
    const region = h('div', { id, hidden: true });
    const btn = h('button', { class: 'linkbtn small', type: 'button', 'aria-expanded': 'false', 'aria-controls': id }, 'How it got this answer', icon('i-chev'));
    let loaded = false;
    btn.addEventListener('click', async () => {
      const open = btn.getAttribute('aria-expanded') !== 'true';
      btn.setAttribute('aria-expanded', String(open));
      region.hidden = !open;
      if (open && !loaded) {
        loaded = true;
        region.replaceChildren(h('p', { class: 'meta', text: 'Loading the steps…' }));
        try { region.replaceChildren(await stepsList(d.steps_url)); }
        catch (e) { loaded = false; region.replaceChildren(h('p', { class: 'meta', text: `Couldn’t load the steps. ${e.message}` })); }
      }
    });
    this.stepsRegion = region;
    return btn;
  }

  // A fast answer can arrive before the Analyst's run row is saved; ask again a few times so its steps link shows up.
  lateSteps(n) {
    if (n >= 3) return;
    setTimeout(async () => {
      if (!this.box || !this.box.isConnected || this.data.steps_url) return;
      try {
        const v = await api(`/api/ask/${encodeURIComponent(this.data.turn_id)}`);
        if (!v.steps_url) { this.lateSteps(n + 1); return; }
        Object.assign(this.data, { steps_url: v.steps_url, run_id: v.run_id });
        const btn = this.stepsButton(this.data);
        this.linksEl.prepend(btn);
        if (!this.linksEl.isConnected) this.footEl.before(this.linksEl);
        this.linksEl.after(this.stepsRegion);
      } catch { /* the thread view resolves it on the next open */ }
    }, [3000, 6000, 12000][n]);
  }

  renderFinal(restored) {
    const d = this.data;
    if (d.status === 'cancelled') {
      if (this.shownCancelled) return;  // a later poll of the same cancelled turn changes nothing on screen
      this.shownCancelled = true;
      const again = this.mine ? h('button', { class: 'linkbtn', type: 'button', text: 'Ask it again',
        onclick: () => (d.retry ? this.retry() : (this.reset(), this.start(Date.now()))) }) : null;
      clear(this.box).append(...[h('p', { class: 'meta', text: 'Cancelled.' }), again].filter(Boolean));
      if (!restored && this.mine) announce('Cancelled.');
      return;
    }
    if (d.status !== 'ok') {
      const msg = d.error || (d.answer && d.status !== 'ok' ? d.answer : null) || (d.status === 'timeout' ? `No answer after ${mmss(cfg().timeout_s)}. Try again, or ask something narrower.` : 'No answer for this one. Try asking it another way.');
      if (d.retry) this.renderProblem(msg, 'Try again', () => this.retry());
      else this.renderProblem(msg, 'Ask again', () => { this.reset(); this.start(); });
      if (!restored && this.mine) announce(msg);
      return;
    }
    const links = h('div', { class: 'a-links' });
    this.linksEl = links;
    if (d.steps_url) links.append(this.stepsButton(d));
    const iid = d.insight_id || this.insightId;
    if (iid && location.hash.startsWith(`#/insights/${encodeURIComponent(iid)}`) && document.getElementById('d-rows')) {
      links.append(h('a', { href: '#d-rows', class: 'small', style: 'font:var(--text-small)', text: 'Open the SKU rows',
        onclick: (e) => { e.preventDefault(); openTarget('d-rows', e.currentTarget); } }));
    } else if (iid) {
      links.append(h('a', { href: `#/insights/${encodeURIComponent(iid)}`, class: 'small', style: 'font:var(--text-small)', onclick: () => closeSheet(false), text: `Open the ${kindWord(thread && thread.tag)}` }));
    }
    const foot = h('div', { class: 'a-foot' });
    this.footEl = foot;
    foot.append(h('span', { class: 'meta', text: d.elapsed_s ? `Answered in ${mmss(d.elapsed_s)}` : 'Answered' }));
    if (!this.mine) { /* ratings are the asker's */ }
    else if (d.logged !== false && d.turn_id) foot.append(...rating(d.turn_id));
    else foot.append(h('span', { class: 'meta', text: 'This answer wasn’t saved, so it can’t be rated.' }));
    // Native append() turns null into the text "null", so drop the parts this answer doesn't have.
    clear(this.box).append(...[h('p', { class: 'who-line', text: 'Analyst' }), renderAnswer(d.answer),
      links.childNodes.length ? links : null, this.stepsRegion || null, foot].filter(Boolean));
    if (!restored) { if (this.mine) announce('Answer ready.'); this.scroll(); }
  }

  // A retry is a new server turn for the same question in the same thread.
  async retry() {
    try {
      const data = await api(this.data.retry, { method: 'POST' });
      this.reset();
      this.phases = [{ phase: data.phase || 'sending', at: 0 }];
      this.data = null;
      this.update(data);
      this.startClock();
      this.schedule();
    } catch (e) {
      if (e instanceof ApiError && e.code === 'still_running') { this.reset(); this.startClock(); this.schedule(); return; }
      this.renderProblem(`Couldn’t try again. ${e.message}`, 'Try again', () => this.retry());
    }
  }
}

let noteUid = 0;
function rating(turnId) {
  const status = h('span', { class: 'meta', role: 'status' });
  let last = null;
  // After a rating, an optional note. It's saved as the same rating plus a comment (rows are insert-only; latest wins).
  const nid = `rn-${++noteUid}`;
  const note = h('textarea', { id: nid, rows: '2', maxlength: '8000' });
  const sendNote = h('button', { class: 'btn sm', type: 'button', text: 'Send note' });
  const noteBox = h('div', { class: 'rate-note', hidden: true },
    h('label', { for: nid, text: 'What was good or wrong about it? (optional)' }), note, sendNote);
  sendNote.addEventListener('click', async () => {
    const comment = note.value.trim();
    if (!comment || last === null) { note.focus(); return; }
    sendNote.setAttribute('aria-busy', 'true'); status.textContent = 'Sending…';
    try {
      await api('/api/feedback', { method: 'POST', body: { kind: 'answer', turn_id: turnId, rating: last, comment, ...roleFields(), page: location.hash || '#/feed' } });
      noteBox.hidden = true;
      note.dataset.sent = '1';
      status.textContent = 'Thanks. Note sent.';
    } catch (e) { status.textContent = `Couldn’t send the note. ${e.message}`; }
    sendNote.removeAttribute('aria-busy');
  });
  const make = (val, label, ico) => {
    const b = h('button', { class: 'btn quiet icon', type: 'button', 'aria-label': label, 'aria-pressed': 'false' }, icon(ico));
    b.addEventListener('click', async () => {
      b.setAttribute('aria-busy', 'true');
      status.textContent = 'Saving…';
      try {
        await api('/api/feedback', { method: 'POST', body: { kind: 'answer', turn_id: turnId, rating: val, ...roleFields(), page: location.hash || '#/feed' } });
        for (const x of b.parentElement.querySelectorAll('[aria-pressed]')) x.setAttribute('aria-pressed', String(x === b));
        status.textContent = 'Rating saved.';
        last = val;
        if (noteBox.hidden && !note.dataset.sent) { noteBox.hidden = false; noteBox.scrollIntoView({ block: 'nearest' }); }
      } catch (e) { status.textContent = `Couldn’t save the rating. ${e.message}`; }
      b.removeAttribute('aria-busy');
    });
    return b;
  };
  return [make(1, 'Useful', 'i-up-thumb'), make(-1, 'Not useful', 'i-down-thumb'), status, noteBox];
}
