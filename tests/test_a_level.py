"""Tester för A-läget i Pullback i trend (scripts/pullback.py a_level, swing.upcoming_reports, utvärderingen).
Fiktiva bolag och syntetiska kurser."""

import json
import sys
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import pullback  # noqa: E402
import swing  # noqa: E402
import swing_eval  # noqa: E402
from signals import Bar  # noqa: E402


def bars(closes: list[float], volumes: list[float] | None = None, start: date = date(2025, 1, 2)) -> list[Bar]:
    out, d = [], start
    volumes = volumes or [1000.0] * len(closes)
    for c, v in zip(closes, volumes):
        while d.weekday() >= 5:
            d += timedelta(days=1)
        out.append(Bar(day=d, close=c, adj_close=c, high=c, low=c, volume=v))
        d += timedelta(days=1)
    return out


def a_case(n: int = 300, up6m: float = 30.0, top: float = 150.0, drop: float = 3.0, drop_days: int = 2,
           vol_drop: float = 500.0) -> list[Bar]:
    """Kurs som stigit up6m % på 6 månader till en topp `drop_days` dagar före sista dagen och fallit drop %; en äldre
    topp `top` ger avståndet till 52v-högsta och rekordnivån."""
    c = [100.0] * n
    peak_i = n - 1 - drop_days
    base = 100.0
    for k in range(n - 1 - 126, peak_i + 1):  # jämn uppgång från 6 månader sedan till toppen
        c[k] = base * (1 + up6m / 100 * (k - (n - 1 - 126)) / (peak_i - (n - 1 - 126)) * 1.0)
    last_top = c[peak_i]
    # Fallet från toppen fördelat på dagarna efter.
    for k in range(peak_i + 1, n):
        c[k] = last_top * (1 - drop / 100 * (k - peak_i) / drop_days)
    # 6 månaders utveckling: justera så att sista dagen är up6m mot dag n-1-126.
    c[n - 1 - 126] = c[-1] / (1 + up6m / 100)
    c[60] = top  # äldre topp inom 52 veckor
    v = [1000.0] * n
    for k in range(peak_i + 1, n):
        v[k] = vol_drop
    return bars(c, v)


def test_a_level_all_criteria():
    b = a_case()
    a = pullback.a_level(b, len(b) - 1, report_soon=False)
    assert a["criteria"] == {"upp_6m": True, "under_toppar": True, "nedgang": True, "lagre_volym": True,
                             "ingen_rapport": True}, a
    assert a["ok"] and a["measures"]["drop_days"] == 2 and a["measures"]["up6m_pct"] == 30.0
    assert a["measures"]["record_source"] == "kurshistorik"


def test_a_level_each_criterion_fails():
    n = 300
    assert not pullback.a_level(a_case(up6m=60), n - 1, report_soon=False)["criteria"]["upp_6m"]
    assert not pullback.a_level(a_case(up6m=10), n - 1, report_soon=False)["criteria"]["upp_6m"]
    # Nära den äldre toppen: inte minst 8 % under.
    assert not pullback.a_level(a_case(top=133.0), n - 1, report_soon=False)["criteria"]["under_toppar"]
    assert not pullback.a_level(a_case(drop=1.0), n - 1, report_soon=False)["criteria"]["nedgang"]
    assert not pullback.a_level(a_case(drop=6.0), n - 1, report_soon=False)["criteria"]["nedgang"]
    assert not pullback.a_level(a_case(vol_drop=1500.0), n - 1, report_soon=False)["criteria"]["lagre_volym"]
    rep = pullback.a_level(a_case(), n - 1, report_soon=True)
    assert rep["criteria"]["ingen_rapport"] is False and not rep["ok"]
    unknown = pullback.a_level(a_case(), n - 1, report_soon=None)
    assert unknown["criteria"]["ingen_rapport"] is None and not unknown["ok"]
    # Historiken prövar inte rapportkravet.
    hist = pullback.a_level(a_case(), n - 1, check_report=False)
    assert "ingen_rapport" not in hist["criteria"] and hist["ok"]


