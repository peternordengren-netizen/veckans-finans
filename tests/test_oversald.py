"""Tester för Översåld med bekräftelse (scripts/oversald.py), nyhetskontrollen (scripts/oversald_news.py), status i
dag (scripts/bollinger.py) och historiken. Fiktiva bolag och syntetiska kurser."""

import sys
from datetime import date, datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import bollinger  # noqa: E402
import oversald  # noqa: E402
import oversald_news  # noqa: E402
import pullback  # noqa: E402
import swing  # noqa: E402
from prices import INDEX_TICKER  # noqa: E402
from signals import Bar  # noqa: E402
from swing import rsi  # noqa: E402
from validate import Instrument, validate_swing  # noqa: E402

TZ = swing.STOCKHOLM
INST = {"ALFA": Instrument(namn="Alfaverken", alias=(), ticker="ALFA", yahoo_ticker="ALFA.ST", bors="Large Cap",
                           sektor="industri")}


def bars_from(closes: list[float], volumes: list[float] | None = None, start: date = date(2025, 1, 2),
              spread: float = 0.01) -> list[Bar]:
    out, d = [], start
    volumes = volumes or [1000.0] * len(closes)
    prev = closes[0]
    for c, v in zip(closes, volumes):
        while d.weekday() >= 5:
            d += timedelta(days=1)
        o = prev
        out.append(Bar(day=d, close=c, adj_close=c, high=max(o, c) * (1 + spread), low=min(o, c) * (1 - spread),
                       volume=v, open=o))
        prev = c
        d += timedelta(days=1)
    return out


def dip(n: int = 260, drop_days: int = 4, drop: float = 0.03, rebound: list[float] | None = None,
        volumes: list[float] | None = None) -> list[Bar]:
    """Stadig uppgång (0,3 % per dag), drop_days dagars fall med drop per dag och sedan dagarna i rebound (andelar)."""
    rebound = rebound or []
    c, x = [], 100.0
    for _ in range(n - drop_days - len(rebound)):
        x *= 1.003
        c.append(x)
    for _ in range(drop_days):
        x *= 1 - drop
        c.append(x)
    for r in rebound:
        x *= 1 + r
        c.append(x)
    return bars_from(c, volumes)


def os_of(b: list[Bar]) -> dict | None:
    o, h, lo, c = pullback.adjusted(b)
    i = len(b) - 1
    m = swing.series(b)[-1]
    return swing.oversald_strategy(b, o, h, lo, c, i, m["atr_pct"] / 100 * c[i], None)


def test_step1_waiting_and_levels():
    b = dip()
    r = os_of(b)
    assert r is not None and r["labels"] == ["oversald-vantar"] and not r["confirmed"]
    assert set(r["confirmations"]) == set(oversald.CONFIRMATIONS)
    assert r["confirmations"]["vandning"] is False  # fallet pågår i dag
    st, lv = r["state"], r["levels"]
    assert st["rsi2"] < oversald.RSI2_MAX and st["close"] > st["ma200"]
    assert lv["stop"] == st["low"] and lv["ref"] == lv["trigger"] == st["high"] and lv["r2"] > lv["ref"]
    assert st["top_day"] < st["first_oversold"] <= b[-1].day.isoformat()
    assert not any(k.endswith("_index") for k in st)


def test_no_state_below_ma200_or_not_oversold():
    up = bars_from([100 * 1.003 ** k for k in range(260)])
    assert os_of(up) is None
    deep = dip(drop_days=12, drop=0.04)
    o, h, lo, c = pullback.adjusted(deep)
    assert c[-1] < sum(c[-200:]) / 200 and os_of(deep) is None


def test_reversal_is_required():
    assert oversald.confirmed({"vandning": True, "stod": False, "volym": True, "divergens": False})
    assert not oversald.confirmed({"vandning": False, "stod": True, "volym": True, "divergens": True})
    assert not oversald.confirmed({"vandning": True, "stod": False, "volym": False, "divergens": False})
    assert oversald.others_ok({"stod": False, "volym": False, "divergens": True})


def test_confirmed_with_reversal_and_lower_volume_after_bottom():
    n = 262
    v = [1000.0] * n
    v[-2], v[-1] = 600.0, 700.0  # under 20-dagarssnittet efter botten
    b = dip(n=n, rebound=[0.02, 0.03], volumes=v)
    r = os_of(b)
    assert r["confirmations"]["vandning"] and r["confirmations"]["volym"], r["confirmations"]
    assert r["confirmed"] and r["labels"] == ["oversald-bekraftad"]
    # Samma kurser men högre omsättning efter botten: volymvillkoret faller.
    v2 = list(v)
    v2[-2], v2[-1] = 1500.0, 1400.0
    assert os_of(dip(n=n, rebound=[0.02, 0.03], volumes=v2))["confirmations"]["volym"] is False


