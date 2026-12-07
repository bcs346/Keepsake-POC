// SKU rows: GET /api/insights/{id}/rows (and ?side=peer for gap findings), rendered from its column
// metadata. Totals come from the server (whole cohort), never from summing the rows on screen.
import { api } from './api.js';
import { h, icon, clear, announce } from './dom.js';
import { byKind, count, plural, dollars, perPiece, percent } from './format.js';
import { MEASURES, colLabel, valueText, stripCodes } from './sizer.js';

// Table text drops source tags: "(photo)" on headers, "[LK]" on countries. The CSV keeps the raw values.
const head = (label) => String(label).replace(/\s*\(photo(?: est\.)?\)/i, '');
const cellText = (c, v) => (c.kind === 'text' ? stripCodes(byKind(c.kind, v)) : byKind(c.kind, v));

const FIRST = 10;
const PIN = ['season_year', 'units', 'whsl_rev'];

export async function loadRows(d) {
  const url = (d.links && d.links.rows) || `/api/insights/${encodeURIComponent(d.insight_id)}/rows`;
  return api(url);
}

// Peer rows (gap findings only): GET links.peer_rows, i.e. /rows?side=peer.
export async function loadPeerRows(d) {
  const url = d.links && d.links.peer_rows;
  if (!url) return null;
  const res = await api(url);
  return res && res.side === 'peer' ? res : null;
}

// The finding's own measure decides the sort and which columns sit next to the SKU.
function sizing(d, side) {
  const s = d.sizer || {};
  const p = s.params || {};
  if (s.method === 'gap_to_peer') {
    const m = MEASURES[p.measure || (s.peer && s.peer.measure)];
    if (!m) return null;
    const peer = s.peer && s.peer.value;
    if (side === 'peer' || peer == null) return { metric: [m.num, m.den] };
    return { metric: [m.num, m.den], derived: { num: m.num, den: m.den, peer, measure: p.measure, share: s.share ?? p.share ?? 1 } };
  }
  if (s.method === 'cohort_sum' && p.column) return { metric: [p.column] };
  if (s.method === 'ratio' && p.numerator) return { metric: [p.numerator, p.denominator] };
  return null;
}

