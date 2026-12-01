"""Tester för Insynsförsäljning utan dålig nyhet (scripts/insider_sell.py) och FI-historiken (scripts/fi_fetch.py).
Fiktiva bolag, personer och syntetiska kurser."""

import json
import sys
from datetime import date, datetime, timedelta
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import fi_fetch  # noqa: E402
import insider_sell as ins  # noqa: E402
from prices import INDEX_TICKER  # noqa: E402
from signals import Bar  # noqa: E402
from validate import Instrument  # noqa: E402

TZ = ins.TZ
INST = {
    "ALFA": Instrument(namn="Alfaverken", alias=(), ticker="ALFA", yahoo_ticker="ALFA.ST", bors="Large Cap",
                       sektor="industri", isin=("SE0000000001",)),
    "BETA": Instrument(namn="Betabolaget", alias=(), ticker="BETA", yahoo_ticker="BETA.ST", bors="Large Cap",
                       sektor="industri", isin=("SE0000000002",)),
}


def row(isin="SE0000000001", person="Anna Alfa", nature="Avyttring", volume=10000.0, price=250.0,
        published="2026-01-14 09:00:00", **kw):
    return {"published": published, "published_date": published[:10], "issuer": "x", "person": person,
            "position": "Verkställande direktör (VD)", "closely_associated": "", "correction": "",
            "share_program": False, "nature": nature, "instrument_type": "Aktie", "isin": isin,
            "transaction_date": "2026-01-13", "volume": volume, "price": price, "currency": "SEK",
            "status": "Aktuell", **kw}


def business_days(start: date, n: int) -> list[date]:
    out, d = [], start
    while len(out) < n:
        if d.weekday() < 5:
            out.append(d)
        d += timedelta(days=1)
    return out


def make_bars(moves: dict[str, dict[date, float]] | None = None, start: date = date(2025, 1, 2), n: int = 300):
    """Platta kurser (index och bolag), med dagsrörelser i procent enligt moves[ticker][dag]."""
    moves = moves or {}
    days = business_days(start, n)
    out = {}
    for t in (INDEX_TICKER, "ALFA.ST", "BETA.ST"):
        c, bars = 100.0, []
        for d in days:
            c *= 1 + moves.get(t, {}).get(d, 0.0) / 100
            bars.append(Bar(day=d, close=c, adj_close=c, high=c * 1.005, low=c * 0.995, volume=1000.0))
        out[t] = bars
    return out


def test_sales_filters_and_aggregates():
    rows = [row(volume=5000), row(volume=4000, published="2026-01-14 10:00:00"),  # 2,25 Mkr tillsammans
            row(person="Bo Beta", volume=1000),  # 0,25 Mkr: under gränsen
            row(person="Carl", share_program=True, volume=20000),
            row(person="Dora", correction="Ja", volume=20000),
            row(person="Eva", status="Reviderad", volume=20000),
            row(person="Fia", currency="EUR", volume=20000),
            row(person="Gun", nature="Förvärv", volume=20000),
            row(isin="SE0000000009", person="Hans", volume=20000)]  # inte i listan
    s = ins.sales(rows, INST)
    assert len(s) == 1 and s[0]["ticker"] == "ALFA" and s[0]["value_sek"] == 2_250_000
    assert [p["person"] for p in s[0]["persons"]] == ["Anna Alfa"] and s[0]["published"] == "2026-01-14 09:00:00"


def test_price_move_timing():
    bars = make_bars({"ALFA.ST": {date(2026, 1, 15): -4.0}, INDEX_TICKER: {date(2026, 1, 15): -1.0}})
    b, ib = bars["ALFA.ST"], bars[INDEX_TICKER]
    m = ins.price_move(b, ib, datetime(2026, 1, 14, 9, 0, tzinfo=TZ))  # under dagen: från 13 jan till 15 jan
    assert m["ref_day"] == "2026-01-13" and m["day"] == "2026-01-15" and m["vs_index_pp"] == pytest.approx(-3.0, abs=0.01)
    m = ins.price_move(b, ib, datetime(2026, 1, 14, 18, 0, tzinfo=TZ))  # efter stängningen: från 14 jan
    assert m["ref_day"] == "2026-01-14" and m["day"] == "2026-01-15"


