"""Tester för Översåld med bekräftelse (scripts/oversald.py), status i dag (scripts/bollinger.py) och historiken.
Fiktiva bolag och syntetiska kurser."""

import sys
from datetime import date, datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import bollinger  # noqa: E402
import oversald  # noqa: E402
import pullback  # noqa: E402
import swing  # noqa: E402
from prices import INDEX_TICKER  # noqa: E402
from signals import Bar  # noqa: E402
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


def dip(n: int = 260, drop_days: int = 4, drop: float = 0.03, rebound: float | None = None,
        volumes: list[float] | None = None) -> list[Bar]:
    """Stadig uppgång (0,3 % per dag) och sedan drop_days dagars fall med drop per dag; rebound = sista dagens
    uppgång (procent som andel)."""
    c, x = [], 100.0
    for _ in range(n - drop_days - (1 if rebound is not None else 0)):
        x *= 1.003
        c.append(x)
    for _ in range(drop_days):
        x *= 1 - drop
        c.append(x)
    if rebound is not None:
        x *= 1 + rebound
        c.append(x)
    return bars_from(c, volumes)


def os_of(b: list[Bar], news: bool | None = False) -> dict | None:
    o, h, lo, c = pullback.adjusted(b)
    i = len(b) - 1
    m = swing.series(b)[-1]
    atr = m["atr_pct"] / 100 * c[i]
    ctx = None if news is None else {"news": {"ALFA": [{"published": b[-2].day.isoformat() + "T08:00:00+01:00",
                                                         "title": "Alfaverken sänker prognosen för året"}]} if news else {},
                                     "negative_events": {}}
    return swing.oversald_strategy(b, o, h, lo, c, i, atr, None, "ALFA", {}, ctx)


def test_step1_waiting_and_levels():
    b = dip()
    r = os_of(b)
    assert r is not None and r["labels"] == ["oversald-vantar"], r["confirmations"]
    st, lv = r["state"], r["levels"]
    assert st["rsi2"] < oversald.RSI2_MAX and st["close"] > st["ma200"]
    assert lv["stop"] == st["low"] and lv["ref"] == lv["trigger"] == st["high"] and lv["r2"] > lv["ref"]
    assert st["top_day"] < st["first_oversold"] <= b[-1].day.isoformat()
    assert r["confirmations"]["ingen_nyhet"] is True and not r["confirmed"]


def test_no_state_below_ma200_or_not_oversold():
    up = bars_from([100 * 1.003 ** k for k in range(260)])
    assert os_of(up) is None  # inte översåld
    deep = dip(drop_days=12, drop=0.04)  # ned under 200 MA
    o, h, lo, c = pullback.adjusted(deep)
    assert c[-1] < sum(c[-200:]) / 200 and os_of(deep) is None


def test_confirmed_with_reversal_and_volume():
    n = 261
    v = [1000.0] * n
    v[-3] = 3000.0  # 2× snittet i fallet, lägre efter
    v[-2], v[-1] = 1500.0, 1200.0
    b = dip(n=n, rebound=0.04, volumes=v)
    r = os_of(b)
    assert r["confirmations"]["vandning"] and r["confirmations"]["volym"], r["confirmations"]
    assert r["confirmed"] and r["labels"] == ["oversald-bekraftad"]


def test_negative_news_and_unknown():
    b = dip()
    assert os_of(b, news=True)["confirmations"]["ingen_nyhet"] is False
    assert os_of(b, news=None)["confirmations"]["ingen_nyhet"] is None
    rep = {"ALFA": {"published": "2026-01-10T08:00:00+01:00", "verdict": "under"}}
    assert oversald.negative_news("ALFA", "2026-01-05", {}, rep, {})
    assert not oversald.negative_news("ALFA", "2026-01-11", {}, rep, {})
    assert oversald.negative_news("ALFA", "2026-01-05", {}, {}, {"ALFA": ["2026-01-07"]})
    for title in ("Alfaverken utfärdar vinstvarning", "Alfaverken förlorar order från kund", "Alfaverken lowers its guidance"):
        assert oversald.negative_news("ALFA", "2026-01-05", {"ALFA": [{"published": "2026-01-06", "title": title}]}, {}, {})
    assert not oversald.negative_news("ALFA", "2026-01-05", {"ALFA": [{"published": "2026-01-06",
                                                                         "title": "Alfaverken kallar till stämma"}]}, {}, {})


