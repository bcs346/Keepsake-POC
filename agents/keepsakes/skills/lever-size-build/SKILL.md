---
name: lever-size-build
description: Playbook for ornament size and build spec (volume, weight, injection parts, assembly) versus cost at the same price, on the v_deco_build_explorer claim view (PLM dimensions + H.K. deco-steps log + booked tracker $). Use when hunting whether bigger or more complex builds earn their tooling, resin, deco and packaging cost for the 2028 line.
---

# Lever: size and build spec (act on 2028+)

Gary's levers include "size / box count (~20 sizes)". The 12/02 data adds what was missing: PLM width / height / depth,
weight and volume per SKU, and the quote's injection parts, molds, assembly steps and molding / packaging lines. All of it
sits next to booked $ in `v_deco_build_explorer` (2025-26). Size and spec are fixed at concept, so act_year is 2028.

## First reads (exploratory; licensed non-magic plastic at $20-30)
| volume band | 2026 SKUs | COS | fixed / unit | variable / unit | revenue / unit | parts | 2025 ST |
|---|---:|---:|---:|---:|---:|---:|---:|
| < 15 in3 | 54 | ~25% | ~$0.88 | ~$2.15 | ~$12.2 | ~13 | ~82% |
| 15-30 in3 | 43 | ~30% | ~$1.30 | ~$2.51 | ~$12.9 | ~13 | ~84% |
| 30+ in3 | 20 | ~32% | ~$1.65 | ~$2.77 | ~$13.6 | ~12 | ~80% |

Parts stay flat while weight roughly doubles (1.1 -> 2.1 oz): bigger sculpts cost more tooling, resin and packaging at about
the same price. Same direction in 2025. Non-licensed $20-30 shows it too but with fewer large SKUs.

## Open hypotheses (confirm, size or kill)
- **SB1 Size within a price band (H8).** Does a cohort's volume push COS above same-band peers at the same parts count?
  Size with `gap_to_peer` (measure `cos`, or `fixed_per_unit` and `variable_per_unit` as two separate numbers) on
  `v_deco_build_explorer`: cohort `volume_band in ('15-30','30-60','60+')`, peer `volume_band in ('<8','8-15')`, same price_band,
  licensed_flag, magic_flag, material, and parts_band if the balance table shows a parts gap. Mechanism lines:
  `molding_per_unit` (resin), `pkg_per_unit` (box), `mold_per_unit` (tooling). Action: a 2028 size guideline per price band.
- **SB2 Parts count.** Do 16+ part builds at the same price and volume cost more than they sell? Mold and molding scale
  with parts; check `mold_per_unit` and `molding_per_unit` by parts_band within one price band.
- **SB3 Assembly.** Killed on volume: Minimax (~$0.97/pc, ~34 steps) has only 8 SKUs in 2026 and is mostly metal; FF is
  ~$0.23/pc, Mona ~$0.27. Don't spend calls on it unless a 2028 plan moves volume to Minimax.

## Confounders (state them; the reviewer checks)
- Licensor scale and proportion rules: licensed sculpts may have to be a given size (`licensed_note`).
- Multi-piece sets, tabletop pieces and premium figurines in the band: check top SKUs and split if 1-2 carry the $.
- Heft and size are part of perceived value: show 2025 full-season sell-through for both groups (2026 is partial).
- Bad PLM dimensions: use the view's `volume_in3` / `volume_band` (rows in mm are NULL), never raw fact_plm_line volume.
- Series: a new edition must match its series' size; say how many series SKUs are in the cohort (p_series).
- Don't add a size gap to a published vendor gap on the same SKUs (check overlap with `pilot.insights`).

## Good verify_check
"Engineering resize study on the N named 2028 $20-30 licensed concepts above 15 in3: mold, resin and box quotes at the
current size and at the band median, with licensor scale approval." Not "ask vendors".
