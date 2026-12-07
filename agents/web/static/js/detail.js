// Finding detail. Everything comes from the live API: /api/insights/{id}, its /rows (and peer rows when the API
// offers them), /rows.csv and run steps. Page order (DESIGN.md "Detail page order"): head, Sizer tape, the Analyst's
// text, evidence disclosures, What-If; the verdict sign-off box gets a slot at the end.
import { api } from './api.js';
import { h, icon, clear, setTitle } from './dom.js';
import { sentence, cap, humanId, dayDate, clockTime, plural, count, sourcePhrase, plainWords, firstSentence, kindWord } from './format.js';
import { state, roleLabel, setCameFrom, dispositionLabel } from './store.js';
import { GROUPS, feedItems, loadFeed, sizeParts, rankedIdeas, knownItems, ideaGroups, groupOf, feasibilityChip } from './feed.js';
import { errorBlock, pageNotice } from './views.js';
import { stepsEl, countShown } from './steps.js';
import { loadRows, loadPeerRows, rowsBlock, photoStrip } from './rows.js';
import { buildTape, tapeEl, formulaEl, checksEl, figureMeasure, groupsEl, qaNotes, qaCorrections, cosPoints, ruleShown, compareSummary } from './sizer.js';
import { whatIfSection } from './whatif.js';
import { wireLandOn } from './land.js';
import { verdictBox } from './verdict.js';

const KIND = { sql: 'SQL', doc: 'Document', python: 'Python analysis', photo: 'Photo attributes' };
const VIEWS = {
  v_cohort_cos_explorer: 'cohort COS view', v_fixed_cost_amortization: 'fixed-cost view', v_qty_change_exposure: '2027 quantity view',
  v_sell_through_by_attribute: 'sell-through view', v_sku_cost_waterfall: 'cost waterfall view', v_coo_vendor_compare: 'country and vendor view',
};

export async function renderDetail(view, id) {
  setCameFrom(id);
  clear(view);
  view.append(h('div', { 'aria-busy': 'true' }, h('p', { class: 'meta', text: 'Loading…' })));
  let d;
  try {
    d = await api(`/api/insights/${encodeURIComponent(id)}`);
    if (!state.feed) { try { await loadFeed(); } catch { /* the pager is optional */ } }
  } catch (e) {
    if (e.status === 404) pageNotice(view, 'Not found', 'It may have been taken out of the feed.', h('a', { class: 'btn', href: '#/feed', text: 'All discoveries' }));
    else clear(view).append(errorBlock(`Couldn’t load this page. ${e.message}`, () => renderDetail(view, id)));
    return null;
  }
  if (!view.isConnected) return null;
  setTitle(d.title || cap(kindWord(d.tag)));
  const art = page(d);
  clear(view).append(art);
  wireLandOn(art);
  fillEvidence(d, art);
  return d;
}

