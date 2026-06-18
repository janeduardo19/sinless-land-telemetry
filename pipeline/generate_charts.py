"""
Sinless Land — Dashboard Chart Generator
Reads runs.db and exports PNG charts to docs/dashboard/charts/
Usage: python pipeline/generate_charts.py [db_path]
"""

import sqlite3
import sys
import os
import textwrap

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.patches as mpatches
import pandas as pd

# ── paths ──────────────────────────────────────────────────────────────────
DB_PATH  = sys.argv[1] if len(sys.argv) > 1 else "runs.db"
OUT_DIR  = "docs/dashboard/charts"
os.makedirs(OUT_DIR, exist_ok=True)

conn = sqlite3.connect(DB_PATH)

# ── palette / style ────────────────────────────────────────────────────────
BG       = "#12121f"
BG_AX    = "#1c1c30"
TEXT     = "#dce0f0"
GRID     = "#2a2a45"
RED      = "#e94560"
TEAL     = "#1b998b"
GOLD     = "#f5a623"
PURPLE   = "#7b5ea7"
BLUE     = "#4a90d9"
OUTCOME_COLORS = {"died": RED, "boss_win": TEAL, "abandoned": GOLD}

plt.rcParams.update({
    "figure.facecolor":  BG,
    "axes.facecolor":    BG_AX,
    "axes.edgecolor":    GRID,
    "axes.labelcolor":   TEXT,
    "axes.titlecolor":   TEXT,
    "xtick.color":       TEXT,
    "ytick.color":       TEXT,
    "text.color":        TEXT,
    "grid.color":        GRID,
    "grid.linewidth":    0.6,
    "font.family":       "sans-serif",
    "font.size":         11,
    "axes.titlesize":    13,
    "axes.titleweight":  "bold",
})

def save(fig, name):
    path = os.path.join(OUT_DIR, name)
    fig.savefig(path, dpi=150, bbox_inches="tight", facecolor=BG)
    plt.close(fig)
    print(f"  saved -> {path}")

def subtitle(ax, text):
    ax.set_title(text, fontsize=10, color="#9090b0", pad=4)

# ═══════════════════════════════════════════════════════════════════════════
# Chart 1 — Outcome distribution (donut)
# ═══════════════════════════════════════════════════════════════════════════
print("Generating Chart 1: Outcome distribution…")
df = pd.read_sql("""
    SELECT outcome, COUNT(*) AS runs,
           ROUND(AVG(duration_sec)) AS avg_dur_sec,
           ROUND(AVG(max_floor_reached),1) AS avg_floor
    FROM run GROUP BY outcome ORDER BY runs DESC
""", conn)

fig, (ax_pie, ax_stats) = plt.subplots(1, 2, figsize=(10, 5))
fig.suptitle("Run Outcomes", fontsize=15, fontweight="bold", y=1.01)

colors = [OUTCOME_COLORS.get(o, BLUE) for o in df["outcome"]]
wedges, texts, autotexts = ax_pie.pie(
    df["runs"], labels=None, colors=colors,
    autopct="%1.1f%%", pctdistance=0.75,
    wedgeprops={"width": 0.55, "edgecolor": BG, "linewidth": 2},
    startangle=90,
)
for at in autotexts:
    at.set_color(TEXT); at.set_fontsize(10)
ax_pie.legend(
    handles=[mpatches.Patch(color=c, label=f"{o}  ({r} runs)")
             for o, r, c in zip(df["outcome"], df["runs"], colors)],
    loc="lower center", bbox_to_anchor=(0.5, -0.08),
    framealpha=0, fontsize=10,
)
subtitle(ax_pie, "How runs end")

cols = ["outcome", "runs", "avg_dur_sec", "avg_floor"]
labels = ["Outcome", "Runs", "Avg duration (s)", "Avg floor"]
ax_stats.axis("off")
tbl = ax_stats.table(
    cellText=df[cols].values, colLabels=labels,
    cellLoc="center", loc="center",
    bbox=[0, 0, 1, 1],
)
tbl.auto_set_font_size(False)
tbl.set_fontsize(10)
for (r, c), cell in tbl.get_celld().items():
    cell.set_facecolor(BG_AX if r % 2 == 0 else "#22223a")
    cell.set_edgecolor(GRID)
    cell.set_text_props(color=TEXT)
    if r == 0:
        cell.set_facecolor("#2a2a50")

save(fig, "01_outcome_distribution.png")

# ═══════════════════════════════════════════════════════════════════════════
# Chart 2 — Death by floor (where is the difficulty wall?)
# ═══════════════════════════════════════════════════════════════════════════
print("Generating Chart 2: Death by floor…")
df = pd.read_sql("""
    SELECT max_floor_reached AS floor, COUNT(*) AS deaths
    FROM run WHERE outcome='died'
    GROUP BY max_floor_reached ORDER BY max_floor_reached
""", conn)

