// Markdown-lite for Analyst answers: paragraphs, lists, pipe tables, ### headings, **bold**, `code`.
// Builds DOM nodes from text; never parses HTML.
import { h } from './dom.js';
import { scrollCue } from './rows.js';

export function renderAnswer(text) {
  const root = h('div', { class: 'answer' });
  const blocks = String(text || '').replace(/\r\n/g, '\n').split(/\n{2,}/);
  for (const raw of blocks) {
    const block = raw.trim();
    if (!block) continue;
    const lines = block.split('\n');
    if (lines.every((l) => /^\s*[-*•]\s+/.test(l))) {
      root.append(h('ul', null, lines.map((l) => h('li', null, inline(l.replace(/^\s*[-*•]\s+/, ''))))));
    } else if (lines.every((l) => /^\s*\d+[.)]\s+/.test(l))) {
      root.append(h('ol', null, lines.map((l) => h('li', null, inline(l.replace(/^\s*\d+[.)]\s+/, ''))))));
    } else if (lines.length >= 2 && /\|/.test(lines[0]) && /^\s*\|?\s*:?-{2,}/.test(lines[1])) {
      root.append(table(lines));
    } else if (/^#{1,6}\s+/.test(lines[0]) && lines.length === 1) {
      root.append(h('h3', null, inline(lines[0].replace(/^#{1,6}\s+/, ''))));
    } else {
      const p = h('p');
      lines.forEach((l, i) => { if (i) p.append(h('br')); p.append(...inline(l.replace(/^#{1,6}\s+/, ''))); });
      root.append(p);
    }
  }
  return root;
}

function cells(line) {
  return line.trim().replace(/^\|/, '').replace(/\|$/, '').split('|').map((c) => c.trim());
}

function table(lines) {
  const head = cells(lines[0]);
  const body = lines.slice(2).filter((l) => l.includes('|')).map(cells);
  const numeric = head.map((_, i) => body.length > 0 && body.every((r) => /^[\s$~≈+\-−(]*[\d.,]+\s*(%|K|M|pts?)?\)?$/.test(r[i] || '')));
  const thead = h('thead', null, h('tr', null, head.map((c, i) => h('th', { scope: 'col', style: numeric[i] ? 'text-align:right' : null }, inline(c)))));
  const tbody = h('tbody', null, body.map((r) => h('tr', null, head.map((_, i) => h('td', { style: numeric[i] ? 'text-align:right' : null }, inline(r[i] || ''))))));
  const wrap = h('div', { class: 't-wrap scroll', role: 'region', 'aria-label': 'Table in the answer', tabindex: '0' }, h('table', null, thead, tbody));
  scrollCue(wrap);
  return wrap;
}

function inline(s) {
  const out = [];
  // **bold**, `code`, *em* and _em_. Emphasis needs non-space edges and no word character outside, so "5 * 3" and snake_case stay as text.
  const re = /(\*\*[^*]+\*\*|`[^`]+`|(?<![\w*])\*(?!\s)[^*\n]+?(?<!\s)\*(?![\w*])|(?<![\w_])_(?!\s)[^_\n]+?(?<!\s)_(?![\w_]))/g;
  let last = 0, m;
  while ((m = re.exec(s))) {
    if (m.index > last) out.push(s.slice(last, m.index));
    const t = m[0];
    out.push(t.startsWith('**') ? h('strong', { text: t.slice(2, -2) }) : t.startsWith('`') ? h('code', { text: t.slice(1, -1) }) : h('em', { text: t.slice(1, -1) }));
    last = m.index + t.length;
  }
  if (last < s.length) out.push(s.slice(last));
  return out;
}