def manual(closes, lows=None, highs=None):
    """Kurser med givna stängningar, low och high (öppning = föregående stängning)."""
    lows = lows or [x * 0.995 for x in closes]
    highs = highs or [x * 1.005 for x in closes]
    o = [closes[0]] + closes[:-1]
    return o, highs, lows, closes


def test_support_touch_and_close_above():
    c = [100.0] * 250 + [101.0]
    lo = [99.5] * 250 + [99.6]  # nuddar 50 och 200 MA (100) och stänger över
    o, h, lo, c = manual(c, lo)
    i = len(c) - 1
    st = {"first_index": i - 1, "top_index": i - 5, "low_index": i - 1}
    conf = oversald.confirmations(st, o, h, lo, c, [1000.0] * len(c), rsi(c, 14), i, 1.0)
    assert conf["stod"] is True
    lo2 = lo[:-1] + [100.5]  # low över medelvärdena och zonerna: ingen beröring
    conf2 = oversald.confirmations(st, o, h, lo2, c, [1000.0] * len(c), rsi(c, 14), i, 1.0)
    assert conf2["stod"] is False


def test_divergence():
    c = [100 * 1.003 ** k for k in range(240)]
    x = c[-1]
    for _ in range(12):
        x *= 0.975
        c.append(x)
    for _ in range(4):
        x *= 1.01
        c.append(x)
    for _ in range(4):
        x *= 0.985
        c.append(x)
    b = bars_from(c)
    o, h, lo, cc = pullback.adjusted(b)
    r14 = rsi(cc, 14)
    i = len(cc) - 1
    st = {"first_index": i - 8, "top_index": i - 20, "low_index": i}
    conf = oversald.confirmations(st, o, h, lo, cc, [1000.0] * len(cc), r14, i, None)
    assert cc[i] < min(cc[i - 19:i - 4]) and conf["divergens"] is True
    c2 = c[:-4] + [c[-5] * 0.999 ** k for k in range(1, 5)]
    b2 = bars_from(c2)
    o2, h2, lo2, cc2 = pullback.adjusted(b2)
    assert oversald.confirmations(st, o2, h2, lo2, cc2, [1000.0] * len(cc2), rsi(cc2, 14), i, None)["divergens"] is False


def test_build_and_validate():
    b = dip()
    bars = {"ALFA.ST": b, INDEX_TICKER: bars_from([100.0] * len(b))}
    today = b[-1].day + timedelta(days=1)
    data = swing.build(today, datetime.now(TZ), INST, bars, {})
    a = data["companies"][0]
    assert "oversald-vantar" in a["labels"] and a["oversald"]["labels"] == ["oversald-vantar"]
    assert data["strategies"]["oversald"]["labels"] == list(oversald.LABELS)
    assert validate_swing(data, INST).errors == []
    a["oversald"]["confirmed"] = True
    assert any("bekräftad" in e for e in validate_swing(data, INST).errors)


def test_day_status():
    assert bollinger.oversald_day_status(high=101, low=99, trigger=100, stop=95, others_ok=True) == "confirmed_intraday"
    assert bollinger.oversald_day_status(high=101, low=99, trigger=100, stop=95, others_ok=False) == "reversal_intraday"
    assert bollinger.oversald_day_status(high=99.5, low=98, trigger=100, stop=95) == "os_waiting"
    assert bollinger.oversald_day_status(high=101, low=94, trigger=100, stop=95) == "below_stop"
    assert bollinger.TODAY_STATUS["confirmed_intraday"] == "Bekräftad under dagen"


NOW = datetime(2026, 1, 20, 18, 30, tzinfo=TZ)


def swing_with_case(day="2026-01-21", top="2026-01-12"):
    return {"date": day, "companies": [{"ticker": "ALFA", "name": "Alfaverken", "labels": ["oversald-vantar"],
                                        "oversald": {"state": {"top_day": top}, "levels": {"stop": 1}}}]}


