-- =========================================================================
-- Sinless Land — Run analytics queries
-- =========================================================================
-- Apply against the database created by sql/schema.sql.
--   psql -d sinless_land -f sql/queries.sql      (runs all of them)
-- Or copy individual blocks into psql / a DB GUI.
-- The queries use standard SQL (CTEs, window functions, FILTER) and run on
-- PostgreSQL 13+; most also run on SQLite 3.30+ against schema_sqlite.sql.
--
-- Each query is self-contained and answers ONE design question. Comments
-- above the SELECT explain what the result tells you.
-- =========================================================================


-- ▶ Q1. Outcome distribution
--   "How are runs ending? How long do they last?"
--   Reads as: 70% of submitted runs end in died, with an average of 8min.
SELECT
    outcome,
    COUNT(*)                                AS runs,
    ROUND(AVG(duration_sec))                AS avg_dur_sec,
    ROUND(AVG(max_floor_reached), 1)        AS avg_floor
FROM run
GROUP BY outcome
ORDER BY runs DESC;


-- ▶ Q2. Dominant moral route per run
--   "Are players actually splitting across pacifist / aggressive / mixed,
--   or is one route dominant?"
SELECT
    CASE
        WHEN pacifist > aggression AND pacifist > self_defense THEN 'pacifist'
        WHEN aggression > pacifist AND aggression > self_defense THEN 'aggressive'
        WHEN self_defense > pacifist AND self_defense > aggression THEN 'self_defense'
        WHEN pacifist = 0 AND aggression = 0 AND self_defense = 0 THEN 'untouched'
        ELSE 'mixed'
    END                                     AS route,
    COUNT(*)                                AS runs,
    ROUND(AVG(total_score), 1)              AS avg_karma
FROM karma_summary
GROUP BY route
ORDER BY runs DESC;


-- ▶ Q3. Win rate per route
--   "Is the pacifist route playable? Does aggression actually pay off?"
--   Join karma_summary → run to bring outcome into the route bucket.
SELECT
    CASE
        WHEN k.pacifist > k.aggression AND k.pacifist > k.self_defense THEN 'pacifist'
        WHEN k.aggression > k.pacifist AND k.aggression > k.self_defense THEN 'aggressive'
        WHEN k.self_defense > k.pacifist AND k.self_defense > k.aggression THEN 'self_defense'
        ELSE 'mixed'
    END                                     AS route,
    COUNT(*) FILTER (WHERE r.outcome = 'boss_win')                 AS wins,
    COUNT(*) FILTER (WHERE r.outcome = 'died')                     AS deaths,
    COUNT(*)                                                       AS total,
    ROUND(100.0 * COUNT(*) FILTER (WHERE r.outcome = 'boss_win')
          / NULLIF(COUNT(*), 0), 1)                                AS win_pct
FROM karma_summary k
JOIN run r USING (run_id)
GROUP BY route
ORDER BY total DESC;


-- ▶ Q4. Card pick rate
--   "Which cards are picked most often vs offered most often?"
--   Pick rate = times picked / times offered (picked OR skipped).
WITH picks AS (
    SELECT picked AS card_id, COUNT(*) AS times_picked
    FROM card_acquisition
    WHERE picked IS NOT NULL
    GROUP BY picked
),
skips AS (
    SELECT card_id, COUNT(*) AS times_skipped
    FROM card_acquisition_skipped
    GROUP BY card_id
)
SELECT
    COALESCE(p.card_id, s.card_id)          AS card_id,
    COALESCE(p.times_picked, 0)             AS picked,
    COALESCE(s.times_skipped, 0)            AS skipped,
    COALESCE(p.times_picked, 0) + COALESCE(s.times_skipped, 0) AS offered,
    ROUND(100.0 * COALESCE(p.times_picked, 0) /
          NULLIF(COALESCE(p.times_picked, 0) + COALESCE(s.times_skipped, 0), 0), 1)
                                            AS pick_rate_pct
FROM picks p
FULL OUTER JOIN skips s USING (card_id)
ORDER BY offered DESC;


