// Feed: one ranked list of discoveries (leads included), same-money groups collapsed, Already known folded at the
// bottom. Live from GET /api/feed (DESIGN.md "Feed").
import { api, apiWait, waitMessage } from './api.js';
import { h, icon, clear, setTitle } from './dom.js';
import { money3, clockTime, humanId } from './format.js';
import { state, dispositionLabel, takeCameFrom, roleFields } from './store.js';
import { errorBlock } from './views.js';

// The API's buckets. Since 12/3 the page shows discoveries and leads as one list; Already known folds at the bottom.
export const GROUPS = [
  { id: 'discoveries', label: 'Discoveries' },
  { id: 'leads', label: 'Discoveries' },
  { id: 'already_known', label: 'Already known' },
];

let lastOkAt = null;
let inflight = null;
const waitHooks = new Set();

// Compare on a per-season figure: the API's average for summed multi-season totals, else the single-season amount.
export function comparable(it) {
  const v = it.impact_per_season_usd ?? it.impact_usd;
  return typeof v === 'number' && isFinite(v) ? v : -Infinity;
}

// One request at a time: callers that arrive while one is in flight share it. budgetMs > 0 rides out a cold start
// (apiWait); the default fails fast, for optional callers such as the detail page's pager.
export function loadFeed({ onWait, budgetMs = 0 } = {}) {
  if (onWait) waitHooks.add(onWait);
  if (!inflight) {
    inflight = apiWait('/api/feed', { budgetMs, onWait: (e) => waitHooks.forEach((f) => f(e)) }).then((data) => {
      for (const g of Object.keys(data.groups || {})) data.groups[g] = [...data.groups[g]].sort((a, b) => comparable(b) - comparable(a));
      const changed = !state.feed || JSON.stringify(state.feed) !== JSON.stringify(data);
      state.feed = data;
      lastOkAt = new Date();
      return changed;
    }).finally(() => { inflight = null; waitHooks.clear(); });
  }
  return inflight;
}

const COLD_BUDGET_MS = 150000;

// Boot starts the feed alongside /api/me and /api/config.
export function prefetchFeed() { loadFeed({ budgetMs: COLD_BUDGET_MS }).catch(() => {}); }

const fresh = () => lastOkAt && Date.now() - lastOkAt < 5000;

export function feedItems(groupId) {
  return (state.feed && state.feed.groups && state.feed.groups[groupId]) || [];
}

// ---------- one ranked list (12/3): discoveries and leads together, same-money groups collapsed ----------
const isIdea = (it) => it.tag !== 'rediscovery';
export function ideaGroups() { return (state.feed && state.feed.idea_groups) || []; }
// Units in rank order: a card, or a group ranked by its top member. Feasibility never changes the order.
export function rankedUnits() {
  const ideas = [...feedItems('discoveries'), ...feedItems('leads')].filter(isIdea);
  const byId = new Map(ideas.map((it) => [it.insight_id, it]));
  const units = [];
  const grouped = new Set();
  for (const g of ideaGroups()) {
    const members = g.members.map((m) => byId.get(m)).filter(Boolean).sort((a, b) => comparable(b) - comparable(a));
    if (!members.length) continue;
    members.forEach((m) => grouped.add(m.insight_id));
    units.push({ group: g, members, rank: Math.max(...members.map(comparable)) });
  }
  for (const it of ideas) if (!grouped.has(it.insight_id)) units.push({ item: it, rank: comparable(it) });
  return units.sort((a, b) => b.rank - a.rank);
}
// The order the detail page's Previous/Next walk: the list as shown, group members in place.
export function rankedIdeas() { return rankedUnits().flatMap((u) => (u.group ? u.members : [u.item])); }
export function knownItems() { return feedItems('already_known'); }
export function groupOf(id) { return ideaGroups().find((g) => g.members.includes(id)) || null; }

export function feasibilityChip(score) {
  if (!(score >= 1 && score <= 10)) return null;
  // Plain text, not a pill: it's the AI's guess, and nothing to press (Option 2, 12/3).
  return h('span', { class: 'feas', title: 'Proposed by the AI. You can agree or disagree in your verdict.' }, `Feasibility ${score}/10`);
}

