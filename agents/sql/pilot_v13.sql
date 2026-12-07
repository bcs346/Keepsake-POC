-- Pilot v13 (12/3): count-once notes computed by code. A short name per idea (used to name the other ideas in a note, e.g.
-- "the Mona packaging idea"), the Verifier's right to keep pilot.insights.overlap_note current (column-level only), and an
-- append-only log of every note change. keepsakes/overlap.py computes the notes from each item's Sizer SQL, between
-- matching cost lines; the Verifier refreshes them when it publishes, scripts/lead_checks.py on a promotion, and
-- scripts/overlap_notes.py after a hand restatement. New nullable column, a new table and grants only. Idempotent.
IF COL_LENGTH('pilot.insights', 'short_name') IS NULL ALTER TABLE pilot.insights ADD short_name NVARCHAR(60) NULL;
GO
IF OBJECT_ID('pilot.overlap_note_changes') IS NULL
CREATE TABLE pilot.overlap_note_changes (
    change_id   BIGINT IDENTITY(1,1) NOT NULL PRIMARY KEY,
    changed_at  DATETIME2     NOT NULL DEFAULT SYSUTCDATETIME(),
    by_upn      NVARCHAR(320) NOT NULL,                 -- verifier | lead_checks:<name> | overlap_notes:<name>
    insight_id  NVARCHAR(64)  NOT NULL,
    old_note    NVARCHAR(300) NULL,
    new_note    NVARCHAR(300) NULL,
    trigger_id  NVARCHAR(64)  NULL                      -- the insight published, promoted or restated that caused the refresh
);
GO
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = 'ix_overlap_note_changes_insight') CREATE INDEX ix_overlap_note_changes_insight ON pilot.overlap_note_changes (insight_id, changed_at);
GO
GRANT UPDATE (overlap_note) ON pilot.insights TO keepsakes_verifier;
GRANT INSERT ON pilot.overlap_note_changes TO keepsakes_verifier;
GRANT SELECT ON pilot.overlap_note_changes TO keepsakes_app;
DENY INSERT ON pilot.overlap_note_changes TO keepsakes_app;
GO