-- ▶ Q5. Cards that get removed most
--   "Which cards do players actively cut from their deck?"
--   Strong signal that the card feels bad or doesn't fit their build.
SELECT
    card_id,
    COUNT(*)                                AS removals,
    SUM(cost)                               AS total_cost_spent
FROM card_removal
GROUP BY card_id
ORDER BY removals DESC;


-- ▶ Q6. Floor of death distribution
--   "Where are players dying? Is there a difficulty wall?"
--   For boss_win runs, max_floor_reached = 9 (or whatever FLOORS is).
SELECT
    max_floor_reached                       AS died_on_floor,
    COUNT(*)                                AS deaths
FROM run
WHERE outcome = 'died'
GROUP BY max_floor_reached
ORDER BY died_on_floor;


-- ▶ Q7. Per-species karma totals
--   "Which species gets more violence vs more mercy on average?"
--   Useful to calibrate per-species karma pressure tuning.
SELECT
    s.display_name,
    SUM(k.pacifist)                         AS total_pacifist,
    SUM(k.aggression)                       AS total_aggression,
    SUM(k.self_defense)                     AS total_sd,
    ROUND(100.0 * SUM(k.aggression) /
          NULLIF(SUM(k.aggression) + SUM(k.pacifist), 0), 1)
                                            AS aggression_pct
FROM karma_per_species k
JOIN species s ON s.species_id = k.species_id
GROUP BY s.display_name
ORDER BY total_aggression DESC;


-- ▶ Q8. Room mix per run
--   "Are players seeing enough campfires / shops / events?"
--   Pivots room_visit into a column per type.
SELECT
    rt.name,
    COUNT(*)                                AS runs_that_visited,
    SUM(rv.visit_count)                     AS total_visits,
    ROUND(AVG(rv.visit_count), 2)           AS avg_visits_per_visiting_run
FROM room_visit rv
JOIN room_type rt USING (room_type_id)
GROUP BY rt.name
ORDER BY total_visits DESC;


-- ▶ Q9. Final deck composition (across all winning runs)
--   "What does a winning deck look like on average?"
SELECT
    df.card_id,
    COUNT(DISTINCT df.run_id)               AS runs_with_card,
    SUM(df.count)                           AS total_copies,
    ROUND(AVG(df.count)::numeric, 2)        AS avg_copies_per_run
FROM deck_final df
JOIN run r ON r.run_id = df.run_id
WHERE r.outcome = 'boss_win'
GROUP BY df.card_id
ORDER BY total_copies DESC;


-- ▶ Q10. Recent submission velocity
--   "Are people still sending data? Spike from a release?"
--   Buckets by day, oldest first.
SELECT
    DATE_TRUNC('day', ingested_at)::date    AS day,
    COUNT(*)                                AS runs_submitted
FROM run
GROUP BY day
ORDER BY day DESC
LIMIT 30;


-- ▶ Q11. Locale split
--   "Are EN-GB and PT-BR players engaging similarly?"
SELECT
    locale,
    COUNT(*)                                AS runs,
    COUNT(*) FILTER (WHERE outcome = 'boss_win')   AS wins,
    ROUND(AVG(duration_sec))                AS avg_dur_sec
FROM run
GROUP BY locale
ORDER BY runs DESC;


-- =========================================================================
-- Schema version 2 queries — per-battle telemetry
-- These work only on runs submitted from clients that produced SL2
-- payloads. Old SL1 runs have no rows in `battle` / `battle_enemy`.
-- =========================================================================


-- ▶ Q12. Difficulty curve by floor
--   "On which floors do battles become punishing?"
--   Average damage taken and average turns by floor, separated by
--   regular vs boss encounter. Used to detect a difficulty spike
--   (e.g. floor 5 doubles avg_damage relative to floor 4).
SELECT
    floor,
    encounter_type,
    COUNT(*)                                AS battles,
    ROUND(AVG(duration_turns), 1)           AS avg_turns,
    ROUND(AVG(damage_taken), 1)             AS avg_damage_taken,
    COUNT(*) FILTER (WHERE outcome = 'player_died') AS deaths
FROM battle
GROUP BY floor, encounter_type
ORDER BY floor, encounter_type;


