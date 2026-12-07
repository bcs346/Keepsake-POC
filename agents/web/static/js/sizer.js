// The Sizer tape (DESIGN.md signature): the Verifier's arithmetic laid out like a cost sheet, rebuilt from the
// server's whole-cohort totals (/rows) and the Sizer's own terms (/api/insights/{id} sizer), then checked against
// the stored number. No AI and no client-side sums of a page of rows.
import { h, icon } from './dom.js';
import { dollars, perPiece, count, percent, pts, sentence, enumWords, shortDate } from './format.js';

// Mirrors api/insights.py MEASURES (and agents/keepsakes/sizer.py). New measures need an entry here for the tape.
const pc = { unit: 'per piece', rate: (v) => perPiece(v, 3) };
export const MEASURES = {
  cos: { num: 'cop_dollars', den: 'whsl_rev', unit: 'COS', rate: (v) => percent(v, 1) },
  fixed_per_unit: { num: 'fixed_landed', den: 'units', ...pc },
  variable_per_unit: { num: 'variable_landed', den: 'units', ...pc },
  deco_per_step: { num: 'deco_landed', den: 'deco_step_units', unit: 'per step per piece', rate: (v) => perPiece(v, 4) },
  deco_per_unit: { num: 'deco_landed', den: 'units', ...pc },
  assy_per_unit: { num: 'assy_landed', den: 'units', ...pc },
  molding_per_unit: { num: 'molding_landed', den: 'units', ...pc },
  quote_ohp_per_unit: { num: 'quote_ohp_landed', den: 'units', ...pc },
  pkg_per_unit: { num: 'quote_pkg_landed', den: 'units', ...pc },
  mold_per_unit: { num: 'fx_mold_landed', den: 'units', ...pc },
  mask_per_unit: { num: 'fx_paint_mask_landed', den: 'units', ...pc },
  mold_per_part: { num: 'fx_mold_landed', den: 'part_units', unit: 'per part per piece', rate: (v) => perPiece(v, 4) },
  molding_per_part: { num: 'molding_landed', den: 'part_units', unit: 'per part per piece', rate: (v) => perPiece(v, 4) },
  assy_per_step: { num: 'assy_landed', den: 'assy_step_units', unit: 'per assembly step per piece', rate: (v) => perPiece(v, 4) },
  ohp_rate: { num: 'quote_ohp_landed', den: 'quote_basic_landed', unit: 'markup on basic cost', rate: (v) => percent(v, 1) },
  components_per_unit: { num: 'components_landed', den: 'units', ...pc },
};

