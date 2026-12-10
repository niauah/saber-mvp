#!/usr/bin/env python3
"""Fetch every CPBL pitcher with a recorded appearance in a season.

Source: https://www.cpbl.com.tw/stats/recordall  (POST /stats/recordallaction)

Notes on the site's behaviour (discovered by probing):
  * Sortby=01 (ERA) only lists qualified pitchers (~13 rows, no paging).
    Any other sort key (we use 02 = games played) lists everyone.
  * Online=01 = all players (incl. released / retired); 02 = active only.
  * The endpoint returns an HTML table fragment, not JSON.
  * A __RequestVerificationToken form field must match the cookie set by
    the initial GET.

Usage:
    python3 fetch_pitchers.py [--year 2026] [--kind A] [--out pitchers_2026.csv]
"""
import argparse
import csv
import re
import sys
import time

import requests
from bs4 import BeautifulSoup

BASE = "https://www.cpbl.com.tw"
PAGE_URL = f"{BASE}/stats/recordall"
LIST_URL = f"{BASE}/stats/recordallaction"
SORT_ALL = "02"  # games played; does not apply the "qualified only" filter


def get_token(session: requests.Session) -> str:
    html = session.get(PAGE_URL, timeout=30).text
    m = re.search(r'name="__RequestVerificationToken"[^>]*value="([^"]+)"', html)
    if not m:
        raise RuntimeError("verification token not found on /stats/recordall")
    return m.group(1)


def fetch_page(session, token, year, kind, page_idx):
    resp = session.post(
        LIST_URL,
        data={
            "__RequestVerificationToken": token,
            "ExecAction": "Q",
            "IndexOfPages": page_idx,
            "Sortby": SORT_ALL,
            "KindCode": kind,
            "Year": year,
            "Online": "01",
            "Position": "02",  # pitchers
            "PageSize": 60,
        },
        headers={"X-Requested-With": "XMLHttpRequest", "Referer": PAGE_URL},
        timeout=30,
    )
    resp.raise_for_status()
    return BeautifulSoup(resp.text, "html.parser")


def parse(soup):
    """Return (stat_headers, rows, total_pages)."""
    headers = [th.get_text(strip=True) for th in soup.select("th[data-sortby]")]
    rows = []
    for tr in soup.select("table tr"):
        link = tr.select_one(".name a[href*='acnt=']")
        if not link:
            continue  # header row
        team = tr.select_one(".team_logo a")
        # Registration-status markers are prefixed to the name (per season):
        #   # = deregistered this season, ✽ = contract-only (minors),
        #   ◎ = unregistered / trainee / tryout import. Seen as "*" for ✽.
        raw_name = link.get_text(strip=True)
        m = re.match(r"^([#＃*✽◎]*)(.+)$", raw_name)
        status_mark, clean_name = m.group(1), m.group(2)
        stats = [td.get_text(strip=True) for td in tr.select("td.num")]
        if len(stats) != len(headers):
            raise RuntimeError(
                f"column mismatch for {clean_name}: "
                f"{len(stats)} cells vs {len(headers)} headers"
            )
        rows.append(
            {
                "acnt": link["href"].split("acnt=")[1],
                "name": clean_name,
                "status_mark": status_mark,
                "team_no": team["href"].split("TeamNo=")[1] if team else "",
                "team": team.get_text(strip=True) if team else "",
                **dict(zip(headers, stats)),
            }
        )
    paging = soup.select_one("[total-paging]")
    total = int(paging["total-paging"]) if paging else 1
    return headers, rows, total


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--year", default="2026")
    ap.add_argument("--kind", default="A", help="A=一軍例行賽, D=二軍例行賽, ...")
    ap.add_argument("--out", default=None)
    args = ap.parse_args()
    out = args.out or f"pitchers_{args.year}_{args.kind}.csv"

    session = requests.Session()
    session.headers["User-Agent"] = "Mozilla/5.0"
    token = get_token(session)

    all_rows, headers, seen = [], None, set()
    page, total = 0, 1
    while page < total:
        soup = fetch_page(session, token, args.year, args.kind, page)
        headers, rows, total = parse(soup)
        for r in rows:
            if r["acnt"] in seen:
                raise RuntimeError(f"duplicate player across pages: {r['acnt']} {r['name']}")
            seen.add(r["acnt"])
        all_rows.extend(rows)
        print(f"page {page + 1}/{total}: {len(rows)} rows", file=sys.stderr)
        page += 1
        time.sleep(0.5)

    fields = ["acnt", "name", "status_mark", "team_no", "team"] + headers
    with open(out, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows(all_rows)
    print(f"wrote {len(all_rows)} pitchers -> {out}", file=sys.stderr)


if __name__ == "__main__":
    main()