-- ▶ Q13. Which species deals the most damage?
--   Cross-joins battle.damage_taken (player HP lost) over the species
--   present in that fight. NOTE: this attributes damage to the whole
--   encounter composition; per-enemy attribution requires the future
--   schema_version 3 hook discussed in the report's "future work".
SELECT
    s.display_name,
    COUNT(DISTINCT b.battle_id)             AS battles_appeared_in,
    SUM(b.damage_taken)                     AS total_player_damage_across_fights,
    ROUND(AVG(b.damage_taken), 1)           AS avg_player_damage_per_fight
FROM battle b
JOIN battle_enemy be ON be.battle_id = b.battle_id
JOIN species s ON s.species_id = be.species_id
GROUP BY s.display_name
ORDER BY total_player_damage_across_fights DESC;


-- ▶ Q14. How much damage does each species absorb before going down?
--   Damage taken BY this enemy (player damage output) — useful to spot
--   tankiness imbalances. Pacified enemies show low damage_taken;
--   killed ones show the full HP. The gap between aggressive_avg and
--   pacified_avg gives an indication of how much HP-erosion the
--   pacifist route requires.
SELECT
    s.display_name,
    COUNT(*) FILTER (WHERE be.fate = 'killed_aggressive') AS killed,
    ROUND(AVG(be.damage_taken) FILTER (WHERE be.fate = 'killed_aggressive'), 1) AS avg_damage_when_killed,
    COUNT(*) FILTER (WHERE be.fate = 'pacified')          AS pacified,
    ROUND(AVG(be.damage_taken) FILTER (WHERE be.fate = 'pacified'), 1) AS avg_damage_when_pacified
FROM battle_enemy be
JOIN species s ON s.species_id = be.species_id
GROUP BY s.display_name
ORDER BY killed + pacified DESC;


-- ▶ Q15. Pacifist route is longer — by how much?
--   Compares average turns-per-fight for fights ending in `all_pacified`
--   vs `all_killed`. Quantifies the pacifism tax.
SELECT
    outcome,
    COUNT(*)                                AS fights,
    ROUND(AVG(duration_turns), 1)           AS avg_turns,
    ROUND(AVG(damage_taken), 1)             AS avg_damage_taken
FROM battle
WHERE outcome IN ('all_killed', 'all_pacified', 'mixed')
GROUP BY outcome
ORDER BY avg_turns DESC;


-- ▶ Q16. Clean battle rate by encounter type
--   "How often does the player walk out of a fight at full HP?"
--   Pacifist designs reward clean battles via the cruzeiros bonus —
--   if clean_rate for boss fights is <5%, the bonus rarely fires.
SELECT
    encounter_type,
    COUNT(*)                                AS battles,
    COUNT(*) FILTER (WHERE clean = TRUE)    AS clean_battles,
    ROUND(100.0 * COUNT(*) FILTER (WHERE clean = TRUE)
          / NULLIF(COUNT(*), 0), 1)         AS clean_pct
FROM battle
GROUP BY encounter_type;


-- ▶ Q17. Encounter composition lethality
--   "Are 3-enemy fights disproportionately deadly?"
--   Counts kills caused (player_died outcome) per encounter size.
SELECT
    composition_size,
    COUNT(*)                                AS fights,
    COUNT(*) FILTER (WHERE outcome = 'player_died') AS player_deaths,
    ROUND(100.0 * COUNT(*) FILTER (WHERE outcome = 'player_died')
          / NULLIF(COUNT(*), 0), 1)         AS death_rate_pct
FROM (
    SELECT b.battle_id, b.outcome,
           COUNT(be.species_id) AS composition_size
    FROM battle b
    JOIN battle_enemy be ON be.battle_id = b.battle_id
    GROUP BY b.battle_id, b.outcome
) sized
GROUP BY composition_size
ORDER BY composition_size;


-- =========================================================================
-- Schema version 3 queries — per-card play / draw counters
-- These work only on runs submitted from clients that produced SL3
-- payloads. Old SL1/SL2 runs have no rows in `card_play_count`.
-- =========================================================================


