// Tiny DOM helpers. Text always goes in as text nodes, never as HTML.
export function h(tag, attrs, ...kids) {
  const el = document.createElement(tag);
  if (attrs) {
    for (const [k, v] of Object.entries(attrs)) {
      if (v === undefined || v === null || v === false) continue;
      if (k === 'class') el.className = v;
      else if (k === 'text') el.textContent = v;
      else if (k.startsWith('on') && typeof v === 'function') el.addEventListener(k.slice(2), v);
      else if (k in el && typeof v !== 'string') el[k] = v;
      else el.setAttribute(k, v === true ? '' : v);
    }
  }
  append(el, kids);
  return el;
}

function append(el, kids) {
  for (const k of kids.flat(Infinity)) {
    if (k === undefined || k === null || k === false) continue;
    el.append(k instanceof Node ? k : document.createTextNode(String(k)));
  }
}

const SVG = 'http://www.w3.org/2000/svg';
export function icon(id, extra) {
  const s = document.createElementNS(SVG, 'svg');
  s.setAttribute('class', 'i' + (extra ? ' ' + extra : ''));
  s.setAttribute('aria-hidden', 'true');
  s.setAttribute('focusable', 'false');
  const u = document.createElementNS(SVG, 'use');
  u.setAttribute('href', '#' + id);
  s.append(u);
  return s;
}

export function clear(el) { while (el.firstChild) el.firstChild.remove(); return el; }

export function announce(msg) {
  const r = document.getElementById('announce');
  r.textContent = '';
  setTimeout(() => { r.textContent = msg; }, 30);
}

export let currentTitle = '';
export function setTitle(part) { currentTitle = part || ''; document.title = part ? `${part} | Keepsake IQ` : 'Keepsake IQ'; }
