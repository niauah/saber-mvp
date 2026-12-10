"""Turn one raw getpitchscore response into a flat record ready for the database."""
import json
import re
from decimal import Decimal

# The site publishes GB%/LD%/FB% with 6 decimals, so rounding error on a count
# is at most M * 5e-9 (< 5e-6 for M <= 1000). Over 2026, valid fits were off by
# <= 1.8e-6 and the closest wrong candidate by 0.05. 1e-4 sits well between.
INT_TOL = 1e-4
MAX_GAP = 3
BATTED_BALL_FROM = 2018  # the site only has GB/LD/FB data from this season

_MARK_RE = re.compile(r"^([#＃*✽◎]*)(.+)$")


def split_name(raw):
    """'#王維中' -> ('王維中', '#')."""
    mark, name = _MARK_RE.match(raw.strip()).groups()
    return name, mark or None


def ip_to_outs(ip):
    """CPBL writes 5.1 for 5 1/3 innings. Pass the number as a string/Decimal."""
    whole, _, frac = str(ip).partition(".")
    frac = int(frac or 0)
    if frac not in (0, 1, 2):
        raise ValueError(f"bad innings value: {ip}")
    return int(whole) * 3 + frac


def solve_bip(x):
    """Recover (bip, gb, ld, fb, ambiguous) from the published percentages.

    Candidate denominators are L = H+GO+FO, N = PA-K-BB-HBP and N-1 .. N-MAX_GAP.
    A candidate fits when all three percentages give whole counts that sum to it.
    The largest fitting candidate wins: the only way we have seen the site's
    denominator fall short is a plate appearance with no batted-ball type
    (suspected catcher's interference), so a bigger denominator is the safer pick.
    `ambiguous` is True when more than one candidate fits (tiny samples).
    Returns None if the site has no batted-ball data; raises if nothing fits.
    """
    pcts = [x["GB_Pct"], x["LD_Pct"], x["FB_Pct"]]
    if any(p is None for p in pcts) or int(x["Year"]) < BATTED_BALL_FROM:
        return None
    pcts = [float(p) for p in pcts]

    n = x["PlateAppearances"] - x["StrikeOutCnt"] - x["BasesONBallsCnt"] - x["HitBYPitchCnt"]
    ell = x["HittingCnt"] + x["GroundOut"] + x["FlyOut"]
    candidates = sorted({m for m in [ell, n] + [n - g for g in range(1, MAX_GAP + 1)] if m > 0},
                        reverse=True)

    fits = []
    for m in candidates:
        raw = [p / 100 * m for p in pcts]
        counts = [round(v) for v in raw]
        if max(abs(v - c) for v, c in zip(raw, counts)) <= INT_TOL and sum(counts) == m:
            fits.append((m, *counts))
    if not fits:
        raise ValueError(f"{x['Name']}: no denominator in {candidates} fits GB/LD/FB {pcts}")
    return (*fits[0], len(fits) > 1)


def parse_response(text, season):
    """Raw response text -> record dict for `season` (exactly one row expected)."""
    outer = json.loads(text, parse_float=Decimal)
    if outer.get("Success") is not True:
        raise ValueError("response not successful")
    rows = [r for r in json.loads(outer["PitchScore"] or "[]", parse_float=Decimal)
            if r["Year"] == str(season)]
    if len(rows) != 1:
        raise ValueError(f"expected 1 row for {season}, got {len(rows)}")
    x = rows[0]

    name, mark = split_name(x["Name"])
    bip = solve_bip(x)
    rec = {
        "player_id": x["Acnt"],
        "name": name,
        "season": int(x["Year"]),
        "team_no": x["TeamNo"],
        "team_name": x["TeamAbbrName"],
        "status_mark": mark,
        "outs": ip_to_outs(x["InningPitched"]),
        "bf": x["PlateAppearances"],
        "h": x["HittingCnt"], "hr": x["HomeRunCnt"],
        "r": x["RunCnt"], "er": x["EarnedRunCnt"],
        "bb": x["BasesONBallsCnt"], "ibb": x["IntentionalBasesONBallsCnt"],
        "hbp": x["HitBYPitchCnt"], "so": x["StrikeOutCnt"],
        "go": x["GroundOut"], "fo": x["FlyOut"],
        "gb_pct": x["GB_Pct"], "ld_pct": x["LD_Pct"], "fb_pct": x["FB_Pct"],
        "bip": None, "bip_gap": None, "bip_ambiguous": None,
        "gb": None, "ld": None, "fb": None,
        "fip_official": x["FIP"],
    }
    if bip:
        m, gb, ld, fb, ambiguous = bip
        rec.update(bip=m, bip_gap=(rec["h"] + rec["go"] + rec["fo"]) - m,
                   bip_ambiguous=ambiguous, gb=gb, ld=ld, fb=fb)
    return rec