fig, ax = plt.subplots(figsize=(9, 5))
fig.suptitle("Where Players Die", fontsize=15, fontweight="bold")
bars = ax.bar(df["floor"].astype(str), df["deaths"],
              color=RED, alpha=0.85, edgecolor=BG, linewidth=1.2)
for bar, val in zip(bars, df["deaths"]):
    ax.text(bar.get_x() + bar.get_width()/2, bar.get_height() + 0.8,
            str(val), ha="center", va="bottom", fontsize=9, color=TEXT)
ax.set_xlabel("Floor reached"); ax.set_ylabel("Deaths")
subtitle(ax, "Death count per floor — spikes indicate difficulty walls")
ax.yaxis.grid(True, linestyle="--"); ax.set_axisbelow(True)
save(fig, "02_death_by_floor.png")

# ═══════════════════════════════════════════════════════════════════════════
# Chart 3 — Moral route: count + win rate
# ═══════════════════════════════════════════════════════════════════════════
print("Generating Chart 3: Moral routes…")
df_route = pd.read_sql("""
    SELECT
        CASE
            WHEN pacifist > aggression AND pacifist > self_defense THEN 'pacifist'
            WHEN aggression > pacifist AND aggression > self_defense THEN 'aggressive'
            WHEN self_defense > pacifist AND self_defense > aggression THEN 'self_defense'
            WHEN pacifist=0 AND aggression=0 AND self_defense=0 THEN 'untouched'
            ELSE 'mixed'
        END AS route,
        COUNT(*) AS runs
    FROM karma_summary GROUP BY route ORDER BY runs DESC
""", conn)

df_win = pd.read_sql("""
    SELECT
        CASE
            WHEN k.pacifist > k.aggression AND k.pacifist > k.self_defense THEN 'pacifist'
            WHEN k.aggression > k.pacifist AND k.aggression > k.self_defense THEN 'aggressive'
            WHEN k.self_defense > k.pacifist AND k.self_defense > k.aggression THEN 'self_defense'
            ELSE 'mixed'
        END AS route,
        ROUND(100.0 * SUM(CASE WHEN r.outcome='boss_win' THEN 1 ELSE 0 END)
              / COUNT(*), 1) AS win_pct
    FROM karma_summary k JOIN run r USING(run_id)
    GROUP BY route
""", conn)

df = df_route.merge(df_win, on="route", how="left").fillna(0)
route_colors = {"pacifist": TEAL, "aggressive": RED,
                "self_defense": GOLD, "mixed": PURPLE, "untouched": BLUE}
colors = [route_colors.get(r, BLUE) for r in df["route"]]

fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(11, 5))
fig.suptitle("Moral Routes", fontsize=15, fontweight="bold")

bars = ax1.bar(df["route"], df["runs"], color=colors, edgecolor=BG, linewidth=1.2)
for bar, val in zip(bars, df["runs"]):
    ax1.text(bar.get_x() + bar.get_width()/2, bar.get_height() + 0.5,
             str(val), ha="center", va="bottom", fontsize=9)
ax1.set_ylabel("Runs"); subtitle(ax1, "How players are playing")
ax1.yaxis.grid(True, linestyle="--"); ax1.set_axisbelow(True)

bars2 = ax2.bar(df["route"], df["win_pct"], color=colors, edgecolor=BG, linewidth=1.2)
for bar, val in zip(bars2, df["win_pct"]):
    ax2.text(bar.get_x() + bar.get_width()/2, bar.get_height() + 0.5,
             f"{val:.1f}%", ha="center", va="bottom", fontsize=9)
ax2.set_ylabel("Win rate (%)"); subtitle(ax2, "Is any route easier?")
ax2.yaxis.grid(True, linestyle="--"); ax2.set_axisbelow(True)
ax2.set_ylim(0, max(df["win_pct"].max() * 1.25, 10))

save(fig, "03_moral_routes.png")

