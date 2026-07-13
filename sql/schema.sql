-- =========================================================================
-- Sinless Land — Run telemetry schema (PostgreSQL 13+)
-- =========================================================================
-- Apply once with:
--     createdb sinless_land
--     psql -d sinless_land -f sql/schema.sql
--
-- One row in `run` for every player run that was ever submitted. Variable-
-- cardinality data (karma per species, room visits, card acquisitions, etc.)
-- lives in child tables joined by run_id, so the schema scales to whatever
-- a future run adds without ALTER-ing the parent.
--
-- run_id is stored as TEXT not UUID. The game generates a 16-byte random
-- hex formatted UUID-like (8-4-4-4-12) but doesn't set the RFC variant bits,
-- so strict UUID validation could reject otherwise-valid ids. TEXT keeps
-- ingestion robust to game-side format drift.
-- =========================================================================

BEGIN;

-- -------------------------------------------------------------------------
-- Lookup: room types (matches Room.Type enum order in the game)
-- -------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS room_type (
    room_type_id SMALLINT PRIMARY KEY,
    name         TEXT NOT NULL UNIQUE
);

INSERT INTO room_type (room_type_id, name) VALUES
    (0, 'NOT_ASSIGNED'),
    (1, 'MONSTER'),
    (2, 'TREASURE'),
    (3, 'CAMPFIRE'),
    (4, 'SHOP'),
    (5, 'BOSS'),
    (6, 'EVENT'),
    (7, 'ELITE')
ON CONFLICT (room_type_id) DO NOTHING;


-- -------------------------------------------------------------------------
-- Lookup: known species ids → display names (for friendlier reports)
-- -------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS species (
    species_id   TEXT PRIMARY KEY,
    display_name TEXT NOT NULL,
    tribe        TEXT
);

INSERT INTO species (species_id, display_name, tribe) VALUES
    ('saci',             'Saci',             NULL),
    ('cururupeba',       'Cururupeba',       'cururupeba'),
    ('cururupeba_ancia', 'Cururupeba Anciã', 'cururupeba'),
    ('ipupiara',         'Ipupiara',         NULL)
ON CONFLICT (species_id) DO NOTHING;


-- -------------------------------------------------------------------------
-- The headline table: one row per run
-- -------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS run (
    run_id            TEXT PRIMARY KEY,                                   -- game-generated UUID-ish hex
    schema_version    SMALLINT NOT NULL,                                  -- bump on incompatible game changes
    locale            TEXT NOT NULL,                                      -- 'pt_BR' / 'en_GB'
    started_at        TIMESTAMPTZ NOT NULL,                               -- converted from unix
    ended_at          TIMESTAMPTZ NOT NULL,
    duration_sec      INTEGER NOT NULL CHECK (duration_sec >= 0),
    outcome           TEXT NOT NULL CHECK (outcome IN
                          ('boss_win', 'died', 'abandoned', 'in_progress')),
    max_floor_reached SMALLINT NOT NULL CHECK (max_floor_reached >= 0),
    gold_final        INTEGER,                                            -- NULL on death-screen submissions
    is_dev_run        BOOLEAN,                                            -- v7+: TRUE = developer/editor run; NULL = pre-v7 (unknown)
    ingested_at       TIMESTAMPTZ NOT NULL DEFAULT NOW()                  -- when WE received it
);


-- -------------------------------------------------------------------------
-- Karma aggregates (1:1 with run)
-- -------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS karma_summary (
    run_id        TEXT PRIMARY KEY REFERENCES run(run_id) ON DELETE CASCADE,
    pacifist      INTEGER NOT NULL DEFAULT 0,
    aggression    INTEGER NOT NULL DEFAULT 0,
    self_defense  INTEGER NOT NULL DEFAULT 0,
    sd_aggravator INTEGER NOT NULL DEFAULT 0,
    total_score   INTEGER NOT NULL DEFAULT 0
);


-- -------------------------------------------------------------------------
-- Karma broken down by species (1:N with run; 0..N rows per run)
-- -------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS karma_per_species (
    run_id       TEXT NOT NULL REFERENCES run(run_id) ON DELETE CASCADE,
    species_id   TEXT NOT NULL REFERENCES species(species_id),
    pacifist     INTEGER NOT NULL DEFAULT 0,
    aggression   INTEGER NOT NULL DEFAULT 0,
    self_defense INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (run_id, species_id)
);