// Card titles drop a trailing "up to $X a season" when the size column already says it.
const cardTitle = (t) => String(t || '').replace(/(?::|,)?\s+(?:worth\s+)?up to \$[\d.,]+\s?[KM]? a season$/i, '').replace(/:$/, '');

// "Up to $X a season": a ceiling, not booked savings (12/3).
export function upTo(it) {
  const s = sizeParts(it);
  return s ? (it.tag === 'rediscovery' ? s.headline : `Up to ${s.headline}`) : null;
}

const OPEN_KEY = 'ks.openGroups';
const openGroups = () => { try { return new Set(JSON.parse(sessionStorage.getItem(OPEN_KEY) || '[]')); } catch { return new Set(); } };
const saveOpen = (s) => { try { sessionStorage.setItem(OPEN_KEY, JSON.stringify([...s])); } catch { /* ignore */ } };

export function renderFeed(view, _groupId, { returning, open } = {}) {
  setTitle('Discoveries');
  clear(view);
  const title = h('div', { class: 'feed-title' }, h('h1', { class: 'view-h', tabindex: '-1', text: 'Discoveries' }));
  const head = h('div', { class: 'pane-head' }, title);
  const status = h('div', { class: 'refresh-status', role: 'status' });
  const panel = h('div', { id: 'feed-panel', tabindex: '-1' });
  view.append(head, status, panel);
  const taken = takeCameFrom();
  const cameFrom = returning ? taken : null;
  if (open && open.group) { const s = openGroups(); s.add(open.group); saveOpen(s); }
  if (cameFrom) { const g = groupOf(cameFrom); if (g) { const s = openGroups(); s.add(g.group_id); saveOpen(s); } }
  let first = true;
  let missed;

  const draw = () => {
    const a = document.activeElement;
    const keep = a && panel.contains(a) ? (a.closest('[data-id]') || {}).dataset : null;
    head.querySelectorAll('.fresh').forEach((n) => n.remove());
    const info = freshness();
    if (info) { info.btn.classList.add('fresh'); info.list.classList.add('fresh'); title.append(info.btn); head.append(info.list); }
    clear(panel);
    if (missed === undefined && state.feed) missed = missedCard();
    const units = rankedUnits();
    const ideas = rankedIdeas();
    const meter = progressBar(ideas);
    if (meter) title.append(meter);
    const rank = new Map(ideas.map((it, i) => [it.insight_id, i + 1]));
    panel.append(...[
      progressLine(ideas),
      units.length ? h('ol', { class: 'idea-list' }, units.map((u) => (u.group ? groupRow(u, rank) : card(u.item, { n: rank.get(u.item.insight_id) })))) : h('div', { class: 'empty' }, h('p', { text: 'No discoveries in this drop.' })),
      knownSection(open && open.known, cameFrom),
      missed].filter(Boolean));
    if (cameFrom) markCameFrom(panel, cameFrom, first);
    else if (first && open && open.group) { const g = panel.querySelector(`[data-group="${CSS.escape(open.group)}"] .grp-btn`); if (g) { g.scrollIntoView({ block: 'nearest' }); g.focus({ preventScroll: true }); } }
    else if (keep && keep.id) { const l = panel.querySelector(`[data-id="${CSS.escape(keep.id)}"] a`); if (l) l.focus({ preventScroll: true }); }
    first = false;
  };

  const ctl = { draw, panel, status };
  if (state.feed) { draw(); if (!fresh()) refresh(ctl, false); }
  else refresh(ctl, true);
}

