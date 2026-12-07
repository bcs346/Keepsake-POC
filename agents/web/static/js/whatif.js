// What-If (gap_to_peer and gap_to_peer_by_band): POST /api/insights/{id}/whatif. Deterministic Sizer, no model.
// Unchecking every filter in a group sends an explicit [] (no filters), which the API treats differently from "omitted".
import { api, ApiError } from './api.js';
import { h, icon, clear, announce } from './dom.js';
import { money3, dollars, count, percent, pts, enumWordsIn, kindWord } from './format.js';
import { filterText } from './sizer.js';

export { filterText };

let uid = 0;

export function whatIfSection(d, cols) {
  const w = d.whatif || {};
  const def = w.defaults || {};
  const id = `wi-${++uid}`;
  const seasons = Array.isArray(def.season_year) ? def.season_year : def.season_year ? [def.season_year] : [];
  const share = def.share ?? 1;

  const shareIn = h('input', { type: 'range', id: `${id}-share`, min: '5', max: '100', step: '5', value: String(Math.round(share * 100)), 'aria-describedby': `${id}-share-out` });
  const shareOut = h('output', { id: `${id}-share-out`, for: `${id}-share`, text: `${Math.round(share * 100)}%` });
  shareIn.addEventListener('input', () => { shareOut.textContent = `${shareIn.value}%`; });

  const seasonBoxes = seasons.map((y) => h('label', { class: 'check' }, h('input', { type: 'checkbox', value: String(y), checked: true }), String(y)));
  const cohortBoxes = (def.filters || []).map((f, i) => filterBox(f, i, cols));
  const peerBoxes = (def.peer_filters || []).map((f, i) => filterBox(f, i, cols));

  const err = h('div', { role: 'alert' });
  const result = h('div', { class: 'wi-result', 'aria-live': 'polite' });
  const run = h('button', { class: 'btn', type: 'submit', text: 'Recalculate' });
  const reset = h('button', { class: 'btn quiet', type: 'button', text: 'Reset' });

  const form = h('form', { class: 'whatif', novalidate: true },
    h('div', { class: 'wi-controls' },
      h('div', { class: 'wi-field' },
        h('label', { for: `${id}-share` }, 'Share of the difference you expect to close'),
        h('div', { class: 'wi-range' }, shareIn, shareOut)),
      seasons.length > 1 ? h('fieldset', { class: 'wi-field' }, h('legend', { text: 'Seasons' }), seasonBoxes) : null,
      cohortBoxes.length ? h('fieldset', { class: 'wi-field' }, h('legend', { text: 'These SKUs' }), cohortBoxes) : null,
      peerBoxes.length ? h('fieldset', { class: 'wi-field' }, h('legend', { text: 'Compared with' }), peerBoxes) : null),
    h('div', { class: 'acts' }, run, reset),
    err, result);

  reset.addEventListener('click', () => {
    shareIn.value = String(Math.round(share * 100)); shareOut.textContent = `${shareIn.value}%`;
    form.querySelectorAll('input[type=checkbox]').forEach((c) => { c.checked = true; });
    clear(err); clear(result);
  });

  form.addEventListener('submit', async (e) => {
    e.preventDefault();
    clear(err);
    const ys = seasons.length > 1 ? seasonBoxes.map((l) => l.querySelector('input')).filter((c) => c.checked).map((c) => Number(c.value)) : seasons;
    if (!ys.length) { err.append(problem('Pick at least one season.')); return; }
    if (peerBoxes.length && !peerBoxes.some((l) => l.querySelector('input').checked)) {
      err.append(problem('Keep at least one “Compared with” box ticked.'));
      return;
    }
    const body = {
      share: Number(shareIn.value) / 100,
      season_year: ys,
      filters: picked(cohortBoxes, def.filters),
      peer_filters: picked(peerBoxes, def.peer_filters),
    };
    run.setAttribute('aria-busy', 'true'); run.textContent = 'Recalculating…';
    result.setAttribute('aria-busy', 'true');
    try {
      const url = (d.links && d.links.whatif) || `/api/insights/${encodeURIComponent(d.insight_id)}/whatif`;
      const res = await api(url, { method: 'POST', body });
      clear(result).append(resultBlock(d, res, ys));
      announce('New estimate ready.');
    } catch (ex) {
      const msg = ex instanceof ApiError && ex.status === 502
        ? 'That didn’t go through. Try again in a few seconds.'
        : `Couldn’t recalculate this one. ${ex.message}`;
      err.append(problem(msg));
    }
    run.removeAttribute('aria-busy'); run.textContent = 'Recalculate';
    result.removeAttribute('aria-busy');
  });

  return h('div', { class: 'whatif-body' },
    h('p', { class: 'meta', text: `Change these to see a new estimate. It isn’t checked the way the ${kindWord(d.tag)} is. Untick a rule to widen the group.` }),
    form);
}

function picked(boxes, all) {
  // Every box on: send the stored filters unchanged. Any box off: send what's left, [] if nothing.
  const on = boxes.map((l, i) => (l.querySelector('input').checked ? (all || [])[i] : null)).filter(Boolean);
  return on;
}

function filterBox(f, i, cols) {
  // A long list of SKU codes isn't something to read or untick: it shows as one fixed line and always stays in (S9, 12/4).
  // The hidden ticked box keeps it in picked(), so the query is the stored one.
  if (f.col === 'base_sku' && Array.isArray(f.value) && f.value.length > 5) {
    const n = f.value.length.toLocaleString('en-US');
    const text = f.op === 'not in' ? `Leaves out ${n} SKUs (the ones being compared)` : `${n} matched SKUs (listed in the SKU table)`;
    return h('p', { class: 'check fixed meta' }, h('input', { type: 'checkbox', checked: true, hidden: true, tabindex: '-1', 'aria-hidden': 'true', value: String(i) }), text);
  }
  return h('label', { class: 'check' }, h('input', { type: 'checkbox', checked: true, value: String(i) }), filterText(f, cols, { short: true }));
}

