// App feedback: POST /api/feedback kind=app. Lives in the dock, never a modal.
import { api } from './api.js';
import { h, icon, clear, announce } from './dom.js';
import { clockTime } from './format.js';
import { state, roleFields } from './store.js';

let pane, form, text, pageBox, pageLabel, err, done, support;

export function buildFeedbackPane() {
  text = h('textarea', { id: 'fb-text', name: 'comment', rows: '6', maxlength: '8000', 'aria-describedby': 'fb-err', required: true });
  pageBox = h('input', { type: 'checkbox', id: 'fb-page', checked: true });
  pageLabel = h('span');
  err = h('p', { class: 'field-error', id: 'fb-err', hidden: true }, icon('i-error'), h('span', { text: 'Tell us what happened first.' }));
  const send = h('button', { class: 'btn primary', type: 'submit', text: 'Send to the pilot team' });
  form = h('form', { novalidate: true },
    h('label', { for: 'fb-text' }, h('span', { text: 'What happened?' }), text),
    err,
    h('label', { class: 'check', for: 'fb-page' }, pageBox, pageLabel),
    send);
  done = h('div', { hidden: true });
  support = supportLine();
  form.addEventListener('submit', async (e) => {
    e.preventDefault();
    const comment = text.value.trim();
    if (!comment) { err.hidden = false; text.setAttribute('aria-invalid', 'true'); text.focus(); return; }
    send.setAttribute('aria-busy', 'true'); send.textContent = 'Sending…';
    try {
      await api('/api/feedback', { method: 'POST', body: {
        kind: 'app', comment, ...roleFields(), page: pageBox.checked ? (location.hash || '#/feed') : null,
        app_version: state.config && state.config.app_version ? `d2+${state.config.app_version}` : 'd2' } });
      text.value = '';
      form.hidden = true;
      clear(done).append(
        h('div', { class: 'notice ok', role: 'status' }, icon('i-check'), h('p', { text: `Sent to the pilot team at ${clockTime()}.` })),
        h('div', { class: 'acts' }, h('button', { class: 'linkbtn', type: 'button', text: 'Write another', onclick: () => { done.hidden = true; form.hidden = false; text.focus(); } })));
      done.hidden = false;
      announce('Feedback sent.');
    } catch (ex) {
      clear(err).append(icon('i-error'), h('span', { text: `Couldn’t send it. ${ex.message} Your note is still here.` }));
      err.hidden = false;
    }
    send.removeAttribute('aria-busy'); send.textContent = 'Send to the pilot team';
  });
  text.addEventListener('input', () => { err.hidden = true; text.removeAttribute('aria-invalid'); });
  pane = h('div', { class: 'fb-panel' }, form, done, support);
  return pane;
}

// Labels use the page's title, never the raw route. The route still goes into `page` for triage.
export function syncFeedbackPage(title) {
  if (!pageLabel) return;
  pageLabel.textContent = title ? `Include the page I’m on: ${title}` : 'Include the page I’m on';
}

// "Phone a friend" from /api/config support: the pilot's Teams channel (KS_SUPPORT_TEAMS; a neutral name until it's set).
function supportLine() {
  const s = (state.config && state.config.support) || {};
  const name = s.teams ? `the ${s.teams} channel` : 'the pilot’s Teams channel';
  const url = /^https:\/\//.test(s.teams_url || '') ? s.teams_url : null;
  return h('div', { class: 'support' },
    h('p', { class: 'meta' }, `${s.note || 'Questions or something broken?'} Post in `,
      url ? h('a', { href: url, target: '_blank', rel: 'noopener', text: name }) : name,
      s.teams ? ' on Teams.' : '.'));
}

export function focusFeedback() { if (!form.hidden) text.focus(); }
