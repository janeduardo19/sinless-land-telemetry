# Dashboard layer

This folder holds the BI / visualization layer that sits on top of the SQL
queries in [`sql/queries.sql`](../../sql/queries.sql).

## Planned

- **Power BI** report (`.pbix`) connected to the Postgres `sinless_land`
  database, with pages for:
  - **Run overview** — outcome mix, win rate over time, session length distribution.
  - **Combat balance** — most-killed / most-pacified species, boss damage spikes.
  - **Card economy** — dead-card finder (played ÷ drawn), pick vs. skip rates,
    final-deck composition.
  - **Defense tuning** — dodge / parry success ratios to flag timing windows
    that are too tight or too lenient.

## Screenshots

> _Placeholder._ Add exported PNGs of each report page here and embed them in
> the top-level `README.md`. Until then, the analytics are reproducible from
> the SQL files against the bundled synthetic sample data.

## Reproduce the numbers without Power BI

Every dashboard figure traces back to a query you can run directly:

```bash
sqlite3 runs.db < sql/schema_sqlite.sql
python pipeline/ingest_runs.py data/sample_runs.txt runs.db
sqlite3 runs.db ".read sql/queries.sql"
```
