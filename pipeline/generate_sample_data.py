"""
generate_sample_data.py — Emit synthetic "SL4:" telemetry payloads.

The real pipeline ingests run reports submitted by players. To keep this
showcase repo free of any real player data (and LGPD-clean), this script
fabricates statistically plausible runs and encodes them in the exact same
wire format the game produces:

    SL4:<base64( gzip( json(run) ) )>

The output file can be fed straight into the ingester:

    python pipeline/generate_sample_data.py 400 data/sample_runs.txt
    python pipeline/ingest_runs.py data/sample_runs.txt postgresql:///sinless_land

Every field is shaped to satisfy the schema's CHECK constraints and foreign
keys (room_type 0-6, the four seeded species, the outcome / fate enums), so
the generated file ingests with zero failures.

Schema version 4 is emitted: it carries karma, rooms, card economy, final
deck, per-battle telemetry, per-card play counters, and defense stats —
everything the v4 ingester knows how to store.
"""

from __future__ import annotations

import base64
import gzip
import json
import random
import sys
import uuid
from datetime import datetime, timedelta, timezone

SCHEMA_VERSION = 4
WIRE_PREFIX = f"SL{SCHEMA_VERSION}:"

LOCALES = ["pt_BR", "pt_BR", "pt_BR", "en_GB"]  # weighted toward pt_BR
SPECIES = ["saci", "cururupeba", "cururupeba_ancia", "ipupiara"]

# Room.Type enum order, matching the room_type lookup table.
ROOM_TYPES = {
    1: "MONSTER",
    2: "TREASURE",
    3: "CAMPFIRE",
    4: "SHOP",
    5: "BOSS",
    6: "EVENT",
}

# A small, stable card pool so deck/acquisition/play data is internally
# consistent and queries return meaningful groupings.
CARD_POOL = [
    "strike_basic", "guard_basic", "feint", "riposte", "war_cry",
    "mercy", "ember_toss", "thorn_ward", "second_wind", "bloodlust",
    "calm_mind", "iron_skin", "quick_step", "snare", "offering",
    "vampiric_bite", "stone_shield", "rally", "smoke_bomb", "last_stand",
]

ACQ_SOURCES = ["reward", "reward", "reward", "shop", "treasure"]
BATTLE_OUTCOMES = ["all_killed", "all_pacified", "mixed", "player_died"]
ENEMY_FATES = ["killed_aggressive", "killed_defensive", "pacified", "survived"]


def _uuid_hex() -> str:
    """UUID-like hex (8-4-4-4-12), matching the game's run_id format."""
    return str(uuid.uuid4())


def _weighted_outcome() -> str:
    # Most runs end in death; a minority clear the boss; a few are abandoned.
    return random.choices(
        ["died", "boss_win", "abandoned"],
        weights=[0.58, 0.27, 0.15],
    )[0]


def _karma(play_style: str, species_seen: list[str]) -> dict:
    """Generate karma totals plus the per-species breakdowns the ingester
    unions back together. play_style biases pacifist vs aggressive."""
    pacifist_w, aggr_w, sd_w = {
        "pacifist": (0.6, 0.15, 0.25),
        "aggressive": (0.1, 0.7, 0.2),
        "balanced": (0.35, 0.35, 0.3),
    }[play_style]

    pacifist_by = {}
    aggression_by = {}
    self_defense_by = {}
    for sp in species_seen:
        encounters = random.randint(1, 8)
        for _ in range(encounters):
            roll = random.random()
            if roll < pacifist_w:
                pacifist_by[sp] = pacifist_by.get(sp, 0) + 1
            elif roll < pacifist_w + aggr_w:
                aggression_by[sp] = aggression_by.get(sp, 0) + 1
            else:
                self_defense_by[sp] = self_defense_by.get(sp, 0) + 1

    pacifist = sum(pacifist_by.values())
    aggression = sum(aggression_by.values())
    self_defense = sum(self_defense_by.values())
    sd_aggravator = random.randint(0, self_defense)
    total = pacifist * 2 - aggression * 3 + self_defense - sd_aggravator

    return {
        "pacifist": pacifist,
        "aggression": aggression,
        "self_defense": self_defense,
        "sd_aggravator": sd_aggravator,
        "total_score": total,
        "pacifist_by_species": pacifist_by,
        "aggression_by_species": aggression_by,
        "self_defense_by_species": self_defense_by,
    }


