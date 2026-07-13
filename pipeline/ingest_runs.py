"""
ingest_runs.py — Read SL1: payloads from a file and INSERT them into the
                 telemetry database.

Supports both PostgreSQL (recommended for the TCC) and SQLite (zero-setup
local prototype). Choose via the connection string:

    PostgreSQL: postgresql://user:pass@host:5432/sinless_land
                postgresql:///sinless_land           (local default user)
    SQLite:     runs.db                              (any plain file path)

Examples:
    python tools/ingest_runs.py runs.txt
    python tools/ingest_runs.py runs.csv postgresql:///sinless_land
    python tools/ingest_runs.py runs.csv runs.db

Dependencies:
    - PostgreSQL backend needs `psycopg2-binary` (pip install psycopg2-binary)
    - SQLite backend uses the standard library, no install needed

Idempotency:
    run_id is the PK on the `run` table. Re-ingesting the same payload is
    a no-op (gracefully reported as a duplicate). Safe to run the same
    file twice.
"""

from __future__ import annotations

import base64
import gzip
import json
import re
import sqlite3
import sys
from collections import Counter
from pathlib import Path
from typing import Any


# Match any SLn: prefix where n is 1+ digits — keeps the ingester
# forward-compatible: an SL3 payload will still be extracted, decoded,
# and either accepted (if its schema is a superset) or surfaced as a
# warning for the new fields the v2 inserter doesn't know about.
PAYLOAD_RE = re.compile(r"SL\d+:[A-Za-z0-9+/=]+")


# ---------------------------------------------------------------------------
# Decoding
# ---------------------------------------------------------------------------

def extract_payloads(text: str) -> list[str]:
    return PAYLOAD_RE.findall(text)


def decode(payload: str) -> dict:
    # Strip the "SLn:" version prefix. The base64 / gzip / JSON pipeline
    # is the same across versions; what differs is the JSON shape, which
    # is gated downstream via `schema_version`.
    _, _, encoded = payload.partition(":")
    return json.loads(gzip.decompress(base64.b64decode(encoded)))


def _as_dev_flag(value: Any) -> "bool | None":
    """Normalise the v7+ `is_dev_run` payload value for the run table.

    Pre-v7 payloads have no such key: `run.get("is_dev_run")` returns None,
    which we pass straight through as SQL NULL ("unknown provenance").
    v7+ payloads carry a JSON bool. We return a Python bool, which works
    for both backends: psycopg2 maps it to a native BOOLEAN, and sqlite3
    stores it in the INTEGER column as 1/0 (bool is an int subclass).
    """
    if value is None:
        return None
    return bool(value)


# ---------------------------------------------------------------------------
# DB driver abstraction
# ---------------------------------------------------------------------------
#
# We keep the SQL portable enough that the only differences between
# PostgreSQL and SQLite are:
#   - parameter style (%s vs ?)
#   - timestamp insertion (to_timestamp() vs datetime conversion)
#   - lastrowid retrieval (RETURNING vs cursor.lastrowid)
#
# Adapters here translate the few queries that diverge.

class DBAdapter:
    """Common interface; subclasses fill in dialect-specific bits."""

    paramstyle: str = "?"     # "?" for sqlite, "%s" for psycopg

    def __init__(self, conn: Any) -> None:
        self.conn = conn

    def cursor(self) -> Any:
        return self.conn.cursor()

    def commit(self) -> None:
        self.conn.commit()

    def close(self) -> None:
        self.conn.close()

    # ---- INSERT helpers (override per dialect) -------------------------

    def insert_run(self, cur: Any, run: dict) -> None:
        raise NotImplementedError

    def insert_acquisition(self, cur: Any, run_id: str, acq: dict) -> int:
        """Returns acquisition_id of the inserted row."""
        raise NotImplementedError


class SQLiteAdapter(DBAdapter):
    paramstyle = "?"

    def insert_run(self, cur: Any, run: dict) -> None:
        cur.execute(
            "INSERT INTO run (run_id, schema_version, locale, started_at, ended_at, "
            "duration_sec, outcome, max_floor_reached, gold_final, is_dev_run) "
            "VALUES (?, ?, ?, datetime(?, 'unixepoch'), datetime(?, 'unixepoch'), ?, ?, ?, ?, ?)",
            (
                run["run_id"], run["schema_version"], run["locale"],
                run["started_at_unix"], run["ended_at_unix"],
                run["duration_sec"], run["outcome"],
                run["max_floor_reached"], run.get("gold_final"),
                _as_dev_flag(run.get("is_dev_run")),
            ),
        )

    def insert_acquisition(self, cur: Any, run_id: str, acq: dict) -> int:
        cur.execute(
            "INSERT INTO card_acquisition (run_id, floor, source, picked, cost) "
            "VALUES (?, ?, ?, ?, ?)",
            (run_id, acq["floor"], acq["source"],
             (acq.get("picked") or None), acq.get("cost", 0)),
        )
        return cur.lastrowid

    def insert_battle(self, cur: Any, run_id: str, battle: dict) -> int:
        cur.execute(
            "INSERT INTO battle (run_id, floor, encounter_type, duration_turns, "
            "damage_taken, clean, outcome) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (run_id, battle["floor"], battle["encounter_type"],
             battle["duration_turns"], battle["damage_taken"],
             1 if battle["clean"] else 0, battle["outcome"]),
        )
        return cur.lastrowid