function page(d) {
  const known = d.tag === 'rediscovery';
  // The pager walks the list as the feed shows it: ranked discoveries (group members in place), or Already known.
  const items = known ? knownItems() : rankedIdeas();
  const ig = d.idea_group || null;
  const group = { href: ig ? `#/feed/group/${encodeURIComponent(ig.group_id)}` : known ? '#/feed/already_known' : '#/feed', label: 'discoveries' };
  const i = items.findIndex((x) => x.insight_id === d.insight_id);
  const next = i >= 0 && i < items.length - 1 ? items[i + 1] : null;
  const prev = i > 0 ? items[i - 1] : null;
  const size = sizeParts(d);
  const fm = figureMeasure(d, []);
  const qa = qaNotes(d);
  const qaReal = qaCorrections(d);
  const n = d.sizer && d.sizer.n_skus;
  const src = d.lineage && VIEWS[d.lineage.view];

  const basisBits = [];
  const from = sourcePhrase(d);
  if (size && n) basisBits.push(`${plural(n, skuWord(d))}${from ? ` from ${from}` : ''}.`);
  else if (from) basisBits.push(`From ${from}.`);
  const p = size ? cosPoints(d) : null;
  // First COS mention on the page gets a plain gloss.
  if (p) basisBits.push(`${p} COS points${d.tag !== 'rediscovery' && d.impact_period && (d.impact_period.summed || (d.impact_period.seasons || []).length === 1) ? ' a season' : ''} (cost of sales).`);
  if (d.known_id) basisBits.push(`Ledger ${d.known_id}${d.ledger && d.ledger.status ? `, ${d.ledger.status}` : ''}.`);
  if (!d.act_year && d.tag !== 'rediscovery') basisBits.push('No year to act in.');

  const caveats = caveatLines(d);
  const sizedWord = size ? size.totalOver : fm ? fm.value : 'this result';
  const kw = kindWord(d.tag);
  const mathLink = (text) => h('a', { href: '#d-sizer', 'data-open': 'd-sizer', text });
  const verdictPanel = buildVerdictPanel(d, next, group);
  const bar = actionBar(d, verdictPanel, next, group);

  // Progressive disclosure (DESIGN.md "Detail page order"): title, size + facts, in short, next step; the rest folds.
  return h('article', { class: 'detail', 'aria-labelledby': 'd-title' },
    h('nav', { class: 'crumbs', 'aria-label': 'Discovery navigation' },
      h('a', { href: group.href }, icon('i-left'), 'Back to discoveries'),
      i >= 0 ? h('span', { class: 'pager' },
        h('span', { class: 'meta', text: `${i + 1} of ${items.length}` }),
        prev ? h('a', { class: 'btn sm', href: `#/insights/${encodeURIComponent(prev.insight_id)}`, 'aria-label': `Previous ${kw}` }, icon('i-left'), 'Previous') : null,
        next ? h('a', { class: 'btn sm', href: `#/insights/${encodeURIComponent(next.insight_id)}`, 'aria-label': `Next ${kw}` }, 'Next', icon('i-right')) : null) : null),

    // 1. Title and 2. size
    h('header', { class: 'd-top' },
      h('h1', { id: 'd-title', class: 'view-h', tabindex: '-1', text: d.title || `Untitled ${kw}` }),
      h('div', { class: 'figure-block' },
        size ? h('p', { class: 'fig-line' }, h('span', { class: 'est', text: known ? 'Baseline ' : 'Up to ' }), h('span', { class: 'amt', text: size.headline }))
          : fm ? [h('p', { class: 'fig-cap', id: 'fig-cap', text: glossCos(fm.caption) }), h('p', { class: 'fig-line' }, h('span', { class: 'amt', text: fm.value }))]
          : h('p', { class: 'fig-line muted', text: known ? 'Baseline, with no dollar size.' : `No dollar size for this ${kw}.` }),
        size ? h('p', { class: 'period' }, `${size.sub}.${known ? ' Already known, so it isn’t a new saving.' : ''} `, known ? null : recheckText(d, size), mathLink('See the math'))
          : fm ? h('p', { class: 'period' }, h('span', { id: 'fig-how', text: `${fm.how} ` }), mathLink('See the math')) : null,
        fm && fm.mismatch ? h('p', { class: 'period mismatch', id: 'fig-mismatch' }, icon('i-warn'), h('span', { text: fm.mismatch })) : null,
        known ? null : factsLine(d))),
    known ? factsEl(d, size) : null,
    partOf(d),
    // What it compared, with photos: filled once the SKU rows are here (replaces the facts row, Option 2 12/3).
    known ? null : h('section', { class: 'cmp', id: 'd-compare', 'aria-label': 'What it compared', hidden: true }),

    // 3. In plain words
    plainEl(d),

    // 4. Next step: one line, the full steps folded under it; caveats sit with the step they limit.
    nextStep(d, caveats, qaReal),

    // 5. Deeper, three rows (Option 2, 12/3): what could make it wrong, the ways to check the number, how the AI got there.
    // The sections inside keep their ids, so every "See the math"-style link still lands on them (land.js opens the row).
    h('section', { class: 'section wide deeper', 'aria-labelledby': 's-deeper' },
      h('h2', { id: 's-deeper', text: 'Dig deeper' }),
      h('div', { class: 'disc' },
        wrongDisclosure(d),
        h('details', { id: 'd-check', class: 'grp-d' },
          h('summary', null, h('span', { text: 'Check the numbers' }), h('span', { class: 'meta', text: d.whatif && d.whatif.available ? 'The math, the SKUs, try other numbers' : 'The math and the SKUs' }), icon('i-chev')),
          h('div', { class: 'inner' }, h('div', { class: 'disc' },
            h('details', { id: 'd-sizer' },
              h('summary', null, h('span', { id: 's-sizer', text: `How we got ${sizedWord}` }), h('span', { class: 'meta', text: 'The math, line by line' }), icon('i-chev')),
              h('div', { class: 'inner' },
                basisBits.length ? h('p', { class: 'basis meta', text: basisBits.join(' ') }) : null,
                h('div', { class: 'tape-slot', 'aria-busy': 'true' }, h('p', { class: 'meta', text: 'Loading the numbers…' })),
                foundLine(d))),
            disclosure('d-rows', 'SKUs', n ? plural(n, skuWord(d)) : '', h('div', { class: 'rows-slot' }, h('p', { class: 'meta', text: 'Loading the rows…' }))),
            d.links && d.links.peer_rows ? disclosure('d-peer', 'SKUs it’s compared with', d.sizer && d.sizer.peer && d.sizer.peer.n ? plural(d.sizer.peer.n, skuWord(d)) : '', h('div', { class: 'peer-slot' }, h('p', { class: 'meta', text: 'Loading…' }))) : null,
            d.whatif && d.whatif.available ? disclosure('d-whatif', 'Try other numbers', whatIfHint(d), h('div', { class: 'whatif-slot' }, h('p', { class: 'meta', text: 'Loading…' }))) : null))),
        h('details', { id: 'd-how', class: 'grp-d' },
          h('summary', null, h('span', { text: 'How the AI got here' }), h('span', { class: 'meta', text: 'Its explanation, steps, sources and query' }), icon('i-chev')),
          h('div', { class: 'inner' }, h('div', { class: 'disc' },
            d.claim ? disclosure('d-claim', 'The full explanation', 'In the AI’s words',
              h('div', { class: 'notes' }, h('p', null, richText(d.claim)),
                d.why_non_obvious ? h('p', null, h('strong', { text: 'Why it isn’t obvious. ' }), richText(d.why_non_obvious)) : null)) : null,
            notesDisclosure(d, qa),
            disclosure('d-steps', 'How it was found', '', h('div', { class: 'steps-slot' }, h('p', { class: 'meta', text: 'Loading the steps…' }))),
            sourcesDisclosure(d),
            disclosure('d-sql', 'The query', 'SQL, for analysts', h('div', { class: 'sql-slot' }, sqlBlock('Recompute: the Verifier’s Sizer query', d.lineage && d.lineage.sql, d.lineage && d.lineage.sql_params)))))))),

    bar,
  );
}

// ---------- the top of the page ----------
// "Arithmetic rechecked": the sum was worked out again from the data. It says nothing about whether the comparison is fair.
function recheckText(d, size) {
  const s = d.sizer || {};
  if (size && s.match) return 'Arithmetic rechecked. ';
  if (size && s.computed_value !== undefined && s.match === false) return h('strong', { text: 'The arithmetic doesn’t recheck. ' });
  return null;
}