// "licensed_flag = 1" reads as "Licensed is Yes"; "coo like Thailand%" as "Country of origin starts with Thailand".
export function filterText(f, cols, { short = false } = {}) {
  const name = colLabel(cols, f.col).replace(/\s*\(photo(?: est\.)?\)/i, '');
  const flag = /_flag$|^has_|^p_|^quote_ties_booked$/.test(f.col);
  const one = (v) => (flag && (v === 0 || v === 1) ? (v ? 'Yes' : 'No') : typeof v === 'number' ? count(v) : stripCodes(enumWords(v)));
  // Short form for checklists: "Magic" / "Not magic", "Plastic".
  if (short && flag && (f.value === 0 || f.value === 1) && (f.op === '=' || f.op === '!=')) {
    const yes = (f.op === '=') === (f.value === 1);
    return yes ? name : `Not ${name.toLowerCase()}`;
  }
  if (short && f.op === 'like' && String(f.value).endsWith('%') && !String(f.value).startsWith('%')) return stripCodes(String(f.value).slice(0, -1));
  if (short && f.col === 'coo' && f.op === '=') return `Made in ${stripCodes(f.value)}`;
  if (short && f.col === 'coo' && f.op === 'in' && Array.isArray(f.value)) {
    const xs = f.value.map((v) => stripCodes(v));
    return `Made in ${xs.length > 1 ? `${xs.slice(0, -1).join(', ')} or ${xs.at(-1)}` : xs.join('')}`;
  }
  // Text values that contain commas get quoted, so "Plastic" and "Plastic, ABS" read as two values. Numbers never do.
  const val = (v) => { const s = one(v); return typeof v === 'string' && s.includes(',') ? `“${s}”` : s; };
  // Values that are words ("Plastic", "Motion and Sound") name themselves; numbers and bands keep the column name.
  const words = (v) => (Array.isArray(v) ? v : [v]).every((x) => typeof x === 'string' && /[A-Za-z]{3}/.test(x));
  const list = (v) => {
    if (!Array.isArray(v)) return val(v);
    const xs = v.map(val);
    return xs.length > 1 ? `${xs.slice(0, -1).join(', ')} or ${xs.at(-1)}` : xs.join('');
  };
  switch (f.op) {
    case '=': return short ? (words(f.value) ? val(f.value) : `${name}: ${val(f.value)}`) : `${name} is ${val(f.value)}`;
    case '!=': return `${name} is not ${val(f.value)}`;
    // Short group names ("Size (cubic inches): 15-30, 30-60 or 60+") name the tape lines; they keep their unit.
    case 'in': return short ? (words(f.value) ? list(f.value) : `${name}: ${list(f.value)}`) : `${name} is one of ${list(f.value)}`;
    case 'not in': return `${name} is not one of ${list(f.value)}`;
    case 'between': return Array.isArray(f.value) ? `${name} between ${val(f.value[0])} and ${val(f.value[1])}` : `${name} between ${list(f.value)}`;
    case 'like': {
      const s = String(f.value);
      if (s.startsWith('%') && s.endsWith('%')) return `${name} contains ${s.slice(1, -1)}`;
      if (s.endsWith('%')) return `${name} starts with ${s.slice(0, -1)}`;
      return `${name} matches ${s}`;
    }
    case 'is null': return `${name} is empty`;
    case 'is not null': return `${name} is filled in`;
    // Comparisons in words, never the SQL operator ("Units booked: at least 10,000").
    case '>=': return `${name}${short ? ':' : ''} at least ${list(f.value)}`;
    case '>': return `${name}${short ? ':' : ''} more than ${list(f.value)}`;
    case '<=': return `${name}${short ? ':' : ''} at most ${list(f.value)}`;
    case '<': return `${name}${short ? ':' : ''} under ${list(f.value)}`;
    default: return `${name} ${f.op} ${list(f.value)}`;
  }
}

const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
// "QA 11/30: …" entries in caveats.flags are corrections made after the second review.
export function qaNotes(d) {
  return ((d.caveats && d.caveats.flags) || []).map((f) => {
    const m = String(f).match(/^QA\s+(\d{1,2})\/(\d{1,2})(?:\/\d{2,4})?:\s*(.+)$/i);
    if (m) return { date: `${MONTHS[Number(m[1]) - 1] || m[1]}\u00a0${Number(m[2])}`, text: sentence(m[3]), plain: plainQa(m[3]) };
    const c = String(f).match(/^Corrected\s+([A-Z][a-z]{2})\w*\s+(\d{1,2}):\s*(.+)$/);
    return c ? { date: `${c[1]}\u00a0${Number(c[2])}`, text: sentence(c[3]), plain: plainQa(c[3]) } : null;
  }).filter(Boolean);
}

// QA notes were written for the agent team. Copy edits ("meaning unchanged") change no number, so they're not shown;
// corrections are restated in plain words.
function isCopyEdit(t) { return /meaning (?:and numbers )?unchanged|copy edit/i.test(t); }
function plainQa(t) {
  // Clauses are chained with semicolons; each becomes its own sentence. Two older phrasings still in one note get plain words.
  const x = String(t).trim().replace(/\btitle framed as\b/gi, 'the title now describes').replace(/\bseries-care wording added\b/gi, 'we added a note on collector series');
  return x.split(/;\s*/).filter(Boolean).map((c) => sentence(c)).join(' ');
}

