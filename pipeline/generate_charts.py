"""
Sinless Land - Dashboard Chart Generator
Reads runs.db and exports PNG charts to docs/dashboard/charts/

The seven primary charts (q1..q7) map one-to-one to the seven research
questions of the companion study. Four supplementary charts (s1..s4) are
design-tuning tools. Each figure carries a research-question badge and a
data-driven verdict footer.

Usage: python pipeline/generate_charts.py [db_path]
"""

import sqlite3
import sys
import os

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.patches as mpatches
from matplotlib.patches import FancyBboxPatch
import pandas as pd

# -- paths -------------------------------------------------------------------
DB_PATH = sys.argv[1] if len(sys.argv) > 1 else "runs.db"
OUT_DIR = "docs/dashboard/charts"
os.makedirs(OUT_DIR, exist_ok=True)
conn = sqlite3.connect(DB_PATH)

# -- palette / style ---------------------------------------------------------
BG     = "#12121f"
BG_AX  = "#1c1c30"
TEXT   = "#dce0f0"
MUTED  = "#9090b0"
GRID   = "#2a2a45"
RED    = "#e94560"
TEAL   = "#1b998b"
GOLD   = "#f5a623"
PURPLE = "#7b5ea7"
BLUE   = "#4a90d9"
GREEN  = "#3ec97a"
OUTCOME_COLORS = {"died": RED, "boss_win": TEAL, "abandoned": GOLD}

plt.rcParams.update({
    "figure.facecolor": BG,
    "axes.facecolor":   BG_AX,
    "axes.edgecolor":   GRID,
    "axes.labelcolor":  TEXT,
    "axes.titlecolor":  TEXT,
    "xtick.color":      TEXT,
    "ytick.color":      TEXT,
    "text.color":       TEXT,
    "grid.color":       GRID,
    "grid.linewidth":   0.6,
    "font.family":      "sans-serif",
    "font.size":        11,
    "axes.titlesize":   12,
    "axes.titleweight": "bold",
})


def save(fig, name):
    path = os.path.join(OUT_DIR, name)
    fig.savefig(path, dpi=150, facecolor=BG)
    plt.close(fig)
    print(f"  saved -> {path}")


def frame(title, question, badge="RESEARCH QUESTION", accent=RED,
          figsize=(10, 5.6), nrows=1, ncols=1, top=0.80):
    """Build a figure with a question badge, title, sub-question and a
    reserved footer band for the data verdict."""
    fig, axes = plt.subplots(nrows, ncols, figsize=figsize)
    fig.subplots_adjust(top=top, bottom=0.16, left=0.10, right=0.95, wspace=0.22)
    # badge (top-left)
    fig.text(0.012, 0.945, f"  {badge}  ", fontsize=8.5, fontweight="bold",
             color="#ffffff", va="center", ha="left",
             bbox=dict(boxstyle="round,pad=0.45", fc=accent, ec="none"))
    # title + sub-question
    fig.text(0.012, 0.875, title, fontsize=16, fontweight="bold",
             color=TEXT, va="center", ha="left")
    fig.text(0.012, 0.825, question, fontsize=10.5, color=MUTED,
             va="center", ha="left", style="italic")
    return fig, axes


def verdict(fig, text, accent=GOLD):
    """A footer band stating what the data says."""
    fig.text(0.012, 0.045, "VERDICT", fontsize=8, fontweight="bold",
             color="#ffffff", va="center", ha="left",
             bbox=dict(boxstyle="round,pad=0.4", fc=accent, ec="none"))
    fig.text(0.105, 0.045, text, fontsize=9.5, color=TEXT,
             va="center", ha="left")


def label_bars(ax, bars, vals, fmt="{:.0f}", dy=0.0, fs=9, color=TEXT):
    for bar, v in zip(bars, vals):
        ax.text(bar.get_x() + bar.get_width() / 2,
                bar.get_height() + dy, fmt.format(v),
                ha="center", va="bottom", fontsize=fs, color=color)


