"""Load saved getpitchscore responses (data/raw/<season>/A/*.json) into PostgreSQL.

Usage:  python3 -m etl.load [--season 2026]
Needs DATABASE_URL in the environment (see .env.example). Safe to re-run: every
write is an upsert.
"""
import argparse
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

import psycopg

from etl.parse import parse_response

STAT_COLS = [
    "team_no", "status_mark", "outs", "bf", "h", "hr", "r", "er", "bb", "ibb", "hbp", "so",
    "go", "fo", "gb_pct", "ld_pct", "fb_pct", "bip", "bip_gap", "bip_ambiguous", "gb", "ld", "fb", "fip_official",
]

UPSERT_TEAM = """
INSERT INTO teams (team_no, name) VALUES (%(team_no)s, %(team_name)s)
ON CONFLICT (team_no) DO UPDATE SET name = EXCLUDED.name
"""
UPSERT_PLAYER = """
INSERT INTO players (player_id, name) VALUES (%(player_id)s, %(name)s)
ON CONFLICT (player_id) DO UPDATE SET name = EXCLUDED.name
"""
UPSERT_STATS = f"""
INSERT INTO pitcher_season_stats (player_id, season, {', '.join(STAT_COLS)}, fetched_at)
VALUES (%(player_id)s, %(season)s, {', '.join(f'%({c})s' for c in STAT_COLS)}, %(fetched_at)s)
ON CONFLICT (player_id, season) DO UPDATE SET
  {', '.join(f'{c} = EXCLUDED.{c}' for c in STAT_COLS)}, fetched_at = EXCLUDED.fetched_at
"""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--season", type=int, default=2026)
    args = ap.parse_args()

    files = sorted(Path("data/raw", str(args.season), "A").glob("*.json"))
    if not files:
        sys.exit(f"no raw files under data/raw/{args.season}/A (run fetch_pitch_scores.py first)")

    # Parse everything first: a bad file should fail before we touch the database.
    records = []
    for f in files:
        rec = parse_response(f.read_text(encoding="utf-8"), args.season)
        rec["fetched_at"] = datetime.fromtimestamp(f.stat().st_mtime, tz=timezone.utc)
        records.append(rec)

    with psycopg.connect(os.environ["DATABASE_URL"]) as conn:
        run_id = conn.execute(
            "INSERT INTO etl_runs (status) VALUES ('running') RETURNING id"
        ).fetchone()[0]
        conn.commit()
        try:
            with conn.cursor() as cur:
                for rec in records:
                    cur.execute(UPSERT_TEAM, rec)
                    cur.execute(UPSERT_PLAYER, rec)
                    cur.execute(UPSERT_STATS, rec)
            conn.execute(
                "UPDATE etl_runs SET finished_at = now(), rows_upserted = %s, status = 'ok' WHERE id = %s",
                (len(records), run_id),
            )
            conn.commit()
        except Exception:
            conn.rollback()
            conn.execute("UPDATE etl_runs SET finished_at = now(), status = 'failed' WHERE id = %s", (run_id,))
            conn.commit()
            raise

    flagged = [(r["name"], r["bip_gap"]) for r in records if r["bip_gap"]]
    print(f"upserted {len(records)} rows for {args.season}", file=sys.stderr)
    print(f"bip_gap != 0: {flagged}", file=sys.stderr)
    ambiguous = [r["name"] for r in records if r["bip_ambiguous"]]
    print(f"bip_ambiguous ({len(ambiguous)}): {ambiguous}", file=sys.stderr)


if __name__ == "__main__":
    main()
