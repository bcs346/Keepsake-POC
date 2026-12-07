-- Pilot v14 (12/4): the feasibility question is now "Harder than this / About right / Easier than this"
-- instead of Agree / Disagree, so an answer says which way the score is off. pilot.feedback.feasibility_view holds
-- harder | right | easier (new) or agree | disagree (rows from 12/3, still read as written). The note (feasibility_note) goes
-- with harder, easier or the old disagree. The values fit the old NVARCHAR(10); this widens it so a longer id never truncates.
-- No new grants. Idempotent; safe to re-run.
IF COL_LENGTH('pilot.feedback', 'feasibility_view') IS NOT NULL
   AND (SELECT max_length FROM sys.columns WHERE object_id = OBJECT_ID('pilot.feedback') AND name = 'feasibility_view') < 32
    ALTER TABLE pilot.feedback ALTER COLUMN feasibility_view NVARCHAR(16) NULL;  -- harder | right | easier | agree | disagree | NULL
GO
