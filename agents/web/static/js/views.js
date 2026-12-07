// Shared view pieces: inline error with a retry, full-page notices.
import { h, icon } from './dom.js';

export function errorBlock(message, retry, retryLabel = 'Try again') {
  return h('div', null,
    h('div', { class: 'notice error', role: 'alert' }, icon('i-error'), h('p', { text: message })),
    retry ? h('div', { class: 'acts' }, h('button', { class: 'btn', type: 'button', onclick: retry, text: retryLabel })) : null);
}

export function pageNotice(view, title, message, action) {
  view.replaceChildren(h('div', { class: 'empty' },
    h('h1', { class: 'view-h', tabindex: '-1', style: 'font:var(--text-title);margin:0 0 var(--s-2)', text: title }),
    h('p', { text: message }),
    action ? h('div', { class: 'acts' }, action) : null));
}