# ===========================================================================
# Q1 - Moral routes: how are players ending their runs, and is any route easier?
# ===========================================================================
print("Q1: Moral routes...")
df_route = pd.read_sql("""
    SELECT CASE
        WHEN pacifist > aggression AND pacifist > self_defense THEN 'pacifist'
        WHEN aggression > pacifist AND aggression > self_defense THEN 'aggressive'
        WHEN self_defense > pacifist AND self_defense > aggression THEN 'self-defense'
        WHEN pacifist=0 AND aggression=0 AND self_defense=0 THEN 'untouched'
        ELSE 'mixed' END AS route,
        COUNT(*) AS runs
    FROM karma_summary GROUP BY route ORDER BY runs DESC
""", conn)
df_win = pd.read_sql("""
    SELECT CASE
        WHEN k.pacifist > k.aggression AND k.pacifist > k.self_defense THEN 'pacifist'
        WHEN k.aggression > k.pacifist AND k.aggression > k.self_defense THEN 'aggressive'
        WHEN k.self_defense > k.pacifist AND k.self_defense > k.aggression THEN 'self-defense'
        ELSE 'mixed' END AS route,
        ROUND(100.0*SUM(CASE WHEN r.outcome='boss_win' THEN 1 ELSE 0 END)/COUNT(*),1) AS win_pct
    FROM karma_summary k JOIN run r USING(run_id) GROUP BY route
""", conn)
df = df_route.merge(df_win, on="route", how="left").fillna(0)
route_colors = {"pacifist": TEAL, "aggressive": RED, "self-defense": GOLD,
                "mixed": PURPLE, "untouched": BLUE}
colors = [route_colors.get(r, BLUE) for r in df["route"]]

fig, (ax1, ax2) = frame(
    "Moral Routes", "Q1 - Which route are players finishing on, and is any one easier?",
    accent=TEAL, figsize=(11, 5.8), ncols=2, top=0.70)
bars = ax1.bar(df["route"], df["runs"], color=colors, edgecolor=BG, linewidth=1.2)
label_bars(ax1, bars, df["runs"], dy=max(df["runs"])*0.01)
ax1.set_ylabel("Runs"); ax1.set_title("How players play", color=MUTED, fontsize=10)
ax1.yaxis.grid(True, linestyle="--"); ax1.set_axisbelow(True)
ax1.tick_params(axis="x", rotation=15)

dfw = df[df["route"] != "untouched"]
cw = [route_colors.get(r, BLUE) for r in dfw["route"]]
bars2 = ax2.bar(dfw["route"], dfw["win_pct"], color=cw, edgecolor=BG, linewidth=1.2)
label_bars(ax2, bars2, dfw["win_pct"], fmt="{:.1f}%", dy=max(dfw["win_pct"])*0.01)
ax2.set_ylabel("Win rate (%)"); ax2.set_title("Is any route easier?", color=MUTED, fontsize=10)
ax2.yaxis.grid(True, linestyle="--"); ax2.set_axisbelow(True)
ax2.set_ylim(0, max(dfw["win_pct"].max()*1.25, 10))
ax2.tick_params(axis="x", rotation=15)

top = df.iloc[0]
spread = dfw["win_pct"].max() - dfw["win_pct"].min()
verdict(fig, f"'{top['route']}' is the most-played route ({int(top['runs'])} runs); "
             f"win-rate spread across routes is {spread:.1f} pts.", accent=TEAL)
save(fig, "q1_moral_routes.png")