// Act in and feasibility, in one plain line under the size. The score is the AI's guess; its reason opens on "Why?".
function factsLine(d) {
  const bits = [];
  if (d.act_year) bits.push(`Act in ${d.act_year >= 2029 ? `${d.act_year} or later` : d.act_year}.`);
  const score = d.feasibility_score >= 1 && d.feasibility_score <= 10 ? d.feasibility_score : null;
  if (score) bits.push(`Proposed feasibility ${score}/10.`);
  // Ideas that share pieces say so right under the figure, where someone reads the number (not on the list).
  // The full count-once note stays under Next step ("Before you start").
  const overlap = d.overlap_note ? h('p', { class: 'meta overlap-line' }, 'Shares pieces with other ideas, so don’t add their figures together. ',
    h('a', { href: '#d-action', 'data-open': 'd-action', text: 'Which ones?' })) : null;
  if (!bits.length) return overlap ? [overlap] : null;
  const reason = score && d.feasibility_reason ? h('p', { class: 'meta feas-why', id: 'feas-why', hidden: true },
    sentence(d.feasibility_reason), ' You can agree or disagree in your verdict.') : null;
  const why = reason ? h('button', { class: 'linkbtn inline', type: 'button', 'aria-expanded': 'false', 'aria-controls': 'feas-why', text: 'Why?',
    onclick: (e) => { const on = reason.hidden; reason.hidden = !on; e.currentTarget.setAttribute('aria-expanded', String(on)); } }) : null;
  return [h('p', { class: 'facts-line' }, bits.join(' '), why ? ' ' : null, why), reason, overlap].filter(Boolean);
}

// Already known items keep the facts row: their status and Ledger line are the point.
function factsEl(d, size) {
  const known = d.tag === 'rediscovery';
  const items = known ? [['Status', h('span', { class: 'tag known', text: 'Already known' })]] : [];
  if (d.act_year) items.push(['Act in', d.act_year >= 2029 ? `${d.act_year} or later` : String(d.act_year)]);
  const chip = feasibilityChip(d.feasibility_score);
  if (chip) items.push(['Feasibility', chip]);
  const n = d.sizer && d.sizer.n_skus;
  if (n) items.push(['SKUs', count(n)]);
  if (d.known_id) items.push(['Ledger', `${d.known_id}${d.ledger && d.ledger.status ? `, ${d.ledger.status}` : ''}`]);
  const s = d.sizer || {};
  if (size && s.match) items.push(['Math', 'Arithmetic rechecked']);
  else if (size && s.computed_value !== undefined && s.match === false) items.push(['Math', 'Doesn’t recheck. See the math']);
  return h('div', { class: 'facts-wrap' },
    h('dl', { class: 'facts' }, items.map(([k, v]) => h('div', null, h('dt', { text: k }), typeof v === 'string' ? h('dd', { text: v }) : h('dd', null, v)))),
    chip && d.feasibility_reason ? h('p', { class: 'meta feas-why' }, h('strong', { text: 'Why this score: ' }), sentence(d.feasibility_reason), ' You can agree or disagree in your verdict.') : null);
}

// "Part of" a same-money group: its members share money, so their savings never add up.
function partOf(d) {
  const g = d.idea_group;
  if (!g) return null;
  const n = (groupOf(d.insight_id) || { members: [] }).members.length;
  return h('p', { class: 'part-of' }, h('strong', { text: 'Part of: ' }),
    h('a', { href: `#/feed/group/${encodeURIComponent(g.group_id)}`, text: g.title || 'a group of related discoveries' }),
    `. ${n > 1 ? `${n} related ideas look at the same money, so don’t add their savings together.` : 'Related ideas look at the same money, so don’t add their savings together.'}`);
}

// The plain-English summary, when the insight has one whose dollars match the Sizer. Otherwise the claim's first two
// sentences stand in, with the full explanation one click away.
function plainEl(d) {
  const ok = d.plain_summary && (!d.plain_summary_check || d.plain_summary_check.ok);
  let text = ok ? d.plain_summary : null;
  if (!text && d.claim) {
    const a = firstSentence(plainWords(d.claim));
    const b = a.more ? firstSentence(plainWords(d.claim).slice(a.first.length).trim()) : null;
    text = b ? `${a.first} ${b.first}` : a.first;
  }
  if (!text) return null;
  return h('section', { class: 'section plain', 'aria-labelledby': 's-plain' },
    h('h2', { id: 's-plain', text: 'In short' }),
    h('p', { class: 'lede' }, richText(text)));
}

function nextStep(d, caveats, qaReal) {
  const a = d.action || {};
  const proof = d.verify_check || null;
  const v10Ready = ideaGroups().length || rankedIdeas().some((x) => x.overlap_note);
  const rel = d.overlap_note || d.idea_group || v10Ready ? [] : relatedFindings(d);
  const caveatList = caveats.length || qaReal.length || rel.length || d.overlap_note ? h('ul', { class: 'caveats', 'aria-label': 'Before you start' },
    d.overlap_note ? h('li', null, icon('i-warn'), h('span', null, h('span', { class: 'sr', text: 'Caveat: ' }), d.overlap_note)) : null,
    rel.length ? h('li', null, icon('i-warn'), h('span', null, h('span', { class: 'sr', text: 'Caveat: ' }), 'Linked to ',
      ...rel.flatMap((it, i) => [i ? (i === rel.length - 1 ? ' and ' : ', ') : '', h('a', { href: `#/insights/${encodeURIComponent(it.insight_id)}`, text: it.title || 'another discovery' })]),
      '. They may count the same SKUs or costs, so check before adding up the savings.')) : null,
    caveats.map((c) => h('li', null, icon('i-warn'), h('span', null, h('span', { class: 'sr', text: 'Caveat: ' }), c))),
    qaReal.length ? h('li', null, icon('i-warn'), h('span', null, h('span', { class: 'sr', text: 'Caveat: ' }),
      `Corrected on ${qaReal[0].date} after review. `, h('a', { href: '#d-notes', 'data-open': 'd-notes', text: 'See what changed' }), '.')) : null) : null;
  // One line (next_step, pilot_v10; else plain_action, pilot_v8). The full steps, and the check that would prove it,
  // fold under it. With no one-liner, the full steps show as they are.
  const line = d.next_step || d.plain_action || null;
  if (!a.description && !line && !proof && !caveatList) return null;
  const full = [a.description ? h('p', null, richText(a.description)) : null,
    proof ? h('p', null, h('strong', { text: 'What would prove it. ' }), richText(proof)) : null].filter(Boolean);
  const steps = !full.length ? null : line
    ? h('details', { class: 'more', id: 'd-steps-full' }, h('summary', null, h('span', { text: 'The full steps' }), icon('i-chev')), ...full)
    : h('div', null, ...full);
  return h('section', { class: 'section todo', id: 'd-action', 'aria-labelledby': 's-action' },
    h('h2', { id: 's-action', tabindex: '-1', text: 'Next step' }),
    line ? h('p', { class: 'lede do' }, richText(line)) : null,
    steps,
    d.owner_role || d.act_year ? h('p', { class: 'meta who-when', text: [
      d.owner_role ? `Suggested owner: ${roleLabel(d.owner_role) || humanId(d.owner_role)}.` : null,
      d.act_year ? whenLine(d.act_year) : null].filter(Boolean).join(' ') }) : null,
    caveatList ? h('h3', { text: 'Before you start' }) : null,
    caveatList);
}