def test_news_rule_claude_and_exclusion(tmp_path):
    path = tmp_path / "news.json"
    news: dict = {}
    fn = lambda inst, since, until: news  # noqa: E731
    data = oversald_news.update(swing_with_case(), NOW, INST, path=path, news_fn=fn)
    c = data["cases"][0]
    # Inga pressmeddelanden: regeln, ingen Claude-bedömning behövs.
    assert c["id"] == "ALFA-2026-01-12" and c["judgement"]["source"] == "regel"
    assert not oversald_news.needs_judgement(c) and not oversald_news.excluded(c)
    oversald_news.write(data, path)
    news["ALFA"] = [{"published": "2026-01-15T08:00:00+01:00", "title": "Alfaverken sänker prognosen",
                     "url": "https://example.com/a", "source": "MFN", "raw_file": None}]
    data = oversald_news.update(swing_with_case(), NOW, INST, path=path, news_fn=fn)
    c = data["cases"][0]
    assert c["judgement"] is None and oversald_news.needs_judgement(c)
    claude = {"judgements": [{"id": c["id"], "class": "negativ nyhet", "label": "Claudes tolkning",
                              "reason": "Bolaget sänkte sin prognos den 15 januari."}]}
    assert oversald_news.check_judgements(data, claude) == []
    assert oversald_news.check_judgements(data, {"judgements": []})
    bad = {"judgements": [{**claude["judgements"][0], "reason": "Läget talar för att sälja."}]}
    assert oversald_news.check_judgements(data, bad)
    oversald_news.merge_judgements(data, claude, NOW)
    c = data["cases"][0]
    assert oversald_news.excluded(c) and not oversald_news.needs_judgement(c)
    assert oversald_news.for_swing(data, "2026-01-21")["ALFA"]["id"] == c["id"]
    oversald_news.write(data, path)
    # Samma pressmeddelanden nästa dag: bedömningen behålls.
    data2 = oversald_news.update(swing_with_case(day="2026-01-22"), NOW, INST, path=path, news_fn=fn)
    assert oversald_news.excluded(data2["cases"][0])


def test_bollinger_excludes_negative_news(monkeypatch):
    sw = {"date": "2026-01-21", "strategies": {"oversald": {"labels": list(oversald.LABELS)}},
          "companies": [{"ticker": "ALFA", "name": "Alfaverken", "labels": ["oversald-vantar"],
                         "oversald": {"levels": {"stop": 1.0}}}]}
    case = {"ticker": "ALFA", "swing_date": "2026-01-21", "judgement": {"class": "negativ nyhet"}}
    monkeypatch.setattr(oversald_news, "load", lambda path=None: {"cases": [case]})
    assert bollinger.strategy_candidates(sw, "oversald") == []
    case["judgement"]["class"] = "ingen negativ nyhet"
    assert [c["ticker"] for c in bollinger.strategy_candidates(sw, "oversald")] == ["ALFA"]


def test_history_groups():
    n = 262
    v = [1000.0] * n
    v[-2], v[-1] = 600.0, 700.0
    b0 = dip(n=n, rebound=[0.02, 0.03], volumes=v)
    c = [x.close for x in b0] + [b0[-1].close * 1.01 ** k for k in range(1, 7)]
    b = bars_from(c, v + [500.0] * 6)
    o, h, lo, cc = pullback.adjusted(b)
    ms = swing.series(b)
    days = [x.day for x in b]
    cases = oversald.history_cases(days, o, h, lo, cc, [x.volume for x in b],
                                   [m["atr_pct"] if m else None for m in ms], 200, len(b) - 1)
    assert len(cases) >= 1 and cases[0]["confirmed"] is not None and "vandning" in cases[0]["first"]
    idx = {d: 100.0 for d in days}
    out = oversald.history_outcomes([(days, cc, cases)], idx)
    assert set(out) == set(oversald.HISTORY_GROUPS)
    assert out["alla"]["cases"] == len(cases) == out["bekraftad"]["cases"] + out["ej_bekraftad"]["cases"]
    assert out["bekraftad"]["5"]["better"] == 1.0


# --- Föll med kollega ---------------------------------------------------------------------------------


def event_file(d, as_of, direction="ned", followed=True, own_news=False, peer="ALFA"):
    import json

    data = {"date": as_of, "as_of": as_of, "events": [{
        "ticker": "BETA", "name": "Betabolaget", "direction": direction, "vs_index_pp": -9.5,
        "peers": [{"ticker": peer, "name": "Alfaverken", "followed": followed, "own_news": own_news,
                   "vs_index_pp": -3.1}]}]}
    (d / f"{as_of}.json").write_text(json.dumps(data), encoding="utf-8")


