-- Pilot v6 (12/3): a plain-English summary for each insight, shown under the size on the detail page ("In short").
-- Two short sentences an average reader gets in one pass; its dollar sizes must be within 3% of the Sizer's per-season
-- figure or total (the BFF checks this, api/insights.py plain_check). NULL = the page falls back to the claim.
-- Written by the Verifier's store step for new insights, backfilled for Drop 1 by agents/scripts/backfill_plain_text.py.
-- Idempotent; safe to re-run.
IF COL_LENGTH('pilot.insights', 'plain_summary') IS NULL
ALTER TABLE pilot.insights ADD plain_summary NVARCHAR(1000) NULL;
GO
