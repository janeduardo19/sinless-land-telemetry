-- =========================================================================
-- Sinless Land — Run telemetry schema (SQLite port)
-- =========================================================================
-- A zero-setup mirror of schema.sql for local prototyping and for running
-- this repo end to end without a Postgres server:
--
--     sqlite3 runs.db < sql/schema_sqlite.sql
--     python pipeline/ingest_runs.py data/sample_runs.txt runs.db
--
-- The relational design is identical to the Postgres schema; only the
-- dialect-specific bits differ:
--   - BIGSERIAL          -> INTEGER PRIMARY KEY AUTOINCREMENT
--   - TIMESTAMPTZ        -> TEXT (ISO-8601, written via datetime(?,'unixepoch'))
--   - to_timestamp()     -> handled in the ingester's SQLiteAdapter
--   - NOW()              -> CURRENT_TIMESTAMP
--
-- Postgres remains the reference / production target (see schema.sql).
-- =========================================================================

PRAGMA foreign_keys = ON;

-- ---- Lookups -----------------------------------------------------------
CREATE TABLE IF NOT EXISTS room_type (
    room_type_id INTEGER PRIMARY KEY,
    name         TEXT NOT NULL UNIQUE
);
INSERT OR IGNORE INTO room_type (room_type_id, name) VALUES
    (0, 'NOT_ASSIGNED'), (1, 'MONSTER'), (2, 'TREASURE'), (3, 'CAMPFIRE'),
    (4, 'SHOP'), (5, 'BOSS'), (6, 'EVENT'), (7, 'ELITE');

CREATE TABLE IF NOT EXISTS species (
    species_id   TEXT PRIMARY KEY,
    display_name TEXT NOT NULL,
    tribe        TEXT
);
INSERT OR IGNORE INTO species (species_id, display_name, tribe) VALUES
    ('saci', 'Saci', NULL),
    ('cururupeba', 'Cururupeba', 'cururupeba'),
    ('cururupeba_ancia', 'Cururupeba Ancia', 'cururupeba'),
    ('ipupiara', 'Ipupiara', NULL);