// A card is the glance: rank, title with its feasibility in grey under it, size, and your verdict once given. Every card is
// two lines, so a short title leaves no gap. The next step and the count-once note live on the detail page.
function card(it, { member, n } = {}) {
  const mine = it.verdicts && it.verdicts.mine;
  const verdict = mine ? (dispositionLabel(mine.disposition) || humanId(mine.disposition)) : null;
  const money = upTo(it);
  const feas = feasibilityChip(it.feasibility_score);
  return h('li', { class: `idea${member ? ' member' : ''}`, 'data-id': it.insight_id },
    n ? h('span', { class: 'idea-no', 'aria-hidden': 'true', text: String(n) }) : null,
    h('div', { class: 'idea-main' },
      h('a', { class: 'idea-title', href: `#/insights/${encodeURIComponent(it.insight_id)}`, text: cardTitle(it.title) || 'Untitled discovery' }),
      feas ? h('p', { class: 'meta idea-feas' }, feas) : null),
    h('div', { class: 'idea-side' },
      money ? h('span', { class: 'fig', text: money }) : h('span', { class: 'muted', text: 'No dollar size' }),
      verdict ? h('span', { class: 'vstate' }, h('span', { class: 'sr', text: 'Your verdict: ' }), verdict) : null));
}

function groupRow(u, rank) {
  const g = u.group;
  const id = `grp-${g.group_id}`;
  const isOpen = openGroups().has(g.group_id);
  const lo = money3(g.low_usd_season), hi = money3(g.high_usd_season);
  const range = lo && hi ? (lo === hi ? `Up to ${hi} a season` : `Up to ${lo}–${hi} a season`) : null;
  const list = h('ol', { class: 'idea-list members', id, hidden: !isOpen }, u.members.map((m) => card(m, { member: true, n: rank && rank.get(m.insight_id) })));
  const btn = h('button', { class: 'grp-btn', type: 'button', 'aria-expanded': String(isOpen), 'aria-controls': id },
    h('span', { class: 'grp-title', text: g.title || 'Related discoveries' }),
    h('span', { class: 'grp-count' }, `${u.members.length} related ideas`, icon('i-chev')));
  btn.addEventListener('click', () => {
    const on = btn.getAttribute('aria-expanded') !== 'true';
    btn.setAttribute('aria-expanded', String(on));
    list.hidden = !on;
    const s = openGroups(); if (on) s.add(g.group_id); else s.delete(g.group_id); saveOpen(s);
  });
  return h('li', { class: 'idea grp', 'data-group': g.group_id },
    h('div', { class: 'idea-main' },
      btn,
      g.next_step ? h('p', { class: 'idea-next' }, h('span', { class: 'lbl', text: 'Next step: ' }), g.next_step) : null),
    h('div', { class: 'idea-side' },
      range ? h('span', { class: 'fig', text: range }) : null,
      h('span', { class: 'meta grp-warn', text: 'Don’t add these together' })),
    list);
}

function knownSection(forceOpen, cameFrom) {
  const items = knownItems();
  if (!items.length) return null;
  const open = forceOpen || (cameFrom && items.some((it) => it.insight_id === cameFrom));
  return h('details', { class: 'known', id: 'known', open: open || null },
    h('summary', null, h('span', { text: `Already known (${items.length})` }), icon('i-chev')),
    h('p', { class: 'meta', text: 'Things your team already knew. Here to show the numbers line up.' }),
    h('ol', { class: 'idea-list' }, items.map((it) => {
      const mine = it.verdicts && it.verdicts.mine;
      const s = sizeParts(it);
      return h('li', { class: 'idea known-row', 'data-id': it.insight_id },
        h('div', { class: 'idea-main' }, h('a', { class: 'idea-title', href: `#/insights/${encodeURIComponent(it.insight_id)}`, text: it.title || 'Untitled' })),
        h('div', { class: 'idea-side' },
          s ? h('span', { class: 'meta', text: `Baseline ${s.headline}` }) : null,
          mine ? h('span', { class: 'vstate' }, h('span', { class: 'sr', text: 'Your verdict: ' }), dispositionLabel(mine.disposition) || humanId(mine.disposition)) : null));
    })));
}