// Findings this one names in its own text (claim, why it isn't obvious, confounders), so nobody sums overlapping savings.
function relatedFindings(d) {
  const text = [d.claim, d.why_non_obvious, ...((d.caveats && d.caveats.confounders) || [])].join(' ');
  const ids = [...new Set([...text.matchAll(/\b(ins-[0-9a-f]{10})\b/g)].map((m) => m[1]))].filter((x) => x !== d.insight_id);
  const all = state.feed ? GROUPS.flatMap((g) => feedItems(g.id)) : [];
  const card = all.find((it) => it.insight_id === d.insight_id);
  for (const x of (card && card.related) || []) if (!ids.includes(x)) ids.push(x);
  return ids.map((x) => all.find((it) => it.insight_id === x)).filter(Boolean);
}

// Why this year: 2026 has shipped and 2027 costs are locked except freight and allocation.
function whenLine(y) {
  if (y >= 2029) return `Act in ${y} or later: it needs more lead time.`;
  if (y === 2028) return 'Act in 2028: the first year design, sourcing and run-size changes are still open.';
  if (y === 2027) return 'Act in 2027: only freight and allocation can still change.';
  return `Act in ${y}.`;
}

// ---------- verdict and Ask: a bar that stays on screen, and a panel beside the page ----------
function actionBar(d, panel, next, group) {
  const known = d.tag === 'rediscovery';
  const mine = d.verdicts && d.verdicts.mine;
  const status = h('p', { class: 'ab-status meta', 'aria-live': 'polite' });
  const setStatus = (v) => {
    const kids = v && v.disposition
      ? [icon('i-check'), h('span', null, 'Your verdict: ', h('strong', { text: dispositionLabel(v.disposition) || humanId(v.disposition) }))]
      : [h('span', { text: 'No verdict from you yet.' })];
    clear(status).append(...kids);
  };
  setStatus(mine);
  const vBtn = h('button', { class: known ? 'btn' : 'btn primary', type: 'button', 'aria-haspopup': 'dialog', 'aria-controls': 'v-panel', 'aria-expanded': 'false',
    text: mine ? 'Change your verdict' : 'Give your verdict' });
  vBtn.addEventListener('click', () => panel.open(vBtn));
  panel.onSaved = (v) => { setStatus(v); vBtn.textContent = 'Change your verdict'; };
  return h('div', { class: 'action-bar', role: 'region', 'aria-label': 'Your verdict' },
    status,
    h('div', { class: 'ab-btns' },
      vBtn,
      next ? h('a', { class: 'btn quiet ab-next', href: `#/insights/${encodeURIComponent(next.insight_id)}`, 'aria-label': `Next ${kindWord(d.tag)}: ${next.title || ''}` }, h('span', { class: 'ab-next-t', text: 'Next' }), icon('i-right')) : null));
}

// The sign-off box (verdict.js) lives in a panel: beside the page on wide screens so the finding stays readable,
// over it on phones. One per page; it leaves with the page.
function buildVerdictPanel(d, next, group) {
  const old = document.getElementById('v-panel');
  if (old) { if (old.open) document.getElementById('view').inert = false; old.remove(); }
  const ctl = { onSaved: null };
  // After a save: where to go next, so a tester can work through the list without hunting for the pager.
  const after = h('div', { class: 'v-after', hidden: true });
  // Already known: the number the tester is asked to check, in words. None when there's no single figure.
  const nk = d.sizer && d.sizer.n_skus;
  const kSize = sizeParts(d);
  const kFm = !kSize ? figureMeasure(d, []) : null;
  const knownFigure = d.tag !== 'rediscovery' ? null
    : kSize ? `The tool’s figure: ${kSize.headline}${nk ? ` for ${count(nk)} SKUs` : ''}, ${kSize.sub}.`
    : kFm ? `The tool’s figure: ${glossCos(kFm.caption)}, ${kFm.value}${nk ? ` for ${count(nk)} SKUs` : ''}.` : null;
  const box = verdictBox(d, { knownFigure, onSaved: (v) => {
    for (const g of GROUPS) for (const it of feedItems(g.id)) if (it.insight_id === d.insight_id) it.verdicts = { ...(it.verdicts || {}), mine: v };
    d.verdicts = { ...(d.verdicts || {}), mine: v };
    if (ctl.onSaved) ctl.onSaved(v);
    clear(after).append(...[
      next ? h('a', { class: 'btn primary', href: `#/insights/${encodeURIComponent(next.insight_id)}` }, 'Next discovery', icon('i-right')) : null,
      h('a', { class: 'btn', href: group.href, text: 'Back to discoveries' }),
    ].filter(Boolean));
    after.hidden = false;
    // Show the way on right away: the saved form can be taller than the screen. Focus stays on Save.
    after.scrollIntoView({ block: 'nearest' });
  } });
  const closeBtn = h('button', { class: 'btn quiet sm v-close', type: 'button' }, icon('i-x'), 'Close');
  const size = sizeParts(d);
  // The panel repeats what's being judged, so on a phone (where it covers the page) the finding isn't lost.
  const dlg = h('dialog', { id: 'v-panel', class: 'v-panel', 'aria-labelledby': box.getAttribute('aria-labelledby'), 'data-insight': d.insight_id },
    h('div', { class: 'v-panel-top' },
      h('div', { class: 'v-what' }, h('p', { class: 'v-title', text: d.title || '' }),
        size ? h('p', { class: 'meta', text: `${d.tag === 'rediscovery' ? 'Baseline' : 'Up to'} ${size.headline}` }) : null),
      closeBtn), box, after);
  let opener = null;
  const wide = () => window.matchMedia('(min-width: 900px)').matches;
  const expanded = (on) => document.querySelectorAll('[aria-controls="v-panel"]').forEach((b) => b.setAttribute('aria-expanded', String(on)));
  // While the panel is open on a wide screen, the page under it is inert, so Tab never lands behind the panel. The Ask dock
  // stays usable.
  const pageInert = (on) => { const v = document.getElementById('view'); if (v) v.inert = on; };
  const close = () => {
    if (!dlg.open) return;
    dlg.close();
    pageInert(false);
    expanded(false);
    if (opener && opener.isConnected) opener.focus();
  };
  closeBtn.addEventListener('click', close);
  dlg.addEventListener('keydown', (e) => { if (e.key === 'Escape') { e.preventDefault(); dismiss(); } });
  dlg.addEventListener('cancel', (e) => { e.preventDefault(); dismiss(); });
  // Browser Back closes the panel instead of leaving the finding: opening it adds a history entry (same URL).
  const mine = () => history.state && history.state.vpanel === d.insight_id;
  const dismiss = () => { const had = dlg.open; close(); if (had && mine()) history.back(); };
  closeBtn.removeEventListener('click', close);
  closeBtn.addEventListener('click', dismiss);
  dlg.addEventListener('ks-close', close);
  dlg.addEventListener('ks-dismiss', () => dismiss());
  ctl.close = () => { opener = null; dismiss(); };
  // Opened by the bar, or by the route #/insights/<id>/verdict (land.js dispatches ks-open).
  ctl.open = (from) => {
    opener = from || document.activeElement;
    if (!dlg.isConnected) document.body.append(dlg);
    if (!dlg.open) { if (wide()) { dlg.show(); pageInert(true); } else dlg.showModal(); }
    if (!mine()) history.pushState({ ...(history.state || {}), vpanel: d.insight_id }, '');
    expanded(true);
    const hd = dlg.querySelector('h2');
    if (hd) hd.focus({ preventScroll: true });
  };
  dlg.addEventListener('ks-open', () => ctl.open());
  document.body.append(dlg);
  // Back from the next finding lands on this entry: put the panel back the way it was left.
  if (history.state && history.state.vpanel === d.insight_id) setTimeout(() => { if (dlg.isConnected) ctl.open(); }, 0);
  return ctl;
}