// QA notes that changed something. "Meaning unchanged" copy edits don't touch any number.
// Rule flags the page shows. Licensor approval matters only when something can change, so Already known findings skip it.
export function ruleShown(d, code) { return !(d.tag === 'rediscovery' && code === 'L1_LICENSED'); }

export function qaCorrections(d) { return qaNotes(d).filter((q) => !isCopyEdit(q.text)); }

// What a non-dollar headline measures, named from the sizing itself (DESIGN.md "Detail figure").
const RATIO_NAMES = {
  'cop_dollars/whsl_rev': 'COS',
  'fixed_landed/whsl_rev': 'Fixed cost as a share of revenue',
  'variable_landed/whsl_rev': 'Variable cost as a share of revenue',
  'tariff_amt/whsl_rev': 'Tariff as a share of revenue',
  'units_sold/units_shipped': 'Sell-through',
};
export function figureMeasure(d, cols) {
  const s = d.sizer || {};
  const p = s.params || {};
  const v = s.computed_value;
  if (v === null || v === undefined || (s.kind !== 'ratio' && s.kind !== 'count')) return null;
  const period = d.impact_period && d.impact_period.label ? d.impact_period.label : null;
  const where = (s.filters || d.lineage && d.lineage.filters || []).map((f) => filterText(f, cols));
  const whereText = where.length ? ` where ${where.join(' and ')}` : '';
  const n = s.n_skus;
  if (s.kind === 'ratio') {
    const num = colLabel(cols, p.numerator), den = colLabel(cols, p.denominator);
    const name = RATIO_NAMES[`${p.numerator}/${p.denominator}`] || `${num} ÷ ${den.toLowerCase()}`;
    const value = percent(v, 2);
    const inTitle = [(v * 100).toFixed(2), (v * 100).toFixed(1)].some((x) => new RegExp(`(^|[^\\d.])${x.replace('.', '\\.')}(?!\\d)`).test(d.title || ''));
    const c = compareGroup(d);
    const vs = c ? ` Against ${percent(c.rate, 2)} for the ${count(c.n_skus)} SKUs where ${c.where}.` : '';
    return { name, value, caption: period ? `${name}, ${period}` : name,
      how: `${num} ÷ ${den.toLowerCase()}${n ? ` for the ${count(n)} SKUs` : ''}${whereText}.${vs} Not a dollar saving.`,
      mismatch: inTitle || (c && c.margin != null) ? null : `Only this ${name === 'COS' ? 'COS' : 'number'} was checked, not the claim in the title.` };
  }
  const value = count(v);
  const inTitle = new RegExp(`(^|[^\\d,.])(${value.replace(/,/g, ',?')})(?![\\d,])`).test(d.title || '');
  return { name: 'SKUs', value, caption: period ? `SKUs, ${period}` : 'SKUs',
    how: `SKUs${whereText}. Not a dollar saving.`,
    mismatch: inTitle ? null : 'Only this count was checked, not the claim in the title.' };
}

// The other group for a ratio finding (detail `compare`): same view and seasons, the 0/1 flag filters flipped.
export function compareGroup(d) {
  const c = d.compare;
  if (!c || c.rate == null) return null;
  const where = (c.filters || []).map((f) => (f.label ? String(f.label).replace(/:\s*/, ' is ') : filterText(f, []))).join(' and ');
  const sums = c.sums || {};
  const margin = sums.whsl_rev != null && sums.cop_dollars != null && c.n_skus ? (sums.whsl_rev - sums.cop_dollars) / c.n_skus : null;
  return { ...c, where, margin };
}

// "Sri Lanka [LK]" → "Sri Lanka".
export function stripCodes(s) { return String(s).replace(/\s*\[[A-Z]{2,3}\]/g, '').trim(); }

