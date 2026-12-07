-- Pilot v12 (12/3): pilot.v_feed, the feed as testers see it, for the Analyst's chat answers. One row per live item:
-- section 'ranked' (the ranked list of ideas: tag discovery / lead) or 'already_known' (rediscoveries, a separate collapsed
-- section: not savings ideas, so no "up to" figure and no rank). up_to_usd_season is the per-season "Up to $X a season"
-- figure on the card, computed the way the web does (stored impact is per season when the Sizer's impact_basis says so,
-- otherwise a total over the sized seasons); feed_rank orders the ranked ideas by it. Counts, rankings and "biggest"
-- answers use section = 'ranked' only. Read-only; ownership chaining covers pilot.insights / pilot.proposals.
-- Idempotent; safe to re-run.
CREATE OR ALTER VIEW pilot.v_feed AS
WITH b AS (
    SELECT i.insight_id, i.title, i.tag, i.lever, i.act_year, i.n_skus, i.impact_usd, i.known_id, i.group_id,
           i.feasibility_score, i.feasibility_reason, i.next_step, i.overlap_note, i.plain_summary,
           (SELECT COUNT(DISTINCT value) FROM OPENJSON(i.lineage_json, '$.season_year')) AS n_seasons,
           JSON_VALUE(p.sizer_json, '$.impact_basis') AS impact_basis
    FROM pilot.insights i
    LEFT JOIN pilot.proposals p ON p.proposal_id = i.proposal_id
    WHERE i.status <> 'rejected'
), s AS (
    SELECT b.*,
           CASE WHEN tag IN ('discovery', 'lead') THEN 'ranked' ELSE 'already_known' END AS section,
           CASE WHEN tag NOT IN ('discovery', 'lead') THEN NULL
                WHEN impact_basis LIKE 'per season%' OR n_seasons <= 1 THEN impact_usd
                ELSE impact_usd / n_seasons END AS up_to_usd_season
    FROM b
)
SELECT insight_id, section, title,
       CAST(ROUND(up_to_usd_season, 0) AS DECIMAL(14, 0)) AS up_to_usd_season,
       CASE WHEN section = 'ranked' THEN ROW_NUMBER() OVER (PARTITION BY section ORDER BY up_to_usd_season DESC, insight_id) END AS feed_rank,
       CASE WHEN section = 'already_known' THEN impact_usd END AS already_known_figure,  -- context only (e.g. an exposure), not a saving
       group_id, feasibility_score, feasibility_reason, next_step, overlap_note, plain_summary, act_year, n_skus, lever, known_id
FROM s;
GO
GRANT SELECT ON pilot.v_feed TO keepsakes_explorer;
GRANT SELECT ON pilot.v_feed TO keepsakes_app;
GO
