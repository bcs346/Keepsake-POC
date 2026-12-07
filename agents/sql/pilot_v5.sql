-- Pilot v5 (12/2): Ask threads. A thread is an Ask conversation (thread_id = pilot.ask_turns.conversation_id), either
-- general or about one insight. ask_jobs records each accepted question and each agent response it started, so an
-- unfinished answer can be picked back up after the app restarts. ask_thread_shares lets a thread's owner give every
-- signed-in tester read access (latest row per thread wins). keepsakes_app can only INSERT here (no UPDATE/DELETE on
-- pilot, from v2). Existing tables are unchanged. Idempotent; safe to re-run.
IF OBJECT_ID('pilot.ask_threads') IS NULL
CREATE TABLE pilot.ask_threads (
    thread_id   NVARCHAR(64)  NOT NULL PRIMARY KEY,   -- = pilot.ask_turns.conversation_id
    created_at  DATETIME2     NOT NULL DEFAULT SYSUTCDATETIME(),
    user_upn    NVARCHAR(320) NOT NULL,               -- owner; only the owner can ask in it
    user_name   NVARCHAR(200) NULL,
    insight_id  NVARCHAR(64)  NULL,                   -- NULL = general; else every turn sends this insight as context
    title       NVARCHAR(200) NOT NULL                -- the first question, shortened
);
GO
IF OBJECT_ID('pilot.ask_jobs') IS NULL
CREATE TABLE pilot.ask_jobs (
    turn_id          NVARCHAR(64)  NOT NULL,          -- = pilot.ask_turns.turn_id once the turn finishes
    attempt          SMALLINT      NOT NULL,          -- 0 = question accepted; 1..n = an agent response started
    created_at       DATETIME2     NOT NULL DEFAULT SYSUTCDATETIME(),
    thread_id        NVARCHAR(64)  NOT NULL,
    user_upn         NVARCHAR(320) NOT NULL,
    user_role        NVARCHAR(40)  NULL,
    insight_id       NVARCHAR(64)  NULL,
    question         NVARCHAR(MAX) NULL,              -- attempt 0 only
    retry_of         NVARCHAR(64)  NULL,
    trace_id         NVARCHAR(64)  NULL,
    agent            NVARCHAR(64)  NULL,              -- hosted agent that owns response_id
    response_id      NVARCHAR(128) NULL,              -- Foundry background response (attempt >= 1)
    agent_session_id NVARCHAR(200) NULL,
    CONSTRAINT pk_ask_jobs PRIMARY KEY (turn_id, attempt)
);
GO
IF OBJECT_ID('pilot.ask_thread_shares') IS NULL
CREATE TABLE pilot.ask_thread_shares (
    share_id    BIGINT IDENTITY(1,1) NOT NULL PRIMARY KEY,
    thread_id   NVARCHAR(64)  NOT NULL,
    created_at  DATETIME2     NOT NULL DEFAULT SYSUTCDATETIME(),
    user_upn    NVARCHAR(320) NOT NULL,               -- the owner who changed it
    shared      BIT           NOT NULL                -- 1 = any signed-in tester with the link can read it; 0 = owner only
);
GO
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = 'ix_ask_threads_user') CREATE INDEX ix_ask_threads_user ON pilot.ask_threads (user_upn, created_at);
GO
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = 'ix_ask_jobs_thread') CREATE INDEX ix_ask_jobs_thread ON pilot.ask_jobs (thread_id, created_at);
GO
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = 'ix_ask_thread_shares_thread') CREATE INDEX ix_ask_thread_shares_thread ON pilot.ask_thread_shares (thread_id, share_id);
GO
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = 'ix_ask_turns_user') CREATE INDEX ix_ask_turns_user ON pilot.ask_turns (user_upn, created_at);
GO
GRANT INSERT ON pilot.ask_threads TO keepsakes_app;
GRANT INSERT ON pilot.ask_jobs TO keepsakes_app;
GRANT INSERT ON pilot.ask_thread_shares TO keepsakes_app;
DENY INSERT, UPDATE, DELETE ON pilot.ask_threads TO keepsakes_verifier;
DENY INSERT, UPDATE, DELETE ON pilot.ask_jobs TO keepsakes_verifier;
DENY INSERT, UPDATE, DELETE ON pilot.ask_thread_shares TO keepsakes_verifier;
GO