// Names for the two groups, from the filters where they differ ("Sri Lanka" / "Thailand", "Licensed" / "Not licensed").
export function groupNames(d, cols) {
  const s = d.sizer || {};
  const mine = s.filters || [];
  const other = (s.method === 'gap_to_peer' ? s.peer && s.peer.filters : d.compare && d.compare.filters) || [];
  const diffs = [];
  for (const f of mine) {
    const g = other.find((x) => x.col === f.col);
    if (!g || JSON.stringify(g.value) === JSON.stringify(f.value)) continue;
    // Prefer the difference that splits the groups cleanly ("Motion and sound" vs "Sound") over one where the
    // comparison group just widens ("Sri Lanka" vs "Sri Lanka or China").
    const vs = (x) => (Array.isArray(x.value) ? x.value : [x.value]).map(String);
    const disjoint = !vs(f).some((v) => vs(g).includes(v));
    diffs.push({ disjoint, a: filterText(f, cols, { short: true }).replace(/^Made in /, ''), b: filterText(g, cols, { short: true }).replace(/^Made in /, '') });
  }
  diffs.sort((x, y) => Number(y.disjoint) - Number(x.disjoint));
  const a = diffs.map((x) => x.a), b = diffs.map((x) => x.b);
  // One short name per group; the full rules are listed under the tape.
  const cap = (x) => (x.length > 48 ? `${x.slice(0, 47).trimEnd()}…` : x);
  return a.length ? { mine: cap(a[0]), other: cap(b[0]) } : null;
}

export function colLabel(cols, name) {
  const c = (cols || []).find((x) => x.name === name);
  if (c) return c.label;
  const s = String(name || '').replace(/_/g, ' ').trim();
  return s.charAt(0).toUpperCase() + s.slice(1);
}
function colKind(cols, name) { const c = (cols || []).find((x) => x.name === name); return c ? c.kind : null; }
function fmtCol(cols, name, v) {
  const k = colKind(cols, name);
  return k === 'count' ? count(v) : k === 'money_unit' ? perPiece(v) : dollars(v);
}

