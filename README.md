# Sinless Land — Game Telemetry Pipeline

An end-to-end **data engineering + analytics** project: a privacy-first
telemetry pipeline that turns raw player-run reports from an indie game into a
normalized SQL warehouse and a set of design-decision queries.

I built this to answer real questions about a game I'm developing — *Which
moral route do players actually take? Which cards never get played? Is the
boss disproportionately punishing?* — but the interesting part is the data
work: schema design, idempotent ETL, schema evolution, and analytics SQL.

> **Privacy note.** The game collects **opt-in, zero-PII** telemetry (LGPD by
> design — no names, no emails, no device IDs). The data in this repo is
> **100% synthetic**, produced by [`pipeline/generate_sample_data.py`](pipeline/generate_sample_data.py).
> No real player data is included.

---

## The pipeline

```
 Game client (Godot 4)
   │  serialize run → JSON
   ▼
 gzip → base64 → "SL4:" wire prefix     ← compact, copy-pasteable payload
   │
   ▼
 Opt-in submission (Google Form) ──► CSV export
   │
   ▼
 ingest_runs.py  ── decode ──► validate ──► INSERT (idempotent)
   │
   ▼
 PostgreSQL  (19 tables, FKs, CHECKs, indexes)   ──►  queries.sql  ──►  Power BI
   └── or SQLite for a zero-setup local run
```

Each run is encoded as a single line: `SL4:` + base64(gzip(JSON)). The version
prefix (`SL1`…`SL6`) lets the ingester stay **forward-compatible** — an older
ingester extracts and decodes a newer payload and simply skips fields it
doesn't know how to store.

---

## What's in here

| Path | What it is |
|---|---|
| [`sql/schema.sql`](sql/schema.sql) | Production schema (PostgreSQL 13+) — 19 normalized tables, foreign keys, CHECK constraints, indexes |
| [`sql/schema_sqlite.sql`](sql/schema_sqlite.sql) | Zero-setup SQLite port for running the repo with no server |
| [`sql/queries.sql`](sql/queries.sql) | The analytics layer — self-contained queries (CTEs, window functions, `FILTER`), each answering one design question |
| [`pipeline/ingest_runs.py`](pipeline/ingest_runs.py) | The ETL job: extract → decode → validate → idempotent insert. Dialect-agnostic (Postgres or SQLite) |
| [`pipeline/decode_runs.py`](pipeline/decode_runs.py) | Standalone decoder for inspecting a payload as JSON |
| [`pipeline/generate_sample_data.py`](pipeline/generate_sample_data.py) | Synthetic `SL4:` payload generator (the source of the sample data) |
| [`data/sample_runs.txt`](data/sample_runs.txt) | 400 synthetic runs, ready to ingest |
| [`docs/telemetry-report.md`](docs/telemetry-report.md) | Full technical write-up: design rationale, schema evolution v1→v6, every query explained |
| [`docs/dashboard/`](docs/dashboard/) | Charts (PNG) and CSVs exported for Power BI |
| [`pipeline/generate_charts.py`](pipeline/generate_charts.py) | Generates all dashboard charts from the database |

---

## Run it in 30 seconds (SQLite, no install)

```bash
# 1. Build the database
sqlite3 runs.db < sql/schema_sqlite.sql

# 2. Load 400 synthetic runs (idempotent — safe to re-run)
python pipeline/ingest_runs.py data/sample_runs.txt runs.db

# 3. Ask a question
sqlite3 runs.db "SELECT outcome, COUNT(*) FROM run GROUP BY outcome ORDER BY 2 DESC;"
```

Want fresh data? `python pipeline/generate_sample_data.py 1000 data/sample_runs.txt`

### Or against PostgreSQL (the production target)

```bash
createdb sinless_land
psql -d sinless_land -f sql/schema.sql
pip install psycopg2-binary
python pipeline/ingest_runs.py data/sample_runs.txt postgresql:///sinless_land
psql -d sinless_land -f sql/queries.sql
```

---

## Dashboard