-- ---- Headline table ----------------------------------------------------
CREATE TABLE IF NOT EXISTS run (
    run_id            TEXT PRIMARY KEY,
    schema_version    INTEGER NOT NULL,
    locale            TEXT NOT NULL,
    started_at        TEXT NOT NULL,
    ended_at          TEXT NOT NULL,
    duration_sec      INTEGER NOT NULL CHECK (duration_sec >= 0),
    outcome           TEXT NOT NULL CHECK (outcome IN
                          ('boss_win', 'died', 'abandoned', 'in_progress')),
    max_floor_reached INTEGER NOT NULL CHECK (max_floor_reached >= 0),
    gold_final        INTEGER,
    is_dev_run        INTEGER,  -- v7+: 1 = developer/editor run; NULL = pre-v7 (unknown)
    ingested_at       TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS karma_summary (
    run_id        TEXT PRIMARY KEY REFERENCES run(run_id) ON DELETE CASCADE,
    pacifist      INTEGER NOT NULL DEFAULT 0,
    aggression    INTEGER NOT NULL DEFAULT 0,
    self_defense  INTEGER NOT NULL DEFAULT 0,
    sd_aggravator INTEGER NOT NULL DEFAULT 0,
    total_score   INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS karma_per_species (
    run_id       TEXT NOT NULL REFERENCES run(run_id) ON DELETE CASCADE,
    species_id   TEXT NOT NULL REFERENCES species(species_id),
    pacifist     INTEGER NOT NULL DEFAULT 0,
    aggression   INTEGER NOT NULL DEFAULT 0,
    self_defense INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (run_id, species_id)
);

CREATE TABLE IF NOT EXISTS room_visit (
    run_id       TEXT NOT NULL REFERENCES run(run_id) ON DELETE CASCADE,
    room_type_id INTEGER NOT NULL REFERENCES room_type(room_type_id),
    visit_count  INTEGER NOT NULL CHECK (visit_count > 0),
    PRIMARY KEY (run_id, room_type_id)
);

CREATE TABLE IF NOT EXISTS card_acquisition (
    acquisition_id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id         TEXT NOT NULL REFERENCES run(run_id) ON DELETE CASCADE,
    floor          INTEGER NOT NULL,
    source         TEXT NOT NULL CHECK (source IN ('reward', 'shop', 'treasure', 'elite_reward')),
    picked         TEXT,
    cost           INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS card_acquisition_skipped (
    acquisition_id INTEGER NOT NULL
                   REFERENCES card_acquisition(acquisition_id) ON DELETE CASCADE,
    card_id        TEXT NOT NULL,
    PRIMARY KEY (acquisition_id, card_id)
);

CREATE TABLE IF NOT EXISTS card_removal (
    removal_id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id     TEXT NOT NULL REFERENCES run(run_id) ON DELETE CASCADE,
    floor      INTEGER NOT NULL,
    card_id    TEXT NOT NULL,
    cost       INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS deck_final (
    run_id  TEXT NOT NULL REFERENCES run(run_id) ON DELETE CASCADE,
    card_id TEXT NOT NULL,
    count   INTEGER NOT NULL CHECK (count > 0),
    PRIMARY KEY (run_id, card_id)
);

CREATE TABLE IF NOT EXISTS battle (
    battle_id       INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id          TEXT NOT NULL REFERENCES run(run_id) ON DELETE CASCADE,
    floor           INTEGER NOT NULL,
    encounter_type  TEXT NOT NULL CHECK (encounter_type IN ('regular', 'boss')),
    duration_turns  INTEGER NOT NULL CHECK (duration_turns >= 0),
    damage_taken    INTEGER NOT NULL DEFAULT 0,
    clean           INTEGER NOT NULL,
    outcome         TEXT NOT NULL CHECK (outcome IN
                        ('all_killed', 'all_pacified', 'mixed', 'player_died'))
);

CREATE TABLE IF NOT EXISTS battle_enemy (
    battle_id     INTEGER NOT NULL REFERENCES battle(battle_id) ON DELETE CASCADE,
    species_id    TEXT NOT NULL REFERENCES species(species_id),
    slot_index    INTEGER NOT NULL CHECK (slot_index >= 0),
    fate          TEXT NOT NULL CHECK (fate IN
                      ('killed_aggressive', 'killed_defensive', 'pacified', 'survived')),
    damage_taken  INTEGER NOT NULL DEFAULT 0,
    damage_dealt  INTEGER NOT NULL DEFAULT 0,  -- v6: HP this enemy removed from the player
    PRIMARY KEY (battle_id, slot_index)
);

CREATE TABLE IF NOT EXISTS card_play_count (
    run_id   TEXT NOT NULL REFERENCES run(run_id) ON DELETE CASCADE,
    card_id  TEXT NOT NULL,
    drawn    INTEGER NOT NULL DEFAULT 0 CHECK (drawn >= 0),
    played   INTEGER NOT NULL DEFAULT 0 CHECK (played >= 0),
    PRIMARY KEY (run_id, card_id)
);

CREATE TABLE IF NOT EXISTS run_defense_stats (
    run_id              TEXT PRIMARY KEY REFERENCES run(run_id) ON DELETE CASCADE,
    dodges_triggered    INTEGER NOT NULL DEFAULT 0 CHECK (dodges_triggered >= 0),
    dodges_successful   INTEGER NOT NULL DEFAULT 0 CHECK (dodges_successful >= 0),
    parries_triggered   INTEGER NOT NULL DEFAULT 0 CHECK (parries_triggered >= 0),
    parries_successful  INTEGER NOT NULL DEFAULT 0 CHECK (parries_successful >= 0),
    block_gained        INTEGER NOT NULL DEFAULT 0 CHECK (block_gained >= 0)
);

-- v5 tables (event_choice, run_points*) and the v6 table (campfire_rest)
-- below. The v6 sample generator populates all of them; the schema also
-- accepts older payloads, which simply leave the newer tables empty.
CREATE TABLE IF NOT EXISTS event_choice (
    event_choice_id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id          TEXT NOT NULL REFERENCES run(run_id) ON DELETE CASCADE,
    floor           INTEGER NOT NULL,
    event_id        TEXT NOT NULL,
    choice_id       TEXT NOT NULL,
    gold_delta      INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS run_points (
    run_id TEXT PRIMARY KEY REFERENCES run(run_id) ON DELETE CASCADE,
    total  INTEGER NOT NULL DEFAULT 0 CHECK (total >= 0)
);

CREATE TABLE IF NOT EXISTS run_points_by_source (
    run_id TEXT NOT NULL REFERENCES run(run_id) ON DELETE CASCADE,
    source TEXT NOT NULL,
    amount INTEGER NOT NULL DEFAULT 0 CHECK (amount >= 0),
    PRIMARY KEY (run_id, source)
);

CREATE TABLE IF NOT EXISTS run_points_unlocked (
    run_id  TEXT NOT NULL REFERENCES run(run_id) ON DELETE CASCADE,
    item_id TEXT NOT NULL,
    PRIMARY KEY (run_id, item_id)
);

-- v6: one row per campfire where the player rested instead of removing a card.
CREATE TABLE IF NOT EXISTS campfire_rest (
    campfire_rest_id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id           TEXT NOT NULL REFERENCES run(run_id) ON DELETE CASCADE,
    floor            INTEGER NOT NULL,
    heal             INTEGER NOT NULL DEFAULT 0 CHECK (heal >= 0)
);

-- ---- Indexes -----------------------------------------------------------
CREATE INDEX IF NOT EXISTS idx_run_outcome    ON run(outcome);
CREATE INDEX IF NOT EXISTS idx_run_locale     ON run(locale);
CREATE INDEX IF NOT EXISTS idx_acq_picked     ON card_acquisition(picked);
CREATE INDEX IF NOT EXISTS idx_acq_source     ON card_acquisition(source);
CREATE INDEX IF NOT EXISTS idx_acq_run        ON card_acquisition(run_id);
CREATE INDEX IF NOT EXISTS idx_rem_card       ON card_removal(card_id);
CREATE INDEX IF NOT EXISTS idx_deck_card      ON deck_final(card_id);
CREATE INDEX IF NOT EXISTS idx_battle_run     ON battle(run_id);
CREATE INDEX IF NOT EXISTS idx_be_species     ON battle_enemy(species_id);
CREATE INDEX IF NOT EXISTS idx_be_fate        ON battle_enemy(fate);
CREATE INDEX IF NOT EXISTS idx_cpc_card       ON card_play_count(card_id);
CREATE INDEX IF NOT EXISTS idx_cfr_run        ON campfire_rest(run_id);