def test_a_level_record_from_peaks():
    b = a_case()
    # En sparad rekordnivå långt över (sattes före dagen): fortfarande minst 8 % under.
    rec = {"record": 400.0, "record_day": "2020-01-02", "prev_record": 300.0, "prev_record_day": "2019-01-02",
           "first_day": "2000-01-03", "last_day": b[-6].day.isoformat(), "last_close": b[-6].close}
    a = pullback.a_level(b, len(b) - 1, rec, report_soon=False)
    assert a["ok"] and a["measures"]["record_source"] == "peaks" and a["measures"]["vs_record_pct"] < -50


def test_upcoming_reports(tmp_path):
    (tmp_path / "2026-W01.json").write_text(json.dumps({"events": [
        {"ticker": "ALFA", "date": "2026-01-02", "kind": "rapport"},
        {"ticker": "BETA", "date": "2026-01-02", "kind": "stämma"}]}), encoding="utf-8")
    # 2026-01-01 (fredag 2 jan): fem handelsdagar sträcker sig in i vecka 2, som saknar kalender.
    assert swing.upcoming_reports(date(2026, 1, 2), calendar_dir=tmp_path) is None
    (tmp_path / "2026-W02.json").write_text(json.dumps({"events": [
        {"ticker": "GAMMA", "date": "2026-01-09", "kind": "rapport"},
        {"ticker": "DELTA", "date": "2026-01-10", "kind": "rapport"}]}), encoding="utf-8")
    # 2, 5, 7, 8 och 9 jan (6 jan är helgdag); lördagen 10 jan räknas inte.
    assert swing.upcoming_reports(date(2026, 1, 2), calendar_dir=tmp_path) == {"ALFA", "GAMMA"}


def test_upcoming_reports_falls_back_to_yahoo_dates(tmp_path):
    # Torsdag 8 jan: fönstret 8, 9, 12, 13 och 14 jan; vecka 3 saknar kalender, Yahoos datum täcker den.
    (tmp_path / "2026-W02.json").write_text(json.dumps({"events": [
        {"ticker": "ALFA", "date": "2026-01-09", "kind": "rapport"}]}), encoding="utf-8")
    up = {"from": "2026-01-07", "to": "2026-01-28", "reports": {"BETA": ["2026-01-13"], "GAMMA": ["2026-01-15"]}}
    (tmp_path / "upcoming.json").write_text(json.dumps(up), encoding="utf-8")
    assert swing.upcoming_reports(date(2026, 1, 8), calendar_dir=tmp_path) == {"ALFA", "BETA"}
    # För gammal hämtning: okänt.
    (tmp_path / "upcoming.json").write_text(json.dumps({**up, "from": "2026-01-01"}), encoding="utf-8")
    assert swing.upcoming_reports(date(2026, 1, 8), calendar_dir=tmp_path) is None


def test_fill_a_level_and_summary(tmp_path):
    b = a_case()
    d0 = b[-1].day
    entry = {"ticker": "ALFA", "name": "Alfaverken", "yahoo_ticker": "ALFA.ST", "strategies": ["pullback"],
             "features": ["strategi:pullback"], "follow": {}}
    snap = {"day": d0.isoformat(), "swing_date": (d0 + timedelta(days=1)).isoformat(), "entries": [entry]}
    (tmp_path / f"{d0.isocalendar()[0]}-W{d0.isocalendar()[1]:02d}.json").write_text('{"events": []}', encoding="utf-8")
    nxt = d0 + timedelta(days=7)
    (tmp_path / f"{nxt.isocalendar()[0]}-W{nxt.isocalendar()[1]:02d}.json").write_text('{"events": []}',
                                                                                          encoding="utf-8")
    assert swing_eval.fill_a_level([snap], {"ALFA.ST": b}, {}, calendar_dir=tmp_path) == 1
    assert entry["a_level"] is True and entry["a_level_filled"] and "pullback:a-lage" in entry["features"]
    assert swing_eval.fill_a_level([snap], {"ALFA.ST": b}, {}, calendar_dir=tmp_path) == 0  # redan ifyllt
    assert "pullback:a-lage" in swing_eval.features({**entry, "strong": False, "labels": [], "criteria": {},
                                                    "signals": [], "volume_ratio": None, "rsi14": None,
                                                    "stoch_k": None, "support_r": None, "resistance_r": None,
                                                    "sector": None, "report_5d": False})
