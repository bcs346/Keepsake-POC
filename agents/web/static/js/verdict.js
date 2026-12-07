// Verdict box (Form B + one-list layout, 12/3; panel fixes, 12/4): POST /api/feedback kind=verdict. Hosted by the
// item page; interface: verdictBox(d, { onSaved, knownFigure }) returns section#verdict. Calls, prompts and tags come from
// /api/config. Already-known items answer "[figure]. Does that match your records?" instead of the four calls (knownFigure is
// the page's own number, in words). When the item has a feasibility score (d.feasibility_score, 1-10), an optional
// "Proposed feasibility N/10" row asks Agree / Disagree / Unsure.
// Design notes and sources: agents/web/VERDICTS.md. Each call keeps its own draft (text, tags), so switching never carries
// one rationale into another. Every call, "Outside my expertise" included, saves only with Save verdict (WCAG 3.2.2).
import { api } from './api.js';
import { h, icon, clear, announce } from './dom.js';
import { clockTime } from './format.js';
import { state, getRole, roleLabel, roleFields, displayName } from './store.js';

let uid = 0;

// Feasibility answers: the stored value and its button label. Rows saved by r38 hold harder / right / easier.
const FEAS = [['agree', 'Agree'], ['disagree', 'Disagree'], ['unsure', 'Unsure']];
const FEAS_IDS = new Set(FEAS.map(([v]) => v));
const FEAS_OLD = { right: 'agree', harder: 'disagree', easier: 'disagree' };
// "Who should look at this?" can name several roles; stored comma-joined in route_to (pilot_v15). Old rows hold one id.
const routeList = (v) => (Array.isArray(v) ? v : String(v || '').split(',')).map((s) => s.trim()).filter(Boolean);
const OUTSIDE_LINE = 'You’re passing on this one. That’s useful too.';