def _battles(max_floor: int, play_style: str, died: bool) -> list[dict]:
    battles = []
    n = random.randint(max(1, max_floor // 2), max_floor + 2)
    for i in range(n):
        floor = random.randint(1, max_floor)
        is_boss = (i == n - 1 and floor >= 5)
        n_enemies = random.randint(1, 3) if not is_boss else 1
        enemies = []
        for slot in range(n_enemies):
            if play_style == "pacifist":
                fate = random.choices(ENEMY_FATES, weights=[0.1, 0.2, 0.6, 0.1])[0]
            elif play_style == "aggressive":
                fate = random.choices(ENEMY_FATES, weights=[0.6, 0.2, 0.1, 0.1])[0]
            else:
                fate = random.choice(ENEMY_FATES)
            enemies.append({
                "species": random.choice(SPECIES if not is_boss else ["cururupeba_ancia", "ipupiara"]),
                "slot": slot,
                "fate": fate,
                "damage_taken": random.randint(0, 18),
            })

        fates = {e["fate"] for e in enemies}
        player_died_here = died and i == n - 1
        if player_died_here:
            outcome = "player_died"
        elif fates <= {"killed_aggressive", "killed_defensive"}:
            outcome = "all_killed"
        elif fates == {"pacified"}:
            outcome = "all_pacified"
        else:
            outcome = "mixed"

        dmg = sum(e["damage_taken"] for e in enemies)
        battles.append({
            "floor": floor,
            "encounter_type": "boss" if is_boss else "regular",
            "duration_turns": random.randint(3, 22),
            "damage_taken": dmg,
            "clean": dmg == 0,
            "outcome": outcome,
            "enemies": enemies,
        })
    return battles


def _card_economy(max_floor: int) -> tuple[list[dict], list[dict], list[str]]:
    acquisitions = []
    removals = []
    deck = ["strike_basic", "strike_basic", "strike_basic", "strike_basic",
            "guard_basic", "guard_basic", "guard_basic", "guard_basic"]

    for floor in range(1, max_floor + 1):
        if random.random() < 0.7:
            source = random.choice(ACQ_SOURCES)
            offered = random.sample(CARD_POOL, k=3 if source == "reward" else 1)
            skip = random.random() < 0.2
            picked = None if skip else random.choice(offered)
            cost = random.randint(20, 75) if source == "shop" and picked else 0
            skipped = [c for c in offered if c != picked]
            acquisitions.append({
                "floor": floor,
                "source": source,
                "picked": picked,
                "cost": cost,
                "skipped": skipped,
            })
            if picked:
                deck.append(picked)

        if random.random() < 0.15 and len(deck) > 6:
            removed = random.choice(deck)
            deck.remove(removed)
            removals.append({
                "floor": floor,
                "card": removed,
                "cost": random.choice([0, 25, 50]),
            })

    return acquisitions, removals, deck


def _card_plays(deck: list[str]) -> dict:
    plays = {}
    for card in set(deck):
        drawn = random.randint(1, 30)
        played = random.randint(0, drawn)
        plays[card] = {"drawn": drawn, "played": played}
    return plays


def _defense_stats() -> dict:
    dodges_t = random.randint(0, 40)
    parries_t = random.randint(0, 40)
    return {
        "dodges_triggered": dodges_t,
        "dodges_successful": random.randint(0, dodges_t),
        "parries_triggered": parries_t,
        "parries_successful": random.randint(0, parries_t),
        "block_gained": random.randint(0, 200),
    }


def make_run(when: datetime) -> dict:
    play_style = random.choice(["pacifist", "aggressive", "balanced"])
    outcome = _weighted_outcome()
    max_floor = {
        "boss_win": random.randint(5, 8),
        "died": random.randint(1, 7),
        "abandoned": random.randint(1, 5),
    }[outcome]
    died = outcome == "died"

    duration = random.randint(180, 2700)
    started = when
    ended = when + timedelta(seconds=duration)

    species_seen = random.sample(SPECIES, k=random.randint(2, 4))
    acquisitions, removals, deck = _card_economy(max_floor)

    rooms = {}
    for _ in range(max_floor + random.randint(2, 6)):
        rt = random.choices(
            list(ROOM_TYPES.keys()),
            weights=[0.45, 0.12, 0.13, 0.1, 0.07, 0.13],
        )[0]
        rooms[str(rt)] = rooms.get(str(rt), 0) + 1
    if outcome == "boss_win":
        rooms["5"] = rooms.get("5", 0) + 1  # ensure a boss room

    return {
        "run_id": _uuid_hex(),
        "schema_version": SCHEMA_VERSION,
        "locale": random.choice(LOCALES),
        "started_at_unix": int(started.timestamp()),
        "ended_at_unix": int(ended.timestamp()),
        "duration_sec": duration,
        "outcome": outcome,
        "max_floor_reached": max_floor,
        "gold_final": None if died else random.randint(0, 400),
        "karma": _karma(play_style, species_seen),
        "rooms_visited": rooms,
        "card_acquisitions": acquisitions,
        "card_removals": removals,
        "deck_final": deck,
        "battles": _battles(max_floor, play_style, died),
        "card_plays": _card_plays(deck),
        "defense_stats": _defense_stats(),
    }


def encode(run: dict) -> str:
    raw = json.dumps(run, separators=(",", ":")).encode("utf-8")
    return WIRE_PREFIX + base64.b64encode(gzip.compress(raw)).decode("ascii")


def main(argv: list[str]) -> int:
    count = int(argv[1]) if len(argv) > 1 else 300
    out_path = argv[2] if len(argv) > 2 else "data/sample_runs.txt"

    # Spread runs across the last ~90 days for time-series friendliness.
    now = datetime.now(timezone.utc)
    lines = []
    for _ in range(count):
        when = now - timedelta(
            days=random.uniform(0, 90),
            seconds=random.uniform(0, 86400),
        )
        lines.append(encode(make_run(when)))

    with open(out_path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")

    print(f"Wrote {count} synthetic SL{SCHEMA_VERSION}: payloads -> {out_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