# ===========================================================================
# Q2 - Card pick vs skip: which cards are chosen, which are rejected?
# ===========================================================================
print("Q2: Card pick vs skip...")
df = pd.read_sql("""
    WITH picks AS (
        SELECT picked AS card_id, COUNT(*) AS picked
        FROM card_acquisition WHERE picked IS NOT NULL GROUP BY picked),
    skips AS (
        SELECT card_id, COUNT(*) AS skipped
        FROM card_acquisition_skipped GROUP BY card_id),
    combined AS (
        SELECT p.card_id, COALESCE(p.picked,0) picked, COALESCE(s.skipped,0) skipped
        FROM picks p LEFT JOIN skips s USING(card_id)
        UNION
        SELECT s.card_id, COALESCE(p.picked,0), COALESCE(s.skipped,0)
        FROM skips s LEFT JOIN picks p USING(card_id))
    SELECT card_id, picked, skipped, picked+skipped AS offered,
           ROUND(100.0*picked/MAX(picked+skipped,1),1) AS pick_rate
    FROM combined ORDER BY offered DESC LIMIT 12
""", conn)

if not df.empty:
    df = df.sort_values("pick_rate")
    fig, ax = frame("Card Pick vs Skip",
                    "Q2 - Which cards do players choose, and which do they reject?",
                    accent=GOLD, figsize=(10.5, 6.4))
    y = range(len(df))
    ax.barh(y, df["picked"], color=TEAL, edgecolor=BG, linewidth=1, label="picked")
    ax.barh(y, -df["skipped"], color=RED, edgecolor=BG, linewidth=1, label="skipped")
    ax.set_yticks(list(y)); ax.set_yticklabels(df["card_id"], fontsize=9)
    ax.axvline(0, color=TEXT, linewidth=0.8)
    for yi, (_, r) in zip(y, df.iterrows()):
        ax.text(r["picked"]+max(df["offered"])*0.01, yi, f"{r['pick_rate']:.0f}%",
                va="center", fontsize=8, color=GOLD, fontweight="bold")
    ax.set_xlabel("<- skipped        chosen ->")
    ax.legend(framealpha=0, loc="lower right", fontsize=9)
    ax.xaxis.grid(True, linestyle="--"); ax.set_axisbelow(True)
    worst = df.iloc[0]; best = df.iloc[-1]
    verdict(fig, f"Most rejected: '{worst['card_id']}' ({worst['pick_rate']:.0f}% pick). "
                 f"Most chosen: '{best['card_id']}' ({best['pick_rate']:.0f}%). "
                 f"<30% = redesign candidate.", accent=GOLD)
    save(fig, "q2_card_pick_skip.png")

# ===========================================================================
# Q3 - Death by floor: where is the difficulty wall?
# ===========================================================================
print("Q3: Death by floor...")
df = pd.read_sql("""
    SELECT max_floor_reached AS floor, COUNT(*) AS deaths
    FROM run WHERE outcome='died'
    GROUP BY max_floor_reached ORDER BY max_floor_reached
""", conn)
fig, ax = frame("Where Players Die",
                "Q3 - On which floor does mortality peak?",
                accent=RED, figsize=(10, 5.6))
peak = df.loc[df["deaths"].idxmax()]
bar_colors = [RED if f == peak["floor"] else "#a83248" for f in df["floor"]]
bars = ax.bar(df["floor"].astype(str), df["deaths"], color=bar_colors,
              edgecolor=BG, linewidth=1.2)
label_bars(ax, bars, df["deaths"], dy=max(df["deaths"])*0.01)
ax.set_xlabel("Floor reached"); ax.set_ylabel("Deaths")
ax.yaxis.grid(True, linestyle="--"); ax.set_axisbelow(True)
verdict(fig, f"Deadliest floor: {int(peak['floor'])} ({int(peak['deaths'])} deaths) - "
             f"the main difficulty wall.", accent=RED)
save(fig, "q3_death_by_floor.png")

# ===========================================================================
# Q4 - Gold economy: do players end with surplus or shortage?
# ===========================================================================
print("Q4: Gold economy...")
df = pd.read_sql("SELECT gold_final FROM run WHERE gold_final IS NOT NULL", conn)
stats = pd.read_sql("""
    SELECT outcome, ROUND(AVG(gold_final),1) avg_gold, COUNT(*) n
    FROM run WHERE gold_final IS NOT NULL GROUP BY outcome ORDER BY avg_gold DESC
""", conn)
fig, ax = frame("Gold Economy",
                "Q4 - Is the in-game currency calibrated - surplus or shortage at the end?",
                accent=GOLD, figsize=(10, 5.6))