// The panel sits on <body>; a different page takes it away. Back (popping the panel's history entry) closes it.
window.addEventListener('hashchange', () => {
  const p = document.getElementById('v-panel');
  if (p && !location.hash.startsWith(`#/insights/${encodeURIComponent(p.dataset.insight)}`)) {
    if (p.open && !document.getElementById('app').classList.contains('ask-full')) document.getElementById('view').inert = false;
    p.remove();
  }
});
window.addEventListener('popstate', () => {
  const p = document.getElementById('v-panel');
  if (p && p.open && !(history.state && history.state.vpanel === p.dataset.insight)) p.dispatchEvent(new CustomEvent('ks-close'));
});
// Esc closes the open panel from anywhere outside it too (the Ask dock, the top bar), unless another dialog is on top.
document.addEventListener('keydown', (e) => {
  if (e.key !== 'Escape' || e.defaultPrevented) return;
  const p = document.getElementById('v-panel');
  if (!p || !p.open || p.contains(document.activeElement) || document.querySelector('dialog[open]:not(#v-panel)')) return;
  p.dispatchEvent(new CustomEvent('ks-dismiss'));
});

// ---------- after the page is up: rows, tape, What-If, steps ----------
async function fillEvidence(d, art) {
  const tapeSlot = art.querySelector('.tape-slot');
  const rowsSlot = art.querySelector('.rows-slot');
  const peerSlot = art.querySelector('.peer-slot');
  const stepsP = loadSteps(d);
  let rows = null, peer = null;
  const [ra, pa] = await Promise.allSettled([loadRows(d), loadPeerRows(d)]);
  if (ra.status === 'fulfilled') rows = ra.value;
  else clear(rowsSlot).append(errorBlock(`Couldn’t load the SKUs. ${ra.reason.message}`, () => { clear(rowsSlot).append(h('p', { class: 'meta', text: 'Loading the rows…' })); fillEvidence(d, art); }));
  if (pa.status === 'fulfilled') peer = pa.value;
  if (!art.isConnected) return;
  const cols = rows ? rows.columns : [];

  // Name the headline measure with the real column labels now that they're here.
  const fm = figureMeasure(d, cols);
  if (fm) {
    const c = art.querySelector('#fig-cap'), w = art.querySelector('#fig-how');
    if (c) c.textContent = glossCos(fm.caption);
    if (w) w.textContent = `${fm.how} `;
  }

  const tape = rows ? buildTape(d, rows) : null;
  fillCompare(d, art, rows, peer);
  tapeSlot.removeAttribute('aria-busy');
  clear(tapeSlot).append(...[tape ? tapeEl(tape) : formulaEl(d),
    tape && /^gap_to_peer/.test((d.sizer || {}).method || '') ? h('p', { class: 'meta tape-note', text: 'Rates are rounded to show here. The total is worked out from the exact figures, so multiplying the rounded lines can be a little off.' }) : null,
    groupsEl(d, cols), tapeLinks(d, rows), peerNote(d), checksEl(d, rows, tape)].filter(Boolean));
  if (rows) {
    clear(rowsSlot).append(rowsBlock(d, rows, { side: 'cohort', peerCount: peer && peer.totals ? peer.totals.rows : 0 }));
    const sqlSlot = art.querySelector('.sql-slot');
    if (rows.sql) sqlSlot.append(sqlBlock('Rows: the SKU table', rows.sql, rows.sql_params));
    if (d.compare && d.compare.sql) sqlSlot.append(sqlBlock('Compared group: the other SKUs', d.compare.sql, d.compare.sql_params));
    if (d.peer && d.peer.sql) sqlSlot.append(sqlBlock('Comparison rate: the peer cohort’s sums', d.peer.sql, d.peer.sql_params));
    if (peer && peer.sql) sqlSlot.append(sqlBlock('Peer rows: the comparison SKUs', peer.sql, peer.sql_params));
    const rs = rawSources(d);
    if (rs) sqlSlot.append(rs);
  }
  if (peerSlot) {
    if (peer) clear(peerSlot).append(rowsBlock(d, peer, { side: 'peer', tools: !(d.links && d.links.both_csv) }));
    else clear(peerSlot).append(h('p', { class: 'meta', text: pa.status === 'rejected' ? `Couldn’t load them. ${pa.reason.message}` : `No list for this ${kindWord(d.tag)}.` }));
  }
  const wi = art.querySelector('.whatif-slot');
  if (wi) clear(wi).append(whatIfSection(d, cols));

  wireSteps(d, art, stepsP);
}