def test_divergence():
    # Lägre stängning de senaste dagarna men högre RSI(14): fallet bromsar in.
    c = [100 * 1.003 ** k for k in range(240)]
    x = c[-1]
    for k in range(12):  # första fallet, brant
        x *= 0.975
        c.append(x)
    for k in range(4):  # studs
        x *= 1.01
        c.append(x)
    for k in range(4):  # ny, lägre botten men långsammare fall
        x *= 0.985
        c.append(x)
    b = bars_from(c)
    o, h, lo, cc = pullback.adjusted(b)
    from swing import rsi

    r14 = rsi(cc, 14)
    i = len(cc) - 1
    st = oversald.state([x.day for x in b], o, h, lo, cc, rsi(cc, 2), r14, i) or {
        "open": o[i], "high": h[i], "low_today": lo[i], "close": cc[i], "prev_open": o[i - 1], "prev_close": cc[i - 1],
        "ma50": None, "ma200": None, "top_index": i - 20}
    conf = oversald.confirmations(st, h, lo, cc, [1000.0] * len(cc), r14, i, None, None, False)
    assert cc[i] < min(cc[i - 19:i - 4]) and conf["divergens"] is True
    # Utan lägre botten: ingen divergens.
    c2 = c[:-4] + [c[-5] * 0.999 ** k for k in range(1, 5)]
    b2 = bars_from(c2)
    o2, h2, lo2, cc2 = pullback.adjusted(b2)
    conf2 = oversald.confirmations({**st, "top_index": i - 20}, h2, lo2, cc2, [1000.0] * len(cc2), rsi(cc2, 14), i,
                                   None, None, False)
    assert conf2["divergens"] is False


def test_build_and_validate():
    b = dip()
    bars = {"ALFA.ST": b, INDEX_TICKER: bars_from([100.0] * len(b))}
    today = b[-1].day + timedelta(days=1)
    data = swing.build(today, datetime.now(TZ), INST, bars, {}, os_context={"news": {}, "negative_events": {}})
    a = data["companies"][0]
    assert "oversald-vantar" in a["labels"] and a["oversald"]["labels"] == ["oversald-vantar"]
    assert data["strategies"]["oversald"]["labels"] == list(oversald.LABELS)
    assert validate_swing(data, INST).errors == []
    a["oversald"]["confirmed"] = True
    assert any("bekräftad" in e for e in validate_swing(data, INST).errors)


def test_day_status():
    assert bollinger.oversald_day_status(high=101, low=99, trigger=100, stop=95) == "confirmed_intraday"
    assert bollinger.oversald_day_status(high=99.5, low=98, trigger=100, stop=95) == "os_waiting"
    assert bollinger.oversald_day_status(high=101, low=94, trigger=100, stop=95) == "below_stop"
    assert bollinger.TODAY_STATUS["confirmed_intraday"] == "Bekräftad under dagen"


def test_history_groups():
    n = 261
    v = [1000.0] * n
    v[-3] = 3000.0
    v[-2], v[-1] = 1500.0, 1200.0
    b = dip(n=n, rebound=0.04, volumes=v)
    # Fem dagar till efter studsen, så att 3 och 5 dagar kan följas upp.
    c = [x.close for x in b] + [b[-1].close * 1.01 ** k for k in range(1, 7)]
    b = bars_from(c, v + [1000.0] * 6)
    o, h, lo, cc = pullback.adjusted(b)
    ms = swing.series(b)
    days = [x.day for x in b]
    cases = oversald.history_cases(days, o, h, lo, cc, [x.volume for x in b],
                                   [m["atr_pct"] if m else None for m in ms], 200, len(b) - 1)
    assert len(cases) >= 1 and cases[0]["confirmed"] is not None and "vandning" in cases[0]["first"]
    idx = {d: 100.0 for d in days}
    out = oversald.history_outcomes([(days, cc, cases)], idx)
    assert set(out) == set(oversald.HISTORY_GROUPS)
    assert out["alla"]["cases"] == len(cases) and out["bekraftad"]["5"]["n"] >= 1
    assert out["bekraftad"]["5"]["better"] == 1.0  # stigande efteråt, platt index