// Returns { lines: [{op, label, value, total}], tapeValue, comparable } or null when the method isn't tape-able.
export function buildTape(d, rows) {
  const s = d.sizer || {};
  const t = rows && rows.totals && rows.totals.values;
  const cols = rows && rows.columns;
  const n = rows && rows.totals ? rows.totals.rows : s.n_skus;
  const period = d.impact_period && d.impact_period.label ? d.impact_period.label : null;
  // A gap to a comparison group isn't a saving anyone has found: it's how far these SKUs sit from the comparison rate.
  // "Saving" stays for ideas that name a change.
  const resultLabel = (/^gap_to_peer/.test(s.method || '') ? 'Cost gap at the comparison rate' : s.is_savings ? 'Estimated saving' : 'Total') + (period ? `, ${period}` : '');
  const sku = d.impact_period && d.impact_period.seasons && d.impact_period.seasons.length > 1 ? 'SKU-seasons' : 'SKUs';
  const lines = [];
  let tapeValue = null;
  let marginNote = null;
  const p = s.params || {};

  if (s.method === 'gap_to_peer' && t) {
    const m = MEASURES[p.measure || (s.peer && s.peer.measure)];
    const peer = s.peer && s.peer.value;
    if (!m || t[m.num] === undefined || t[m.den] === undefined || peer === null || peer === undefined) return null;
    const num = t[m.num], den = t[m.den], share = s.share ?? p.share ?? 1;
    const cohortRate = num / den, gap = cohortRate - peer;
    tapeValue = share * (num - peer * den);
    // The API recomputes the peer cohort (detail `peer`); show its sums instead of a bare rate.
    const dp = d.peer && d.peer.numerator && d.peer.denominator ? d.peer : null;
    const peerBlock = dp ? { [m.num]: dp.numerator.value, [m.den]: dp.denominator.value } : null;
    const gn = groupNames(d, cols);
    lines.push({ op: '', label: gn ? `${gn.mine}, ${count(n)} ${sku}: ${colLabel(cols, m.num).toLowerCase()}` : `${colLabel(cols, m.num)}, ${count(n)} ${sku}`, value: fmtCol(cols, m.num, num) });
    lines.push({ op: '÷', label: colLabel(cols, m.den), value: fmtCol(cols, m.den, den), spoken: 'divided by' });
    lines.push({ op: '=', label: `${gn ? `${gn.mine} ` : ''}${m.unit === 'COS' ? 'COS' : `cost ${m.unit}`}`.replace(/^c/, 'C'), value: m.rate(cohortRate), spoken: 'equals' });
    if (peerBlock) {
      lines.push({ op: '', label: gn ? `${gn.other}, ${count(dp.n_skus)} ${sku}: ${colLabel(cols, m.num).toLowerCase()}` : `Compared with: ${colLabel(cols, m.num).toLowerCase()}, ${count(dp.n_skus)} ${sku}`, value: fmtCol(cols, m.num, peerBlock[m.num]), gap: true });
      lines.push({ op: '÷', label: colLabel(cols, m.den), value: fmtCol(cols, m.den, peerBlock[m.den]), spoken: 'divided by' });
      lines.push({ op: '=', label: gn ? `${gn.other} ${m.unit === 'COS' ? 'COS' : `cost ${m.unit}`}` : m.unit === 'COS' ? 'Comparison COS' : `Comparison cost ${m.unit}`, value: m.rate(peer), spoken: 'equals' });
      lines.push({ op: '', label: `Difference ${m.unit === 'COS' ? 'in COS' : m.unit}`, value: m.unit === 'COS' ? `${(gap * 100).toFixed(1)} pts` : perPiece(gap, 3), gap: true });
    } else {
      lines.push({ op: '−', label: `${m.unit === 'COS' ? 'Comparison COS' : `Comparison cost ${m.unit}`}, ${count(s.peer.n)} ${sku}`, value: m.rate(peer), spoken: 'minus' });
      lines.push({ op: '=', label: `Difference ${m.unit === 'COS' ? 'in COS' : m.unit}`, value: m.unit === 'COS' ? `${(gap * 100).toFixed(1)} pts` : perPiece(gap, 3), spoken: 'equals' });
    }
    lines.push({ op: '×', label: colLabel(cols, m.den), value: fmtCol(cols, m.den, den), spoken: 'times' });
    if (share !== 1) lines.push({ op: '×', label: 'Share of the difference counted', value: percent(share, 0), spoken: 'times' });
    lines.push({ op: '=', label: resultLabel, value: dollars(tapeValue), total: true, spoken: 'equals' });
  } else if (s.method === 'cohort_sum' && t && t[p.column] !== undefined) {
    tapeValue = t[p.column];
    lines.push({ op: '', label: `${colLabel(cols, p.column)}, added up over ${count(n)} ${sku}`, value: fmtCol(cols, p.column, tapeValue) });
    lines.push({ op: '=', label: resultLabel, value: dollars(tapeValue), total: true, spoken: 'equals' });
  } else if (s.method === 'ratio' && t && t[p.numerator] !== undefined && t[p.denominator] !== undefined) {
    const num = t[p.numerator], den = t[p.denominator];
    tapeValue = num / den;
    lines.push({ op: '', label: `${colLabel(cols, p.numerator)}, ${count(n)} ${sku}`, value: fmtCol(cols, p.numerator, num) });
    lines.push({ op: '÷', label: colLabel(cols, p.denominator), value: fmtCol(cols, p.denominator, den), spoken: 'divided by' });
    const fm = figureMeasure(d, cols);
    lines.push({ op: '=', label: fm ? fm.caption : `${colLabel(cols, p.numerator)} as a share of ${colLabel(cols, p.denominator).toLowerCase()}`, value: percent(tapeValue, 2), total: true, spoken: 'equals' });
    const c = compareGroup(d);
    if (c && c.numerator && c.denominator) {
      lines.push({ op: '', label: `Compared with: ${colLabel(cols, p.numerator).toLowerCase()}, ${count(c.n_skus)} ${sku} where ${c.where}`, value: fmtCol(cols, p.numerator, c.numerator.value), gap: true });
      lines.push({ op: '÷', label: colLabel(cols, p.denominator), value: fmtCol(cols, p.denominator, c.denominator.value), spoken: 'divided by' });
      lines.push({ op: '=', label: `${fm ? fm.name : 'Rate'}, compared group`, value: percent(c.rate, 2), spoken: 'equals' });
    }
    // Margin per SKU (wholesale revenue − cost of product, ÷ SKUs) when both groups have the sums: the title's claim.
    if (c && c.margin != null && t.whsl_rev != null && t.cop_dollars != null && n) {
      const mine = (t.whsl_rev - t.cop_dollars) / n;
      lines.push({ op: '', label: `Margin per SKU, these SKUs: (wholesale revenue − cost of product) ÷ ${count(n)}`, value: dollars(mine), gap: true });
      lines.push({ op: '', label: `Margin per SKU, compared group: same, ÷ ${count(c.n_skus)}`, value: dollars(c.margin) });
      lines.push({ op: '=', label: 'Difference in margin per SKU', value: `${mine >= c.margin ? '+' : '−'}${(Math.abs(mine / c.margin - 1) * 100).toFixed(1)}%`, total: true, spoken: 'equals' });
      marginNote = { mine, other: c.margin };
    }
  } else if (s.method === 'cohort_count' && rows && rows.totals) {
    tapeValue = rows.totals.rows;
    lines.push({ op: '', label: 'SKUs', value: count(tapeValue), total: true });
  } else {
    return null;
  }

  // A multi-season total becomes a per-season average first; COS points are per season, so they come last.
  const summed = d.impact_period && d.impact_period.summed && d.impact_per_season_usd;
  if (summed) {
    lines.push({ op: '÷', label: 'Seasons in the total', value: String(d.impact_period.seasons.length), spoken: 'divided by' });
    lines.push({ op: '=', label: sentence(d.impact_per_season_label || 'average per season').replace(/\.$/, ''), value: dollars(d.impact_per_season_usd), spoken: 'equals' });
  }
  const perPt = cosPoints(d);
  if (s.kind === 'usd' && s.usd_per_point && perPt) {
    lines.push({ op: '÷', label: 'Dollars per COS point', value: dollars(s.usd_per_point), spoken: 'divided by' });
    lines.push({ op: '=', label: summed ? 'COS points per season' : 'COS points', value: perPt, spoken: 'equals' });
  }
  const stored = s.computed_value;
  const tol = Math.max(s.kind === 'usd' ? 1 : 1e-6, Math.abs(stored || 0) * 1e-6);
  const matches = stored !== null && stored !== undefined && Math.abs(tapeValue - stored) <= tol;
  return { lines, tapeValue, stored, matches, marginNote };
}

