// Formatting rules from DESIGN.md: headline money at 3 significant digits, sentence case, "Mon Nov 30" dates.
const DAYS = ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat'];
const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];

export function money3(v) {
  if (v === null || v === undefined || !isFinite(v)) return null;
  const a = Math.abs(v), sign = v < 0 ? '-' : '';
  if (a >= 1e6) return `${sign}$${trim(sig3(a / 1e6))}M`;
  if (a >= 1e3) return `${sign}$${trim(sig3(a / 1e3))}K`;
  return `${sign}$${Math.round(a)}`;
}
function sig3(x) { return x >= 100 ? x.toFixed(0) : x >= 10 ? x.toFixed(1) : x.toFixed(2); }
function trim(s) { return s.includes('.') ? s.replace(/\.?0+$/, '') : s; }

export function pts(v) { return v === null || v === undefined || !isFinite(v) ? null : v.toFixed(2); }

function parse(iso) {
  if (!iso) return null;
  const d = /^\d{4}-\d{2}-\d{2}$/.test(iso) ? new Date(iso + 'T12:00:00') : new Date(iso);
  return isNaN(d) ? null : d;
}
export function dayDate(iso) {
  const d = parse(iso);
  return d ? `${DAYS[d.getDay()]}\u00a0${MONTHS[d.getMonth()]}\u00a0${d.getDate()}` : null;
}
export function shortDate(iso) {
  const d = parse(iso);
  if (!d) return null;
  const yr = d.getFullYear() !== new Date().getFullYear() ? `, ${d.getFullYear()}` : '';
  return `${MONTHS[d.getMonth()]}\u00a0${d.getDate()}${yr}`;
}
export function clockTime(d = new Date()) {
  let hr = d.getHours(); const m = String(d.getMinutes()).padStart(2, '0');
  const ap = hr >= 12 ? 'PM' : 'AM'; hr = hr % 12 || 12;
  return `${hr}:${m} ${ap}`;
}
export function mmss(s) {
  s = Math.max(0, Math.floor(s || 0));
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, '0')}`;
}

export function cap(s) { return s ? s.charAt(0).toUpperCase() + s.slice(1) : s; }
export function sentence(s) {
  if (!s) return '';
  s = cap(String(s).trim());
  return /[.!?…]$/.test(s) ? s : s + '.';
}
export function humanId(id) { return id ? cap(String(id).replace(/_/g, ' ')) : ''; }

export function plural(n, one, many) { return `${n.toLocaleString('en-US')} ${n === 1 ? one : (many || one + 's')}`; }

// First whole sentence of a passage. Skips abbreviations like "H.K.", "e.g.", "vs." and "approx.".
const ABBR = /\b(?:e\.g|i\.e|vs|etc|approx|incl|no|est|cf|al)\.$/i;
const INITIALS = /(?:^|[\s(])[A-Z](?:\.[A-Z])*\.$/;
export function firstSentence(text) {
  const s = String(text || '').trim();
  const re = /[.!?](?=\s+["“(]?[A-Z0-9])/g;
  let m;
  while ((m = re.exec(s))) {
    const upto = s.slice(0, m.index + 1);
    if (ABBR.test(upto) || INITIALS.test(upto)) continue;
    const rest = s.slice(m.index + 1).trim();
    return { first: upto, more: rest.length > 0 };
  }
  return { first: s, more: false };
}

// ---------- Detail: table cells and Sizer values ----------
const nf0 = new Intl.NumberFormat('en-US', { maximumFractionDigits: 0 });
export function dollars(v) { return v === null || v === undefined || !isFinite(v) ? null : `${v < 0 ? '-' : ''}$${nf0.format(Math.abs(Math.round(v)))}`; }
export function perPiece(v, digits = 2) { return v === null || v === undefined || !isFinite(v) ? null : `${v < 0 ? '-' : ''}$${Math.abs(v).toFixed(digits)}`; }
export function count(v) { return v === null || v === undefined || !isFinite(v) ? null : nf0.format(Math.round(v)); }
export function percent(v, digits = 1) { return v === null || v === undefined || !isFinite(v) ? null : `${(v * 100).toFixed(digits)}%`; }

// Formats a value by the /rows column kind (CONTRACT.md "Columns").
// Snake-case enum values ("figural_object_vehicle") read as words.
const ENUM_WORDS = { figural_object_vehicle: 'Figural object/vehicle' };
export function enumWords(v) {
  const s = String(v);
  if (ENUM_WORDS[s]) return ENUM_WORDS[s];
  return /^[a-z0-9]+(_[a-z0-9]+)+$/.test(s) ? `${s.charAt(0).toUpperCase()}${s.slice(1).replace(/_/g, ' ')}` : s;
}
// "mold_in_color,masked_detail" → "Mold in color, masked detail". Plain text passes through unchanged.
export function enumList(v) {
  const s = String(v);
  const parts = s.split(/\s*,\s*/);
  if (!parts.some((x) => /^[a-z0-9]+(_[a-z0-9]+)+$/.test(x))) return enumWords(s);
  return parts.map((x, i) => { const w = enumWords(x); return i ? w.charAt(0).toLowerCase() + w.slice(1) : w; }).join(', ');
}
export function enumWordsIn(text) {
  return String(text || '').replace(/\b[a-z0-9]+(?:_[a-z0-9]+)+\b/g, (w) => enumWords(w));
}

// Stored text is now written plainly (11/30). Only exact whole-word swaps remain, so punctuation is never touched.
const SWAPS = [[/\bcohorts\b/g, 'groups'], [/\bcohort\b/g, 'group'], [/\bex-tariff\b/g, 'before tariffs']];
export function plainWords(text) {
  let t = String(text || '');
  for (const [re, to] of SWAPS) t = t.replace(re, to);
  return t;
}

// Where the numbers come from, in a tester's words (kpi_basis is written for analysts).
export function sourcePhrase(it) {
  const k = String(it.kpi_basis || '').toLowerCase();
  const ys = (it.impact_period && it.impact_period.seasons) || [];
  const yrs = ys.length > 1 ? `${ys[0]}–${String(ys.at(-1)).slice(-2)}` : ys.length ? String(ys[0]) : '';
  if (/2027 plan|workbook/.test(k)) return 'the 2027 plan';
  if (/tracker/.test(k)) return `the ${yrs ? `${yrs} ` : ''}cost tracker`;
  return null;
}

export function byKind(kind, v) {
  if (v === null || v === undefined || v === '') return '';
  if (typeof v !== 'number') return enumList(v);
  switch (kind) {
    case 'money': return dollars(v);
    case 'money_unit': return perPiece(v);
    case 'count': return count(v);
    case 'pct': return percent(v);
    case 'year': return String(v);
    default: return Number.isInteger(v) ? count(v) : String(Math.round(v * 1000) / 1000);
  }
}

// What testers call an item: leads stay leads; everything else is a discovery.
export function kindWord() { return 'discovery'; }  // one list since 12/3: leads and already-known items are discoveries too
