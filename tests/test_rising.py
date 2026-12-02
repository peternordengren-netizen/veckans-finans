"""Tester för bekräftelsen "Stigande stängningar med ökande volym" (scripts/rising.py) och uppföljningen i
utvärderingen (scripts/swing_eval.py). Syntetiska kurser och fiktiva bolag."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import oversald  # noqa: E402
import rising  # noqa: E402
import swing_eval  # noqa: E402


def series(last_closes, last_volumes, decline_volume=1500.0, base_volume=1000.0):
    """30 dagar på 100 (omsättning base), topp dag 30 (110), fall till dag 34 (omsättning decline) och sedan de
    sista dagarnas stängningar och omsättningar."""
    c = [100.0] * 30 + [110.0, 106.0, 103.0, 100.0, 98.0] + list(last_closes)
    v = [base_volume] * 30 + [base_volume] + [decline_volume] * 4 + list(last_volumes)
    return c, v, 30


def test_rising_volume_ok():
    c, v, top = series([99.0, 100.5, 101.0], [1800.0, 1900.0, 2000.0])
    r = rising.rising_volume(c, v, len(c) - 1, top)
    assert r["ok"] and r["up_days"] == 3 and r["decline_volume"] == 1500.0


def test_rising_volume_two_of_three():
    c, v, top = series([99.0, 98.5, 99.5], [1800.0, 500.0, 1700.0])  # dag 2 ned (låg omsättning räknas inte)
    assert rising.rising_volume(c, v, len(c) - 1, top)["ok"]


def test_rising_volume_fails():
    i = lambda c: len(c) - 1  # noqa: E731
    c, v, top = series([97.0, 96.0, 96.5], [1800.0, 1800.0, 1800.0])  # bara en stigande stängning (96 -> 96,5)
    assert not rising.rising_volume(c, v, i(c), top)["ok"]
    c, v, top = series([99.0, 100.5, 101.0], [1400.0, 1900.0, 2000.0])  # en uppdag under fallets omsättning
    assert not rising.rising_volume(c, v, i(c), top)["ok"]
    c, v, top = series([99.0, 100.5, 101.0], [900.0, 950.0, 990.0], decline_volume=800.0)  # under 20-dagarssnittet
    assert not rising.rising_volume(c, v, i(c), top)["ok"]
    c = [100.0] * 30 + [101.0 + k for k in range(5)]  # inget fall efter toppen (toppen = sista dagen)
    assert not rising.rising_volume(c, [1000.0] * len(c), len(c) - 1, len(c) - 1)["ok"]
    assert rising.rising_volume([1.0] * 10, [1.0] * 10, 9, 2) is None  # för kort historik


def test_top_since():
    h = [1.0, 3.0, 2.0, 3.0, 1.0]
    assert rising.top_since(h, 0, 4) == 3  # vid lika den senaste


def test_oversald_has_confirmation():
    assert "stigande_volym" in oversald.CONFIRMATIONS and "stigande_volym" in oversald.OTHERS
    assert oversald.confirmed({"vandning": True, "stod": False, "volym": False, "divergens": False,
                               "stigande_volym": True})


def entry(rv, status="lyckad", v5=1.0):
    return {"ticker": "ALFA", "name": "Alfaverken", "strategies": ["pullback"], "strong": False, "signals": [],
            "labels": [], "criteria": {}, "volume_ratio": None, "rsi14": None, "stoch_k": None, "support_r": None,
            "resistance_r": None, "sector": None, "report_5d": False, "rising_volume": rv,
            "follow": {"5": {"vs_index_pp": v5}}, "status": status}


def test_entry_and_features():
    c = {"ticker": "ALFA", "name": "Alfaverken", "labels": ["rekyl-i-trend"],
         "pullback": {"levels": {"ref": 10.0, "stop": 9.0}, "state": {"close": 10.0},
                      "rising_volume": {"ok": True, "up_days": 2, "up_volume_min": 1.0, "decline_volume": 1.0,
                                        "avg20": 1.0}}}
    sw = {"strategies": {"pullback": {"labels": ["rekyl-i-trend"]}}}
    e = swing_eval.entry_of(c, sw, {}, "ALFA.ST")
    assert e["rising_volume"] is True
    assert "bekraftelse:stigande-volym" in swing_eval.features(e)
    no = swing_eval.entry_of({**c, "pullback": {**c["pullback"], "rising_volume": None}}, sw, {}, "ALFA.ST")
    assert "rising_volume" not in no