async function refresh(ctl, firstLoad) {
  const { draw, panel, status } = ctl;
  let skelTimer = null, slowTimer = null, shownAt = 0;
  // Says why only when the server said why (waitMessage); a slow load alone is just "Still loading".
  const waiting = (e) => {
    if (e) clearTimeout(slowTimer);  // the server's reason stays up; the 4 s "Still loading" mustn't replace it
    if (!panel.isConnected) return;
    const p = status.querySelector('.waking');
    if (p) p.textContent = waitMessage(e);
    else clear(status).append(h('p', { class: 'meta waking', text: waitMessage(e) }));
  };
  if (firstLoad) {
    skelTimer = setTimeout(() => { shownAt = Date.now(); clear(panel).append(skeleton()); }, 200);
    slowTimer = setTimeout(() => waiting(), 4000);
  }
  try {
    const changed = await loadFeed({ onWait: firstLoad ? waiting : null, budgetMs: COLD_BUDGET_MS });
    if (shownAt) await new Promise((r) => setTimeout(r, Math.max(0, 400 - (Date.now() - shownAt))));
    clearTimeout(skelTimer);
    clearTimeout(slowTimer);
    if (!panel.isConnected) return;
    clear(status);
    if (firstLoad || changed) draw();
  } catch (e) {
    clearTimeout(skelTimer);
    clearTimeout(slowTimer);
    if (!panel.isConnected) return;
    if (!state.feed) {
      clear(status);
      clear(panel).append(errorBlock(`Couldn’t load discoveries. ${e.message} Verdicts you already saved are safe.`, () => refresh(ctl, true)));
    } else if (firstLoad) {
      clear(status);
      draw();  // another load got the feed while this one failed
    } else {
      const when = lastOkAt ? ` Showing discoveries from ${clockTime(lastOkAt)}.` : '';
      clear(status).append(h('div', { class: 'notice warn' }, icon('i-warn'),
        h('p', null, `Couldn’t refresh. ${e.message}${when} `,
          h('button', { class: 'linkbtn', type: 'button', text: 'Try again', onclick: () => refresh(ctl, false) }))));
    }
  }
}

// "What data is in here": the toggle sits beside the heading and opens the full source list from
// /api/config data_catalog. The drop/date/order line that used to sit here is gone.
let dataOpen = false;
function freshness() {
  const c = state.config && state.config.data_catalog;
  if (!c || !(c.numbers || []).length) return null;
  const list = h('div', { class: 'data-info', id: 'data-dates', hidden: !dataOpen },
    ...[c.numbers_intro ? h('p', { class: 'meta', text: c.numbers_intro }) : null,
      h('ul', { class: 'sources-list' }, c.numbers.map((s) => h('li', null, h('strong', { text: s.name }), s.when ? ` (${s.when}). ` : '. ', s.what || ''))),
      c.documents ? h('p', { class: 'meta' }, h('strong', { text: 'Documents. ' }), c.documents) : null,
      c.footer ? h('p', { class: 'meta', text: c.footer }) : null].filter(Boolean));
  const btn = h('button', { class: 'linkbtn small inline', type: 'button', 'aria-expanded': String(dataOpen), 'aria-controls': 'data-dates' }, 'What data is in here', icon('i-chev'));
  btn.addEventListener('click', () => {
    dataOpen = btn.getAttribute('aria-expanded') !== 'true';
    btn.setAttribute('aria-expanded', String(dataOpen));
    list.hidden = !dataOpen;
  });
  return { btn, list };
}

// The one instruction above the list (Option 2, 12/3). Your count is the bar by the heading.
function progressLine(items) {
  if (!items.length) return null;
  const done = items.filter((it) => it.verdicts && it.verdicts.mine).length;
  return h('p', { class: 'v-progress', text: done === items.length ? 'Thank you. You’ve given a verdict on every one.'
    : 'Pick one you know. Ask it why. Then tell us what you’d do.' });
}

// "3 of 13 verdicts given" with a slim purple bar, at the right of the Discoveries heading. Noticeable, not a nag.
function progressBar(items) {
  if (!items.length) return null;
  const done = items.filter((it) => it.verdicts && it.verdicts.mine).length;
  const pct = Math.round((100 * done) / items.length);
  return h('div', { class: 'v-meter fresh' },
    h('span', { class: 'v-meter-txt' }, h('strong', { text: `${done} of ${items.length}` }), ' verdicts given'),
    h('span', { class: 'v-meter-bar', 'aria-hidden': 'true' }, h('span', { style: `width:${pct}%` })));
}