-- ▶ Q18. Dead-card detection
--   "Which cards get drawn but rarely played?"
--   Aggregates over all runs: total times each card was drawn vs played.
--   Low play_rate is a strong signal — the card either costs too much
--   relative to its impact, or fires only in a narrow window the
--   player rarely hits.
SELECT
    card_id,
    SUM(drawn)                              AS total_drawn,
    SUM(played)                             AS total_played,
    ROUND(100.0 * SUM(played)
          / NULLIF(SUM(drawn), 0), 1)       AS play_rate_pct
FROM card_play_count
GROUP BY card_id
HAVING SUM(drawn) >= 5  -- ignore cards seen too few times to be meaningful
ORDER BY play_rate_pct ASC;     -- worst offenders first


-- ▶ Q19. Cross-reference: pick rate vs play rate
--   "Which cards are popular at reward time but disappointing in hand?"
--   High pick_rate + low play_rate is the worst combination — the card
--   LOOKS good but feels bad to play. High pick + high play is a
--   staple. Low pick + high play is a hidden gem.
WITH picks AS (
    SELECT picked AS card_id, COUNT(*) AS times_picked
    FROM card_acquisition
    WHERE picked IS NOT NULL
    GROUP BY picked
),
skips AS (
    SELECT card_id, COUNT(*) AS times_skipped
    FROM card_acquisition_skipped
    GROUP BY card_id
),
plays AS (
    SELECT card_id,
           SUM(drawn) AS total_drawn,
           SUM(played) AS total_played
    FROM card_play_count
    GROUP BY card_id
)
SELECT
    COALESCE(pl.card_id, p.card_id, s.card_id)       AS card_id,
    COALESCE(p.times_picked, 0)                      AS picked,
    COALESCE(s.times_skipped, 0)                     AS skipped,
    ROUND(100.0 * COALESCE(p.times_picked, 0) /
          NULLIF(COALESCE(p.times_picked, 0) + COALESCE(s.times_skipped, 0), 0), 1) AS pick_rate_pct,
    COALESCE(pl.total_drawn, 0)                      AS drawn,
    COALESCE(pl.total_played, 0)                     AS played,
    ROUND(100.0 * COALESCE(pl.total_played, 0)
          / NULLIF(COALESCE(pl.total_drawn, 0), 0), 1) AS play_rate_pct
FROM plays pl
FULL OUTER JOIN picks p USING (card_id)
FULL OUTER JOIN skips s USING (card_id)
ORDER BY (COALESCE(pl.total_drawn, 0)) DESC;


-- ▶ Q20. Winning vs losing run play habits
--   "Do winning runs play different cards than losing ones?"
--   Compares average play count per card_id between boss_win and died
--   outcomes. A card with much higher play count in wins is a
--   "winning signature"; same applies in reverse for losing runs.
SELECT
    cpc.card_id,
    ROUND(AVG(cpc.played) FILTER (WHERE r.outcome = 'boss_win'), 1) AS avg_played_in_wins,
    ROUND(AVG(cpc.played) FILTER (WHERE r.outcome = 'died'),    1) AS avg_played_in_deaths,
    COUNT(*) FILTER (WHERE r.outcome = 'boss_win')                 AS appears_in_wins,
    COUNT(*) FILTER (WHERE r.outcome = 'died')                     AS appears_in_deaths
FROM card_play_count cpc
JOIN run r ON r.run_id = cpc.run_id
GROUP BY cpc.card_id
ORDER BY avg_played_in_wins DESC NULLS LAST;


-- =========================================================================
-- Schema version 4 queries — defense usage stats
-- These work only on runs submitted from clients that produced SL4
-- payloads. Old SL1/SL2/SL3 runs have no rows in `run_defense_stats`.
-- =========================================================================


-- ▶ Q21. Are players using active defense at all?
--   "How many runs end without triggering a single parry or dodge?"
--   If this number is high, the mechanic isn't being communicated.
--   The 'never_used_active' column is the most damning — a player
--   finished a whole run without pressing Z or X even once.
SELECT
    COUNT(*)                                                   AS total_runs,
    COUNT(*) FILTER (WHERE dodges_triggered = 0
                       AND parries_triggered = 0)              AS never_used_active,
    ROUND(AVG(dodges_triggered), 1)                            AS avg_dodge_triggers,
    ROUND(AVG(parries_triggered), 1)                           AS avg_parry_triggers,
    ROUND(AVG(block_gained), 1)                                AS avg_block_gained
