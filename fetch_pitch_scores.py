#!/usr/bin/env python3
"""Fetch per-pitcher season JSON (POST /team/getpitchscore) and save raw responses.

Reads player ids (acnt) from the CSV written by fetch_pitchers.py and writes
one raw response per player to data/raw/<year>/<kind>/<acnt>.json.
Already-saved players are skipped, so an interrupted run can be resumed.

Usage:
    python3 fetch_pitch_scores.py [--year 2026] [--kind A] [--limit N]
"""
import argparse
import csv
import json
import re
import sys
import time
from pathlib import Path

import requests

BASE = "https://www.cpbl.com.tw"
DELAY = 1.0  # seconds between requests


def person_url(acnt):
    return f"{BASE}/team/person?acnt={acnt}"


def get_token(session, acnt):
    html = session.get(person_url(acnt), timeout=30).text
    m = re.search(r"RequestVerificationToken:\s*'([^']+)'", html)
    if not m:
        raise RuntimeError(f"token not found on person page {acnt}")
    return m.group(1)


def post_score(session, token, acnt, kind):
    return session.post(
        f"{BASE}/team/getpitchscore",
        data={"acnt": acnt, "kindCode": kind},
        headers={
            "RequestVerificationToken": token,
            "Referer": person_url(acnt),
            "X-Requested-With": "XMLHttpRequest",
        },
        timeout=30,
    )


def is_ok(resp):
    try:
        return resp.status_code == 200 and resp.json().get("Success") is True
    except ValueError:
        return False


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--year", default="2026")
    ap.add_argument("--kind", default="A")
    ap.add_argument("--limit", type=int, default=None)
    args = ap.parse_args()

    with open(f"pitchers_{args.year}_{args.kind}.csv", encoding="utf-8-sig") as f:
        ids = [r["acnt"] for r in csv.DictReader(f)]
    if args.limit:
        ids = ids[: args.limit]

    outdir = Path("data/raw") / args.year / args.kind
    outdir.mkdir(parents=True, exist_ok=True)

    session = requests.Session()
    session.headers["User-Agent"] = "Mozilla/5.0"
    token = None
    token_fetches = saved = skipped = 0
    missing_year = []

    for i, acnt in enumerate(ids, 1):
        path = outdir / f"{acnt}.json"
        if path.exists():
            skipped += 1
            continue

        if token is None:
            token = get_token(session, acnt)
            token_fetches += 1
            time.sleep(DELAY)
        resp = post_score(session, token, acnt, args.kind)
        if not is_ok(resp):  # token may be tied to a page: refresh once and retry
            token = get_token(session, acnt)
            token_fetches += 1
            time.sleep(DELAY)
            resp = post_score(session, token, acnt, args.kind)
            if not is_ok(resp):
                raise RuntimeError(f"{acnt}: HTTP {resp.status_code}, {resp.text[:200]}")

        rows = json.loads(resp.json()["PitchScore"] or "[]")
        if not any(r.get("Year") == args.year for r in rows):
            missing_year.append(acnt)
        path.write_text(resp.text, encoding="utf-8")
        saved += 1
        print(f"[{i}/{len(ids)}] {acnt} ok", file=sys.stderr)
        time.sleep(DELAY)

    print(
        f"saved {saved}, skipped {skipped}, token fetches {token_fetches}, "
        f"no {args.year} row: {len(missing_year)} {missing_year[:5]}",
        file=sys.stderr,
    )


if __name__ == "__main__":
    main()
