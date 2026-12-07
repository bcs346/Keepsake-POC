-- Pilot v10 (12/3): one ranked list (pre-Dec 7 redesign). Per insight: a one-line "Next step" (what to check first and what
-- to do if it holds; replaces "What to do" + "What would prove it" at a glance), a proposed feasibility score (1-10) with a
-- one-line reason, an optional same-money group, and a count-once note for smaller overlaps. pilot.insight_groups holds
-- one row per same-money group (title, summary, per-season $ range across members, group next step).
-- Backfilled for Drop 1 by the SQL Entra admin; for new insights, written by the Verifier's store step.
-- The web falls back to plain_action when next_step is NULL and hides the chip when feasibility_score is NULL.
-- New nullable columns and a new table only; existing rows are untouched. Idempotent; safe to re-run.
IF COL_LENGTH('pilot.insights', 'next_step') IS NULL ALTER TABLE pilot.insights ADD next_step NVARCHAR(300) NULL;
GO
IF COL_LENGTH('pilot.insights', 'feasibility_score') IS NULL ALTER TABLE pilot.insights ADD feasibility_score TINYINT NULL;
GO
IF COL_LENGTH('pilot.insights', 'feasibility_reason') IS NULL ALTER TABLE pilot.insights ADD feasibility_reason NVARCHAR(300) NULL;
GO
IF COL_LENGTH('pilot.insights', 'group_id') IS NULL ALTER TABLE pilot.insights ADD group_id NVARCHAR(40) NULL;
GO
IF COL_LENGTH('pilot.insights', 'overlap_note') IS NULL ALTER TABLE pilot.insights ADD overlap_note NVARCHAR(300) NULL;
GO
IF NOT EXISTS (SELECT 1 FROM sys.check_constraints WHERE name = 'ck_insights_feasibility_score')
ALTER TABLE pilot.insights ADD CONSTRAINT ck_insights_feasibility_score CHECK (feasibility_score IS NULL OR feasibility_score BETWEEN 1 AND 10);
GO
IF OBJECT_ID('pilot.insight_groups') IS NULL
CREATE TABLE pilot.insight_groups (                     -- same-money groups: members are pilot.insights rows with this group_id
    group_id        NVARCHAR(40)   NOT NULL PRIMARY KEY,
    title           NVARCHAR(200)  NOT NULL,
    summary         NVARCHAR(400)  NULL,                 -- plain line, e.g. why the members are the same money
    low_usd_season  DECIMAL(14,2)  NULL,                 -- smallest member's per-season $
    high_usd_season DECIMAL(14,2)  NULL,                 -- largest member's per-season $ (the group ranks on this)
    next_step       NVARCHAR(300)  NULL,
    created_at      DATETIME2      NOT NULL DEFAULT SYSUTCDATETIME()
);
GO
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = 'ix_insights_group_id') CREATE INDEX ix_insights_group_id ON pilot.insights (group_id);
GO
GRANT SELECT ON pilot.insight_groups TO keepsakes_app;
GRANT SELECT ON pilot.insight_groups TO keepsakes_explorer;
GO