export function rowsBlock(d, data, opts = {}) {
  const side = opts.side || 'cohort';
  const cols = data.columns || [];
  const ix = (name) => cols.findIndex((c) => c.name === name);
  const isFile = (v) => typeof v === 'string' && /\.(?:xlsx|xls|csv|pdf|pptx|docx)$/i.test(v.trim());
  const fileOnly = new Set(cols.map((c, i) => i).filter((i) => {
    const vals = (data.rows || []).map((r) => r[i]).filter((v) => v !== null && v !== '');
    return vals.length && vals.every(isFile);
  }));
  const sz = sizing(d, side) || (data.sort && data.sort.column ? { metric: [data.sort.column] } : null);

  // Column order: SKU, the sized metric, season, units, revenue, other numbers, then text columns.
  const used = new Set();
  const take = (i) => { if (i >= 0 && !used.has(i)) { used.add(i); return [i]; } return []; };
  const order = [
    ...take(ix('base_sku')),
    ...(sz ? sz.metric.flatMap((n) => take(ix(n))) : []),
    ...PIN.flatMap((n) => take(ix(n))),
    ...cols.map((c, i) => i).filter((i) => !used.has(i) && !fileOnly.has(i) && cols[i].kind !== 'text'),
    ...cols.map((c, i) => i).filter((i) => !used.has(i) && !fileOnly.has(i) && cols[i].kind === 'text'),
  ];
  const skuFirst = cols[order[0]] && cols[order[0]].name === 'base_sku';

  // A basis column only when the API sends one and the view doesn't already carry it as a column.
  const basisDup = !!(data.basis && cols.some((c) => c.label === data.basis.label));
  const basis = data.basis && Array.isArray(data.basis.values) && !basisDup ? data.basis : null;
  const totals = (data.totals && data.totals.values) || {};
  const methods = (data.totals && data.totals.method) || {};
  const thumbs = data.thumbs || [];
  const hasThumbs = thumbs.some(Boolean);

  // Cost above the peer rate, per row: the gap the Sizer sums. Worked out here from each row's own columns.
  const dv = sz && sz.derived;
  const dn = dv ? ix(dv.num) : -1, dd = dv ? ix(dv.den) : -1;
  const derivedOf = (r) => (dn >= 0 && dd >= 0 && r[dn] != null && r[dd] != null ? r[dn] - dv.peer * r[dd] : null);

  // The server sorts rows (and the CSV) by the measure the finding is sized on; say which.
  const rows = (data.rows || []).map((r, i) => ({ r, i }));
  // The server's sort label is already a sentence ("Biggest gap first"); show it as given.
  const label = data.sort && data.sort.label ? String(data.sort.label).trim() : null;
  const sentenceLabel = label && /^(?:Biggest|Largest|Smallest|Sorted)\b/i.test(label);
  const sortNote = sentenceLabel ? (/[.!?]$/.test(label) ? label : `${label}.`)
    : label ? `Biggest ${label.charAt(0).toLowerCase()}${label.slice(1)} first.`
    : data.order_by ? `Biggest ${colLabel(cols, data.order_by).toLowerCase()} first.` : null;

  const headCells = order.map((i) => h('th', { scope: 'col', class: cols[i].align === 'right' ? 'r' : null, text: head(cols[i].label) }));
  const extraAt = skuFirst ? 1 : 0;
  if (dv) headCells.splice(extraAt, 0, h('th', { scope: 'col', class: 'r', text: 'Above comparison' }));
  if (basis) headCells.splice(extraAt + (dv ? 1 : 0), 0, h('th', { scope: 'col', text: basis.label || 'Basis' }));

  const body = h('tbody');
  const renderRows = (n) => {
    clear(body);
    rows.slice(0, n).forEach(({ r, i: ri }) => {
      const cells = order.map((i, k) => {
        const c = cols[i];
        const text = cellText(c, r[i]);
        if (k === 0 && skuFirst) {
          return h('th', { scope: 'row', class: 'sku' }, h('span', { class: 'skuin' }, hasThumbs ? thumb(thumbs[ri], text) : null, h('span', { text })));
        }
        return h('td', { class: c.align === 'right' ? 'r' : c.kind === 'text' ? 'txt' : null, text });
      });
      if (dv) { const v = derivedOf(r); cells.splice(extraAt, 0, h('td', { class: 'r', text: v == null ? '' : dollars(v) })); }
      if (basis) cells.splice(extraAt + (dv ? 1 : 0), 0, h('td', { text: basis.values[ri] ?? '' }));
      body.append(h('tr', null, cells));
    });
  };
  const shown = Math.min(FIRST, rows.length);
  renderRows(shown);

  // tfoot: the server's whole-cohort totals, only where a total means something.
  const total = data.totals ? data.totals.rows : rows.length;
  const footCells = order.map((i, k) => {
    const c = cols[i];
    if (k === 0) return h('th', { scope: 'row', text: `All ${plural(total, 'row')}` });
    const v = totals[c.name];
    return h('td', { class: c.align === 'right' ? 'r' : null, text: v === undefined ? '' : byKind(c.kind, v) });
  });
  if (dv) {
    const v = totals[dv.num] != null && totals[dv.den] != null ? totals[dv.num] - dv.peer * totals[dv.den] : null;
    footCells.splice(extraAt, 0, h('td', { class: 'r', text: v == null ? '' : dollars(v) }));
  }
  if (basis) footCells.splice(extraAt + (dv ? 1 : 0), 0, h('td'));

  const what = side === 'peer' ? 'the SKUs it’s compared with' : 'the SKUs behind it';
  const table = h('table', { class: 'rows' },
    h('caption', { class: 'sr', text: `${plural(total, 'row')}, ${what}. The last row holds totals for the whole set.` }),
    h('thead', null, h('tr', null, headCells)), body, h('tfoot', null, h('tr', null, footCells)));
  const scroller = h('div', { class: 'scroll', role: 'region', 'aria-label': `${side === 'peer' ? 'SKUs it’s compared with' : 'SKUs'}. Scrolls sideways.`, tabindex: '0' }, table);
  scrollCue(scroller);

  const showing = h('p', { class: 'meta showing', text: showingText(shown, total, data) });

  const notes = [];
  if (data.truncated && data.truncation_note) notes.push(data.truncation_note);
  if (dv) {
    const rate = dv.measure === 'cos' ? percent(dv.peer, 1) : perPiece(dv.peer, 3);
    notes.push(`Above comparison = ${colLabel(cols, dv.num).toLowerCase()} − ${colLabel(cols, dv.den).toLowerCase()} × ${rate}. Its total${dv.share !== 1 ? `, times ${percent(dv.share, 0)},` : ''} is the estimate. Rate shown rounded; the total uses the full rate.`);
  }
  const weighted = Object.entries(methods).filter(([, m]) => m && m !== 'sum').map(([name, m]) => `${colLabel(cols, name)}: ${m}`);
  if (data.totals) notes.push(`Totals are for all ${count(total)}.${weighted.length ? ` Some are averages, not sums: ${weighted.join('; ')}.` : ''}`);
  if (basis && basis.legend) notes.push(`${basis.label || 'Basis'}: ` + Object.entries(basis.legend).map(([k, v]) => `“${k}” is ${v.charAt(0).toLowerCase()}${v.slice(1)}`).join('; ') + '.');

  const more = rows.length > shown
    ? h('button', { class: 'linkbtn', type: 'button', text: `Show all ${plural(rows.length, 'row')}` }) : null;
  if (more) more.addEventListener('click', () => {
    renderRows(rows.length);
    showing.textContent = showingText(rows.length, total, data);
    more.remove();
    announce(`Showing all ${rows.length} rows.`);
    scroller.focus();
  });

  return h('div', null,
    side === 'cohort' ? rerunLine(d, data) : null,
    opts.tools === false ? null : tools(d, data, opts),
    sortNote ? h('p', { class: 'meta sort-note', text: sortNote }) : null,
    showing,
    scroller,
    h('p', { class: 'meta rows-note', text: notes.join(' ') }),
    more ? h('p', null, more) : null);
}

