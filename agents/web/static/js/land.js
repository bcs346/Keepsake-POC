// Land-on links (DESIGN.md "Evidence links"): open the target disclosure, scroll to it, focus its summary.
// From inside the narrow-screen Ask sheet, the sheet closes first and inert clears.
import { closeSheet, isExpanded, setExpanded } from './dock.js';

export function openTarget(id, fromEl) {
  const target = document.getElementById(id);
  if (!target) return false;
  if (fromEl && fromEl.closest && fromEl.closest('#dock')) closeSheet(false);
  // From the expanded chat, a link to the page ("Open the SKU rows") puts the page back beside the chat first,
  // and an open verdict panel (over the page) steps aside so the target is in view.
  if (target.closest('#view')) {
    if (isExpanded()) setExpanded(false);
    const vp = document.getElementById('v-panel');
    if (vp && vp.open) vp.dispatchEvent(new CustomEvent('ks-dismiss'));
  }
  // A target inside a closed panel (the verdict panel): the panel opens itself and focuses its heading.
  const dlg = target.closest('dialog');
  if (dlg && !dlg.open) { dlg.dispatchEvent(new CustomEvent('ks-open')); return true; }
  if (target.tagName === 'DETAILS') target.open = true;
  // A section inside a closed row ("Check the numbers", "How the AI got here") opens the row too.
  for (let p = target.parentElement && target.parentElement.closest('details'); p; p = p.parentElement && p.parentElement.closest('details')) p.open = true;
  // Scroll only the content pane: scrollIntoView also nudged the document on phones, hiding the top bar.
  const pane = target.closest('.pane');
  if (pane) pane.scrollTop += target.getBoundingClientRect().top - pane.getBoundingClientRect().top - 16;
  else target.scrollIntoView({ block: 'start' });
  // Sections land on their heading, which has a visible focus ring.
  const focusEl = target.tagName === 'DETAILS' ? target.querySelector('summary') : target.querySelector('h2[tabindex]') || target;
  if (focusEl.tabIndex < 0 && focusEl.tagName !== 'SUMMARY') focusEl.setAttribute('tabindex', '-1');
  focusEl.focus({ preventScroll: true });
  return true;
}

// Any element with data-open="<id>" inside root becomes a land-on link.
export function wireLandOn(root) {
  root.addEventListener('click', (e) => {
    const a = e.target.closest('[data-open]');
    if (!a || !root.contains(a)) return;
    if (openTarget(a.getAttribute('data-open'), a)) e.preventDefault();
  });
}