-- -------------------------------------------------------------------------
-- Room visit counts per run (1:N; one row per visited type)
-- -------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS room_visit (
    run_id       TEXT NOT NULL REFERENCES run(run_id) ON DELETE CASCADE,
    room_type_id SMALLINT NOT NULL REFERENCES room_type(room_type_id),
    visit_count  SMALLINT NOT NULL CHECK (visit_count > 0),
    PRIMARY KEY (run_id, room_type_id)
);


-- -------------------------------------------------------------------------
-- One row per card-pick decision (1:N with run)
-- Skips are kept as rows with picked = NULL so we can see what was rejected
-- -------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS card_acquisition (
    acquisition_id BIGSERIAL PRIMARY KEY,
    run_id         TEXT NOT NULL REFERENCES run(run_id) ON DELETE CASCADE,
    floor          SMALLINT NOT NULL,
    source         TEXT NOT NULL CHECK (source IN ('reward', 'shop', 'treasure', 'elite_reward')),
    picked         TEXT,                          -- card id, NULL on skip
    cost           INTEGER NOT NULL DEFAULT 0     -- cruzeiros spent (shop only)
);


-- Cards that were offered alongside the picked one but not taken (1:N with
-- card_acquisition). Only meaningful when source = 'reward' (3-card screen)
-- or source = 'treasure' (single-card screen, skip → 1 row here).
CREATE TABLE IF NOT EXISTS card_acquisition_skipped (
    acquisition_id BIGINT NOT NULL
                   REFERENCES card_acquisition(acquisition_id) ON DELETE CASCADE,
    card_id        TEXT NOT NULL,
    PRIMARY KEY (acquisition_id, card_id)
);


-- -------------------------------------------------------------------------
-- One row per card removal (campfire or shop)
-- -------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS card_removal (
    removal_id BIGSERIAL PRIMARY KEY,
    run_id     TEXT NOT NULL REFERENCES run(run_id) ON DELETE CASCADE,
    floor      SMALLINT NOT NULL,
    card_id    TEXT NOT NULL,
    cost       INTEGER NOT NULL DEFAULT 0
);


-- -------------------------------------------------------------------------
-- Final deck snapshot (1:N with run, 1 row per unique card id)
-- The `count` column lets us see deck composition without exploding into
-- 12-15 rows of duplicates.
-- -------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS deck_final (
    run_id  TEXT NOT NULL REFERENCES run(run_id) ON DELETE CASCADE,
    card_id TEXT NOT NULL,
    count   SMALLINT NOT NULL CHECK (count > 0),
    PRIMARY KEY (run_id, card_id)
);


-- -------------------------------------------------------------------------
-- Per-battle telemetry (introduced in schema_version 2 / wire format SL2:)
--
-- Captures one row per battle (regular OR boss) plus one row per enemy
-- in each battle. Lets analysis answer "which species kills the most
-- players", "is boss battle disproportionately punishing", "do
-- pacifist runs take longer per fight" — questions v1's aggregate
-- karma counts cannot reach.
--
-- Old SL1 payloads have empty `battles` arrays; rows simply aren't
-- inserted for those runs. Backward-compatible.
-- -------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS battle (
    battle_id       BIGSERIAL PRIMARY KEY,
    run_id          TEXT NOT NULL REFERENCES run(run_id) ON DELETE CASCADE,
    floor           SMALLINT NOT NULL,
    encounter_type  TEXT NOT NULL CHECK (encounter_type IN ('regular', 'boss')),
    duration_turns  SMALLINT NOT NULL CHECK (duration_turns >= 0),
    damage_taken    INTEGER NOT NULL DEFAULT 0,
    clean           BOOLEAN NOT NULL,
    outcome         TEXT NOT NULL CHECK (outcome IN
                        ('all_killed', 'all_pacified', 'mixed', 'player_died'))
);