function showingText(shown, total, data) {
  const csv = data.truncated ? ' The CSV has all of them.' : '';
  return shown >= total ? `Showing all ${count(total)}.` : `Showing ${count(shown)} of ${count(total)}.${csv}`;
}

function rerunLine(d, data) {
  const c = data.check;
  if (!c || c.rerun_value === undefined) return null;
  return c.reproduces
    ? h('p', { class: 'rerun' }, icon('i-check'), h('span', { text: `Ran again just now: ${valueText(d, c.rerun_value)}. Same answer.` }))
    : h('p', { class: 'rerun bad' }, icon('i-error'), h('span', { text: `Run again just now, it comes to ${valueText(d, c.rerun_value)}, not ${valueText(d, c.stored_value)}.` }));
}

function thumb(src, sku, size = 32) {
  // A fixed square box, so a missing photo doesn't shift the SKU. Clicking it shows the photo large.
  if (!src) return h('span', { class: 'thumb' });
  const img = h('img', { src, alt: '', width: String(size), height: String(size), loading: 'lazy', decoding: 'async' });
  const btn = h('button', { class: 'thumb', type: 'button', 'aria-label': `Show the photo of ${sku || 'this SKU'} larger` }, img);
  img.addEventListener('error', () => { btn.replaceWith(h('span', { class: 'thumb' })); });
  btn.addEventListener('click', () => showPhoto(String(src).replace(/\/thumbs\/256\//, '/thumbs/512/'), src, sku, btn));
  return btn;
}

// The first few photos of a SKU set, biggest first (the rows come sorted that way), named by design when the view has it.
// Same button and large-photo dialog as the table. Null when there's no photo at all.
export function photoStrip(data, max = 5) {
  const cols = (data && data.columns) || [];
  const thumbs = (data && data.thumbs) || [];
  const iSku = cols.findIndex((c) => c.name === 'base_sku');
  const iName = cols.findIndex((c) => c.name === 'design_desc');
  const seen = new Set();
  const items = [];
  // A few spares: a SKU-year can have no photo (the thumb 404s), and a blank frame looks broken, so a photo that
  // fails drops out with its name and the next spare takes its place.
  const spare = max + 5;
  (data.rows || []).forEach((r, i) => {
    if (items.length >= spare || !thumbs[i]) return;
    const sku = iSku >= 0 ? r[iSku] : '';
    if (sku && seen.has(sku)) return;  // two seasons of one SKU show once
    seen.add(sku);
    const name = iName >= 0 && r[iName] ? String(r[iName]).split('\n')[0].replace(/[™®]/g, '').trim() : '';
    const t = thumb(thumbs[i], name || sku, 56);
    if (t.tagName === 'BUTTON') t.title = name || sku;
    items.push({ el: h('figure', { class: 'ph', hidden: items.length >= max }, t), name: name || sku, img: t.querySelector('img') });
  });
  if (!items.length) return null;
  const names = h('p', { class: 'ph-names meta' });
  const wrap = h('div', { class: 'ph-wrap' }, h('div', { class: 'ph-strip' }, items.map((x) => x.el)), names);
  const live = () => items.filter((x) => !x.gone);
  // Names run as one line under the photos, so a long name is never cut mid-word under a small photo.
  const redraw = () => {
    const shown = live().slice(0, max);
    live().forEach((x) => { x.el.hidden = !shown.includes(x); });
    names.textContent = shown.map((x) => x.name).filter(Boolean).join(', ');
    wrap.hidden = !shown.length;
  };
  items.forEach((x) => x.img && x.img.addEventListener('error', () => { x.gone = true; x.el.remove(); redraw(); }));
  redraw();
  return wrap;
}

function showPhoto(big, small, sku, opener) {
  document.getElementById('photo-view')?.remove();
  const img = h('img', { src: big, alt: `Photo of ${sku || 'the SKU'}` });
  img.addEventListener('error', () => { if (img.src !== new URL(small, location.href).href) img.src = small; });
  const close = h('button', { class: 'btn quiet sm', type: 'button' }, icon('i-x'), 'Close');
  const dlg = h('dialog', { id: 'photo-view', class: 'photo-view', 'aria-label': `Photo of ${sku || 'the SKU'}` },
    h('div', { class: 'photo-top' }, h('p', { class: 'meta', text: sku || '' }), close), img);
  const done = () => { dlg.close(); dlg.remove(); if (opener && opener.isConnected) opener.focus(); };
  close.addEventListener('click', done);
  dlg.addEventListener('cancel', (e) => { e.preventDefault(); done(); });
  dlg.addEventListener('click', (e) => { if (e.target === dlg) done(); });
  document.body.append(dlg);
  dlg.showModal();
  close.focus();
}

function tools(d, data, opts) {
  const all = d.links && d.links.both_csv;
  const csv = all || data.csv || (d.links && d.links.csv);
  const n = (data.totals ? data.totals.rows : (data.total_rows || (data.rows || []).length)) + (all && opts.peerCount ? opts.peerCount : 0);
  const status = h('span', { class: 'meta', role: 'status' });
  const copy = h('button', { class: 'btn sm', type: 'button' }, 'Copy CSV');
  copy.addEventListener('click', async () => {
    copy.setAttribute('aria-busy', 'true');
    status.textContent = 'Copying…';
    try {
      const res = await fetch(csv, { credentials: 'same-origin' });
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const text = (await res.text()).replace(/^\uFEFF/, '');
      await navigator.clipboard.writeText(text);
      status.textContent = `Copied the CSV, ${plural(n, 'row')}.`;
    } catch (e) { status.textContent = `Couldn’t copy the CSV. ${e.message || ''}`.trim(); }
    copy.removeAttribute('aria-busy');
  });
  return h('div', { class: 'tools' },
    h('span', { class: 'btns' }, copy,
      h('a', { class: 'btn sm', href: csv, download: '' }, icon('i-down'), 'Download CSV')),
    all ? h('span', { class: 'meta', text: 'Includes the SKUs it’s compared with. The Group column says which is which.' }) : null,
    status);
}

export function scrollCue(sc) {
  const cue = () => sc.classList.toggle('more', sc.scrollWidth - sc.clientWidth - sc.scrollLeft > 1);
  sc.addEventListener('scroll', cue, { passive: true });
  new ResizeObserver(cue).observe(sc);
  requestAnimationFrame(cue);
}