Charts generated from the 400 synthetic runs via `pipeline/generate_charts.py`.
The seven primary charts map **one-to-one to the seven research questions** of
the project; four supplementary charts are design-tuning tools. Every figure
carries a research-question badge and a data-driven verdict.

**Primary — one chart per research question**

| Q1 · Moral routes | Q2 · Card pick vs skip |
|---|---|
| ![q1](docs/dashboard/charts/q1_moral_routes.png) | ![q2](docs/dashboard/charts/q2_card_pick_skip.png) |

| Q3 · Death by floor | Q4 · Gold economy |
|---|---|
| ![q3](docs/dashboard/charts/q3_death_by_floor.png) | ![q4](docs/dashboard/charts/q4_gold_economy.png) |

| Q5 · Moral treatment by species | Q6 · Run duration |
|---|---|
| ![q5](docs/dashboard/charts/q5_species_morality.png) | ![q6](docs/dashboard/charts/q6_run_duration.png) |

| Q7 · Winning deck composition | |
|---|---|
| ![q7](docs/dashboard/charts/q7_winning_deck.png) | |

**Supplementary — design-tuning tools**

| Run outcomes | Dead card detector |
|---|---|
| ![s1](docs/dashboard/charts/s1_outcome_distribution.png) | ![s2](docs/dashboard/charts/s2_dead_cards.png) |

| Difficulty curve | Defense usage |
|---|---|
| ![s3](docs/dashboard/charts/s3_difficulty_curve.png) | ![s4](docs/dashboard/charts/s4_defense_usage.png) |

| Event-room choices (v5) | Campfire decision (v6) |
|---|---|
| ![s5](docs/dashboard/charts/s5_event_choices.png) | ![s6](docs/dashboard/charts/s6_campfire_decision.png) |

To regenerate: `python pipeline/generate_charts.py runs.db`

---

## Sample insights (from the 400 synthetic runs)

Real output from the bundled data — reproducible with the commands above:

**Dead-card finder** — cards that get drawn but rarely played (the single most
useful signal for spotting cards to redesign), via per-card `played ÷ drawn`:

| card | played / drawn | play rate |
|---|---|---|
| iron_skin | 210 / 499 | 42% |
| war_cry | 329 / 732 | 45% |
| rally | 262 / 581 | 45% |

**Outcome mix** — how runs end and how long they last, the headline KPI for
difficulty tuning:

| outcome | runs |
|---|---|
| died | 231 |
| boss_win | 109 |
| abandoned | 60 |

See [`sql/queries.sql`](sql/queries.sql) for the full set (win rate by moral
route, most-killed species, boss damage spikes, pick-vs-skip rates, defense
success ratios, and more).

---

## Engineering highlights

- **Normalized relational design (3NF).** One `run` parent row; variable-
  cardinality data (karma per species, room visits, card economy, per-battle
  enemies) lives in child tables joined by `run_id`, so new metrics don't
  require `ALTER`-ing the parent.
- **Idempotent ETL.** `run_id` is the primary key — re-ingesting the same file
  is a clean no-op (verified: 400 new on first load, 400 duplicates on the
  second). This makes the pipeline safe to re-run on overlapping exports.
- **Schema versioning v1→v6.** Each version adds captures (per-battle telemetry,
  per-card play counters, defense stats, event choices, meta-progression
  points, per-enemy damage dealt, campfire rests) while keeping older payloads
  ingestable.
- **Dialect-agnostic loader.** The same ingester targets PostgreSQL (production)
  or SQLite (local prototyping) by switching the connection string.
- **Privacy by design.** Opt-in collection, zero PII, LGPD-aligned.

**Stack:** Python · PostgreSQL · SQL (CTEs, window functions) · SQLite · Power BI

---

## Author

**Jan Eduardo M. Barbosa Junior** — Data Analyst & Software Developer
[github.com/janeduardo19](https://github.com/janeduardo19) · janeduardo526@gmail.com

The game itself (*Sinless Land*) is a separate, private project; this repo
contains only the data-engineering and analytics work.