// The two groups side by side under the size, with photos (Option 2, 12/3). Built from the same totals as the tape.
// Hidden when there's nothing to show (no rows and no photos), so the page never shows an empty box.
function fillCompare(d, art, rows, peer) {
  const box = art.querySelector('#d-compare');
  if (!box || !rows) return;
  const cs = compareSummary(d, rows);
  const mineStrip = photoStrip(rows);
  if (!cs || (!cs.other && !mineStrip)) return;
  const sku = skuWord(d);
  const side = (g, strip, rules, cls) => h('div', { class: `cmp-side${cls ? ` ${cls}` : ''}` },
    h('p', { class: 'cmp-name' }, h('strong', { text: g.name }), g.n ? h('span', { class: 'meta', text: ` · ${plural(g.n, sku)}` }) : null),
    rules ? h('p', { class: 'meta cmp-rules', text: rules }) : null,
    strip,
    g.rate ? h('p', { class: 'cmp-rate' }, h('span', { class: 'meta', text: `${cs.label}: ` }), h('strong', { text: g.rate })) : null);
  clear(box).append(...[
    side(cs.mine, mineStrip, null),
    cs.other ? side(cs.other, peer ? photoStrip(peer) : null, cs.other.rules, 'other') : null,
    h('p', { class: 'cmp-foot meta' }, cs.other && !cs.mine.rate && !cs.other.rate ? 'Compared within each run-size band. ' : null,
      h('a', { href: '#d-sizer', 'data-open': 'd-sizer', text: 'See the math' }),
      ' · ', h('a', { href: '#d-rows', 'data-open': 'd-rows', text: 'All the SKUs' }))].filter(Boolean));
  box.classList.toggle('one', !cs.other);
  box.hidden = false;
}

function tapeLinks(d, rows) {
  const links = [];
  if (rows) links.push(h('a', { href: '#d-rows', 'data-open': 'd-rows', text: 'the SKUs' }));
  if (d.links && d.links.peer_rows) links.push(h('a', { href: '#d-peer', 'data-open': 'd-peer', text: 'the SKUs it’s compared with' }));
  links.push(h('a', { href: '#d-sql', 'data-open': 'd-sql', text: 'the query' }));
  const parts = ['See '];
  links.forEach((a, i) => { if (i) parts.push(i === links.length - 1 ? ' and ' : ', '); parts.push(a); });
  parts.push('.');
  return h('p', { class: 'tape-links' }, parts);
}

// Until the API sends peer rows, say where the peer rate came from instead of implying it's in the rows.
function peerNote(d) {
  const s = d.sizer || {};
  if (s.method !== 'gap_to_peer' || d.peer) return null;
  return h('p', { class: 'meta peer-note', text: `The comparison rate comes from ${plural(s.peer && s.peer.n, skuWord(d))}. Their list isn’t in the app yet.` });
}

// ---------- How the agent got here: this finding's part of the run, with the whole run one click away ----------
// links.steps is scoped to this finding (?insight_id=); links.steps_all is the whole session.
async function loadSteps(d) {
  const url = (d.links && d.links.steps) || (d.run && d.run.run_id ? `/api/runs/${encodeURIComponent(d.run.run_id)}/steps?insight_id=${encodeURIComponent(d.insight_id)}` : null);
  if (!url) return null;
  return api(url);
}

async function wireSteps(d, art, stepsP) {
  const det = art.querySelector('#d-steps');
  const slot = det.querySelector('.steps-slot');
  const hint = det.querySelector('summary .meta') || det.querySelector('summary').appendChild(h('span', { class: 'meta' }));
  let data;
  try { data = await stepsP; } catch (e) {
    clear(slot).append(h('p', { class: 'meta', text: `Couldn’t load the steps. ${e.message}` }));
    return;
  }
  if (!art.isConnected) return;
  if (!data) { clear(slot).append(h('p', { class: 'meta', text: `No steps were saved for this ${kindWord(d.tag)}.` })); return; }
  const mine = data.steps || [];
  const scoped = data.scoped && data.total_steps > data.count;
  const allUrl = d.links && d.links.steps_all;
  let all = null;
  const nMine = countShown(mine);
  hint.textContent = plural(nMine, 'step');
  const list = h('div', null, stepsEl(data, mine));
  const kids = [list];
  if (scoped && allUrl) {
    const intro = h('p', { class: 'meta', text: `The same session found other things too. These are the steps up to this ${kindWord(d.tag)}.` });
    const label = () => 'Show the whole session';
    const btn = h('button', { class: 'linkbtn', type: 'button', 'aria-expanded': 'false', text: label() });
    btn.addEventListener('click', async () => {
      const whole = btn.getAttribute('aria-expanded') !== 'true';
      if (whole && !all) {
        btn.setAttribute('aria-busy', 'true');
        try { all = await api(allUrl); } catch (e) { btn.removeAttribute('aria-busy'); btn.textContent = `Couldn’t load the session. ${e.message}`; return; }
        btn.removeAttribute('aria-busy');
      }
      btn.setAttribute('aria-expanded', String(whole));
      btn.textContent = whole ? `Show only this ${kindWord(d.tag)}’s steps (${nMine})` : label();
      clear(list).append(whole ? stepsEl(all, all.steps || []) : stepsEl(data, mine));
      hint.textContent = plural(whole ? countShown(all.steps || []) : nMine, 'step');
    });
    kids.unshift(intro);
    kids.push(h('p', null, btn));
  } else if (data.scoped === false && mine.length) {
    kids.unshift(h('p', { class: 'meta', text: 'All the steps from this session. It may have found other things too.' }));
  }
  kids.push(reviewerLine(d), runLine(d));
  clear(slot).append(...kids.filter(Boolean));
}

