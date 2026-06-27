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

## Research-question mapping

Each primary chart answers one research question of the companion study
(*Modelagem e Análise de Telemetria em um Jogo Digital Independente*). The
Portuguese question is the one stated in the research document; the chart is its
visual answer over the bundled synthetic data.

| # | Pergunta de pesquisa (PT-BR) | Chart |
|---|---|---|
| Q1 | Em qual rota moral os jogadores terminam, e alguma é mais fácil? | `charts/q1_moral_routes.png` |
| Q2 | Quais cartas são mais escolhidas e quais são mais rejeitadas? | `charts/q2_card_pick_skip.png` |
| Q3 | Em que andar do mapa ocorre maior mortalidade? | `charts/q3_death_by_floor.png` |
| Q4 | A economia da moeda está calibrada — sobra ou falta dinheiro? | `charts/q4_gold_economy.png` |
| Q5 | As espécies de inimigo recebem tratamento moral equilibrado? | `charts/q5_species_morality.png` |
| Q6 | Qual é a duração típica de uma partida? | `charts/q6_run_duration.png` |
| Q7 | Qual é a composição de baralho dos jogadores vencedores? | `charts/q7_winning_deck.png` |

Supplementary design-tuning charts: `s1_outcome_distribution`, `s2_dead_cards`,
`s3_difficulty_curve`, `s4_defense_usage`, `s5_event_choices` (v5 data),
`s6_campfire_decision` (v6 data).

## Screenshots

The exported PNGs live in [`charts/`](charts/) and are embedded in the
top-level [`README.md`](../../README.md). Regenerate them anytime with
`python pipeline/generate_charts.py runs.db`. The analytics are fully
reproducible from the SQL files against the bundled synthetic sample data.

## Reproduce the numbers without Power BI

Every dashboard figure traces back to a query you can run directly:

```bash
sqlite3 runs.db < sql/schema_sqlite.sql
python pipeline/ingest_runs.py data/sample_runs.txt runs.db
sqlite3 runs.db ".read sql/queries.sql"
```
