-- Pilot v15: "Who should look at this?" (after "Outside my expertise") takes several roles.
-- pilot.feedback.route_to now holds a comma-joined list of role ids, e.g. 'merchant,art_director'. Rows from before hold one
-- id, which reads the same as a one-item list. All five ids joined are 53 characters, over the old NVARCHAR(40): apply this
-- BEFORE deploying the app that sends lists, or a save naming four or five roles fails.
-- The feasibility answer is back to Agree / Disagree, plus Unsure (stored agree | disagree | unsure; r38 rows hold
-- harder | right | easier and are still read). These fit the NVARCHAR(16) from pilot_v14.
-- No new grants. Idempotent; safe to re-run.
IF COL_LENGTH('pilot.feedback', 'route_to') IS NOT NULL
   AND (SELECT max_length FROM sys.columns WHERE object_id = OBJECT_ID('pilot.feedback') AND name = 'route_to') < 200
    ALTER TABLE pilot.feedback ALTER COLUMN route_to NVARCHAR(100) NULL;  -- comma-joined role ids, or NULL
GO
