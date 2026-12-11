"""Checks the SQL views against figures published by the site / 野球革命.

Needs a loaded database: set DATABASE_URL (see .env.example), then
    python3 -m etl.load --season 2026 && python3 -m pytest tests
"""
import os

import psycopg
import pytest

pytestmark = pytest.mark.skipif("DATABASE_URL" not in os.environ, reason="DATABASE_URL not set")

# 野球革命's published league constants: season -> (league avg FIP = league ERA, FIP constant)
REFERENCE = {2026: (3.243, 2.869), 2025: (3.449, 2.998), 2024: (3.667, 3.247)}


@pytest.fixture(scope="module")
def conn():
    with psycopg.connect(os.environ["DATABASE_URL"]) as c:
        yield c


def seasons(conn):
    return [r[0] for r in conn.execute("SELECT season FROM league_constants ORDER BY season")]


def test_league_constants_match_published_values(conn):
    loaded = [s for s in seasons(conn) if s in REFERENCE]
    if not loaded:
        pytest.skip("no reference season loaded")
    for season in loaded:
        lg_era, const = conn.execute(
            "SELECT lg_era, fip_constant FROM league_constants WHERE season = %s", (season,)
        ).fetchone()
        ref_era, ref_const = REFERENCE[season]
        assert abs(float(lg_era) - ref_era) < 0.01, season
        assert abs(float(const) - ref_const) < 0.01, season


def test_fip_matches_site_fip_for_three_or_more_innings(conn):
    # Below 3 IP the site rounds innings to 3 decimals before dividing (1/3 -> 0.333),
    # which moves FIP by up to ~0.07; above that our exact value agrees to < 0.001.
    rows = conn.execute(
        "SELECT name, season, fip, fip_official FROM pitcher_metrics WHERE ip >= 3"
    ).fetchall()
    assert rows
    bad = [(n, s, float(f), float(o)) for n, s, f, o in rows if abs(f - o) >= 0.001]
    assert not bad, bad


def test_league_xfip_equals_league_era(conn):
    # Expected HRs add up to the league's actual HRs, so the FIP constant carries over.
    for season in seasons(conn):
        (v,) = conn.execute(
            """SELECT sum(m.xfip * m.ip) / sum(m.ip) - c.lg_era
               FROM pitcher_metrics m JOIN league_constants c USING (season)
               WHERE season = %s AND m.xfip IS NOT NULL GROUP BY c.lg_era""", (season,)
        ).fetchone()
        assert abs(float(v)) < 0.01, (season, v)
