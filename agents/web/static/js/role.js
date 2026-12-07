// Role pick on first sign-in (and "Change your role"). Options come from GET /api/config; stored in localStorage.
// "Other" opens a short text box for the tester's own words (sent as role_other).
import { h, icon, clear, setTitle } from './dom.js';
import { state, getRole, getRoleOther, setRole } from './store.js';

export function renderRole(view, { first, onDone }) {
  setTitle(first ? 'Pick your role' : 'Change your role');
  clear(view);
  const current = getRole() || (state.me && state.me.role_hint) || null;
  const currentOther = getRoleOther() || (state.me && state.me.role_other_hint) || '';
  const max = (state.config && state.config.role_other_max) || 60;
  const errText = h('span');
  const err = h('p', { class: 'field-error', id: 'role-err', hidden: true }, icon('i-error'), errText);
  const other = h('input', { type: 'text', id: 'role-other', maxlength: String(max), autocomplete: 'organization-title',
    value: currentOther, 'aria-describedby': 'role-err' });
  const otherField = h('div', { class: 'role-other', hidden: current !== 'other' },
    h('label', { for: 'role-other', text: 'Your role' }), other);
  const fs = h('fieldset', { class: 'roles', 'aria-describedby': 'role-err' },
    h('legend', { text: 'Which best describes your work on Keepsake?' }),
    state.config.roles.map((r) => h('label', null,
      h('input', { type: 'radio', name: 'role', value: r.id, checked: r.id === current }), r.label)),
    otherField);
  fs.addEventListener('change', (e) => {
    if (e.target.name !== 'role') return;
    otherField.hidden = e.target.value !== 'other';
    err.hidden = true;
    other.removeAttribute('aria-invalid');
    if (!otherField.hidden) other.focus();
  });
  other.addEventListener('input', () => { err.hidden = true; other.removeAttribute('aria-invalid'); });
  const form = h('form', { class: 'role', novalidate: true },
    h('h1', { class: 'view-h', tabindex: '-1', text: first ? 'Pick your role' : 'Change your role' }),
    h('p', { text: 'We save it with your feedback. The AI never sees it.' }),
    fs, err,
    h('div', { class: 'acts' },
      h('button', { class: 'btn primary', type: 'submit', text: first ? 'Continue' : 'Save role' }),
      first ? null : h('a', { class: 'btn quiet', href: '#/feed', text: 'Cancel' })));
  form.addEventListener('submit', (e) => {
    e.preventDefault();
    const pick = form.querySelector('input[name="role"]:checked');
    if (!pick) {
      errText.textContent = 'Pick the role closest to your work.';
      err.hidden = false; form.querySelector('input[name="role"]').focus(); return;
    }
    const words = other.value.replace(/\s+/g, ' ').trim();
    if (pick.value === 'other' && !words) {
      errText.textContent = 'Type your role, for example “Licensing”.';
      err.hidden = false; other.setAttribute('aria-invalid', 'true'); other.focus(); return;
    }
    setRole(pick.value, pick.value === 'other' ? words : null);
    onDone();
  });
  view.append(form);
}