-- Pilot v11 (12/3): verdict panel for the one-list redesign. Testers can agree or disagree with the item's Proposed
-- feasibility score, and we keep the score they saw (it can change between drops). Three nullable columns on pilot.feedback.
-- Already-known items answer "Does the tool get this number right?" with disposition known_yes | known_no | known_unsure
-- (no schema change for that). No new grants: keepsakes_app keeps table-level INSERT on pilot.feedback (pilot_v2.sql).
-- Idempotent; safe to re-run. (v9 = lead checks, v10 = insights next_step/feasibility/groups.)
IF COL_LENGTH('pilot.feedback', 'feasibility_view') IS NULL ALTER TABLE pilot.feedback ADD feasibility_view NVARCHAR(10) NULL;     -- agree | disagree | NULL (not answered)
GO
IF COL_LENGTH('pilot.feedback', 'feasibility_note') IS NULL ALTER TABLE pilot.feedback ADD feasibility_note NVARCHAR(1000) NULL;   -- with disagree: why
GO
IF COL_LENGTH('pilot.feedback', 'feasibility_shown') IS NULL ALTER TABLE pilot.feedback ADD feasibility_shown TINYINT NULL;        -- the Proposed feasibility (1-10) the tester saw
GO