def test_peer_falls_from_events(tmp_path):
    event_file(tmp_path, "2026-01-12")
    event_file(tmp_path, "2026-01-13", direction="upp")  # uppåt räknas inte
    event_file(tmp_path, "2026-01-14", followed=False)  # följde inte med
    event_file(tmp_path, "2026-01-15", peer="GAMMA")
    pf = swing.peer_falls(date(2026, 1, 20), events_dir=tmp_path)
    assert set(pf) == {"ALFA", "GAMMA"} and [f["day"] for f in pf["ALFA"]] == ["2026-01-12"]
    assert pf["ALFA"][0]["event_name"] == "Betabolaget" and pf["ALFA"][0]["vs_index_pp"] == -3.1
    # Händelser från dagen själv eller senare och för gamla räknas inte.
    assert swing.peer_falls(date(2026, 1, 12), events_dir=tmp_path) == {}
    assert swing.peer_falls(date(2026, 4, 1), events_dir=tmp_path) == {}


def test_peer_fall_since_decline_in_swing_file():
    b = dip()
    bars = {"ALFA.ST": b, INDEX_TICKER: bars_from([100.0] * len(b))}
    today = b[-1].day + timedelta(days=1)
    st_top = os_of(b)["state"]["top_day"]
    before = (date.fromisoformat(st_top) - timedelta(days=3)).isoformat()
    falls = {"ALFA": [{"day": b[-1].day.isoformat(), "event_ticker": "BETA", "event_name": "Betabolaget",
                       "event_vs_index_pp": -9.5, "vs_index_pp": -3.1},
                      {"day": before, "event_ticker": "BETA", "event_name": "Betabolaget", "event_vs_index_pp": -8.0,
                       "vs_index_pp": -2.5}]}
    data = swing.build(today, datetime.now(TZ), INST, bars, {}, peer_fall=falls)
    o = data["companies"][0]["oversald"]
    assert [f["day"] for f in o["peer_fall"]] == [b[-1].day.isoformat()]  # bara sedan fallet började
    assert validate_swing(data, INST).errors == []


def test_oversald_snapshot_and_outcomes(tmp_path):
    import swing_eval

    b = dip()
    days = [x.day for x in b]
    ext = bars_from([x.close for x in b] + [b[-1].close * 1.02 ** k for k in range(1, 7)])
    idx = bars_from([100.0] * len(ext))
    bars = {"ALFA.ST": ext, "BETA.ST": ext, INDEX_TICKER: idx}
    sw = {"date": (days[-1] + timedelta(days=1)).isoformat(), "as_of": days[-1].isoformat(),
          "strategies": {"oversald": {"labels": list(oversald.LABELS)}},
          "companies": [
              {"ticker": "ALFA", "name": "Alfaverken", "labels": ["oversald-vantar"],
               "oversald": {"confirmed": False, "peer_fall": [{"event_name": "Betabolaget"}]}},
              {"ticker": "BETA", "name": "Betabolaget", "labels": ["oversald-bekraftad"],
               "oversald": {"confirmed": True, "peer_fall": []}},
              {"ticker": "GAMMA", "name": "Gammagruppen", "labels": ["oversald-vantar"],
               "oversald": {"confirmed": False, "peer_fall": []}}]}
    yahoo = {"ALFA": "ALFA.ST", "BETA": "BETA.ST", "GAMMA": "GAMMA.ST"}
    snaps, changed = swing_eval.update_oversald([sw], bars, yahoo, tmp_path, excluded={sw["date"]: {"GAMMA"}},
                                                keep_open=None)
    assert len(snaps) == 1 and changed[0][1] == f"swing_eval/oversald/{days[-1]}.json"
    e = {x["ticker"]: x for x in snaps[0]["entries"]}
    assert set(e) == {"ALFA", "BETA"} and e["ALFA"]["peer_fall"] and not e["BETA"]["peer_fall"]  # Gamma utesluten
    assert set(e["ALFA"]["follow"]) == {"1", "2", "3", "4", "5"}
    out = swing_eval.oversald_peer_outcomes(snaps)
    assert out["cases"] == {"peer_fall": 1, "others": 1, "peer_fall_confirmed": 0, "others_confirmed": 1,
                            "rising_volume": 0, "no_rising_volume": 0}  # utan bekräftelserna i testfilen
    assert out["groups"]["peer_fall"]["5"]["n"] == 1 and out["groups"]["peer_fall"]["5"]["same_dir"] == 1
    # En ny körning lägger inte till samma signaldag igen och ändrar inte ifyllda värden.
    snaps2, _ = swing_eval.update_oversald([sw], bars, yahoo, tmp_path, keep_open=None)
    assert len(snaps2) == 1 and len(snaps2[0]["entries"]) == 2
    # Äldre swingfiler utan peer_fall ger ingen ögonblicksbild.
    old = {**sw, "as_of": "2025-01-02", "companies": [{**sw["companies"][0], "oversald": {"confirmed": False}}]}
    assert swing_eval.oversald_snapshot(old, yahoo) is None