class PostgresAdapter(DBAdapter):
    paramstyle = "%s"

    def insert_run(self, cur: Any, run: dict) -> None:
        cur.execute(
            "INSERT INTO run (run_id, schema_version, locale, started_at, ended_at, "
            "duration_sec, outcome, max_floor_reached, gold_final, is_dev_run) "
            "VALUES (%s, %s, %s, to_timestamp(%s), to_timestamp(%s), %s, %s, %s, %s, %s)",
            (
                run["run_id"], run["schema_version"], run["locale"],
                run["started_at_unix"], run["ended_at_unix"],
                run["duration_sec"], run["outcome"],
                run["max_floor_reached"], run.get("gold_final"),
                _as_dev_flag(run.get("is_dev_run")),
            ),
        )

    def insert_acquisition(self, cur: Any, run_id: str, acq: dict) -> int:
        cur.execute(
            "INSERT INTO card_acquisition (run_id, floor, source, picked, cost) "
            "VALUES (%s, %s, %s, %s, %s) RETURNING acquisition_id",
            (run_id, acq["floor"], acq["source"],
             (acq.get("picked") or None), acq.get("cost", 0)),
        )
        return cur.fetchone()[0]

    def insert_battle(self, cur: Any, run_id: str, battle: dict) -> int:
        cur.execute(
            "INSERT INTO battle (run_id, floor, encounter_type, duration_turns, "
            "damage_taken, clean, outcome) "
            "VALUES (%s, %s, %s, %s, %s, %s, %s) RETURNING battle_id",
            (run_id, battle["floor"], battle["encounter_type"],
             battle["duration_turns"], battle["damage_taken"],
             battle["clean"], battle["outcome"]),
        )
        return cur.fetchone()[0]


def connect(conn_str: str) -> DBAdapter:
    """Pick the right driver based on the connection string scheme."""
    if conn_str.startswith(("postgresql://", "postgres://", "postgresql:")):
        try:
            import psycopg2  # type: ignore
        except ImportError:
            print("psycopg2 is not installed. Run: pip install psycopg2-binary")
            sys.exit(1)
        return PostgresAdapter(psycopg2.connect(conn_str))
    # Treat everything else as a SQLite file path
    conn = sqlite3.connect(conn_str)
    conn.execute("PRAGMA foreign_keys = ON")
    return SQLiteAdapter(conn)


# ---------------------------------------------------------------------------
# Per-run insertion
# ---------------------------------------------------------------------------