FROM run_defense_stats;


-- ▶ Q22. Active-defense success rate
--   "When a player triggers parry / dodge, how often does it work?"
--   Sub-20% success_rate = timing window is too punishing.
--   Over 90% = system is too lenient (free defense, no skill cap).
--   This is the headline tuning metric for the Parry / Dodge timers.
SELECT
    'dodge' AS action,
    SUM(dodges_triggered) AS total_triggered,
    SUM(dodges_successful) AS total_successful,
    ROUND(100.0 * SUM(dodges_successful)
          / NULLIF(SUM(dodges_triggered), 0), 1) AS success_rate_pct
FROM run_defense_stats
UNION ALL
SELECT
    'parry' AS action,
    SUM(parries_triggered),
    SUM(parries_successful),
    ROUND(100.0 * SUM(parries_successful)
          / NULLIF(SUM(parries_triggered), 0), 1)
FROM run_defense_stats;


-- ▶ Q23. Defense usage by outcome — does using active defense matter?
--   "Do players who use parry / dodge actually survive more?"
--   Compares average defense usage between boss_win and died runs.
--   If wins skew dramatically toward more active defense, the design
--   intent (skill matters) is validated empirically. This is the
--   single most important query for justifying the design pillar.
SELECT
    r.outcome,
    COUNT(*)                                       AS runs,
    ROUND(AVG(ds.dodges_triggered), 1)             AS avg_dodge_triggers,
    ROUND(AVG(ds.dodges_successful), 1)            AS avg_dodge_successes,
    ROUND(AVG(ds.parries_triggered), 1)            AS avg_parry_triggers,
    ROUND(AVG(ds.parries_successful), 1)           AS avg_parry_successes,
    ROUND(AVG(ds.block_gained), 1)                 AS avg_block_gained
FROM run_defense_stats ds
JOIN run r ON r.run_id = ds.run_id
GROUP BY r.outcome
ORDER BY r.outcome;


-- =========================================================================
-- v5 queries — event_choice and points (schema_version >= 5)
-- =========================================================================
-- The next three blocks read tables introduced in v5. They naturally
-- skip runs from older schema versions (those tables are empty for them).


-- ▶ Q24. Event choice popularity — which fork wins per event?
--   "When players see Rivalidade, do they side with Cururupeba, Ipupiara,
--   or just watch? Do they pick the gold options in Oferenda / Brasas?"
--   Pacifist groups (c1 in Rivalidade, c1 in Oferenda, c1 in Brasas) vs
--   the gold-grab options surface route-coherence signal.
SELECT
    event_id,
    choice_id,
    COUNT(*)                                       AS times_picked,
    ROUND(100.0 * COUNT(*) /
        SUM(COUNT(*)) OVER (PARTITION BY event_id), 1) AS pct_of_event
FROM event_choice
GROUP BY event_id, choice_id
ORDER BY event_id, times_picked DESC;


-- ▶ Q25. Points earned per outcome — does winning actually pay better?
--   "How does the Points award scale across boss_win / died /
--   died_before_boss?" Sanity check on the validity-multiplier model
--   in award_battle / award_run_complete.
SELECT
    r.outcome,
    COUNT(*)                                       AS runs,
    ROUND(AVG(rp.total))                           AS avg_total,
    MIN(rp.total)                                  AS min_total,
    MAX(rp.total)                                  AS max_total
FROM run_points rp
JOIN run r ON r.run_id = rp.run_id
GROUP BY r.outcome
ORDER BY avg_total DESC;


-- ▶ Q26. Top points-source split across the player base — what is
--   actually paying the bills meta-progression-wise?
--   "Are players grinding minigames or earning through combats?" If
--   combat dominates by ~95%, the minigames are flavour-only; if
--   minigames are ~30%+, the hub loop is engaging on its own merits.
SELECT
    source,
    COUNT(DISTINCT run_id)                         AS runs_contributing,
    ROUND(AVG(amount), 1)                          AS avg_per_run,
    SUM(amount)                                    AS lifetime_total
FROM run_points_by_source
GROUP BY source
ORDER BY lifetime_total DESC;
