-- Pilot v8 (12/3): a one-line "What to do" for each discovery and lead, shown as the first line of "What to do" on the
-- detail page, with the full action text folded under it. One plain sentence an average reader can act on (who, when,
-- what). NULL = the page shows the full action text as before. Written by the Verifier's store step for new insights,
-- backfilled for Drop 1 by agents/scripts/backfill_plain_text.py. Idempotent; safe to re-run.
IF COL_LENGTH('pilot.insights', 'plain_action') IS NULL
ALTER TABLE pilot.insights ADD plain_action NVARCHAR(200) NULL;
GO