mean_g = df["gold_final"].mean(); med_g = df["gold_final"].median()
ax.hist(df["gold_final"], bins=20, color=GOLD, alpha=0.80, edgecolor=BG, linewidth=1)
ax.axvline(med_g, color=TEAL, linewidth=2, linestyle="--", label=f"median {med_g:.0f}")
ax.axvline(mean_g, color=RED, linewidth=2, linestyle="--", label=f"mean {mean_g:.0f}")
ax.set_xlabel("Gold remaining at run end"); ax.set_ylabel("Runs")
ax.legend(framealpha=0, fontsize=9)
ax.yaxis.grid(True, linestyle="--"); ax.set_axisbelow(True)
read = "surplus (economy too loose)" if med_g > 100 else "tight"
verdict(fig, f"Median run ends with {med_g:.0f} gold unspent -> {read}. "
             f"Boss-winners avg {stats.iloc[0]['avg_gold']:.0f}.", accent=GOLD)
save(fig, "q4_gold_economy.png")

# ===========================================================================
# Q5 - Species morality: are enemy species treated equally (kill vs spare)?
# ===========================================================================
print("Q5: Species morality...")
df = pd.read_sql("""
    SELECT s.display_name AS species,
           SUM(k.pacifist) AS pacified,
           SUM(k.aggression) AS attacked,
           SUM(k.self_defense) AS self_def
    FROM karma_per_species k JOIN species s USING(species_id)
    GROUP BY s.species_id
    ORDER BY (SUM(k.pacifist)+SUM(k.aggression)+SUM(k.self_defense)) DESC
""", conn)
fig, ax = frame("Moral Treatment by Species",
                "Q5 - Does each enemy species get balanced moral treatment?",
                accent=PURPLE, figsize=(10.5, 5.8))
x = range(len(df)); w = 0.26
b1 = ax.bar([i - w for i in x], df["pacified"], w, label="pacified", color=TEAL, edgecolor=BG)
b2 = ax.bar(list(x),            df["attacked"], w, label="attacked", color=RED,  edgecolor=BG)
b3 = ax.bar([i + w for i in x], df["self_def"], w, label="self-defense", color=GOLD, edgecolor=BG)
ax.set_xticks(list(x)); ax.set_xticklabels(df["species"], fontsize=9, rotation=10)
ax.set_ylabel("Karma events (all runs)")
ax.legend(framealpha=0, fontsize=9, ncol=3, loc="upper right")
ax.yaxis.grid(True, linestyle="--"); ax.set_axisbelow(True)
df["spare_pct"] = 100.0 * df["pacified"] / (df["pacified"] + df["attacked"] + df["self_def"])
hi = df.loc[df["spare_pct"].idxmax()]; lo = df.loc[df["spare_pct"].idxmin()]
verdict(fig, f"Most spared: {hi['species']} ({hi['spare_pct']:.0f}% pacified); "
             f"most attacked: {lo['species']} ({lo['spare_pct']:.0f}% pacified).", accent=PURPLE)
save(fig, "q5_species_morality.png")

# ===========================================================================
# Q6 - Run duration: how long is a typical session?
# ===========================================================================
print("Q6: Run duration...")
df = pd.read_sql("SELECT duration_sec/60.0 AS minutes, outcome FROM run", conn)
fig, ax = frame("Run Duration",
                "Q6 - How long does a typical run last?",
                accent=BLUE, figsize=(10, 5.6))
med = df["minutes"].median()
ax.hist([df[df.outcome == "boss_win"]["minutes"], df[df.outcome == "died"]["minutes"]],
        bins=18, stacked=True, color=[TEAL, RED], edgecolor=BG, linewidth=0.8,
        label=["boss_win", "died"])