# ═══════════════════════════════════════════════════════════════════════════
# Chart 4 — Card pick rate (top 15 most offered)
# ═══════════════════════════════════════════════════════════════════════════
print("Generating Chart 4: Card pick rate…")
# SQLite-compatible FULL OUTER JOIN rewrite via LEFT JOIN + UNION
df = pd.read_sql("""
    WITH picks AS (
        SELECT picked AS card_id, COUNT(*) AS times_picked
        FROM card_acquisition WHERE picked IS NOT NULL GROUP BY picked
    ),
    skips AS (
        SELECT card_id, COUNT(*) AS times_skipped
        FROM card_acquisition_skipped GROUP BY card_id
    ),
    combined AS (
        SELECT p.card_id,
               COALESCE(p.times_picked,0) AS picked,
               COALESCE(s.times_skipped,0) AS skipped
        FROM picks p LEFT JOIN skips s USING(card_id)
        UNION
        SELECT s.card_id,
               COALESCE(p.times_picked,0),
               COALESCE(s.times_skipped,0)
        FROM skips s LEFT JOIN picks p USING(card_id)
    )
    SELECT card_id,
           picked, skipped,
           picked + skipped AS offered,
           ROUND(100.0 * picked / MAX(picked + skipped, 1), 1) AS pick_rate_pct
    FROM combined
    ORDER BY offered DESC LIMIT 15
""", conn)

if not df.empty:
    fig, ax = plt.subplots(figsize=(10, 6))
    fig.suptitle("Card Pick Rate — Top 15 Most Offered", fontsize=15, fontweight="bold")
    y = range(len(df))
    ax.barh(y, df["pick_rate_pct"], color=TEAL, alpha=0.85, edgecolor=BG, linewidth=1)
    ax.set_yticks(list(y)); ax.set_yticklabels(df["card_id"], fontsize=9)
    ax.set_xlabel("Pick rate (%)")
    ax.axvline(50, color=GOLD, linewidth=1.2, linestyle="--", label="50% baseline")
    ax.legend(framealpha=0)
    subtitle(ax, "% of times the card was picked when offered — below 50% means players prefer to skip it")
    ax.xaxis.grid(True, linestyle="--"); ax.set_axisbelow(True)
    save(fig, "04_card_pick_rate.png")

# ═══════════════════════════════════════════════════════════════════════════
# Chart 5 — Dead card detector (play rate)
# ═══════════════════════════════════════════════════════════════════════════
print("Generating Chart 5: Dead card detector…")
df = pd.read_sql("""
    SELECT card_id,
           SUM(drawn) AS total_drawn,
           SUM(played) AS total_played,
           ROUND(100.0 * SUM(played) / MAX(SUM(drawn),1), 1) AS play_rate_pct
    FROM card_play_count
    GROUP BY card_id HAVING SUM(drawn) >= 5
    ORDER BY play_rate_pct ASC
""", conn)

if not df.empty:
    fig, ax = plt.subplots(figsize=(10, max(5, len(df) * 0.45)))
    fig.suptitle("Dead Card Detector", fontsize=15, fontweight="bold")
    colors = [RED if p < 40 else (GOLD if p < 65 else TEAL)
              for p in df["play_rate_pct"]]
    y = range(len(df))
    ax.barh(y, df["play_rate_pct"], color=colors, edgecolor=BG, linewidth=1)
    ax.set_yticks(list(y)); ax.set_yticklabels(df["card_id"], fontsize=9)
    ax.set_xlabel("Play rate (drawn → played, %)")
    ax.axvline(40, color=RED,  linewidth=1, linestyle="--", alpha=0.7, label="< 40% — redesign candidate")
    ax.axvline(65, color=GOLD, linewidth=1, linestyle="--", alpha=0.7, label="< 65% — watch list")
    ax.legend(framealpha=0, fontsize=9)
    subtitle(ax, "How often is a card played once drawn? Low = players avoid it in hand")
    ax.xaxis.grid(True, linestyle="--"); ax.set_axisbelow(True)
    for bar, val in zip(ax.patches, df["play_rate_pct"]):
        ax.text(val + 0.5, bar.get_y() + bar.get_height()/2,
                f"{val:.0f}%", va="center", fontsize=8)
    save(fig, "05_dead_cards.png")

# ═══════════════════════════════════════════════════════════════════════════
# Chart 6 — Difficulty curve (avg damage per floor)
# ═══════════════════════════════════════════════════════════════════════════
print("Generating Chart 6: Difficulty curve…")
df = pd.read_sql("""
    SELECT floor, encounter_type,
           ROUND(AVG(damage_taken),1) AS avg_damage,
           COUNT(*) AS battles
    FROM battle
    GROUP BY floor, encounter_type ORDER BY floor, encounter_type
""", conn)

if not df.empty:
    fig, ax = plt.subplots(figsize=(10, 5))
    fig.suptitle("Difficulty Curve — Avg Damage Taken per Floor", fontsize=15, fontweight="bold")
    for enc, color in [("regular", BLUE), ("boss", RED)]:
        sub = df[df["encounter_type"] == enc]
        if not sub.empty:
            ax.plot(sub["floor"], sub["avg_damage"], marker="o",
                    color=color, linewidth=2, label=enc, markersize=7)
    ax.set_xlabel("Floor"); ax.set_ylabel("Avg damage taken")
    ax.legend(framealpha=0)
    subtitle(ax, "Sudden spikes = difficulty wall; boss floor expected to be highest")
    ax.yaxis.grid(True, linestyle="--"); ax.set_axisbelow(True)
    save(fig, "06_difficulty_curve.png")