def test_detect_threshold_and_bid():
    bars = make_bars({"ALFA.ST": {date(2026, 1, 15): -4.0}, "BETA.ST": {date(2026, 1, 15): -1.0}})
    s = ins.sales([row(), row(isin="SE0000000002", person="Bo Beta")], INST)
    cases = ins.detect(s, bars, INST)
    assert [c["id"] for c in cases] == ["ALFA-2026-01-14"]  # Betabolaget bara −1 pe
    assert ins.detect(s, bars, INST, under_offer={"ALFA"}) == []


def raw_dir(tmp_path: Path, rows: list[dict]) -> Path:
    d = tmp_path / "raw" / "2026-W03" / "fi"
    d.mkdir(parents=True)
    (d / "insyn-2026-01-14.json").write_text(json.dumps({"rows": rows}), encoding="utf-8")
    return tmp_path / "raw"


def test_update_keeps_judgement_and_rejudges(tmp_path, monkeypatch):
    bars = make_bars({"ALFA.ST": {date(2026, 1, 15): -4.0}})
    raw = raw_dir(tmp_path, [row()])
    news = {"ALFA": [{"published": "2026-01-12T08:00:00+01:00", "title": "Alfaverken kallar till stämma",
                      "url": "https://example.com/a1", "source": "MFN", "raw_file": None}]}
    import events
    monkeypatch.setattr(events, "company_news", lambda *a, **k: news)
    path = tmp_path / "cases.json"
    now = datetime(2026, 1, 15, 18, 30, tzinfo=TZ)
    data = ins.update(date(2026, 1, 15), now, bars, INST, raw_dirs=[raw], path=path, under_offer=set())
    c = data["cases"][0]
    assert c["id"] == "ALFA-2026-01-14" and c["found_on"] == "2026-01-15" and not c["window_complete"]
    assert ins.needs_judgement(c)
    claude = {"judgements": [{"id": c["id"], "class": "ingen negativ nyhet", "label": ins.JUDGEMENT_LABEL,
                              "reason": "Fönstret har bara en kallelse till stämma."}]}
    assert ins.check_judgements(data, claude) == []
    ins.merge_judgements(data, claude, now)
    assert not ins.needs_judgement(data["cases"][0]) and ins.in_strategy(data["cases"][0])
    ins.write(data, path)
    # Dagen efter fönstret: samma fall, bedömningen kvar men preliminär -> ska göras om.
    later = datetime(2026, 1, 18, 9, 0, tzinfo=TZ)
    data2 = ins.update(date(2026, 1, 18), later, bars, INST, raw_dirs=[raw], path=path, under_offer=set())
    c2 = data2["cases"][0]
    assert c2["found_on"] == "2026-01-15" and c2["judgement"]["class"] == "ingen negativ nyhet"
    assert c2["window_complete"] and ins.needs_judgement(c2)
    # Ett nytt pressmeddelande i fönstret gör också om bedömningen.
    ins.merge_judgements(data2, claude, later)
    assert not ins.needs_judgement(data2["cases"][0])
    news["ALFA"].append({**news["ALFA"][0], "url": "https://example.com/a2", "title": "Alfaverken sänker prognosen"})
    data3 = ins.update(date(2026, 1, 18), later, bars, INST, raw_dirs=[raw], path=path, under_offer=set())
    assert len(data3["cases"][0]["news"]) == 2
    data2["cases"][0]["news"] = data3["cases"][0]["news"]  # den bedömda versionen med det nya meddelandet
    assert ins.needs_judgement(data2["cases"][0])


def test_judgement_rules():
    data = {"cases": [{"id": "ALFA-2026-01-14", "news": [], "window_complete": True, "judgement": None}]}
    ok = {"id": "ALFA-2026-01-14", "class": "negativ nyhet", "label": ins.JUDGEMENT_LABEL,
          "reason": "Bolaget sänkte sin prognos två dagar före publiceringen."}
    assert ins.check_judgements(data, {"judgements": [ok]}) == []
    for bad in ({**ok, "class": "neutral"}, {**ok, "reason": "En mening. Två meningar."},
                {**ok, "reason": "Läget talar för att sälja aktien."}, {**ok, "label": "tolkning"}):
        assert ins.check_judgements(data, {"judgements": [bad]}), bad
    assert ins.check_judgements(data, {"judgements": []})  # saknas
    assert ins.check_judgements(data, {"judgements": [ok, {**ok, "id": "BETA-2026-01-14"}]})  # extra


