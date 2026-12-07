-- Pilot v3 (11/30): Insight Ledger. Hallmark's decisions on each insight and on the agents' data asks, synced by hand
-- from Keepsakes-Insight-Ledger.xlsx with agents/scripts/sync_ledger.py (runs as the SQL Entra admin). Only that script writes here.
-- Existing tables are unchanged. Idempotent; safe to re-run.
IF OBJECT_ID('pilot.ledger') IS NULL
CREATE TABLE pilot.ledger (
    insight_id    NVARCHAR(64)  NOT NULL PRIMARY KEY,   -- pilot.insights.insight_id (checked by the sync script)
    status        NVARCHAR(16)  NOT NULL,               -- active | closed
    disposition   NVARCHAR(32)  NULL,                   -- web app ids (web/api/config.py): pursue | need_data | already_known | drop; '' = cleared on purpose
    owner         NVARCHAR(200) NULL,
    next_step     NVARCHAR(MAX) NULL,
    savings_usd   FLOAT         NULL,                   -- savings Hallmark books ($/yr), not the agent's estimate
    learning_note NVARCHAR(MAX) NULL,                   -- why it was closed / what the team learned
    closed_at     DATETIME2     NULL,                   -- set by the sync when status turns closed
    updated_by    NVARCHAR(320) NOT NULL,
    updated_at    DATETIME2     NOT NULL DEFAULT SYSUTCDATETIME()
);
GO
IF OBJECT_ID('pilot.data_asks') IS NULL
CREATE TABLE pilot.data_asks (
    ask_id        NVARCHAR(64)  NOT NULL PRIMARY KEY,   -- da-lead-<insight_id> | da-t-<topic> | da-v-<hash> | da-h-<hash> (Hallmark)
    source_kind   NVARCHAR(16)  NOT NULL,               -- lead (a feed lead's verify_check) | topic (hunt DATA ASKS grouped) | verdict | hallmark
    source_ids    NVARCHAR(MAX) NULL,                   -- JSON array of pilot.data_asks_raw ids folded into this row
    insight_id    NVARCHAR(64)  NULL,
    source_text   NVARCHAR(MAX) NULL,                   -- as the agent or SME wrote it
    ask_text      NVARCHAR(MAX) NULL,                   -- Hallmark's wording when they edit it (NULL = source_text)
    status        NVARCHAR(16)  NOT NULL,               -- open | in_progress | sent | not_available | not_needed
    owner         NVARCHAR(200) NULL,
    note          NVARCHAR(MAX) NULL,
    first_seen_at DATETIME2     NULL,
    updated_by    NVARCHAR(320) NOT NULL,
    updated_at    DATETIME2     NOT NULL DEFAULT SYSUTCDATETIME()
);
GO
IF OBJECT_ID('pilot.data_asks_raw') IS NULL
CREATE TABLE pilot.data_asks_raw (                      -- every individual ask, as written, and the Data Asks row it was folded into
    raw_id         NVARCHAR(64)  NOT NULL PRIMARY KEY,  -- dr-<hash of source id + text>
    ask_id         NVARCHAR(64)  NULL,                  -- pilot.data_asks row id; NULL when skipped
    source_kind    NVARCHAR(16)  NOT NULL,              -- lead | check (a discovery's verify_check) | hunt | verdict
    source_id      NVARCHAR(64)  NOT NULL,              -- insight_id / run_id / feedback_id
    insight_id     NVARCHAR(64)  NULL,
    raw_text       NVARCHAR(MAX) NOT NULL,
    topic          NVARCHAR(32)  NULL,
    skipped_reason NVARCHAR(200) NULL,                  -- e.g. only about a retired finding
    first_seen_at  DATETIME2     NULL,
    recorded_at    DATETIME2     NOT NULL DEFAULT SYSUTCDATETIME(),
    updated_at     DATETIME2     NULL
);
GO
IF OBJECT_ID('pilot.ledger_changes') IS NULL
CREATE TABLE pilot.ledger_changes (                     -- append-only history of every Ledger edit the sync imports
    change_id   BIGINT IDENTITY(1,1) NOT NULL PRIMARY KEY,
    changed_at  DATETIME2     NOT NULL DEFAULT SYSUTCDATETIME(),
    changed_by  NVARCHAR(320) NOT NULL,
    entity      NVARCHAR(16)  NOT NULL,                 -- insight | data_ask
    entity_id   NVARCHAR(64)  NOT NULL,
    field       NVARCHAR(32)  NOT NULL,
    old_value   NVARCHAR(MAX) NULL,
    new_value   NVARCHAR(MAX) NULL,
    sync_file   NVARCHAR(400) NULL
);
GO
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = 'ix_ledger_changes_entity') CREATE INDEX ix_ledger_changes_entity ON pilot.ledger_changes (entity, entity_id, changed_at);
GO
-- Every insight Hallmark can see, with its effective Ledger state. Defaults until Hallmark decides: rediscoveries sit in
-- Closed & Archive as "Already known"; discoveries and leads are Active. Insights we retired ourselves (status 'rejected',
-- e.g. QA) before any SME verdict or Ledger edit are left out entirely; ones Hallmark already touched stay, closed, with
-- no decision filled in for them.
CREATE OR ALTER VIEW pilot.v_ledger AS
SELECT i.insight_id, i.title, i.lever, i.tag, i.known_id, i.act_year, i.impact_usd, i.impact_pts, i.confidence, i.n_skus,
       i.verify_check, i.created_at, i.run_id,
       COALESCE(l.status, CASE WHEN i.tag = 'rediscovery' OR i.status = 'rejected' THEN 'closed' ELSE 'active' END) AS ledger_status,
       NULLIF(COALESCE(l.disposition, CASE WHEN i.tag = 'rediscovery' THEN 'already_known' END), '') AS disposition,
       l.owner, l.next_step, l.savings_usd, l.learning_note, l.closed_at, l.updated_by, l.updated_at
FROM pilot.insights i
LEFT JOIN pilot.ledger l ON l.insight_id = i.insight_id
WHERE i.status <> 'rejected' OR l.insight_id IS NOT NULL
   OR EXISTS (SELECT 1 FROM pilot.feedback f WHERE f.insight_id = i.insight_id AND f.kind = 'verdict'
              AND f.user_upn NOT LIKE '%@keepsakes.invalid');
GO
-- What Hallmark closed and why. HUNTs read this right after pilot.insights so they don't bring closed items back.
CREATE OR ALTER VIEW pilot.v_ledger_closed AS
SELECT insight_id, title, lever, tag, known_id, act_year, impact_usd, disposition, learning_note, savings_usd, closed_at
FROM pilot.v_ledger
WHERE ledger_status = 'closed';
GO
GRANT SELECT ON pilot.v_ledger_closed TO keepsakes_explorer;
GO
GRANT SELECT ON pilot.v_ledger TO keepsakes_app;
GRANT SELECT ON pilot.v_ledger_closed TO keepsakes_app;
GRANT SELECT ON pilot.ledger TO keepsakes_app;
GRANT SELECT ON pilot.data_asks TO keepsakes_app;
GRANT SELECT ON pilot.ledger_changes TO keepsakes_app;
GRANT SELECT ON pilot.data_asks_raw TO keepsakes_app;
DENY INSERT ON pilot.ledger TO keepsakes_app;
DENY INSERT ON pilot.data_asks TO keepsakes_app;
DENY INSERT ON pilot.ledger_changes TO keepsakes_app;
DENY INSERT ON pilot.data_asks_raw TO keepsakes_app;
DENY INSERT, UPDATE, DELETE ON pilot.ledger TO keepsakes_verifier;
DENY INSERT, UPDATE, DELETE ON pilot.data_asks TO keepsakes_verifier;
DENY INSERT, UPDATE, DELETE ON pilot.ledger_changes TO keepsakes_verifier;
DENY INSERT, UPDATE, DELETE ON pilot.data_asks_raw TO keepsakes_verifier;
GO