ax.axvline(med, color=GOLD, linewidth=2, linestyle="--", label=f"median {med:.0f} min")
ax.set_xlabel("Run length (minutes)"); ax.set_ylabel("Runs")
ax.legend(framealpha=0, fontsize=9)
ax.yaxis.grid(True, linestyle="--"); ax.set_axisbelow(True)
verdict(fig, f"Typical run lasts ~{med:.0f} min "
             f"(range {df['minutes'].min():.0f}-{df['minutes'].max():.0f} min).", accent=BLUE)
save(fig, "q6_run_duration.png")

# ===========================================================================
# Q7 - Winning deck composition: what do victorious decks look like?
# ===========================================================================
print("Q7: Winning deck composition...")
wins = pd.read_sql("SELECT COUNT(*) n FROM run WHERE outcome='boss_win'", conn).iloc[0]["n"]
df = pd.read_sql(f"""
    SELECT d.card_id, COUNT(DISTINCT d.run_id) AS in_decks,
           ROUND(100.0*COUNT(DISTINCT d.run_id)/{wins},1) AS presence_pct
    FROM deck_final d JOIN run r USING(run_id)
    WHERE r.outcome='boss_win'
    GROUP BY d.card_id ORDER BY in_decks DESC LIMIT 12
""", conn)
df = df.sort_values("presence_pct")
basics = {"strike_basic", "guard_basic"}
fig, ax = frame("Winning Deck Composition",
                "Q7 - Which cards appear in victorious decks?",
                accent=GREEN, figsize=(10.5, 6.2))
bar_colors = [MUTED if c in basics else GREEN for c in df["card_id"]]
y = range(len(df))
bars = ax.barh(y, df["presence_pct"], color=bar_colors, edgecolor=BG, linewidth=1)
ax.set_yticks(list(y)); ax.set_yticklabels(df["card_id"], fontsize=9)
ax.set_xlabel("Present in % of winning decks"); ax.set_xlim(0, 105)
for yi, v in zip(y, df["presence_pct"]):
    ax.text(v + 1, yi, f"{v:.0f}%", va="center", fontsize=8)
ax.legend(handles=[mpatches.Patch(color=MUTED, label="starter (in every deck)"),
                   mpatches.Patch(color=GREEN, label="acquired synergy card")],
          framealpha=0, fontsize=9, loc="lower right")
ax.xaxis.grid(True, linestyle="--"); ax.set_axisbelow(True)
synergy = df[~df["card_id"].isin(basics)].sort_values("presence_pct", ascending=False)
top = synergy.iloc[0]
verdict(fig, f"Beyond starters, '{top['card_id']}' is the top synergy pick "
             f"({top['presence_pct']:.0f}% of winning decks).", accent=GREEN)
save(fig, "q7_winning_deck.png")

# ===========================================================================
# SUPPLEMENTARY DESIGN-TUNING CHARTS (s1..s4)
# ===========================================================================
# S1 - Outcome distribution (donut)
print("S1: Outcome distribution...")
df = pd.read_sql("""
    SELECT outcome, COUNT(*) AS runs, ROUND(AVG(duration_sec)) AS avg_dur,
           ROUND(AVG(max_floor_reached),1) AS avg_floor
    FROM run GROUP BY outcome ORDER BY runs DESC
""", conn)
fig, (axp, axt) = frame("Run Outcomes", "Overview - how runs end (win / die / abandon).",
                        badge="SUPPLEMENTARY", accent=BLUE, figsize=(10.5, 5.6), ncols=2)
colors = [OUTCOME_COLORS.get(o, BLUE) for o in df["outcome"]]
wedges, _, autotxt = axp.pie(df["runs"], colors=colors, autopct="%1.1f%%",
                             pctdistance=0.75, startangle=90,
                             wedgeprops={"width": 0.55, "edgecolor": BG, "linewidth": 2})
for at in autotxt: at.set_color(TEXT); at.set_fontsize(10)
axp.legend(handles=[mpatches.Patch(color=c, label=f"{o} ({r})")
                    for o, r, c in zip(df["outcome"], df["runs"], colors)],
           loc="lower center", bbox_to_anchor=(0.5, -0.12), framealpha=0, fontsize=9, ncol=3)
