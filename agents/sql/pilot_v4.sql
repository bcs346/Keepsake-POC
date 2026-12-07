-- Pilot v4 (12/2): verdict detail and the tester's own words for "Other" role. New nullable columns on pilot.feedback only.
-- No new grants: keepsakes_app keeps table-level INSERT on pilot.feedback and SELECT on the schema (pilot_v2.sql), and
-- still can't UPDATE or DELETE. Idempotent; safe to re-run.
IF COL_LENGTH('pilot.feedback', 'role_other') IS NULL ALTER TABLE pilot.feedback ADD role_other NVARCHAR(80) NULL;       -- user_role = other: the tester's own words
GO
IF COL_LENGTH('pilot.feedback', 'issues') IS NULL ALTER TABLE pilot.feedback ADD issues NVARCHAR(200) NULL;              -- verdicts: which part is off, JSON array (web/api/config.py ISSUES)
GO
IF COL_LENGTH('pilot.feedback', 'confidence') IS NULL ALTER TABLE pilot.feedback ADD confidence NVARCHAR(16) NULL;       -- verdicts: sure | unsure (the tester's, not the AI's)
GO
IF COL_LENGTH('pilot.feedback', 'change_mind') IS NULL ALTER TABLE pilot.feedback ADD change_mind NVARCHAR(1000) NULL;   -- verdicts: what would change the tester's mind
GO