function disclosure(id, title, hint, body) {
  return h('details', { id },
    h('summary', null, h('span', { text: title }), h('span', { class: 'meta', text: hint || '' }), icon('i-chev')),
    h('div', { class: 'inner' }, body));
}

let sqlUid = 0;
function sqlBlock(title, sql, params) {
  if (!sql) return h('p', { class: 'meta', text: `${title}: not stored.` });
  const status = h('span', { class: 'meta', role: 'status' });
  const copy = h('button', { class: 'btn sm', type: 'button', text: 'Copy SQL' });
  copy.addEventListener('click', async () => {
    try { await navigator.clipboard.writeText(sql); status.textContent = 'Copied.'; } catch { status.textContent = 'Couldn’t copy. Select the text instead.'; }
  });
  const id = `sql-${++sqlUid}`;
  // pre.sql wraps, so it never scrolls and needs no focus stop of its own.
  return h('div', { class: 'sql-item' },
    h('h3', { id, text: title }),
    h('div', { class: 'tools' }, h('span', { class: 'btns' }, copy), status),
    h('pre', { class: 'sql' }, h('code', { text: sql })),
    params && params.length ? h('p', { class: 'meta', text: `Parameters, in order: ${params.map((p) => JSON.stringify(p)).join(', ')}` }) : null);
}

function glossCos(caption) { return String(caption).replace(/^COS\b/, 'COS (cost of sales)'); }

function whatIfHint(d) {
  const ys = d.whatif && d.whatif.defaults && d.whatif.defaults.season_year;
  return Array.isArray(ys) && ys.length > 1 ? 'Change the share, seasons or SKUs' : 'Change the share or SKUs';
}

function foundLine(d) {
  const r = d.run;
  if (!r || !r.started_at) return null;
  return h('p', { class: 'runline meta', text: `Found ${dayDate(r.started_at)}, ${clockTime(new Date(r.started_at))}.` });
}

function runLine(d) {
  const r = d.run;
  if (!r || !r.run_id) return null;
  const when = r.started_at ? ` ${dayDate(r.started_at)}, ${clockTime(new Date(r.started_at))}` : '';
  return h('p', { class: 'runline meta', text: `Run ${r.run_id},${when}.` });
}

function reviewerLine(d) {
  const m = d.models || {};
  const notes = (d.review && d.review.issues) || [];
  const verdict = d.gate && d.gate.verdict;
  if (!m.reviewer && !notes.length) return null;
  const qa = qaCorrections(d);
  const said = verdict === 'accept' ? 'accepted it' : verdict === 'lead' ? 'marked it not proven yet' : verdict ? `marked it “${verdict}”` : 'reviewed it';
  return h('div', { class: 'review-note' },
    qa.length ? h('h3', { text: `Review notes from before the ${qa[0].date} fixes` }) : null,
    h('p', { text: `Second review${m.reviewer ? ` by ${m.reviewer}` : ''}: ${said}${notes.length ? `, with ${notes.length === 1 ? 'one note' : `${notes.length} notes`}` : ''}.${m.analyst ? ` The Analyst ran on ${m.analyst}.` : ''}` }),
    qa.length && notes.length ? h('p', { class: 'meta' }, 'Numbers in these notes may be out of date. ', h('a', { href: '#d-notes', 'data-open': 'd-notes', text: 'See what changed' }), '.') : null,
    notes.length ? h('ul', { class: 'plain-list' }, notes.map((x) => h('li', null, richText(sentence(x))))) : null);
}

// ---------- caveats and review notes ----------
// Pilot-team audit notes (overrides, proposal ids, settings) are history, not caveats: they go under "What changed".
const AUDIT = /^Override\b|\bprop-\d{8}-[0-9a-f]+\b|\bKS_[A-Z_]{3,}\b/;

function caveatLines(d) {
  const c = d.caveats || {};
  // Licensor approval matters when there's something to change; an already-known baseline asks for nothing.
  const skip = (code) => !ruleShown(d, code);
  const rules = (c.rule_flags || []).filter((f) => f.message && !skip(f.rule));
  const out = rules.map((f) => sentence(f.message));
  const codes = new Set(rules.map((f) => f.rule));
  for (const f of c.flags || []) {
    if (/^(?:QA\b|Corrected\b)/i.test(f) || AUDIT.test(f)) continue;
    const code = (String(f).match(/^([A-Z0-9_]+):/) || [])[1];
    // A flag repeats its rule's message (older wording); the rule list already has it.
    if (skip(code) || (code && codes.has(code))) continue;
    const msg = sentence(String(f).replace(/^[A-Z0-9_]+:\s*/, ''));
    if (!out.includes(msg)) out.push(msg);
  }
  return out;
}

// What could make it wrong, first under the page: the AI's own confounders, then the licensed and story notes.
// Moved up from inside "Caveats and notes" (Option 2, 12/3); nothing new is written here.
function wrongDisclosure(d) {
  const c = d.caveats || {};
  const parts = [];
  if ((c.confounders || []).length) parts.push(h('ul', { class: 'plain-list' }, c.confounders.map((x) => h('li', null, richText(sentence(x))))));
  if (c.story_note) parts.push(h('h3', { text: 'Design and quality' }), h('p', null, richText(c.story_note)));
  if (c.licensed_note) parts.push(h('h3', { text: 'Licensed products' }), h('p', null, richText(c.licensed_note)));
  if (!parts.length) return null;
  const n = (c.confounders || []).length + (c.story_note ? 1 : 0) + (c.licensed_note ? 1 : 0);
  return disclosure('d-wrong', 'What could make this wrong', plural(n, 'note'), h('div', { class: 'notes' }, parts));
}

