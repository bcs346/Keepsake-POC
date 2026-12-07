// Run steps from GET /api/runs/{id}/steps, as an ordered list ("How the agent got here"). Shared by Ask and detail.
import { api } from './api.js';
import { h, icon } from './dom.js';
import { plural } from './format.js';

let uid = 0;

export async function stepsList(url) {
  const data = await api(url);
  return stepsEl(data, (data && data.steps) || []);
}

export function stepsEl(data, steps) {
  if (!steps.length) return h('p', { class: 'meta', text: (data && data.note) || 'No steps were recorded for this run.' });
  const shown = steps.map(readable).filter(Boolean);
  if (!shown.length) return h('p', { class: 'meta', text: (data && data.note) || 'No steps were recorded for this run.' });
  return h('ol', { class: 'how-steps' }, shown.map(step));
}

export function countShown(steps) { return steps.map(readable).filter(Boolean).length; }

// While an Ask is running: what the agent has recorded doing so far (pilot.run_steps), newest last. The agent writes
// each summary in plain words ("Looked up the data: 2027 costs for…"); `note` is its own short interim sentence.
// Bookkeeping (playbook loads, plan updates) is left out. Nothing here is invented or timed.
const LIVE_SKIP = /^(load_skill|todos?_|todo)/;
const clip = (t, n) => (t.length > n ? `${t.slice(0, n - 1).replace(/\s+\S*$/, '')}…` : t);
// Older Analyst builds wrote internal names into summaries; keep those plain too.
function plainLive(s, text) {
  if (s.tool === 'sql_describe') return 'Looked up what the data holds';
  if (s.tool === 'what_if' && /Sizer/i.test(text)) return 'Checked the math';
  if (s.tool === 'python_run' && /^Ran an analysis in Python/.test(text)) return 'Worked through the numbers';
  return text.replace(/^Queried the data:/, 'Looked up the data:').replace(/^Searched the strategy documents:/, 'Searched Hallmark’s strategy documents:');
}
export function liveSteps(steps) {
  const out = [];
  for (const s of steps || []) {
    if (!s || !s.tool || LIVE_SKIP.test(s.tool)) continue;
    const text = plainLive(s, String(s.summary || '').replace(/\s+/g, ' ').trim());
    if (!text) continue;
    const label = clip(text, s.tool === 'note' ? 140 : 110);
    const prev = out.at(-1);
    if (prev && prev.label === label) prev.n++;
    else out.push({ label, n: 1, note: s.tool === 'note' });
  }
  return out.map((x) => ({ text: x.n > 1 ? `${x.label} (${x.n} times)` : x.label, note: x.note }));
}

// Playbook loads are bookkeeping. Known ones get a plain description; the rest are left out, as are harness internals
// (todo lists and the like): only the Analyst's own tools are evidence.
const PLAYBOOKS = { 'keepsakes-data-map': 'Read the data map', 'insight-writing': 'Read the writing guide' };
const TOOLS = new Set(['sql_query', 'sql_describe', 'kb_retrieve', 'python_run', 'what_if', 'submit_proposal']);
function readable(s) {
  if (TOOLS.has(s.tool)) return { ...s, summary: plainSummary(s) };
  if (s.tool !== 'load_skill') return null;
  const name = String(s.summary || '').split(':').pop().trim();
  return PLAYBOOKS[name] ? { ...s, summary: PLAYBOOKS[name], ms: null } : null;
}

// Tool summaries name internal parts ("the deterministic Sizer: gap_to_peer on v_…"); say what happened instead.
function plainSummary(s) {
  const t = String(s.summary || '');
  const after = (t.split(': ').slice(1).join(': ') || '').trim();
  if (s.tool === 'what_if') return 'Worked out the size';
  if (s.tool === 'submit_proposal') return after ? `Sent for checking: ${checkResult(after)}` : 'Sent for checking';
  if (s.tool === 'sql_describe') return 'Looked up what a table holds';
  return t;
}

// The Analyst logs "<title> -> accept (lead) (note)"; testers see the outcome in words, without gate tags or notes.
const RESULTS = { accept: 'published', revise: 'sent back for changes', reject: 'turned down' };
const ACCEPTED = { lead: 'published, not proven yet', rediscovery: 'published under Already known' };
export function checkResult(text) {
  const m = String(text).match(/^(.*?)\s*->\s*(accept|revise|reject)\b(?:\s*\((discovery|lead|rediscovery)\))?.*$/s);
  if (!m) return text;
  const said = m[2] === 'accept' ? ACCEPTED[m[3]] || RESULTS.accept : RESULTS[m[2]];
  return `${m[1].replace(/[.\s]+$/, '')}. Result: ${said}`;
}

function step(s) {
  const bits = [];
  if (s.n_rows !== null && s.n_rows !== undefined) bits.push(plural(s.n_rows, 'row'));
  if (s.ms !== null && s.ms !== undefined && s.ms > 0) bits.push(s.ms >= 1000 ? `${(s.ms / 1000).toFixed(1)} s` : `${s.ms} ms`);
  const li = h('li', null, s.summary || s.tool || 'Step', bits.length ? h('span', { class: 'meta', text: bits.join(', ') }) : null);
  if (s.tool === 'sql_query' && s.detail) {
    const id = `q-${++uid}`;
    // These keep long lines and scroll sideways, so they take a focus stop for keyboard scrolling.
    const pre = h('pre', { id, hidden: true, tabindex: '0', 'aria-label': 'Query' }, h('code', { text: s.detail }));
    const btn = h('button', { class: 'linkbtn small', type: 'button', 'aria-expanded': 'false', 'aria-controls': id }, 'Show query', icon('i-chev'));
    btn.addEventListener('click', () => {
      const open = btn.getAttribute('aria-expanded') !== 'true';
      btn.setAttribute('aria-expanded', String(open));
      btn.firstChild.textContent = open ? 'Hide query' : 'Show query';
      pre.hidden = !open;
    });
    li.append(h('div', null, btn), pre);
  }
  return li;
}