axt.axis("off")
tbl = axt.table(cellText=df.values,
                colLabels=["Outcome", "Runs", "Avg dur (s)", "Avg floor"],
                cellLoc="center", loc="center", bbox=[0, 0.15, 1, 0.7])
tbl.auto_set_font_size(False); tbl.set_fontsize(9.5)
for (r, cc), cell in tbl.get_celld().items():
    cell.set_facecolor("#2a2a50" if r == 0 else (BG_AX if r % 2 else "#22223a"))
    cell.set_edgecolor(GRID); cell.set_text_props(color=TEXT)
save(fig, "s1_outcome_distribution.png")

# S2 - Dead card detector
print("S2: Dead card detector...")
df = pd.read_sql("""
    SELECT card_id, SUM(drawn) drawn, SUM(played) played,
           ROUND(100.0*SUM(played)/MAX(SUM(drawn),1),1) AS play_rate
    FROM card_play_count GROUP BY card_id HAVING SUM(drawn)>=5
    ORDER BY play_rate ASC LIMIT 16
""", conn)
if not df.empty:
    fig, ax = frame("Dead Card Detector",
                    "Design tool - how often is a card played once drawn?",
                    badge="SUPPLEMENTARY", accent=RED, figsize=(10.5, 6.2))
    colors = [RED if p < 40 else (GOLD if p < 65 else TEAL) for p in df["play_rate"]]
    y = range(len(df))
    ax.barh(y, df["play_rate"], color=colors, edgecolor=BG, linewidth=1)
    ax.set_yticks(list(y)); ax.set_yticklabels(df["card_id"], fontsize=9)
    ax.set_xlabel("Play rate (drawn -> played, %)")
    ax.axvline(40, color=RED, linewidth=1, linestyle="--", alpha=0.7, label="<40% redesign")
    ax.axvline(65, color=GOLD, linewidth=1, linestyle="--", alpha=0.7, label="<65% watch")
    ax.legend(framealpha=0, fontsize=9)
    for yi, v in zip(y, df["play_rate"]):
        ax.text(v + 0.5, yi, f"{v:.0f}%", va="center", fontsize=8)
    ax.xaxis.grid(True, linestyle="--"); ax.set_axisbelow(True)
    save(fig, "s2_dead_cards.png")

# S3 - Difficulty curve
print("S3: Difficulty curve...")
df = pd.read_sql("""
    SELECT floor, encounter_type, ROUND(AVG(damage_taken),1) AS avg_damage, COUNT(*) battles
    FROM battle GROUP BY floor, encounter_type ORDER BY floor, encounter_type
""", conn)
if not df.empty:
    fig, ax = frame("Difficulty Curve",
                    "Design tool - average damage taken per floor.",
                    badge="SUPPLEMENTARY", accent=BLUE, figsize=(10, 5.6))
    for enc, color in [("regular", BLUE), ("boss", RED)]:
        sub = df[df["encounter_type"] == enc]
        if not sub.empty:
            ax.plot(sub["floor"], sub["avg_damage"], marker="o", color=color,
                    linewidth=2.2, label=enc, markersize=7)
    ax.set_xlabel("Floor"); ax.set_ylabel("Avg damage taken")
    ax.legend(framealpha=0)
    ax.yaxis.grid(True, linestyle="--"); ax.set_axisbelow(True)
    save(fig, "s3_difficulty_curve.png")

