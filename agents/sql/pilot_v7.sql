-- Pilot v7 (12/3): verdict Form B. "Outside my expertise" (disposition 'outside') can name who should look instead, and
-- "What did we miss?" notes arrive as kind 'missed' (no schema change for that). One new nullable column on pilot.feedback.
-- No new grants: keepsakes_app keeps table-level INSERT on pilot.feedback (pilot_v2.sql). Idempotent; safe to re-run.
IF COL_LENGTH('pilot.feedback', 'route_to') IS NULL ALTER TABLE pilot.feedback ADD route_to NVARCHAR(40) NULL;  -- disposition outside: merchant | procurement | engineering | art_director | finance
GO