// "What did we miss?": once per test window (drop), outside any one item. Hidden after it's sent from this browser.
function missedCard() {
  const meta = (state.feed && state.feed.meta) || {};
  const drop = meta.drop_label || 'drop';
  const key = `ks.missed.${drop}`;
  try { if (localStorage.getItem(key)) return null; } catch { /* storage blocked: show it */ }
  const prompt = (state.config && state.config.missed_prompt) || 'What did we miss? Where should the AI look next?';
  const text = h('textarea', { id: 'missed-text', rows: '2', maxlength: '8000' });
  const err = h('p', { class: 'field-error', hidden: true }, icon('i-error'), h('span'));
  const send = h('button', { class: 'btn', type: 'submit', text: 'Send' });
  const form = h('form', { class: 'missed', novalidate: true },
    h('label', { for: 'missed-text' }, h('strong', { text: prompt }), ' ', h('span', { class: 'meta', text: '(optional)' })),
    text, err, h('div', { class: 'acts' }, send));
  text.addEventListener('input', () => { err.hidden = true; });
  form.addEventListener('submit', async (e) => {
    e.preventDefault();
    const comment = text.value.trim();
    if (!comment) { err.lastChild.textContent = 'Type a few words first.'; err.hidden = false; text.focus(); return; }
    send.setAttribute('aria-busy', 'true'); send.textContent = 'Sending…';
    try {
      await api('/api/feedback', { method: 'POST', body: { kind: 'missed', comment, ...roleFields(), page: drop,
        app_version: state.config && state.config.app_version ? `d7+${state.config.app_version}` : 'd7' } });
      try { localStorage.setItem(key, '1'); } catch { /* ignore */ }
      clear(form).append(h('p', { class: 'meta', role: 'status', text: 'Thanks. The pilot team reads every one.' }));
    } catch (ex) {
      err.lastChild.textContent = `Couldn’t send it. ${ex.message} Your note is still here.`;
      err.hidden = false;
      send.removeAttribute('aria-busy'); send.textContent = 'Send';
    }
  });
  return form;
}

// One basis everywhere (feed, detail, What-If): savings read per season. A multi-season total is the smaller second line,
// so a two-season total is never set against a one-season figure. Already known baselines keep "<amount>, <season>".
export function sizeParts(it, { lead } = {}) {
  const amt = money3(it.impact_usd);
  if (!amt) return null;
  const p = it.impact_period;
  const t = '';  // one list since 12/3: leads no longer get '~'
  const per = p && p.summed ? money3(it.impact_per_season_usd) : null;
  const yrs = p && p.seasons && p.seasons.length > 1 ? `${p.seasons[0]}–${String(p.seasons.at(-1)).slice(-2)}` : (p && p.label) || '';
  const baseline = it.tag === 'rediscovery';
  const one = p && p.seasons && p.seasons.length === 1 ? p.seasons[0] : null;
  if (per) return { headline: `${t}${per} a season`, sub: `${t}${amt} over ${yrs}, average of ${p.seasons.length} seasons`, total: `${t}${amt}`, totalOver: `${t}${amt} over ${yrs}` };
  if (baseline || !one) return { headline: `${t}${amt}`, sub: p && p.label ? p.label : 'Period not recorded', total: `${t}${amt}`, totalOver: `${t}${amt}` };
  return { headline: `${t}${amt} a season`, sub: `${one} season only`, total: `${t}${amt}`, totalOver: `${t}${amt} for ${one}` };
}

function skeleton() {
  const r = () => h('div', { class: 'skel-row' },
    h('div', { class: 'l' }, h('div', { class: 'skel', style: 'width:80%' }), h('div', { class: 'skel', style: 'width:40%' })),
    h('div', { class: 'skel' }), h('div', { class: 'skel' }));
  return h('div', { 'aria-busy': 'true', 'aria-label': 'Loading discoveries' }, r(), r(), r());
}

function markCameFrom(panel, id, firstDraw) {
  const li = panel.querySelector(`li[data-id="${CSS.escape(id)}"]`);
  if (!li) return;
  li.classList.add('came-from');
  if (firstDraw) {
    li.scrollIntoView({ block: 'nearest' });
    li.querySelector('a').focus({ preventScroll: true });
  }
}
