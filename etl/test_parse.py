import pytest

from etl.parse import ip_to_outs, solve_bip, split_name


def row(pa, k, bb, hbp, h, go, fo, counts, year="2026"):
    """Build a minimal site row whose percentages come from `counts` (gb, ld, fb)."""
    m = sum(counts)
    pct = [round(100 * c / m, 6) for c in counts] if m else [None] * 3
    return {
        "Name": "t", "Year": year, "PlateAppearances": pa, "StrikeOutCnt": k,
        "BasesONBallsCnt": bb, "HitBYPitchCnt": hbp, "HittingCnt": h,
        "GroundOut": go, "FlyOut": fo,
        "GB_Pct": pct[0], "LD_Pct": pct[1], "FB_Pct": pct[2],
    }


def test_split_name():
    assert split_name("#王維中") == ("王維中", "#")
    assert split_name("王維中") == ("王維中", None)


def test_ip_to_outs():
    assert ip_to_outs("5.1") == 16
    assert ip_to_outs("133.1") == 400
    assert ip_to_outs("109.0") == 327
    with pytest.raises(ValueError):
        ip_to_outs("5.3")


def test_normal_case_uses_pa_minus_k_bb_hbp():
    # 蔣銲 2026: L = 87+138+122 = 347 = N
    x = row(533, 136, 43, 7, 87, 138, 122, (170, 32, 145))
    assert solve_bip(x) == (347, 170, 32, 145, False)


def test_denominator_one_less_than_n():
    # 游霆崴 2026: N = 57 but the percentages are fractions of 56 (= L)
    x = row(68, 7, 3, 1, 20, 18, 18, (25, 7, 24))
    assert solve_bip(x) == (56, 25, 7, 24, False)


def test_l_and_n_both_wrong():
    # 江承諺 2026: L = N = 382 but the percentages only fit 381
    x = row(466, 50, 28, 6, 116, 104, 162, (141, 41, 199))
    assert solve_bip(x) == (381, 141, 41, 199, False)


def test_tiny_sample_takes_larger_denominator_and_is_flagged():
    # 王定穎 2026: 0/0/100% fits N' = 2 and 1; the larger one wins, flagged ambiguous
    x = row(5, 0, 2, 1, 1, 0, 1, (0, 0, 2))
    assert solve_bip(x) == (2, 0, 0, 2, True)


def test_ambiguous_picks_largest_even_when_l_is_smaller():
    # 50/0/50% fits 4 and 2; here N = 4 and L = 2, the larger N still wins
    x = row(7, 3, 0, 0, 1, 1, 0, (2, 0, 2))
    assert solve_bip(x) == (4, 2, 0, 2, True)


def test_no_data_before_2018_or_without_pcts():
    assert solve_bip(row(100, 10, 5, 1, 20, 30, 34, (30, 10, 49), year="2017")) is None
    x = row(100, 10, 5, 1, 20, 30, 34, (30, 10, 49))
    x["GB_Pct"] = None
    assert solve_bip(x) is None


def test_inconsistent_percentages_raise():
    x = row(100, 10, 5, 1, 20, 30, 34, (30, 10, 49))
    x["GB_Pct"] += 0.5
    with pytest.raises(ValueError):
        solve_bip(x)
