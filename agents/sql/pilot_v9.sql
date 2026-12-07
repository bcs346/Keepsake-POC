-- Pilot v9 (12/3): lead -> discovery. Every live lead names the check that would prove it (insights.verify_check); this
-- tracks that check as a data ask (pilot.data_asks row da-lead-<insight_id>, the id the Ledger sync already uses), holds the
-- evidence when it arrives (pilot.check_quotes: paired same-spec quotes) and keeps an audit row for every re-verification
-- (pilot.lead_promotions). agents/scripts/lead_checks.py does the work, as the SQL Entra admin (like sync_ledger.py): it
-- records the asks, loads quotes, computes the check result and re-runs the Verifier on the lead with that evidence; a lead
-- that passes is promoted to a discovery in place (same insight_id, so verdicts and the Ledger row stay attached).
-- New nullable columns and new tables only; existing rows are untouched. Idempotent; safe to re-run.
IF COL_LENGTH('pilot.data_asks', 'check_kind') IS NULL ALTER TABLE pilot.data_asks ADD check_kind NVARCHAR(16) NULL;     -- paired_quote | refresh
GO
IF COL_LENGTH('pilot.data_asks', 'check_spec') IS NULL ALTER TABLE pilot.data_asks ADD check_spec NVARCHAR(MAX) NULL;    -- JSON: cost lines, sides, min items, seasons
GO
IF COL_LENGTH('pilot.data_asks', 'due_date') IS NULL ALTER TABLE pilot.data_asks ADD due_date DATE NULL;
GO
IF COL_LENGTH('pilot.data_asks', 'evidence_at') IS NULL ALTER TABLE pilot.data_asks ADD evidence_at DATETIME2 NULL;     -- when the evidence was loaded
GO
IF COL_LENGTH('pilot.data_asks', 'last_result') IS NULL ALTER TABLE pilot.data_asks ADD last_result NVARCHAR(32) NULL;  -- latest lead_promotions.outcome
GO
IF COL_LENGTH('pilot.insights', 'promoted_at') IS NULL ALTER TABLE pilot.insights ADD promoted_at DATETIME2 NULL;       -- lead -> discovery
GO
IF OBJECT_ID('pilot.check_quotes') IS NULL
CREATE TABLE pilot.check_quotes (                       -- evidence for a lead's check: one row per item x side x cost line
    quote_row_id BIGINT IDENTITY(1,1) NOT NULL PRIMARY KEY,
    ask_id       NVARCHAR(64)  NOT NULL,                 -- pilot.data_asks.ask_id (da-lead-<insight_id>)
    insight_id   NVARCHAR(64)  NOT NULL,
    item         NVARCHAR(64)  NOT NULL,                 -- the SKU or 2028 concept quoted both ways
    side         NVARCHAR(8)   NOT NULL,                 -- cohort (the lead's costlier group / current spec) | peer (comparison / alternative)
    vendor       NVARCHAR(64)  NULL,
    line         NVARCHAR(32)  NOT NULL,                 -- total | deco | assy | molding | ohp | pkg | components | mold | mask | other
    unit_cost    FLOAT         NOT NULL,                 -- $ per piece (tooling: quoted $ / quantity)
    qty          INT           NULL,
    quote_date   DATE          NULL,
    source_file  NVARCHAR(400) NULL,
    loaded_by    NVARCHAR(320) NOT NULL,
    loaded_at    DATETIME2     NOT NULL DEFAULT SYSUTCDATETIME(),
    CONSTRAINT ck_check_quotes_side CHECK (side IN ('cohort', 'peer'))
);
GO
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = 'ix_check_quotes_ask') CREATE INDEX ix_check_quotes_ask ON pilot.check_quotes (ask_id, item);
GO
IF OBJECT_ID('pilot.lead_promotions') IS NULL
CREATE TABLE pilot.lead_promotions (                    -- append-only: every time a lead's check was evaluated / re-verified
    promotion_id   NVARCHAR(64)  NOT NULL PRIMARY KEY,
    at             DATETIME2     NOT NULL DEFAULT SYSUTCDATETIME(),
    by_upn         NVARCHAR(320) NOT NULL,
    insight_id     NVARCHAR(64)  NOT NULL,
    ask_id         NVARCHAR(64)  NULL,
    check_kind     NVARCHAR(16)  NULL,
    check_result   NVARCHAR(MAX) NULL,                   -- JSON computed by code (items, quoted vs historical gap, verdict)
    outcome        NVARCHAR(32)  NOT NULL,               -- promoted | kept_lead | not_promoted | contradicts | inconclusive | dry_run
    proposal_id    NVARCHAR(64)  NULL,                   -- the re-verification in pilot.proposals
    verdict        NVARCHAR(16)  NULL,
    reason_codes   NVARCHAR(400) NULL,
    old_tag        NVARCHAR(16)  NULL,
    new_tag        NVARCHAR(16)  NULL,
    old_impact_usd FLOAT         NULL,
    new_impact_usd FLOAT         NULL,
    reviewer_model NVARCHAR(64)  NULL,
    cost_usd       FLOAT         NULL,
    note           NVARCHAR(MAX) NULL
);
GO
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = 'ix_lead_promotions_insight') CREATE INDEX ix_lead_promotions_insight ON pilot.lead_promotions (insight_id, at);
GO
GRANT SELECT ON pilot.check_quotes TO keepsakes_app;
GRANT SELECT ON pilot.lead_promotions TO keepsakes_app;
DENY INSERT ON pilot.check_quotes TO keepsakes_app;
DENY INSERT ON pilot.lead_promotions TO keepsakes_app;
DENY INSERT, UPDATE, DELETE ON pilot.check_quotes TO keepsakes_verifier;
DENY INSERT, UPDATE, DELETE ON pilot.lead_promotions TO keepsakes_verifier;
GO