export function verdictBox(d, { onSaved, knownFigure } = {}) {
  const cfg = state.config || {};
  const disps = cfg.dispositions || [];
  const id = `v-${++uid}`;
  const head = h('h2', { id: `${id}-h`, tabindex: '-1', text: 'Your verdict' });
  if (!disps.length) {
    return h('section', { class: 'section signoff', id: 'verdict', 'aria-labelledby': `${id}-h` }, head,
      h('p', { class: 'meta', text: 'Verdicts can’t be saved right now. Try reloading the page.' }));
  }
  const tagsCfg = cfg.issues || [];
  const exclusive = (cfg.issue_exclusive || []).map((p) => new Set(p));
  const routes = cfg.route_roles || [];
  const known = d.tag === 'rediscovery' || d.group === 'already_known';
  const calls = disps.filter((x) => !x.abstain && !!x.known_check === known);
  const score = Number.isInteger(d.feasibility_score) && d.feasibility_score >= 1 && d.feasibility_score <= 10 ? d.feasibility_score : null;
  const abstain = disps.find((x) => x.abstain);
  const label = (dispId) => (disps.find((x) => x.id === dispId) || {}).label || dispId;
  const mine = d.verdicts && d.verdicts.mine;
  const blank = () => ({ tags: new Set(), comment: '' });
  const drafts = {};
  let route = new Set(routeList(mine && mine.route_to));
  // The feasibility answer belongs to the item, not to a call, so it's one draft shared across calls. An r38 "About right"
  // reads as Agree; "Harder" or "Easier" as Disagree, with its note.
  const oldView = mine && mine.feasibility_view;
  const view0 = FEAS_IDS.has(oldView) ? oldView : FEAS_OLD[oldView] || null;
  let feas = { view: view0, note: view0 === 'disagree' ? (mine.feasibility_note || '') : '' };
  if (mine && mine.disposition) drafts[mine.disposition] = { tags: new Set(mine.issues || []), comment: mine.comment || '' };
  let current = null;
  // What was last saved, by the choice actually sent (not whatever is ticked now).
  let lastSaved = mine && mine.disposition ? mine.disposition : null;
  // Unsaved work survives leaving the page: one sessionStorage entry per item, cleared on save.
  const key = `ks.vdraft.${d.insight_id}`;
  const persist = () => {
    stash();
    const out = {};
    for (const [k, v] of Object.entries(drafts)) out[k] = { tags: [...v.tags], comment: v.comment };
    try { sessionStorage.setItem(key, JSON.stringify({ v: 'd', current, drafts: out, feas, route: [...route] })); } catch { /* storage full or blocked */ }
  };
  let restored = null;
  try { restored = JSON.parse(sessionStorage.getItem(key) || 'null'); } catch { restored = null; }
  if (restored && !['b', 'c', 'd'].includes(restored.v)) restored = null;  // a draft from the 12/2 form: its fields no longer exist
  if (restored && restored.drafts) {
    for (const [k, v] of Object.entries(restored.drafts)) drafts[k] = { tags: new Set(v.tags || []), comment: v.comment || '' };
    const rv = restored.feas && (FEAS_IDS.has(restored.feas.view) ? restored.feas.view : FEAS_OLD[restored.feas.view]);
    if (rv) feas = { view: rv, note: rv === 'disagree' ? (restored.feas.note || '') : '' };
    if (restored.route) route = new Set(routeList(restored.route));
  }

  // 1. The call. Nothing is preselected: a default anchors the answer. "Outside my expertise" sits apart from the four.
  const tile = (x) => h('label', { class: 'tile' }, h('input', { type: 'radio', name: `${id}-disp`, value: x.id }), h('span', { text: x.label }));
  const tiles = calls.map(tile);
  const outsideTile = abstain ? tile(abstain) : null;
  if (outsideTile) outsideTile.classList.add('quiet');
  const radios = () => [...tiles, ...(outsideTile ? [outsideTile] : [])].map((l) => l.querySelector('input'));
  const consequence = h('p', { class: 'meta consequence', 'aria-live': 'polite' });

  // 2. The box: one neutral question per call, required on the four calls.
  const whyLabelText = h('span');
  const whyNeed = h('span', { class: 'meta' });
  const whyHint = h('p', { class: 'meta v-hint', id: `${id}-why-hint`, text: 'A sentence or two is enough.' });
  const why = h('textarea', { id: `${id}-why`, rows: '3', maxlength: '8000', 'aria-describedby': `${id}-why-hint ${id}-why-err` });
  // The "empty box" error sits right under the box it's about (usability test, 12/3).
  const whyErr = h('p', { class: 'field-error', id: `${id}-why-err`, hidden: true }, icon('i-error'), h('span', { text: 'Add a few words here first.' }));
  const whyField = h('div', { class: 'v-field' },
    h('label', { for: `${id}-why` }, whyLabelText, ' ', whyNeed), whyHint, why, whyErr);
  // 3. Tags, optional, after the box so they don't steer what people write.
  const tagsBox = h('div', { class: 'chips' });
  const tagsField = h('fieldset', { class: 'v-field' },
    h('legend', null, 'Do any of these apply? ', h('span', { class: 'meta', text: '(optional)' })), tagsBox);
  // 4. Feasibility (optional, only when the item has a score): three equal answers, nothing preselected. Disagree opens an
  // optional note without moving focus, so no answer costs more than another.
  const feasBox = h('div', { class: 'chips feas-3', role: 'group', 'aria-label': `Proposed feasibility ${score}/10` });
  const feasNote = h('textarea', { id: `${id}-feas`, rows: '2', maxlength: String(cfg.feasibility_note_max || 1000) });
  const feasNoteField = h('div', { class: 'v-field', hidden: true },
    h('label', { for: `${id}-feas` }, 'What would you put it at, and why? ', h('span', { class: 'meta', text: '(optional)' })), feasNote);
  // The reason behind the score, so testers can judge it (page usability pass, 12/3). Tolerates a reason that already says "Why N/10:".
  const reason = typeof d.feasibility_reason === 'string' ? d.feasibility_reason.trim().replace(/^why\s+\d+\s*\/\s*10\s*:\s*/i, '') : '';
  const feasField = score ? h('fieldset', { class: 'v-field feas' },
    h('legend', null, `Proposed feasibility ${score}/10 `, h('span', { class: 'meta', text: '(optional)' })),
    reason ? h('p', { class: 'meta feas-why', text: `Why ${score}/10: ${reason}` }) : null,
    feasBox, feasNoteField) : null;
  const drawFeas = () => {
    if (!feasField) return;
    clear(feasBox).append(...FEAS.map(([v, text]) => chip(v, text, feas.view === v, (b) => {
      feas.view = b.getAttribute('aria-pressed') === 'true' ? null : v;
      drawFeas();
      const focusBack = feasBox.querySelector(`[data-id="${v}"]`);
      if (focusBack) focusBack.focus();
      edited();
    })));
    feasNoteField.hidden = feas.view !== 'disagree';
    feasNote.value = feas.note;
  };
  feasNote.addEventListener('input', () => { feas.note = feasNote.value; edited(); });
  const details = h('div', { class: 'v-details', hidden: true }, whyField);
  // The optional parts fold into one closed line, so Save sits right under the required note (Option 2, 12/3).
  const more = h('details', { class: 'v-more', hidden: true },
    h('summary', null, h('span', { text: 'Optional details' }), icon('i-chev')),
    tagsField, feasField);

  // Outside my expertise: picked like the others and saved with Save verdict; an optional "Who should look at this?".
  const routeBox = h('div', { class: 'chips' });
  const outsidePanel = h('div', { class: 'v-details', hidden: true },
    h('fieldset', { class: 'v-field' }, h('legend', null, 'Who should look at this? ', h('span', { class: 'meta', text: '(optional)' })), routeBox));

  const err = h('p', { class: 'field-error', hidden: true }, icon('i-error'), h('span'));
  const save = h('button', { class: 'btn primary', type: 'submit', text: mine ? 'Update verdict' : 'Save verdict' });
  const status = h('p', { class: 'meta', role: 'status' });
  // Unsaved work reads amber, never the green of a save.
  const say = (text, unsaved) => { status.textContent = text; status.classList.toggle('unsaved', !!unsaved); };
  const today = new Date().toLocaleDateString('en-US', { weekday: 'short', month: 'short', day: 'numeric' });
  const sig = h('p', { class: 'meta signature', text: `Signed as ${displayName(state.me)}${getRole() ? `, ${roleLabel(getRole())}` : ''}. ${today}.` });

  const pressed = (box) => [...box.querySelectorAll('[aria-pressed=true]')].map((b) => b.dataset.id);
  const stash = () => {
    if (!current || current === (abstain && abstain.id)) return;
    drafts[current] = { tags: new Set(pressed(tagsBox)), comment: why.value };
  };
  const chip = (cid, text, on, onClick) => {
    const b = h('button', { class: 'chip', type: 'button', 'aria-pressed': String(on), 'data-id': cid }, icon('i-check'), h('span', { text }));
    b.addEventListener('click', () => onClick(b));
    return b;
  };

  // Any change after a save (or while one is in flight) says so, so an edit never looks saved.
  let saving = null, changedInFlight = false;
  const edited = () => {
    persist();
    if (saving) { changedInFlight = true; return; }
    if (lastSaved) say(`Unsaved changes. Last saved: ${label(lastSaved)}.`, true);
  };

  drawFeas();

  const show = (dispId) => {
    stash();
    current = dispId;
    const x = disps.find((y) => y.id === dispId);
    err.hidden = true;
    whyErr.hidden = true;
    why.removeAttribute('aria-invalid');
    save.hidden = false;
    if (x.abstain) {
      consequence.textContent = OUTSIDE_LINE;
      details.hidden = true;
      more.hidden = true;
      outsidePanel.hidden = false;
      // Several roles can be picked; each chip toggles on its own.
      clear(routeBox).append(...routes.map((r) => chip(r.id, r.label, route.has(r.id), (b) => {
        const on = b.getAttribute('aria-pressed') !== 'true';
        b.setAttribute('aria-pressed', String(on));
        if (on) route.add(r.id); else route.delete(r.id);
        edited();
      })));
      return;
    }
    const dr = drafts[dispId] || blank();
    consequence.textContent = '';
    outsidePanel.hidden = true;
    whyLabelText.textContent = (!knownFigure && x.id === 'known_no') ? 'What’s different from what your team knows?'
      : (x.why_prompt || 'What’s the main reason for your choice?');
    whyNeed.textContent = x.why_required ? '(required)' : '(optional)';
    whyHint.hidden = !x.why_required;
    why.required = !!x.why_required;
    why.value = dr.comment;
    clear(tagsBox).append(...tagsCfg.map((t) => chip(t.id, t.label, dr.tags.has(t.id), (b) => {
      const on = b.getAttribute('aria-pressed') !== 'true';
      b.setAttribute('aria-pressed', String(on));
      // "Hurts" and "Safe for" design and collector value rule each other out.
      if (on) exclusive.filter((s) => s.has(t.id)).forEach((s) => tagsBox.querySelectorAll('[aria-pressed=true]').forEach((o) => {
        if (o !== b && s.has(o.dataset.id)) o.setAttribute('aria-pressed', 'false');
      }));
      edited();
    })));
    tagsField.hidden = !(x.ask_issues && tagsCfg.length);
    details.hidden = false;
    more.hidden = tagsField.hidden && !feasField;
    // A draft that already has tags or a feasibility answer opens the fold, so nothing picked is out of sight.
    if (dr.tags.size || feas.view) more.open = true;
  };

  const fail = (msg, focusEl) => {
    err.lastChild.textContent = msg;
    err.hidden = false;
    if (focusEl) focusEl.focus();
  };

  async function submit() {
    err.hidden = true;
    if (!current) { fail('Pick one of the options first.', radios()[0]); return; }
    const sent = current;  // the choice this save sends, whatever is ticked by the time it lands
    const x = disps.find((y) => y.id === sent);
    stash();
    const comment = x.abstain ? '' : why.value.trim();
    if (x.why_required && !comment) {
      why.setAttribute('aria-invalid', 'true');
      whyErr.hidden = false;
      why.focus();
      why.scrollIntoView({ block: 'center', behavior: 'smooth' });
      return;
    }
    const tags = x.ask_issues ? [...(drafts[sent] || blank()).tags].filter((t) => tagsCfg.some((c) => c.id === t)) : [];
    const fv = score && !x.abstain && FEAS_IDS.has(feas.view) ? feas.view : null;
    const picked = routes.filter((r) => route.has(r.id)).map((r) => r.id);
    const body = {
      kind: 'verdict', insight_id: d.insight_id, ...roleFields(), disposition: sent, comment: comment || null, issues: tags,
      route_to: x.abstain && picked.length ? picked : null,
      ...(fv ? { feasibility_view: fv, feasibility_shown: score,
        feasibility_note: fv === 'disagree' ? (feas.note.trim() || null) : null } : {}),
      page: `/insights/${d.insight_id}`, app_version: state.config && state.config.app_version ? `d7+${state.config.app_version}` : 'd7' };
    save.setAttribute('aria-busy', 'true'); save.textContent = 'Saving…';
    changedInFlight = false;
    const mySave = saving = api('/api/feedback', { method: 'POST', body });
    try {
      const res = await mySave;
      if (saving !== mySave) return;
      const saved = { feedback_id: res.feedback_id, disposition: sent, reasons: [], comment, issues: tags,
        route_to: body.route_to ? body.route_to.join(',') : null, feasibility_view: body.feasibility_view || null, feasibility_note: body.feasibility_note || null,
        feasibility_shown: body.feasibility_shown || null, created_at: res.created_at };
      d.verdicts = { ...(d.verdicts || {}), mine: saved };
      lastSaved = sent;
      if (onSaved) onSaved(saved);
      const who = x.abstain && picked.length ? ` Suggested: ${picked.map((p) => (routes.find((r) => r.id === p) || {}).label || p).join(', ')}.` : '';
      if (changedInFlight || current !== sent) say(`Unsaved changes. Last saved: ${x.label}.`, true);
      else {
        try { sessionStorage.removeItem(key); } catch { /* ignore */ }
        say(`Saved at ${clockTime()}: ${x.label}.${who}`);
      }
      announce(`Verdict saved: ${x.label}.`);
    } catch (ex) {
      if (saving !== mySave) return;
      fail(`Couldn’t save it. ${ex.message} Your choices are still here.`);
    } finally {
      if (saving === mySave) {
        saving = null;
        save.removeAttribute('aria-busy');
        save.textContent = d.verdicts && d.verdicts.mine ? 'Update verdict' : 'Save verdict';
      }
    }
  }

  // Picking a choice never saves (an arrow key moves between radios): Save verdict does, for every choice.
  radios().forEach((inp) => inp.addEventListener('change', (e) => { show(e.target.value); edited(); }));
  why.addEventListener('input', () => { err.hidden = true; whyErr.hidden = true; why.removeAttribute('aria-invalid'); edited(); });

  // Already known: ask about the page's own number, in words. With no single number there's nothing to check it against.
  const knownLegend = knownFigure ? `${knownFigure} Does that match your records?` : 'Does this match what your team already knows?';
  const form = h('form', { novalidate: true },
    h('fieldset', { class: 'v-field' }, h('legend', { text: known ? knownLegend : 'What should happen with it?' }),
      h('div', { class: 'tiles' }, tiles),
      outsideTile ? h('div', { class: 'tiles abstain' }, outsideTile) : null),
    consequence, details, more, outsidePanel, err,
    h('div', { class: 'v-sign' }, h('div', null, sig), save),
    status);
  form.addEventListener('submit', (e) => { e.preventDefault(); submit(); });

  const pick = (dispId) => {
    radios().forEach((inp) => { inp.checked = inp.value === dispId; });
    show(dispId);
  };
  if (mine && mine.disposition && disps.some((x) => x.id === mine.disposition)) {
    // A call from before the redesign (e.g. "Already known" on an already-known item) isn't on offer here: just say it.
    if (calls.some((x) => x.id === mine.disposition) || (abstain && abstain.id === mine.disposition)) pick(mine.disposition);
    say(`You said: ${label(mine.disposition)}${mine.created_at ? `, ${new Date(mine.created_at).toLocaleDateString('en-US', { month: 'short', day: 'numeric' })}` : ''}. Change it any time.`);
  }
  // A restored draft wins over the saved verdict: it's newer. current=null first, so show() doesn't overwrite it.
  const restorable = (x) => calls.some((c) => c.id === x) || (abstain && abstain.id === x);
  if (restored && restored.current && restorable(restored.current)) {
    current = null;
    pick(restored.current);
    say(lastSaved ? `Unsaved changes. Last saved: ${label(lastSaved)}.` : 'Your unsaved verdict is back. Save it when you’re ready.', true);
  }

  return h('section', { class: 'section signoff', id: 'verdict', 'aria-labelledby': `${id}-h` },
    head, h('p', { class: 'meta', text: known ? 'Check whether this matches what your team tracks.'
      : 'Give us your read on this one.' }), form);
}