// COS points for one season. The API's impact_pts divides the whole total by one season's dollars per point, so a
// two-season total needs the per-season average instead.
export function cosPoints(d) {
  const s = d.sizer || {};
  if (d.impact_period && d.impact_period.summed && d.impact_per_season_usd && s.usd_per_point) return pts(d.impact_per_season_usd / s.usd_per_point);
  return d.impact_pts !== null && d.impact_pts !== undefined ? pts(d.impact_pts) : null;
}

// Who is in the cohort and the peer group, in words, under the tape.
export function groupsEl(d, cols) {
  const s = d.sizer || {};
  // Short rule labels joined with semicolons: "Not magic; Not licensed; Plastic".
  const short = (f) => filterText(f, cols, { short: true });
  const cohort = (s.filters || []).map(short);
  const c = compareGroup(d);
  const peer = s.method === 'gap_to_peer' ? ((s.peer && s.peer.filters) || []).map(short) : c ? (d.compare.filters || []).map(short) : [];
  if (!cohort.length && !peer.length) return null;
  const period = d.impact_period && d.impact_period.label ? `, ${d.impact_period.label}` : '';
  const gn = groupNames(d, cols);
  return h('dl', { class: 'groups' },
    cohort.length ? [h('dt', { text: gn ? gn.mine : 'These SKUs' }), h('dd', { text: cohort.join('; ') })] : null,
    peer.length ? [h('dt', { text: gn ? gn.other : 'Compared with' }), h('dd', { text: peer.join('; ') })] : null);
}

