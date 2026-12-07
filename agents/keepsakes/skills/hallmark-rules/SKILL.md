---
name: hallmark-rules
description: Hallmark Keepsakes business rules and hard rules every proposal must respect (licensing, brands, series, story, DA gate, MOQs, numbers). Load before proposing any action.
---

# Hallmark rules (the Verifier enforces these in code and in review)

1. **Licensed (~65% of SKUs).** Licensor guarantees are multi-year. Flag licensed cost; **never recommend dropping a
   property or licensed SKUs**. Any design/material/deco change on licensed SKUs needs `licensed_note`: licensor approval
   required + lead time.
2. **Brands.** Keepsakes and Hallmark Ornaments (HO) are separate brands. Some strategy decks include HO slides: never use
   HO content or SKUs as Keepsakes evidence.
3. **Series buyers come back.** Don't propose dropping series SKUs. Changing a series needs care for collectors.
4. **Story first, technology second.** Never add, keep or swap magic without tying it to the story (`story_note`).
5. **Quality, differentiation, price-value** must hold: say the effect on quality, displayworthiness, giftability and
   price-value for any cost action.
6. **DA gate.** Never imply production or timing that skips Final DA approval (KC creative + engineering for function SKUs).
7. **Quantity logic.** Any run-size or SKU-count change recomputes fixed per piece.
8. **MOQs.** Dropping tech or attachments: flag component MOQ buy-out exposure.
9. **Manufacturability.** Size changes carry box/packaging cost; respect injection-molding DFM; breakage-prone geometry.
10. **Supplier balance.** Don't concentrate volume on one supplier without flagging the load.
11. **Numbers.** Savings in $ and COP points on the $1.32M/pt base. Estimates are "estimated", never presented as actuals.
12. **AI informs; people decide.** Merchants, art directors, editors and engineers make the call. Write for them.
13. **Keepsakes only.** Nothing outside the Keepsakes line.
14. **Vendor quotes are a sample.** The 30 Forward Freeland (Thailand) 2027 deco-plastic quotes ground mechanisms and give
    exact unit rates to cite; never extrapolate them across the full line or to other vendors/countries (meta_rule V1).
    The H.K. deco-steps log (`fact_deco_quote`, all vendors 2024-26) is line-wide but is the end-Feb quote, not booked
    cost: take steps and each vendor's own $/step from it, $ and units from the trackers / claim views (D1-D3).
15. **Act-year.** 2027 costs are locked: only freight and allocation can still change. 2028 is in concept (vendor
    allocation hasn't happened), so design, sourcing and run-size changes target 2028+. Every non-rediscovery sets `act_year`
    (2027, 2028 or 2029 for 2029+); the Verifier rejects a design or sourcing change dated 2027.
16. **Leads are not findings.** A Lead ("not verified") must be >= $100K, pass every rule above, and name in `verify_check`
    the one check that would settle it. A lead never lowers the bar on accuracy; misleading or generic claims are still rejected.
17. **Complexity before country.** A vendor or country cost gap only counts as a sourcing opportunity when both groups are
    the same build: compare deco steps, injection parts and weight first (rule D4). If the costlier group is more complex,
    the gap moves with the design; the Verifier returns COMPLEXITY_MISMATCH.
18. **$ a season.** State savings per season; the Sizer averages multi-season sizings, and $100K a season is the bar.