-- `damage_dealt` (schema_version 6 / SL6:) is the HP this enemy removed
-- FROM the player (post-block, post-parry); `damage_taken` is HP the player
-- removed from the enemy. The column is additive and defaults to 0, so v2-v5
-- payloads (which omit it) ingest unchanged.
CREATE TABLE IF NOT EXISTS battle_enemy (
    battle_id     BIGINT NOT NULL REFERENCES battle(battle_id) ON DELETE CASCADE,
    species_id    TEXT NOT NULL REFERENCES species(species_id),
    slot_index    SMALLINT NOT NULL CHECK (slot_index >= 0),
    fate          TEXT NOT NULL CHECK (fate IN
                      ('killed_aggressive', 'killed_defensive', 'pacified', 'survived')),
    damage_taken  INTEGER NOT NULL DEFAULT 0,
    damage_dealt  INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (battle_id, slot_index)
);


-- -------------------------------------------------------------------------
-- Per-card play / draw counters (introduced in schema_version 3 / SL3:)
--
-- For each card_id this run saw at least once, how many times it was
-- drawn into the hand and how many times it was played. The ratio
-- played / drawn is the single most useful signal for spotting "dead
-- cards" — cards that show up but never go down (wrong context, wrong
-- cost, wrong rarity).
--
-- Pre-SL3 payloads have no `card_plays` dict; the ingester skips this
-- table for those, so the union of v1 / v2 / v3 data stays valid.
-- -------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS card_play_count (
    run_id   TEXT NOT NULL REFERENCES run(run_id) ON DELETE CASCADE,
    card_id  TEXT NOT NULL,
    drawn    INTEGER NOT NULL DEFAULT 0 CHECK (drawn >= 0),
    played   INTEGER NOT NULL DEFAULT 0 CHECK (played >= 0),
    PRIMARY KEY (run_id, card_id)
);


-- -------------------------------------------------------------------------
-- Defense usage stats (introduced in schema_version 4 / SL4:)
--
-- One row per run, capturing how often the player used each of the
-- three defensive pillars (Block / Parry / Dodge) and how successful
-- those uses were. The ratio successful/triggered for dodge and parry
-- is the headline metric — if a player triggers parry 30 times and
-- never lands one, the timing window is probably too narrow; if every
-- single trigger lands, the system is too lenient.
--
-- Pre-SL4 payloads have no `defense_stats` dict; the ingester skips
-- this table for those, keeping v1/v2/v3 runs queryable as before.
-- -------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS run_defense_stats (
    run_id              TEXT PRIMARY KEY REFERENCES run(run_id) ON DELETE CASCADE,
    dodges_triggered    INTEGER NOT NULL DEFAULT 0 CHECK (dodges_triggered >= 0),
    dodges_successful   INTEGER NOT NULL DEFAULT 0 CHECK (dodges_successful >= 0),
    parries_triggered   INTEGER NOT NULL DEFAULT 0 CHECK (parries_triggered >= 0),
    parries_successful  INTEGER NOT NULL DEFAULT 0 CHECK (parries_successful >= 0),
    block_gained        INTEGER NOT NULL DEFAULT 0 CHECK (block_gained >= 0)
);


-- -------------------------------------------------------------------------
-- Per-event-room decisions (introduced in schema_version 5 / wire SL5:)
--
-- One row per resolved event. Decoupled from card_acquisition so
-- non-card narrative choices have their own analysis surface:
-- "which fork of Rivalidade wins?", "do pacifists ever take the
-- Oferenda gold?", "Brasas reach varies by player skill".
--
-- Pre-SL5 payloads have no `event_choices` array; the ingester skips
-- this table for those, so older runs remain valid.
-- -------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS event_choice (
    event_choice_id BIGSERIAL PRIMARY KEY,
    run_id          TEXT NOT NULL REFERENCES run(run_id) ON DELETE CASCADE,
    floor           SMALLINT NOT NULL,
    event_id        TEXT NOT NULL,                    -- e.g. 'rivalidade'
    choice_id       TEXT NOT NULL,                    -- e.g. 'c1' / 'c2'
    gold_delta      INTEGER NOT NULL DEFAULT 0        -- cruzeiros gain/loss
);