export function tapeEl(tape) {
  return h('div', { class: 'tape', role: 'table', 'aria-label': 'Sizer math' },
    tape.lines.map((l) => h('div', { class: `ln${l.total ? ' total' : ''}${l.gap ? ' gap' : ''}`, role: 'row' },
      h('span', { class: 'op', role: 'cell', 'aria-label': l.spoken || null, text: l.op }),
      h('span', { role: 'rowheader', text: l.label }),
      h('span', { class: 'v', role: 'cell', text: l.value || '' }))));
}

// Formula-only fallback when the method can't be rebuilt from totals.
// The two groups side by side for the top of the detail page (Option 2, 12/3): who is in each, how many, and the rate
// the gap is worked out from. Same totals and rates as the tape, so the page never shows two different numbers.
export function compareSummary(d, rows) {
  const s = d.sizer || {};
  const t = rows && rows.totals && rows.totals.values;
  const cols = (rows && rows.columns) || [];
  const n = rows && rows.totals ? rows.totals.rows : s.n_skus;
  const gn = groupNames(d, cols);
  const words = (fs) => (fs || []).filter((f) => f.col !== 'base_sku').map((f) => filterText(f, cols, { short: true })).join('; ');
  const p = s.params || {};
  if (s.method === 'gap_to_peer' && t) {
    const m = MEASURES[p.measure || (s.peer && s.peer.measure)];
    const peer = s.peer && s.peer.value;
    if (!m || !t[m.den] || peer == null) return null;
    const label = m.unit === 'COS' ? 'COS (cost as a share of wholesale sales)' : `Cost ${m.unit}`;
    const dp = d.peer && d.peer.n_skus ? d.peer.n_skus : s.peer && s.peer.n;
    return { label, mine: { name: gn ? gn.mine : 'These SKUs', n, rate: m.rate(t[m.num] / t[m.den]) },
      other: { name: gn ? gn.other : 'Compared with', n: dp, rate: m.rate(peer), rules: words(s.peer && s.peer.filters) } };
  }
  if (s.method === 'ratio' && t && t[p.denominator]) {
    const c = compareGroup(d);
    const fm = figureMeasure(d, cols);
    return { label: fm ? fm.name : 'Rate', mine: { name: gn ? gn.mine : 'These SKUs', n, rate: percent(t[p.numerator] / t[p.denominator], 2) },
      other: c ? { name: gn ? gn.other : 'Compared with', n: c.n_skus, rate: percent(c.rate, 2), rules: c.where } : null };
  }
  if (/^gap_to_peer/.test(s.method || '') && s.peer) {
    // By run-size band: there's a rate per band, not one; the tape has them.
    return { label: null, mine: { name: gn ? gn.mine : 'These SKUs', n, rate: null },
      other: { name: gn ? gn.other : 'Compared with', n: s.peer.n, rate: null, rules: words(s.peer.filters) } };
  }
  return n ? { label: null, mine: { name: 'These SKUs', n, rate: null }, other: null } : null;
}

export function formulaEl(d) {
  const s = d.sizer || {};
  return h('div', { class: 'tape', role: 'table', 'aria-label': 'Sizer math' },
    h('div', { class: 'ln', role: 'row' }, h('span', { class: 'op', role: 'cell' }), h('span', { role: 'rowheader', text: `Formula: ${s.formula || s.method || 'not recorded'}` }), h('span', { class: 'v', role: 'cell' })),
    h('div', { class: 'ln total', role: 'row' }, h('span', { class: 'op', role: 'cell', 'aria-label': 'equals', text: '=' }), h('span', { role: 'rowheader', text: 'Result' }),
      h('span', { class: 'v', role: 'cell', text: s.kind === 'usd' ? dollars(s.computed_value) : s.kind === 'ratio' ? percent(s.computed_value, 2) : count(s.computed_value) })));
}

export function valueText(d, v) {
  const k = (d.sizer || {}).kind;
  return k === 'usd' ? dollars(v) : k === 'ratio' ? percent(v, 2) : count(v);
}