# S4 - Defense usage: wins vs deaths
print("S4: Defense usage...")
df = pd.read_sql("""
    SELECT r.outcome, ROUND(AVG(ds.dodges_triggered),1) avg_dodges,
           ROUND(AVG(ds.parries_triggered),1) avg_parries,
           ROUND(AVG(ds.block_gained),1) avg_block
    FROM run_defense_stats ds JOIN run r ON r.run_id=ds.run_id
    GROUP BY r.outcome ORDER BY r.outcome
""", conn)
if not df.empty and len(df) > 1:
    fig, ax = frame("Defense Usage: Wins vs Deaths",
                    "Design tool - do players who use active defense win more?",
                    badge="SUPPLEMENTARY", accent=TEAL, figsize=(10, 5.6))
    metrics = ["avg_dodges", "avg_parries", "avg_block"]
    labels = ["Avg dodges", "Avg parries", "Avg block"]
    x = range(len(metrics)); w = 0.35
    pick = {row["outcome"]: row for _, row in df.iterrows()}
    pairs = [(o, c) for o, c in [("boss_win", TEAL), ("died", RED)] if o in pick]
    for i, (outcome, color) in enumerate(pairs):
        row = pick[outcome]; vals = [row[m] for m in metrics]
        offset = (i - 0.5) * w
        bars = ax.bar([xi + offset for xi in x], vals, w, label=outcome,
                      color=color, edgecolor=BG, linewidth=1)
        label_bars(ax, bars, vals, fmt="{:.1f}", dy=max(vals)*0.01, fs=9)
    ax.set_xticks(list(x)); ax.set_xticklabels(labels)
    ax.set_ylabel("Average per run"); ax.legend(framealpha=0)
    ax.yaxis.grid(True, linestyle="--"); ax.set_axisbelow(True)
    save(fig, "s4_defense_usage.png")

# S5 - Event-room choices (v5 data)
print("S5: Event-room choices...")
df = pd.read_sql("""
    SELECT event_id, choice_id, COUNT(*) AS picks
    FROM event_choice GROUP BY event_id, choice_id ORDER BY event_id, choice_id
""", conn)
if not df.empty:
    pivot = df.pivot(index="event_id", columns="choice_id", values="picks").fillna(0)
    fig, ax = frame("Event-Room Choices",
                    "v5 data - which fork of each narrative event do players pick?",
                    badge="SUPPLEMENTARY", accent=PURPLE, figsize=(10.5, 5.8))
    bottom = [0] * len(pivot)
    palette = [TEAL, RED, GOLD, BLUE, GREEN, PURPLE]
    for i, col in enumerate(pivot.columns):
        vals = pivot[col].values
        ax.bar(pivot.index, vals, bottom=bottom, label=str(col),
               color=palette[i % len(palette)], edgecolor=BG, linewidth=1)
        bottom = [b + v for b, v in zip(bottom, vals)]
    ax.set_ylabel("Times chosen"); ax.tick_params(axis="x", rotation=10)
    ax.legend(framealpha=0, fontsize=9, ncol=len(pivot.columns), loc="upper center")
    ax.yaxis.grid(True, linestyle="--"); ax.set_axisbelow(True)
    save(fig, "s5_event_choices.png")

# S6 - Campfire decision: rest vs remove (v6 data)
print("S6: Campfire rest vs remove...")
rest_n = pd.read_sql("SELECT COUNT(*) n FROM campfire_rest", conn).iloc[0]["n"]
remove_n = pd.read_sql("SELECT COUNT(*) n FROM card_removal WHERE cost=0", conn).iloc[0]["n"]
avg_heal = pd.read_sql("SELECT ROUND(AVG(heal),1) h FROM campfire_rest", conn).iloc[0]["h"]
if rest_n or remove_n:
    fig, ax = frame("Campfire Decision",
                    "v6 data - at a campfire, do players rest (heal) or remove a card?",
                    badge="SUPPLEMENTARY", accent=GOLD, figsize=(9.5, 5.6))
    vals = [rest_n, remove_n]
    bars = ax.bar(["Rest (heal)", "Remove card"], vals, color=[TEAL, RED],
                  edgecolor=BG, linewidth=1.2, width=0.5)
    label_bars(ax, bars, vals, dy=max(vals)*0.01)
    ax.set_ylabel("Campfire decisions")
    ax.yaxis.grid(True, linestyle="--"); ax.set_axisbelow(True)
    total = rest_n + remove_n
    pct = 100.0 * rest_n / total if total else 0
    verdict(fig, f"{pct:.0f}% of campfire decisions are rests (avg +{avg_heal} HP); "
                 f"the rest thin the deck.", accent=GOLD)
    save(fig, "s6_campfire_decision.png")

