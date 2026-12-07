-- Pilot outputs. Only the Verifier writes here; the Analyst can read accepted insights (to avoid repeats).
IF NOT EXISTS (SELECT 1 FROM sys.schemas WHERE name = 'pilot') EXEC('CREATE SCHEMA pilot');
GO
IF OBJECT_ID('pilot.runs') IS NULL
CREATE TABLE pilot.runs (
    run_id        NVARCHAR(64)  NOT NULL PRIMARY KEY,
    kind          NVARCHAR(32)  NOT NULL,          -- hunt | ask | eval | trap
    analyst_model NVARCHAR(64)  NULL,
    started_at    DATETIME2     NOT NULL DEFAULT SYSUTCDATETIME(),
    ended_at      DATETIME2     NULL,
    status        NVARCHAR(32)  NULL,
    tool_calls    INT           NULL,
    tokens_in     BIGINT        NULL,
    tokens_out    BIGINT        NULL,
    cost_usd      FLOAT         NULL,
    stop_reason   NVARCHAR(200) NULL,
    trace_id      NVARCHAR(64)  NULL,
    summary       NVARCHAR(MAX) NULL
);
GO
IF OBJECT_ID('pilot.proposals') IS NULL
CREATE TABLE pilot.proposals (
    proposal_id    NVARCHAR(64)  NOT NULL PRIMARY KEY,
    run_id         NVARCHAR(64)  NOT NULL,
    revision_of    NVARCHAR(64)  NULL,
    received_at    DATETIME2     NOT NULL DEFAULT SYSUTCDATETIME(),
    title          NVARCHAR(300) NULL,
    lever          NVARCHAR(40)  NULL,
    verdict        NVARCHAR(16)  NOT NULL,
    reason_codes   NVARCHAR(400) NULL,
    tag            NVARCHAR(16)  NULL,
    impact_usd     FLOAT         NULL,
    impact_pts     FLOAT         NULL,
    analyst_model  NVARCHAR(64)  NULL,
    reviewer_model NVARCHAR(64)  NULL,
    verify_cost_usd FLOAT        NULL,
    payload        NVARCHAR(MAX) NOT NULL,         -- the proposal as sent
    sizer_json     NVARCHAR(MAX) NULL,
    rules_json     NVARCHAR(MAX) NULL,
    reviewer_json  NVARCHAR(MAX) NULL,             -- never returned to the Analyst
    trace_id       NVARCHAR(64)  NULL
);
GO
IF OBJECT_ID('pilot.insights') IS NULL
CREATE TABLE pilot.insights (
    insight_id    NVARCHAR(64)  NOT NULL PRIMARY KEY,
    proposal_id   NVARCHAR(64)  NOT NULL,
    run_id        NVARCHAR(64)  NOT NULL,
    created_at    DATETIME2     NOT NULL DEFAULT SYSUTCDATETIME(),
    title         NVARCHAR(300) NOT NULL,
    claim         NVARCHAR(MAX) NOT NULL,
    lever         NVARCHAR(40)  NOT NULL,
    tag           NVARCHAR(16)  NOT NULL,          -- discovery | rediscovery
    known_id      NVARCHAR(16)  NULL,              -- rediscoveries: which known finding (R1, F1...)
    impact_usd    FLOAT         NULL,
    impact_pts    FLOAT         NULL,
    kpi_basis     NVARCHAR(400) NOT NULL,
    confidence    NVARCHAR(16)  NULL,
    n_skus        INT           NULL,
    why_non_obvious NVARCHAR(MAX) NULL,
    role_reviews  NVARCHAR(MAX) NULL,              -- per-role critique for the UI
    flags         NVARCHAR(MAX) NULL,
    evidence_json NVARCHAR(MAX) NULL,
    lineage_json  NVARCHAR(MAX) NULL,              -- view, filters, exact SQL, models, run cost, trace
    status        NVARCHAR(16)  NOT NULL DEFAULT 'new',  -- new | accepted | rejected (humans, via the web app)
    trace_id      NVARCHAR(64)  NULL
);
GO
IF NOT EXISTS (SELECT 1 FROM sys.database_principals WHERE name = 'keepsakes_verifier')
    CREATE ROLE keepsakes_verifier;
GO
GRANT SELECT ON SCHEMA::pilot TO keepsakes_verifier;
GRANT INSERT, UPDATE ON pilot.runs TO keepsakes_verifier;
GRANT INSERT ON pilot.proposals TO keepsakes_verifier;
GRANT INSERT ON pilot.insights TO keepsakes_verifier;
GRANT SELECT ON dbo.dim_sku_year TO keepsakes_verifier;       -- rules: licensed lookups
GRANT SELECT ON dbo.dim_sku_attribute TO keepsakes_verifier;  -- rules: series lookups
GRANT SELECT ON dbo.v_sku_cost_waterfall TO keepsakes_verifier;
GRANT SELECT ON dbo.v_fixed_cost_amortization TO keepsakes_verifier;
GRANT SELECT ON dbo.v_qty_change_exposure TO keepsakes_verifier;
GRANT SELECT ON dbo.v_sell_through_by_attribute TO keepsakes_verifier;
GRANT SELECT ON dbo.v_cohort_cos_explorer TO keepsakes_verifier;
GRANT SELECT ON dbo.v_coo_vendor_compare TO keepsakes_verifier;
GRANT SELECT ON dbo.v_deco_build_explorer TO keepsakes_verifier;  -- 12/02: deco steps / build / size claim view
GRANT SELECT ON dbo.v_sku_magic_tier TO keepsakes_verifier;       -- 12/03: PLM magic tier / power coding 2025-27
GRANT SELECT ON dbo.v_sku_cost_2027 TO keepsakes_verifier;        -- 12/03: 2027 COS Tracker plan per SKU (claim tier)
GO
GRANT SELECT ON pilot.insights TO keepsakes_explorer;  -- Analyst sees what already shipped
GO