function seasonLabel(ys) {
  const s = [...ys].sort();
  if (s.length === 1) return `${s[0]} season`;
  const adjacent = s.every((y, i) => i === 0 || y === s[i - 1] + 1);
  return adjacent ? `${s[0]}–${String(s.at(-1)).slice(-2)} total` : `${s.join(' + ')} total`;
}

function resultBlock(d, res, ys) {
  const r = res.result || {};
  const base = res.baseline || {};
  const amt = money3(r.impact_usd);
  // Same plain average the API uses for impact_per_season_usd (CONTRACT.md); not an annualized figure.
  const seasons = res.seasons || ys;
  const perV = res.impact_per_season_usd ?? (r.impact_usd != null ? r.impact_usd / seasons.length : null);
  const per = seasons.length > 1 && perV != null ? money3(perV) : null;
  // Always compare per season, the basis the page leads with (a two-season total is never set against one season).
  const fSeasons = base.seasons || (d.impact_period && d.impact_period.seasons) || [];
  const baseUsd = base.impact_usd;
  let compare = null;
  if (baseUsd != null && r.impact_usd != null && perV != null) {
    const basePer = base.impact_per_season_usd ?? (fSeasons.length ? baseUsd / fSeasons.length : baseUsd);
    const delta = perV - basePer;
    const baseWhat = `${money3(basePer)} a season`;
    compare = Math.abs(delta) < 500 ? `Same as the ${kindWord(d.tag)}’s ${baseWhat}.`
      : `${delta > 0 ? '+' : '−'}${money3(Math.abs(delta))} a season against the ${kindWord(d.tag)}’s ${baseWhat}.`;
  }
  const upp = d.sizer && d.sizer.usd_per_point;
  const ptsText = upp && perV != null ? `${pts(perV / upp)} COS points a season.`
    : r.impact_pts != null && seasons.length === 1 ? `${pts(r.impact_pts)} COS points a season.` : null;
  const lines = [
    h('p', { class: 'wi-amount' }, ...(per
      ? [h('strong', { text: `Estimated ${per} a season` }), `. ${amt} over ${seasonLabel(seasons).replace(/ total$/, '')}.`]
      : [h('strong', { text: amt ? `Estimated ${amt}${seasons.length === 1 ? ' a season' : ''}` : 'No dollar result' }), seasons.length === 1 ? `, ${seasons[0]} only.` : `, ${seasonLabel(seasons)}.`])),
    h('p', { class: 'meta', text: [compare, ptsText,
      r.n_skus !== undefined ? (r.band_coverage != null
        ? `${count(r.n_skus)} SKUs compared with ${count(r.peer_n)} in the same bands (${percent(r.band_coverage, 0)} of the group has a match).`
        : `${count(r.n_skus)} SKUs compared with ${count(r.peer_n)} at ${peerRate(d, r.peer_value)}.`) : null,
    ].filter(Boolean).join(' ') }),
    r.peer_overlap ? h('p', { class: 'notice warn' }, icon('i-warn'), h('span', { text: `${count(r.peer_overlap)} ${r.peer_overlap === 1 ? 'SKU is' : 'SKUs are'} in both groups, so this compares them with themselves. Tick fewer “Compared with” boxes or untick a “These SKUs” box to separate the groups.` })) : null,
  ].filter(Boolean);
  if (r.sql) {
    const qid = `wiq-${++uid}`;
    const params = Array.isArray(r.params) && r.params.length ? `\n\n-- Parameters, in order: ${r.params.map((p) => JSON.stringify(p)).join(', ')}` : '';
    const pr = res.params || {};
    const words = enumWordsIn;
    const used = [
      pr.share != null ? `Share: ${Math.round(pr.share * 100)}%` : null,
      (pr.season_year || []).length ? `Seasons: ${pr.season_year.join(', ')}` : null,
      (pr.filters || []).length ? `These SKUs: ${pr.filters.map((f) => words(f.label)).join('; ')}` : null,
      (pr.peer_filters || []).length ? `Compared with: ${pr.peer_filters.map((f) => words(f.label)).join('; ')}` : null,
    ].filter(Boolean);
    const pre = h('div', { id: qid, hidden: true },
      used.length ? h('ul', { class: 'plain-list small' }, used.map((u) => h('li', { text: u }))) : null,
      h('pre', { class: 'sql' }, h('code', { text: r.sql + params })));
    const btn = h('button', { class: 'linkbtn small', type: 'button', 'aria-expanded': 'false', 'aria-controls': qid }, 'Show the SQL', icon('i-chev'));
    btn.addEventListener('click', () => { const o = btn.getAttribute('aria-expanded') !== 'true'; btn.setAttribute('aria-expanded', String(o)); pre.hidden = !o; });
    lines.push(h('div', null, btn), pre);
  }
  return h('div', null, lines);
}

function peerRate(d, v) {
  const m = (d.sizer && d.sizer.params && d.sizer.params.measure) || '';
  if (v === null || v === undefined) return 'no rate';
  return m === 'cos' ? `${percent(v, 1)} COS` : `$${v.toFixed(3)} per piece`;
}

function problem(msg) { return h('div', { class: 'notice error' }, icon('i-error'), h('p', { text: msg })); }