# ===========================================================================
# Export CSVs for Power BI
# ===========================================================================
print("\nExporting CSVs for Power BI...")
CSV_DIR = "docs/dashboard/csv"
os.makedirs(CSV_DIR, exist_ok=True)
csv_queries = {
    "outcomes": "SELECT outcome, COUNT(*) AS runs, ROUND(AVG(duration_sec)) AS avg_dur_sec, ROUND(AVG(max_floor_reached),1) AS avg_floor FROM run GROUP BY outcome ORDER BY runs DESC",
    "death_by_floor": "SELECT max_floor_reached AS floor, COUNT(*) AS deaths FROM run WHERE outcome='died' GROUP BY max_floor_reached ORDER BY floor",
    "gold_by_outcome": "SELECT outcome, COUNT(*) n, ROUND(AVG(gold_final),1) avg_gold FROM run WHERE gold_final IS NOT NULL GROUP BY outcome",
    "species_morality": "SELECT s.display_name species, SUM(k.pacifist) pacified, SUM(k.aggression) attacked, SUM(k.self_defense) self_def FROM karma_per_species k JOIN species s USING(species_id) GROUP BY s.species_id",
    "run_duration": "SELECT run_id, duration_sec, outcome FROM run",
    "winning_deck": "SELECT d.card_id, COUNT(DISTINCT d.run_id) in_decks FROM deck_final d JOIN run r USING(run_id) WHERE r.outcome='boss_win' GROUP BY d.card_id ORDER BY in_decks DESC",
    "event_choices": "SELECT event_id, choice_id, COUNT(*) picks, ROUND(AVG(gold_delta),1) avg_gold_delta FROM event_choice GROUP BY event_id, choice_id ORDER BY event_id, picks DESC",
    "campfire_decision": "SELECT 'rest' AS decision, COUNT(*) n FROM campfire_rest UNION ALL SELECT 'remove', COUNT(*) FROM card_removal WHERE cost=0",
    "points_by_source": "SELECT source, ROUND(AVG(amount),1) avg_amount, SUM(amount) total FROM run_points_by_source GROUP BY source ORDER BY total DESC",
    "card_play_count": "SELECT card_id, SUM(drawn) AS total_drawn, SUM(played) AS total_played, ROUND(100.0*SUM(played)/MAX(SUM(drawn),1),1) AS play_rate_pct FROM card_play_count GROUP BY card_id HAVING SUM(drawn)>=5 ORDER BY play_rate_pct",
    "battle_by_floor": "SELECT floor, encounter_type, ROUND(AVG(damage_taken),1) AS avg_damage, ROUND(AVG(duration_turns),1) AS avg_turns, COUNT(*) AS battles FROM battle GROUP BY floor, encounter_type ORDER BY floor, encounter_type",
    "defense_by_outcome": "SELECT r.outcome, ROUND(AVG(ds.dodges_triggered),1) AS avg_dodges, ROUND(AVG(ds.parries_triggered),1) AS avg_parries, ROUND(AVG(ds.dodges_successful),1) AS avg_dodge_success, ROUND(AVG(ds.parries_successful),1) AS avg_parry_success FROM run_defense_stats ds JOIN run r ON r.run_id=ds.run_id GROUP BY r.outcome",
    "runs_raw": "SELECT run_id, outcome, duration_sec, max_floor_reached, gold_final, locale, ingested_at FROM run",
}
for name, sql in csv_queries.items():
    try:
        d = pd.read_sql(sql, conn)
        d.to_csv(os.path.join(CSV_DIR, f"{name}.csv"), index=False)
        print(f"  saved -> {name}.csv ({len(d)} rows)")
    except Exception as e:
        print(f"  skipped {name}: {e}")

conn.close()
print("\nDone.")