// The checks under the tape. Each says only what the API shows happened.
export function checksEl(d, rows, tape) {
  const s = d.sizer || {};
  const items = [];
  const ok = (text) => h('li', null, icon('i-check'), h('span', { text }));
  const bad = (text) => h('li', { class: 'bad' }, icon('i-error'), h('span', { text }));
  // Say what changed, in numbers, not "resized" (S15, 12/4).
  if (s.restated) {
    const when = s.restated.date ? ` ${shortDate(s.restated.date) || s.restated.date}` : '';
    const why = s.restated.note && !/^resized\.?$/i.test(s.restated.note.trim()) ? ` ${sentence(s.restated.note)}` : '';
    const text = s.restated.original_value != null && s.computed_value != null
      ? `Revised${when}: the estimate went from ${valueText(d, s.restated.original_value)} to ${valueText(d, s.computed_value)}.${why}`
      : `Revised by the pilot team${when}.${why}`;
    items.push(h('li', null, icon('i-warn'), h('span', { text })));
  }
  if (s.match) items.push(ok(`Recalculated from the data: ${valueText(d, s.computed_value)}. No AI in this step.`));
  else if (s.computed_value !== undefined) items.push(bad(`Recalculated from the data, it’s ${valueText(d, s.computed_value)}, not the ${valueText(d, s.claimed_value)} the AI claimed.`));
  if (rows && rows.check) {
    if (rows.check.reproduces) items.push(ok(`Ran again just now: ${valueText(d, rows.check.rerun_value)}. Same answer.`));
    else items.push(bad(`Run again just now, it comes to ${valueText(d, rows.check.rerun_value)}, not ${valueText(d, rows.check.stored_value)}. The data may have changed.`));
  }
  if (tape) {
    if (tape.matches) items.push(ok('The SKU totals give the same number.'));
    else items.push(bad(`The SKU totals give ${valueText(d, tape.tapeValue)}, not ${valueText(d, tape.stored)}.`));
  }
  if (tape && tape.marginNote) {
    const c = compareGroup(d);
    items.push(ok(`Margin per SKU worked out for both groups from the data: ${dollars(tape.marginNote.mine)} against ${dollars(tape.marginNote.other)} where ${c.where}.`));
  }
  const dp = d.peer;
  if (dp && dp.rate != null) {
    const m = MEASURES[(s.params || {}).measure || (s.peer && s.peer.measure)];
    const fmt = m ? m.rate : (v) => perPiece(v, 3);
    if (dp.reproduces) items.push(ok(`Worked out again from the ${count(dp.n_skus)} comparison SKUs: ${fmt(dp.rate)}. Same rate.`));
    else items.push(bad(`Worked out again from the comparison SKUs, the rate is ${fmt(dp.rate)}, not ${fmt(dp.stored_rate)}.`));
  }
  const flagged = (d.rules || []).filter((r) => r.status && r.status !== 'pass' && ruleShown(d, r.rule || r.id || r.code));
  const hidden = (d.rules || []).some((r) => r.status && r.status !== 'pass' && !ruleShown(d, r.rule || r.id || r.code));
  const passed = (d.rules || []).filter((r) => r.status === 'pass');
  if (d.rules && d.rules.length) {
    items.push(ok(flagged.length
      ? `Business rules: ${passed.length} passed, ${flagged.length} to check (at the top of the page).`
      : `Business rules: ${passed.length} passed.${hidden ? ' Licensor approval doesn’t apply, since nothing changes.' : ''}`));
  }
  if (d.review) {
    const issues = (d.review.issues || []).length;
    const verdict = d.gate && d.gate.verdict;
    const said = verdict === 'accept' ? 'accepted it' : verdict === 'lead' ? 'marked it not proven yet' : verdict ? `marked it “${verdict}”` : 'reviewed it';
    items.push(h('li', null, icon('i-check'), h('span', null,
      `A second AI review ${said}. `,
      h('a', { href: '#d-steps', 'data-open': 'd-steps', text: 'See how it was found' }), '.')));
  }
  return h('ul', { class: 'checks', 'aria-label': 'Checks' }, items);
}