function notesDisclosure(d, qa) {
  const c = d.caveats || {};
  const parts = [];
  const fixes = qaCorrections(d);
  if (fixes.length) parts.push(h('h3', { text: 'What changed' }), h('ul', { class: 'plain-list' }, fixes.map((q) => h('li', { text: `${q.date}: ${q.plain}` }))));
  const audit = (c.flags || []).filter((f) => AUDIT.test(f));
  if (audit.length) parts.push(h('h3', { text: 'Review history (pilot team)' }), h('ul', { class: 'plain-list' }, audit.map((x) => h('li', { text: sentence(x) }))));
  if (!parts.length) return null;
  const n = fixes.length + audit.length;
  return disclosure('d-notes', 'What changed', plural(n, 'note'), h('div', { class: 'notes' }, parts));
}

// Sources in a tester's words. Raw refs (SQL, view and file names) are listed under "The query" instead.
const SOURCES = [
  [/fact_vendor_quote_pkg|packaging quotes/i, () => 'Vendor packaging quotes'],
  [/fact_vendor_quote|vendor quotes/i, () => 'Vendor quotes (a sample)'],
  [/v_cohort_cos_explorer|cohort COS view|fact_sku_cost|COS tracker/i, (y) => `${y ? `${y} ` : ''}cost tracker`],
  [/v_fixed_cost_amortization|fixed-cost view|fact_fixed_cost_component/i, () => 'Fixed-cost breakdown'],
  [/v_qty_change_exposure|2027 quantity view|fact_qty_2027/i, () => '2027 quantity snapshot'],
  [/v_coo_vendor_compare|country and vendor view/i, () => 'Costs by country and vendor'],
  [/v_sell_through_by_attribute|fact_sales_season|sell-through/i, () => 'Sell-through data'],
  [/v_sku_cost_waterfall|cost waterfall/i, () => 'Cost breakdown by SKU'],
];
const RAW = /\bSELECT\b|\bFROM\b|\bWHERE\b|\b[a-z0-9]+_[a-z0-9_]+\b|\.(?:csv|xlsx|xls|pdf|pptx|docx)\b|\bSizer\b|\bVerifier\b|\brule \d+\b|\(rule|\bV\d\b/;
function plainSource(e, d) {
  const ys = (d.impact_period && d.impact_period.seasons) || [];
  const yrs = ys.length > 1 ? `${ys[0]}–${String(ys.at(-1)).slice(-2)}` : ys.length ? String(ys[0]) : '';
  const raw = `${e.label || ''} ${e.ref || ''}`;
  let label;
  if (e.kind === 'doc') {
    label = String(e.label || e.ref || 'A document').replace(/^Document:\s*/i, '').replace(/\s*\([^)]*\.(?:xlsx|xls|pdf|pptx|docx|csv)[^)]*\)/gi, '')
      .replace(/\S+\.(?:xlsx|xls|pdf|pptx|docx|csv)\b/gi, '').replace(/,\s*p\.\s*(\d+)/i, ', page $1').trim();
  } else if (/what_if|Sizer/i.test(raw)) {
    label = 'Recalculated with different filters';
  } else if (e.kind === 'python') {
    label = 'An analysis of these SKUs';
  } else {
    const names = [...new Set(SOURCES.filter(([re]) => re.test(raw)).map(([, f]) => f(yrs)))];
    label = names.length ? names.map((x, i) => (i ? x.charAt(0).toLowerCase() + x.slice(1) : x.charAt(0).toUpperCase() + x.slice(1))).join(' and ') : 'The pilot data';
  }
  const note = e.note && !RAW.test(e.note) ? sentence(plainWords(e.note).replace(/\bSKU-years\b/g, 'SKUs').replace(/\bpeers\b/g, 'comparison SKUs')) : null;
  return { label, note };
}

function sourcesDisclosure(d) {
  const ev = d.evidence || [];
  if (!ev.length) return disclosure('d-sources', 'Sources', 'None recorded', h('p', { class: 'meta', text: 'No sources were listed.' }));
  return disclosure('d-sources', 'Sources', plural(ev.length, 'source'),
    h('ul', { class: 'sources' }, ev.map((e) => {
      const x = plainSource(e, d);
      return h('li', null, h('span', { text: x.label }), x.note ? h('span', { class: 'meta', text: x.note }) : null);
    })));
}

// The sources exactly as the Analyst recorded them, for analysts. Lives under "The query".
function rawSources(d) {
  const ev = d.evidence || [];
  if (!ev.length) return null;
  return h('div', { class: 'sql-item' }, h('h3', { text: 'Sources as recorded' }),
    h('ul', { class: 'sources raw' }, ev.map((e) => h('li', null,
      h('span', { text: e.label || e.ref || KIND[e.kind] || 'Source' }),
      h('span', { class: 'meta', text: [KIND[e.kind] || humanId(e.kind), e.ref && e.ref !== e.label ? e.ref : null, e.note || null].filter(Boolean).map((x) => String(x).trim().replace(/[.]+$/, '')).join('. ') + '.' })))));
}

// The Analyst's text sometimes carries internal ids: "(ins-…)" becomes a link titled with that finding.
function richText(text) {
  const t = plainWords(String(text || ''));
  const all = state.feed ? GROUPS.flatMap((g) => feedItems(g.id)) : [];
  const out = [];
  let last = 0;
  for (const m of t.matchAll(/(\()?\b(ins-[0-9a-f]{10})\b(\))?/g)) {
    out.push(t.slice(last, m.index));
    const it = all.find((x) => x.insight_id === m[2]);
    const a = h('a', { href: `#/insights/${m[2]}`, text: it && it.title ? it.title : 'a related discovery' });
    out.push(...(m[1] && m[3] ? ['(see ', a, ')'] : [a]));
    last = m.index + m[0].length;
  }
  out.push(t.slice(last));
  return out;
}

// One SKU in one season is one row. Findings over two seasons count SKU-seasons.
function skuWord(d) { return d.impact_period && d.impact_period.seasons && d.impact_period.seasons.length > 1 ? 'SKU-season' : 'SKU'; }