def insert_one(db: DBAdapter, run: dict) -> str:
    """
    Insert one decoded run dict into all the child tables.

    Returns one of:
        "new"  — newly inserted
        "dup"  — run_id already present, no-op
        Raises on any other DB error so the caller can log + continue.
    """
    cur = db.cursor()
    ph = db.paramstyle  # placeholder

    # 1. Parent row. If this fails on PK conflict we treat the whole run
    #    as a duplicate and skip everything else — child tables FK back
    #    here, so attempting to insert them would just rack up errors.
    try:
        db.insert_run(cur, run)
    except Exception as e:
        # SQLite raises IntegrityError; psycopg2 raises UniqueViolation
        # via the more generic IntegrityError too. Treat any unique
        # collision on run_id as a duplicate signal.
        msg = str(e).lower()
        if "unique" in msg or "primary key" in msg or "duplicate key" in msg:
            db.conn.rollback() if hasattr(db.conn, "rollback") else None
            return "dup"
        raise

    run_id = run["run_id"]
    k = run["karma"]

    # 2. Karma summary (1:1)
    cur.execute(
        f"INSERT INTO karma_summary "
        f"(run_id, pacifist, aggression, self_defense, sd_aggravator, total_score) "
        f"VALUES ({ph}, {ph}, {ph}, {ph}, {ph}, {ph})",
        (run_id, k["pacifist"], k["aggression"], k["self_defense"],
         k["sd_aggravator"], k["total_score"]),
    )

    # 3. Karma per species — union of the three by-species dicts
    species = (
        set(k.get("pacifist_by_species", {}))
        | set(k.get("aggression_by_species", {}))
        | set(k.get("self_defense_by_species", {}))
    )
    for sp in species:
        # Auto-register unknown species so unknowns from future content
        # don't break the FK (run-tracker → species lookup).
        cur.execute(
            f"INSERT INTO species (species_id, display_name) VALUES ({ph}, {ph}) "
            f"ON CONFLICT (species_id) DO NOTHING" if ph == "%s"
            else f"INSERT OR IGNORE INTO species (species_id, display_name) VALUES ({ph}, {ph})",
            (sp, sp.replace("_", " ").title()),
        )
        cur.execute(
            f"INSERT INTO karma_per_species "
            f"(run_id, species_id, pacifist, aggression, self_defense) "
            f"VALUES ({ph}, {ph}, {ph}, {ph}, {ph})",
            (run_id, sp,
             k.get("pacifist_by_species", {}).get(sp, 0),
             k.get("aggression_by_species", {}).get(sp, 0),
             k.get("self_defense_by_species", {}).get(sp, 0)),
        )

    # 4. Room visits — JSON keys come in as strings, cast to int
    for rt_str, cnt in run.get("rooms_visited", {}).items():
        cur.execute(
            f"INSERT INTO room_visit (run_id, room_type_id, visit_count) "
            f"VALUES ({ph}, {ph}, {ph})",
            (run_id, int(rt_str), int(cnt)),
        )

    # 5. Card acquisitions + their skipped siblings.
    #    O mesmo card_id pode aparecer 2x na lista `skipped` de uma oferta
    #    (pool pequeno pode repetir a carta ofertada) — legítimo no jogo, mas
    #    colide com o PK (acquisition_id, card_id). Tolera o conflito em vez de
    #    derrubar o run inteiro: ninguém quer perder telemetria histórica por
    #    causa de uma oferta dupla. Mesmo padrão dual-backend do insert de
    #    species acima.
    for acq in run.get("card_acquisitions", []):
        acq_id = db.insert_acquisition(cur, run_id, acq)
        for sk in acq.get("skipped", []):
            cur.execute(
                f"INSERT INTO card_acquisition_skipped (acquisition_id, card_id) "
                f"VALUES ({ph}, {ph}) ON CONFLICT DO NOTHING" if ph == "%s"
                else f"INSERT OR IGNORE INTO card_acquisition_skipped "
                     f"(acquisition_id, card_id) VALUES ({ph}, {ph})",
                (acq_id, sk),
            )

    # 6. Card removals
    for rem in run.get("card_removals", []):
        cur.execute(
            f"INSERT INTO card_removal (run_id, floor, card_id, cost) "
            f"VALUES ({ph}, {ph}, {ph}, {ph})",
            (run_id, rem["floor"], rem["card"], rem.get("cost", 0)),
        )

    # 7. Final deck → counted bag → 1 row per unique card
    deck_counter = Counter(run.get("deck_final", []))
    for card_id, count in deck_counter.items():
        cur.execute(
            f"INSERT INTO deck_final (run_id, card_id, count) "
            f"VALUES ({ph}, {ph}, {ph})",
            (run_id, card_id, count),
        )

    # 8. Per-battle telemetry (schema_version >= 2). Missing from old
    # SL1 payloads, which simply have no `battles` key — the loop
    # then does nothing.
    for battle in run.get("battles", []):
        battle_id = db.insert_battle(cur, run_id, battle)
        for enemy in battle.get("enemies", []):
            sp: str = enemy["species"]
            # Auto-register unknown species (same defensive pattern
            # used in section 3 for karma_per_species).
            cur.execute(
                f"INSERT INTO species (species_id, display_name) VALUES ({ph}, {ph}) "
                f"ON CONFLICT (species_id) DO NOTHING" if ph == "%s"
                else f"INSERT OR IGNORE INTO species (species_id, display_name) VALUES ({ph}, {ph})",
                (sp, sp.replace("_", " ").title()),
            )
            cur.execute(
                f"INSERT INTO battle_enemy "
                f"(battle_id, species_id, slot_index, fate, damage_taken, damage_dealt) "
                f"VALUES ({ph}, {ph}, {ph}, {ph}, {ph}, {ph})",
                (battle_id, sp, enemy["slot"], enemy["fate"],
                 enemy.get("damage_taken", 0),
                 # v6: HP the enemy removed from the player. Missing in v2-v5
                 # payloads -> defaults to 0, matching the column default.
                 enemy.get("damage_dealt", 0)),
            )

    # 9. Per-card play/draw counters (schema_version >= 3). Missing
    # from SL1/SL2 payloads — same no-op-loop pattern.
    for card_id, counts in run.get("card_plays", {}).items():
        cur.execute(
            f"INSERT INTO card_play_count (run_id, card_id, drawn, played) "
            f"VALUES ({ph}, {ph}, {ph}, {ph})",
            (run_id, card_id,
             int(counts.get("drawn", 0)),
             int(counts.get("played", 0))),
        )

    # 10. Defense stats (schema_version >= 4). One row per run, so we
    # only insert when the dict is present in the payload. Missing
    # dict (v1/v2/v3) skips silently.
    ds = run.get("defense_stats")
    if ds is not None:
        cur.execute(
            f"INSERT INTO run_defense_stats "
            f"(run_id, dodges_triggered, dodges_successful, "
            f"parries_triggered, parries_successful, block_gained) "
            f"VALUES ({ph}, {ph}, {ph}, {ph}, {ph}, {ph})",
            (run_id,
             int(ds.get("dodges_triggered", 0)),
             int(ds.get("dodges_successful", 0)),
             int(ds.get("parries_triggered", 0)),
             int(ds.get("parries_successful", 0)),
             int(ds.get("block_gained", 0))),
        )

    # 11. Event choices (schema_version >= 5). Missing from v1-v4 payloads.
    # Each entry is a Dictionary {floor, event_id, choice_id, gold_delta}
    # — see RunTracker.record_event_choice for the contract.
    for evt in run.get("event_choices", []):
        cur.execute(
            f"INSERT INTO event_choice (run_id, floor, event_id, choice_id, gold_delta) "
            f"VALUES ({ph}, {ph}, {ph}, {ph}, {ph})",
            (run_id,
             int(evt.get("floor", 0)),
             evt.get("event_id", ""),
             evt.get("choice_id", ""),
             int(evt.get("gold_delta", 0))),
        )

    # 12. Points snapshot (schema_version >= 5). Three sub-tables:
    # run_points (1:1 with total), run_points_by_source (1:N), and
    # run_points_unlocked (1:N item ids). All gated on the dict being
    # present so v1-v4 runs ingest cleanly.
    pts = run.get("points")
    if pts is not None:
        cur.execute(
            f"INSERT INTO run_points (run_id, total) VALUES ({ph}, {ph})",
            (run_id, int(pts.get("total", 0))),
        )
        by_source = pts.get("by_source", {}) or {}
        for source, amount in by_source.items():
            cur.execute(
                f"INSERT INTO run_points_by_source (run_id, source, amount) "
                f"VALUES ({ph}, {ph}, {ph})",
                (run_id, str(source), int(amount)),
            )
        unlocked = pts.get("unlocked", []) or []
        for item_id in unlocked:
            cur.execute(
                f"INSERT INTO run_points_unlocked (run_id, item_id) "
                f"VALUES ({ph}, {ph})",
                (run_id, str(item_id)),
            )

    # 13. Campfire rests (schema_version >= 6). Each entry is a Dictionary
    # {floor, heal} — see RunTracker.record_campfire_rest. Missing from
    # v1-v5 payloads, so the loop is a no-op for those.
    for rest in run.get("campfire_rests", []):
        cur.execute(
            f"INSERT INTO campfire_rest (run_id, floor, heal) "
            f"VALUES ({ph}, {ph}, {ph})",
            (run_id, int(rest.get("floor", 0)), int(rest.get("heal", 0))),
        )

    return "new"


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def main(argv: list[str]) -> int:
    if len(argv) < 2:
        print("Usage: ingest_runs.py <payloads-file> [conn-string]")
        print("  conn-string examples:")
        print("    postgresql:///sinless_land   (local Postgres, default)")
        print("    runs.db                       (SQLite file)")
        return 1

    src = Path(argv[1])
    if not src.exists():
        print(f"File not found: {src}")
        return 1

    conn_str = argv[2] if len(argv) > 2 else "postgresql:///sinless_land"
    db = connect(conn_str)
    print(f"Ingesting into: {conn_str}")

    text = src.read_text(encoding="utf-8", errors="replace")
    payloads = extract_payloads(text)
    if not payloads:
        print("No SL1: payloads found.")
        return 0

    new = dup = fail = 0
    for i, raw in enumerate(payloads, start=1):
        try:
            run = decode(raw)
        except Exception as e:
            fail += 1
            print(f"[!] Payload #{i} decode failed: {e}")
            continue

        try:
            outcome = insert_one(db, run)
            if outcome == "new":
                new += 1
            else:
                dup += 1
        except Exception as e:
            fail += 1
            print(f"[!] Run {run.get('run_id', '<unknown>')} insert failed: {e}")
            # Make sure a failed insert doesn't poison the next one
            if hasattr(db.conn, "rollback"):
                db.conn.rollback()

    db.commit()
    db.close()

    total = len(payloads)
    print(f"\nDone: {new} new, {dup} duplicates, {fail} failed, {total} total payloads.")
    return 0 if fail == 0 else 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