# ═══════════════════════════════════════════════════════════════════════════
# Chart 7 — Defense usage: wins vs deaths
# ═══════════════════════════════════════════════════════════════════════════
print("Generating Chart 7: Defense usage…")
df = pd.read_sql("""
    SELECT r.outcome,
           ROUND(AVG(ds.dodges_triggered),1) AS avg_dodges,
           ROUND(AVG(ds.parries_triggered),1) AS avg_parries,
           ROUND(AVG(ds.block_gained),1) AS avg_block
    FROM run_defense_stats ds JOIN run r ON r.run_id = ds.run_id
    GROUP BY r.outcome ORDER BY r.outcome
""", conn)

if not df.empty and len(df) > 1:
    fig, ax = plt.subplots(figsize=(9, 5))
    fig.suptitle("Defense Usage: Wins vs Deaths", fontsize=15, fontweight="bold")
    metrics = ["avg_dodges", "avg_parries", "avg_block"]
    labels  = ["Avg dodges", "Avg parries", "Avg block gained"]
    x = range(len(metrics))
    w = 0.35
    for i, (outcome, color) in enumerate([(df.iloc[0]["outcome"], TEAL),
                                          (df.iloc[1]["outcome"], RED)]):
        row = df[df["outcome"] == outcome].iloc[0]
        vals = [row[m] for m in metrics]
        offset = (i - 0.5) * w
        bars = ax.bar([xi + offset for xi in x], vals, w,
                      label=outcome, color=color, edgecolor=BG, linewidth=1)
        for bar, v in zip(bars, vals):
            ax.text(bar.get_x() + bar.get_width()/2, bar.get_height() + 0.05,
                    f"{v:.1f}", ha="center", va="bottom", fontsize=9)
    ax.set_xticks(list(x)); ax.set_xticklabels(labels)
    ax.set_ylabel("Average per run")
    ax.legend(framealpha=0)
    subtitle(ax, "Do players who use active defense actually win more?")
    ax.yaxis.grid(True, linestyle="--"); ax.set_axisbelow(True)
    save(fig, "07_defense_usage.png")

# ═══════════════════════════════════════════════════════════════════════════
# Export CSVs for Power BI
# ═══════════════════════════════════════════════════════════════════════════
print("\nExporting CSVs for Power BI…")
CSV_DIR = "docs/dashboard/csv"
os.makedirs(CSV_DIR, exist_ok=True)

csv_queries = {
    "outcomes": "SELECT outcome, COUNT(*) AS runs, ROUND(AVG(duration_sec)) AS avg_dur_sec, ROUND(AVG(max_floor_reached),1) AS avg_floor FROM run GROUP BY outcome ORDER BY runs DESC",
    "death_by_floor": "SELECT max_floor_reached AS floor, COUNT(*) AS deaths FROM run WHERE outcome='died' GROUP BY max_floor_reached ORDER BY floor",
    "card_play_count": "SELECT card_id, SUM(drawn) AS total_drawn, SUM(played) AS total_played, ROUND(100.0*SUM(played)/MAX(SUM(drawn),1),1) AS play_rate_pct FROM card_play_count GROUP BY card_id HAVING SUM(drawn)>=5 ORDER BY play_rate_pct",
    "battle_by_floor": "SELECT floor, encounter_type, ROUND(AVG(damage_taken),1) AS avg_damage, ROUND(AVG(duration_turns),1) AS avg_turns, COUNT(*) AS battles FROM battle GROUP BY floor, encounter_type ORDER BY floor, encounter_type",
    "defense_by_outcome": "SELECT r.outcome, ROUND(AVG(ds.dodges_triggered),1) AS avg_dodges, ROUND(AVG(ds.parries_triggered),1) AS avg_parries, ROUND(AVG(ds.dodges_successful),1) AS avg_dodge_success, ROUND(AVG(ds.parries_successful),1) AS avg_parry_success FROM run_defense_stats ds JOIN run r ON r.run_id=ds.run_id GROUP BY r.outcome",
    "runs_raw": "SELECT run_id, outcome, duration_sec, max_floor_reached, locale, ingested_at FROM run",
}

for name, sql in csv_queries.items():
    try:
        df = pd.read_sql(sql, conn)
        path = os.path.join(CSV_DIR, f"{name}.csv")
        df.to_csv(path, index=False)
        print(f"  saved -> {path}  ({len(df)} rows)")
    except Exception as e:
        print(f"  skipped {name}: {e}")

conn.close()
print("\nDone.")