-- -------------------------------------------------------------------------
-- Meta-progression points snapshot (introduced in schema_version 5)
--
-- Pontos de Experiência is a separate axis from karma — points never
-- decay, accumulate across runs, and unlock cards/cosmetics. This
-- table mirrors the Points autoload's state at the moment the run
-- ended. by_source lives as a separate table so adding new source
-- buckets doesn't require ALTER.
-- -------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS run_points (
    run_id      TEXT PRIMARY KEY REFERENCES run(run_id) ON DELETE CASCADE,
    total       INTEGER NOT NULL DEFAULT 0 CHECK (total >= 0)
);

CREATE TABLE IF NOT EXISTS run_points_by_source (
    run_id  TEXT NOT NULL REFERENCES run(run_id) ON DELETE CASCADE,
    source  TEXT NOT NULL,                  -- combat / pacify / clean / minigame / run_complete
    amount  INTEGER NOT NULL DEFAULT 0 CHECK (amount >= 0),
    PRIMARY KEY (run_id, source)
);

CREATE TABLE IF NOT EXISTS run_points_unlocked (
    run_id   TEXT NOT NULL REFERENCES run(run_id) ON DELETE CASCADE,
    item_id  TEXT NOT NULL,
    PRIMARY KEY (run_id, item_id)
);


-- -------------------------------------------------------------------------
-- Campfire rests (introduced in schema_version 6 / wire SL6:)
--
-- One row per campfire where the player chose to REST (heal) instead of
-- removing a card. Lets analysis answer "do players rest or thin their
-- deck at campfires?" and "how much HP does a rest actually restore?".
--
-- Pre-SL6 payloads have no `campfire_rests` array; the ingester skips
-- this table for those, so older runs remain valid.
-- -------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS campfire_rest (
    campfire_rest_id BIGSERIAL PRIMARY KEY,
    run_id           TEXT NOT NULL REFERENCES run(run_id) ON DELETE CASCADE,
    floor            SMALLINT NOT NULL,
    heal             INTEGER NOT NULL DEFAULT 0 CHECK (heal >= 0)
);


-- -------------------------------------------------------------------------
-- Indexes — pre-created for the queries you'll write most
-- -------------------------------------------------------------------------
CREATE INDEX IF NOT EXISTS idx_run_outcome    ON run(outcome);
CREATE INDEX IF NOT EXISTS idx_run_ingested   ON run(ingested_at);
CREATE INDEX IF NOT EXISTS idx_run_locale     ON run(locale);
CREATE INDEX IF NOT EXISTS idx_acq_picked     ON card_acquisition(picked);
CREATE INDEX IF NOT EXISTS idx_acq_source     ON card_acquisition(source);
CREATE INDEX IF NOT EXISTS idx_acq_run        ON card_acquisition(run_id);
CREATE INDEX IF NOT EXISTS idx_rem_card       ON card_removal(card_id);
CREATE INDEX IF NOT EXISTS idx_deck_card      ON deck_final(card_id);
CREATE INDEX IF NOT EXISTS idx_battle_run     ON battle(run_id);
CREATE INDEX IF NOT EXISTS idx_battle_floor   ON battle(floor);
CREATE INDEX IF NOT EXISTS idx_battle_outcome ON battle(outcome);
CREATE INDEX IF NOT EXISTS idx_be_species     ON battle_enemy(species_id);
CREATE INDEX IF NOT EXISTS idx_be_fate        ON battle_enemy(fate);
CREATE INDEX IF NOT EXISTS idx_cpc_card       ON card_play_count(card_id);
CREATE INDEX IF NOT EXISTS idx_evt_event       ON event_choice(event_id);
CREATE INDEX IF NOT EXISTS idx_evt_choice      ON event_choice(choice_id);
CREATE INDEX IF NOT EXISTS idx_evt_run         ON event_choice(run_id);
CREATE INDEX IF NOT EXISTS idx_rps_source      ON run_points_by_source(source);
CREATE INDEX IF NOT EXISTS idx_rpu_item        ON run_points_unlocked(item_id);
CREATE INDEX IF NOT EXISTS idx_cfr_run         ON campfire_rest(run_id);

COMMIT;
