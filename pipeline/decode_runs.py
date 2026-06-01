"""
decode_runs.py — Pretty-print SL1: telemetry payloads from Sinless Land.

Reads any text file (raw .txt of pasted payloads, or a Google-Form CSV
export) and writes a human-readable JSON dump per run, plus a short
summary at the end. No third-party deps.

Usage:
    python tools/decode_runs.py runs.txt
    python tools/decode_runs.py "Form Responses 1.csv"

Why a separate decoder?
- The ingester writes straight into PostgreSQL / SQLite. This script
  exists for *eyeballing* — paste a single suspicious payload, run, see
  what's in it without touching the database.
"""

from __future__ import annotations

import base64
import gzip
import json
import re
import sys
from pathlib import Path


PAYLOAD_RE = re.compile(r"SL\d+:[A-Za-z0-9+/=]+")


def extract_payloads(text: str) -> list[str]:
    """Pulls every SLn:... string out of a blob of text.

    Works on raw .txt files (one payload per line), on Google-Form CSV
    exports (payload is the second column, possibly quoted), and on
    anything where someone pasted the payload mid-sentence. We just
    scan for the format prefix. Any version digit is accepted —
    schema-aware code looks at the decoded `schema_version` field
    instead of parsing the prefix.
    """
    return PAYLOAD_RE.findall(text)


def decode_payload(payload: str) -> dict:
    """Reverses RunTracker.snapshot_compact: base64-decode + gunzip + JSON."""
    if not PAYLOAD_RE.match(payload):
        raise ValueError(f"Not a Sinless Land payload: {payload[:20]}...")
    _, _, encoded = payload.partition(":")
    raw = base64.b64decode(encoded)
    decompressed = gzip.decompress(raw)
    return json.loads(decompressed)


def main(argv: list[str]) -> int:
    if len(argv) < 2:
        print("Usage: decode_runs.py <file>")
        return 1

    path = Path(argv[1])
    if not path.exists():
        print(f"File not found: {path}")
        return 1

    text = path.read_text(encoding="utf-8", errors="replace")
    payloads = extract_payloads(text)

    if not payloads:
        print("No SL1: payloads found in this file.")
        return 0

    decoded: list[dict] = []
    failed = 0
    for i, p in enumerate(payloads, start=1):
        try:
            decoded.append(decode_payload(p))
        except Exception as e:
            failed += 1
            print(f"[!] Payload #{i} failed to decode: {e}")

    for run in decoded:
        # Pretty-print with stable key order so diffs across runs read clean
        print(json.dumps(run, indent=2, ensure_ascii=False, sort_keys=True))
        print("-" * 60)

    # ---- Summary ----------------------------------------------------------
    print(f"\n=== Summary ===")
    print(f"Total payloads: {len(payloads)} ({failed} failed)")

    if not decoded:
        return 0 if failed == 0 else 2

    by_outcome: dict[str, int] = {}
    for r in decoded:
        by_outcome[r["outcome"]] = by_outcome.get(r["outcome"], 0) + 1
    print(f"Outcomes: {by_outcome}")

    durations = [r["duration_sec"] for r in decoded]
    print(f"Duration  avg/min/max: {sum(durations)//len(durations)}s "
          f"/ {min(durations)}s / {max(durations)}s")

    locales: dict[str, int] = {}
    for r in decoded:
        locales[r["locale"]] = locales.get(r["locale"], 0) + 1
    print(f"Locales: {locales}")

    return 0 if failed == 0 else 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
