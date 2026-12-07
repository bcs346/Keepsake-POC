-- Pilot v2 (11/30): act-year, lead tier, tester feedback, Ask turns, run steps, web app role. Idempotent; safe to re-run.
IF COL_LENGTH('pilot.proposals', 'act_year') IS NULL ALTER TABLE pilot.proposals ADD act_year INT NULL;
GO
IF COL_LENGTH('pilot.insights', 'act_year') IS NULL ALTER TABLE pilot.insights ADD act_year INT NULL;     -- first season Hallmark can act on it
GO
IF COL_LENGTH('pilot.insights', 'verify_check') IS NULL ALTER TABLE pilot.insights ADD verify_check NVARCHAR(600) NULL;  -- leads: the check that would verify it
GO
-- tag on proposals/insights: discovery | rediscovery | lead ("Lead, not verified")
IF OBJECT_ID('pilot.feedback') IS NULL
CREATE TABLE pilot.feedback (
    feedback_id   NVARCHAR(64)  NOT NULL PRIMARY KEY,
    created_at    DATETIME2     NOT NULL DEFAULT SYSUTCDATETIME(),
    kind          NVARCHAR(16)  NOT NULL,          -- verdict (on an insight) | answer (on an Ask turn) | app (about the app)
    user_upn      NVARCHAR(320) NOT NULL,
    user_name     NVARCHAR(200) NULL,
    user_role     NVARCHAR(40)  NULL,              -- merchant | product_dev | finance | sourcing | other (self-picked)
    insight_id    NVARCHAR(64)  NULL,
    proposal_id   NVARCHAR(64)  NULL,
    run_id        NVARCHAR(64)  NULL,
    trace_id      NVARCHAR(64)  NULL,
    turn_id       NVARCHAR(64)  NULL,
    disposition   NVARCHAR(32)  NULL,              -- Ledger disposition for verdicts
    reasons       NVARCHAR(400) NULL,              -- reason chips, JSON array
    comment       NVARCHAR(MAX) NULL,              -- the "why"
    rating        SMALLINT      NULL,              -- answers: 1 helpful / -1 not helpful
    page          NVARCHAR(200) NULL,              -- app feedback: where it was sent from
    app_version   NVARCHAR(32)  NULL,
    annotation    NVARCHAR(32)  NULL               -- trace annotation dual-write: written | skipped | failed:<reason>
);
GO
IF OBJECT_ID('pilot.ask_turns') IS NULL
CREATE TABLE pilot.ask_turns (
    turn_id         NVARCHAR(64)  NOT NULL PRIMARY KEY,
    conversation_id NVARCHAR(64)  NOT NULL,
    created_at      DATETIME2     NOT NULL DEFAULT SYSUTCDATETIME(),
    user_upn        NVARCHAR(320) NOT NULL,
    user_role       NVARCHAR(40)  NULL,
    insight_id      NVARCHAR(64)  NULL,            -- asked from an insight's detail view
    question        NVARCHAR(MAX) NOT NULL,
    answer          NVARCHAR(MAX) NULL,
    status          NVARCHAR(16)  NOT NULL,        -- ok | timeout | error
    latency_ms      INT           NULL,
    model           NVARCHAR(64)  NULL,
    response_id     NVARCHAR(128) NULL,            -- Foundry Responses id
    run_id          NVARCHAR(64)  NULL,
    trace_id        NVARCHAR(64)  NULL
);
GO
IF OBJECT_ID('pilot.run_steps') IS NULL
CREATE TABLE pilot.run_steps (
    run_id   NVARCHAR(64)   NOT NULL,
    seq      INT            NOT NULL,
    at       DATETIME2      NOT NULL DEFAULT SYSUTCDATETIME(),
    tool     NVARCHAR(64)   NOT NULL,
    summary  NVARCHAR(1000) NULL,                  -- one line a merchant can read
    detail   NVARCHAR(MAX)  NULL,                  -- SQL text, skill name, proposal title
    n_rows   INT            NULL,
    ms       INT            NULL,
    CONSTRAINT pk_run_steps PRIMARY KEY (run_id, seq)
);
GO
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = 'ix_feedback_insight') CREATE INDEX ix_feedback_insight ON pilot.feedback (insight_id, created_at);
GO
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = 'ix_ask_turns_conv') CREATE INDEX ix_ask_turns_conv ON pilot.ask_turns (conversation_id, created_at);
GO
GRANT INSERT ON pilot.run_steps TO keepsakes_verifier;
GO
-- Web app (BFF): read the pilot schema, write tester feedback and Ask turns. Nothing else.
IF NOT EXISTS (SELECT 1 FROM sys.database_principals WHERE name = 'keepsakes_app')
    CREATE ROLE keepsakes_app;
GO
GRANT SELECT ON SCHEMA::pilot TO keepsakes_app;
GRANT INSERT ON pilot.feedback TO keepsakes_app;
GRANT INSERT ON pilot.ask_turns TO keepsakes_app;
DENY UPDATE, DELETE ON SCHEMA::pilot TO keepsakes_app;
DENY INSERT ON pilot.runs TO keepsakes_app;
DENY INSERT ON pilot.proposals TO keepsakes_app;
DENY INSERT ON pilot.insights TO keepsakes_app;
DENY INSERT ON pilot.run_steps TO keepsakes_app;
GO