def test_notice_text():
    today = date(2026, 1, 16)
    case = {"id": "ALFA-2026-01-14", "name": "Alfaverken", "day": "2026-01-15", "found_on": "2026-01-15",
            "value_sek": 2_250_000, "vs_index_pp": -3.04, "persons": [{"position": "VD"}],
            "judgement": {"class": "ingen negativ nyhet", "window_complete": False}}
    text = ins.notice_text({"cases": [case]}, today)
    assert text.startswith("Insynsförsäljning utan dålig nyhet, nytt fall: Alfaverken (VD, 2,3 Mkr, −3,0 pe")
    assert "ingen negativ nyhet enligt Claude, preliminärt" in text and not ins.FORBIDDEN.search(text)
    assert ins.notice_text({"cases": [{**case, "found_on": "2026-01-13"}]}, today) == ""  # inte nytt
    neg = {**case, "judgement": {"class": "negativ nyhet", "window_complete": True}}
    assert ins.notice_text({"cases": [neg]}, today) == ""
    assert "saknas än" in ins.notice_text({"cases": [{**case, "judgement": None}]}, today)


def test_history_big_fall_split():
    # Två fall: Alfaverken utan stort fall, Betabolaget med ett stort fall (−8 % en dag) i nyhetsfönstret.
    moves = {"ALFA.ST": {date(2025, 9, 11): -3.0, date(2025, 9, 16): 1.0},
             "BETA.ST": {date(2025, 9, 9): -8.0, date(2025, 9, 11): -3.0, date(2025, 9, 16): -1.0}}
    bars = make_bars(moves)
    rows = [row(published="2025-09-10 09:00:00"),
            row(isin="SE0000000002", person="Bo Beta", published="2025-09-10 09:00:00")]
    h = ins.history(bars, INST, rows, years=3)
    assert h["cases"] == 2 and h["with_big_fall"] == 1 and h["companies"] == 2
    g = h["groups"]
    assert g["without_big_fall"]["3"]["n"] == 1 and g["with_big_fall"]["3"]["n"] == 1
    assert g["without_big_fall"]["3"]["mean_pp"] > 0 > g["with_big_fall"]["3"]["mean_pp"]
    assert g["all"]["20"]["n"] == 2
    json.dumps(h)


def test_fi_history_weeks_and_cap(tmp_path):
    weeks = fi_fetch.weeks(date(2026, 1, 1), date(2026, 1, 14))
    assert weeks == [(date(2026, 1, 1), date(2026, 1, 4)), (date(2026, 1, 5), date(2026, 1, 11)),
                     (date(2026, 1, 12), date(2026, 1, 14))]
    header = "Publiceringsdatum;Emittent;ISIN;Karaktär;Volym;Pris;Transaktionsdatum"
    calls = []

    def get(url):
        calls.append(url)
        big = "2026-01-05" in url and "2026-01-11" in url  # veckan når taket: hämtas dag för dag
        n = fi_fetch.EXPORT_CAP if big else 2
        day = url.split("Publiceringsdatum.From=")[1][:10]
        lines = [header] + [f"{day} 09:00:00;Alfaverken;SE0000000001;Avyttring;1;1;{day}"] * n
        return "\n".join(lines).encode("utf-16")

    now = datetime(2026, 1, 20, 9, tzinfo=TZ)
    msg = fi_fetch.fetch_history(tmp_path, date(2026, 1, 1), date(2026, 1, 14), now, get, sleep=lambda s: None)
    assert "3 veckor hämtade" in msg and len(calls) == 3 + 7
    week2 = json.loads((tmp_path / "fi_historik" / "insyn-2026-01-05_2026-01-11.json").read_text(encoding="utf-8"))
    assert week2["split_by_day"] and len(week2["rows"]) == 14
    # En ny körning hämtar inget som redan finns.
    calls.clear()
    assert "3 fanns redan" in fi_fetch.fetch_history(tmp_path, date(2026, 1, 1), date(2026, 1, 14), now, get,
                                                      sleep=lambda s: None) and calls == []
