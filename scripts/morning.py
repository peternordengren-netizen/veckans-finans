"""Morgonrapport för en handelsdag, utan Claude: dagens rapporter, nattens pressmeddelanden,
insyn sedan förra handelsdagen och gårdagens kurssignaler. Blankning ingår inte sedan 2026-11-11 (FI tillåter
inte automatisk hämtning); äldre rapporter har kvar fältet "short".

Skriver data/morning/<datum>.json (schema/morning.schema.json). Körs vardagar 08:10 av
scripts/run_morning.ps1, så att rapporter som släpps 07:00–08:00 kommer med före börsöppning.

Källor och hämtning (en hämtning per källa och körning):
- MFN/Cision/Riksbanken (fetch.py) och FI (fi_fetch.py) hämtas lokalt till
  data/morning/raw/ (MFN med 500 poster i stället för 200, så att även en tung rapportdag
  täcks tillbaka till förra morgonrapporten), aldrig till data/raw/ (klonen av det privata repot, som bara Actions
  och säkerhetskopian skriver i). GitHub Actions schemalagda jobb kan komma timmar för sent
  – FI-jobbet "06:37" har committats 10:45–11:15 – så rapporten kan inte vänta på dem.
- data/raw/ (Actions) och data/morning/raw/ läses båda; samma post räknas en gång.
- Rapportkalendern för innevarande vecka skrivs om (scripts/report_calendar.py), så att
  veckosidans "Kommande vecka" också hålls aktuell.
- Kursdata: ett batchanrop till Yahoo (scripts/signals.py) för gårdagens handelsdag. Samma dagsdata
  används för fliken Swing (scripts/swing.py -> data/swing/<datum>.json), utan extra hämtning.
  Datumet är dagsdatans eget (signals.data_day: den senaste dagen som minst 90 % av bolagen har en kursrad
  för), inte det senaste datumet hos något bolag. Är det inte förra handelsdagen blir rapporten "retry"
  ("kurser") med ett fel, och run_morning.ps1 hämtar kurserna igen var tionde minut till 09:10 (--bara-kurser).

Innehåll:
- reports_today: kalenderns rapporter och stämmor i dag
- news: icke-rutinmässiga pressmeddelanden för bolag i listan sedan förra handelsdagen 17:30
- insider: insyn (samma filter som registers.py) publicerad sedan förra rapporten
- price: bolag med hög omsättning eller nära 52-veckorshögsta/-lägsta under gårdagens
  handelsdag (trösklar som signals.THRESHOLDS, men för en enda dag)

Användning:
    python scripts/morning.py                 # i dag
    python scripts/morning.py --date 2026-10-20 --no-fetch
Exit-kod: 0 = filen skriven eller ingen handelsdag, 1 = fel.
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import sys
from datetime import date, datetime, time, timedelta
from pathlib import Path
from typing import Callable
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import report_calendar  # noqa: E402
from registers import insyn_summary  # noqa: E402
from signals import THRESHOLDS, BarFetcher, data_day, price_stats, week_change, yahoo_bars  # noqa: E402
from prices import INDEX_TICKER  # noqa: E402
from validate import DATA_DIR, RAW_DIR, Instrument, listed, load_instruments, validate_morning  # noqa: E402
from workdays import non_business_days  # noqa: E402

STOCKHOLM = ZoneInfo("Europe/Stockholm")
MORNING_DIR = DATA_DIR / "morning"
MORNING_RAW = MORNING_DIR / "raw"
# Kvällens bygge (--kvall): kursdelen för nästa handelsdags morgonrapport, <datum>.json = morgonrapportens datum.
EVENING_DIR = MORNING_DIR / "kvall"
EVENING_EARLIEST = time(17, 45)  # efter eftermiddagskörningen och stängningen (17:30)
MORNING_MFN_LIMIT = 500
NEWS_FROM = time(17, 30)  # nattens nyheter räknas från förra handelsdagens stängning
KEEP_RAW_WEEKS = 3  # data/morning/raw/ rensas från äldre veckor


def is_business_day(d: date) -> bool:
    return d.weekday() < 5 and d not in non_business_days(d.year)


def previous_business_day(d: date) -> date:
    d -= timedelta(days=1)
    while not is_business_day(d):
        d -= timedelta(days=1)
    return d


def next_business_day(d: date) -> date:
    d += timedelta(days=1)
    while not is_business_day(d):
        d += timedelta(days=1)
    return d


def _iso_week(d: date) -> str:
    y, w, _ = d.isocalendar()
    return f"{y}-W{w:02d}"


def _dedupe_url(url: str) -> str:
    return url.split("?")[0].rstrip("/")


# --- Nyheter -----------------------------------------------------------------


def overnight_news(raw_dirs: list[Path], instruments: dict[str, Instrument], since: datetime, until: datetime,
                   reporting_today: set[str]) -> list[dict]:
    """Pressmeddelanden för bolag i listan publicerade i [since, until], per bolag. Poster från bolagets egen
    webbplats (source "bolag", scripts/add_raw_item.py) har tickern i data och antingen en egen sammanfattning
    (visas märkt "manuellt tillagd") eller, när källans villkor tillåter återgivning, ett ordagrant citat."""
    patterns = report_calendar.name_patterns(instruments)
    weeks = {_iso_week(since.date()), _iso_week(until.date())}
    seen: set[str] = set()
    per: dict[str, dict] = {}
    for raw in raw_dirs:
        for wk in sorted(weeks):
            index_path = raw / wk / "index.json"
            if not index_path.exists():
                continue
            for it in json.loads(index_path.read_text(encoding="utf-8")).get("items", []):
                if it.get("source") not in ("mfn", "cision", "bolag") or it.get("routine"):
                    continue
                published = datetime.fromisoformat(it["published"])
                if not since <= published <= until:
                    continue
                key = _dedupe_url(it["url"])
                also = {_dedupe_url(a["url"]) for a in it.get("also_in", [])}
                if key in seen or also & seen:
                    continue
                data = it.get("data") or {}
                if it["source"] == "bolag":
                    ticker = data.get("ticker") if data.get("ticker") in instruments else None
                else:
                    ticker = report_calendar.match_company(it, instruments, patterns)
                if ticker is None:
                    continue
                seen.add(key)
                seen.update(also)
                c = per.setdefault(ticker, {"ticker": ticker, "name": instruments[ticker].namn,
                                            "report_today": ticker in reporting_today, "items": []})
                entry = {"published": published.isoformat(), "title": it["title"], "url": it["url"],
                         "source": it.get("source_name") or it["source"]}
                if it["source"] == "bolag":
                    entry["manual"] = True
                    if data.get("summary"):
                        entry["summary"] = data["summary"]
                    elif data.get("quote"):
                        entry["quote"] = data["quote"]
                c["items"].append(entry)
    out = list(per.values())
    for c in out:
        c["items"].sort(key=lambda i: i["published"])
    # Bolag med rapport i dag först, sedan efter första nyhetens tid.
    out.sort(key=lambda c: (not c["report_today"], c["items"][0]["published"], c["name"]))
    return out


def latest_policy_decision(raw_dirs: list[Path], today: date) -> dict | None:
    """Riksbankens senaste räntebeslut i rådatan (scripts/fetch.py, data.policy_decision), fattat senast i dag.
    Sidan visar det bredvid gällande ränta så länge det inte börjat gälla."""
    best = None
    for raw in raw_dirs:
        for p in sorted(raw.glob("*-W*/index.json"))[-8:]:
            try:
                items = json.loads(p.read_text(encoding="utf-8")).get("items", [])
            except (OSError, ValueError):
                continue
            for it in items:
                d = (it.get("data") or {}).get("policy_decision")
                if d and d["decided_on"] <= today.isoformat() and (best is None or d["decided_on"] > best["decided_on"]):
                    best = d
    return best


# --- FI ----------------------------------------------------------------------


def _fi_files(raw_dirs: list[Path], pattern: str) -> dict[str, Path]:
    """FI-filer per datum ur alla rådatamappar (senast hämtad vinner inte – alla har samma as_of-innehåll)."""
    files: dict[str, Path] = {}
    for raw in raw_dirs:
        for p in raw.glob(f"*/fi/{pattern}-*.json"):
            files.setdefault(p.stem.removeprefix(f"{pattern}-"), p)
    return files


def insider_since(raw_dirs: list[Path], days: list[str], instruments: dict[str, Instrument]) -> dict:
    """Insyn publicerad de angivna dagarna, med samma filter som veckoanalysen."""
    paths = _fi_files(raw_dirs, "insyn")
    files = {d: json.loads(paths[d].read_text(encoding="utf-8")) for d in days if d in paths}
    isin_to_ticker = {isin: t for t, i in instruments.items() for isin in i.isin}
    s = insyn_summary(RAW_DIR, "", date.min, date.min, isin_to_ticker, instruments, days=days, files=files)
    return {"threshold_sek": s["threshold_sek"], "days": days, "days_missing": s["days_missing"],
            "companies": s["companies"]}


# --- Kurser ------------------------------------------------------------------


def price_signals(c: dict, thresholds: dict) -> list[str]:
    """Kurssignaler för en dag (används även av valideringen)."""
    out = []
    if c["volume_ratio"] is not None and c["volume_ratio"] >= thresholds["volume_ratio"]:
        out.append("omsättning")
    if c["from_high_pct"] is not None and c["from_high_pct"] >= -thresholds["near_52w_pct"]:
        out.append("52v-högsta")
    if c["from_low_pct"] is not None and c["from_low_pct"] <= thresholds["near_52w_pct"]:
        out.append("52v-lägsta")
    return out


def yesterday_prices(instruments: dict[str, Instrument], today: date, fetch: BarFetcher) -> dict:
    """Bolag med kurssignal den senaste handelsdagen som dagsdatan faktiskt täcker (signals.data_day: minst 90 %
    av bolagen har en kursrad den dagen). "day" är alltså datans datum, aldrig ett antaget; "expected_day" är
    förra handelsdagen och "coverage" hur många bolag som har en rad för day respektive expected_day."""
    expected = previous_business_day(today)
    instruments = listed(instruments, expected)  # avnoterade bolag hoppas över (instruments.csv)
    tickers = [i.yahoo_ticker for i in instruments.values()]
    bars = fetch([*tickers, INDEX_TICKER], today - timedelta(days=400), today - timedelta(days=1))
    day, with_day, of = data_day(bars, tickers, today)
    with_expected = sum(1 for t in tickers if any(b.day == expected for b in bars.get(t, [])))
    coverage = {"with_day": with_day, "with_expected": with_expected, "of": of}
    if day is None:
        return {"day": None, "expected_day": expected.isoformat(), "coverage": coverage,
                "index_change_pct": None, "thresholds": _price_thresholds(), "companies": []}
    index_change = week_change(bars.get(INDEX_TICKER, []), day, day)
    companies = []
    for inst in instruments.values():
        stats = price_stats(bars.get(inst.yahoo_ticker, []), day, day)
        if not stats:
            continue
        change = stats["change_pct"]
        c = {
            "ticker": inst.ticker, "name": inst.namn, "change_pct": change,
            "relative_pp": round(change - index_change, 2)
            if change is not None and index_change is not None and inst.yahoo_ticker.endswith(".ST") else None,
            "volume_ratio": stats["volume_ratio"], "from_high_pct": stats["from_high_pct"],
            "from_low_pct": stats["from_low_pct"],
        }
        c["signals"] = price_signals(c, THRESHOLDS)
        if c["signals"]:
            companies.append(c)
    companies.sort(key=lambda c: (-(c["volume_ratio"] or 0), c["name"]))
    return {"day": day.isoformat(), "expected_day": expected.isoformat(), "coverage": coverage,
            "index_change_pct": index_change, "thresholds": _price_thresholds(), "companies": companies}


def _price_thresholds() -> dict:
    return {"volume_ratio": THRESHOLDS["volume_ratio"], "near_52w_pct": THRESHOLDS["near_52w_pct"]}


# --- Sammanställning ---------------------------------------------------------


def build(today: date, now: datetime, instruments: dict[str, Instrument], raw_dirs: list[Path],
          calendar: dict | None, fetch: BarFetcher, price: dict | None = None) -> dict:
    """Morgonrapporten. price: kursdelen från kvällens bygge (load_evening), annars hämtas den nu."""
    prev = previous_business_day(today)
    since = datetime.combine(prev, NEWS_FROM, STOCKHOLM)
    reports_today = [
        {k: e[k] for k in ("ticker", "name", "kind", "status", "yahoo_date", "mfn_date", "mfn_url")}
        for e in (calendar or {}).get("events", []) if e["date"] == today.isoformat()
    ]
    reporting = {e["ticker"] for e in reports_today if e["kind"] == "rapport"}
    # Insyn: publiceringsdagar sedan förra rapporten (förra handelsdagen t.o.m. i går).
    days = [(prev + timedelta(days=i)).isoformat() for i in range((today - prev).days)]
    return {
        "schema_version": 1,
        "date": today.isoformat(),
        "generated_at": now.isoformat(timespec="seconds"),
        "news_since": since.isoformat(),
        "reports_today": reports_today,
        "news": overnight_news(raw_dirs, instruments, since, now, reporting),
        "insider": insider_since(raw_dirs, days, instruments),
        "price": price if price is not None else yesterday_prices(instruments, today, fetch),
        "policy_decision": latest_policy_decision(raw_dirs, today),
    }


def _prune_morning_raw(today: date, morning_raw: Path | None = None, complete=None) -> list[str]:
    """Rensar data/morning/raw/ från veckor äldre än KEEP_RAW_WEEKS. Först kopieras veckans poster som bara finns
    lokalt till rådatarepot (merge_morning_raw.complete); misslyckas det står veckan kvar och felet returneras.
    (Vecka 43 rensades 2026-11-09 med tre rapporttexter som bara fanns här.)"""
    morning_raw = morning_raw or MORNING_RAW
    if complete is None:
        from merge_morning_raw import complete
    keep = {_iso_week(today - timedelta(weeks=i)) for i in range(KEEP_RAW_WEEKS)}
    errors = []
    for p in sorted(morning_raw.glob("*-W*")):
        if p.is_dir() and re.fullmatch(r"\d{4}-W\d{2}", p.name) and p.name not in keep:
            ok, msg, _ = complete(p.name, morning_raw=morning_raw)
            print(f"[rensning] {msg}")
            if not ok:
                errors.append(f"rensning: {p.name} står kvar i data/morning/raw, kopian till rådatarepot misslyckades: {msg}")
                continue
            shutil.rmtree(p)
    return errors


FETCH_FAILED = "fetch.py: alla källor fallerade"
UPCOMING_DAYS = 21  # data/calendar/upcoming.json: Yahoos rapportdatum så här många dagar framåt


def write_upcoming(seen: dict[str, list[date]], instruments: dict[str, Instrument], today: date,
                   now: datetime) -> None:
    """Yahoos kommande rapportdatum de närmaste UPCOMING_DAYS dagarna per bolag (ur rapportkalenderns anrop, inga egna)
    till data/calendar/upcoming.json. Fel här stoppar inte morgonrapporten."""
    try:
        by_yahoo = {i.yahoo_ticker: t for t, i in instruments.items()}
        last = today + timedelta(days=UPCOMING_DAYS)
        reports = {by_yahoo[yt]: sorted(d.isoformat() for d in ds if today <= d <= last)
                   for yt, ds in seen.items() if yt in by_yahoo}
        out = DATA_DIR / "calendar" / "upcoming.json"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps({"schema_version": 1, "generated_at": now.isoformat(timespec="seconds"),
                                   "from": today.isoformat(), "to": last.isoformat(), "source": "Yahoo",
                                   "reports": {t: v for t, v in sorted(reports.items()) if v}},
                                  ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    except Exception as exc:  # noqa: BLE001
        print(f"Kommande rapportdatum kunde inte skrivas: {type(exc).__name__}: {exc}", file=sys.stderr)


def fetch_local(today: date) -> list[str]:
    """Hämtar MFN/Cision/Riksbanken och FI till data/morning/raw/. Returnerar fel som text."""
    import fetch
    import fi_fetch

    errors = []
    MORNING_RAW.mkdir(parents=True, exist_ok=True)
    # 500 poster från MFN (ett anrop), så att hämtningen når tillbaka till förra morgonrapporten
    # även på tunga rapportdagar; standardens 200 räcker där bara några timmar.
    if fetch.main(["--raw-dir", str(MORNING_RAW), "--mfn-limit", str(MORNING_MFN_LIMIT)]) != 0:
        errors.append(FETCH_FAILED)
    if fi_fetch.main(["--raw-dir", str(MORNING_RAW)]) != 0:
        # Varje del som misslyckades räknas, också när en annan gick bra (blankningen gav 404 från
        # 29/10 2026 medan insynen fungerade, och morgonrapporten visade då "0 positioner").
        errors += [f"FI {name}: {msg}" for name, msg in fi_fetch.last_errors.items()] or \
            ["fi_fetch.py: fel vid hämtning från FI"]
    errors += _prune_morning_raw(today)
    return errors


def main(argv: list[str] | None = None, fetch_bars: BarFetcher = yahoo_bars,
         get_dates: Callable[[str], list[date]] = report_calendar.yahoo_report_dates,
         now: datetime | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8")
    p = argparse.ArgumentParser()
    p.add_argument("--date", type=date.fromisoformat, help="rapportens datum (standard: i dag)")
    p.add_argument("--no-fetch", action="store_true", help="hämta inget lokalt, använd befintlig rådata")
    p.add_argument("--bara-kurser", action="store_true",
                   help="hämta bara dagsdatan igen och skriv om kursdelen och Swing (exit 2 = gårdagens kurser saknas)")
    p.add_argument("--kvall", action="store_true",
                   help="kvällens bygge för nästa handelsdag: kurser, kurssignaler, Swing och utvärderingens uppföljning "
                        "(exit 0 = klart, 2 = dagens kurser saknas än, 3 = ingen handelsdag eller för tidigt)")
    p.add_argument("--kvall-klar", action="store_true",
                   help="exit 0 om kvällens bygge för nästa handelsdag redan är klart (för run_evening.ps1)")
    args = p.parse_args(argv)
    now = now or datetime.now(STOCKHOLM)
    today = args.date or now.date()
    if args.kvall_klar:
        target = next_business_day(today)
        if load_evening(target) is not None and swing_ready(target):
            print(target)
            return 0
        return 1
    if args.kvall:
        return evening(today, now, fetch_bars)
    if not is_business_day(today):
        print(f"{today} är ingen handelsdag – ingen morgonrapport.")
        return 0
    if args.bara_kurser:
        return refresh_prices(today, now, fetch_bars)

    errors = [] if args.no_fetch else fetch_local(today)
    instruments = load_instruments()
    raw_dirs = [RAW_DIR, MORNING_RAW]

    # Rapportkalendern för veckan skrivs om, med både Actions- och den lokala rådatan.
    week = _iso_week(today)
    # Yahoos kommande rapportdatum sparas också för de närmaste veckorna (data/calendar/upcoming.json, samma anrop),
    # för A-lägets rapportkrav när fönstret sträcker sig in i nästa vecka (swing.upcoming_reports).
    seen_dates: dict[str, list[date]] = {}

    def get_dates_rec(yt: str) -> list[date]:
        ds = get_dates(yt)
        seen_dates[yt] = list(ds)
        return ds

    calendar = report_calendar.build(week, RAW_DIR, instruments, today, now, get_dates_rec)
    write_upcoming(seen_dates, instruments, today, now)
    cal_res = report_calendar.validate_calendar(calendar, week, instruments, RAW_DIR)
    if cal_res.errors:
        errors += [f"kalender: {e}" for e in cal_res.errors]
        calendar = None
    else:
        out_cal = DATA_DIR / "calendar" / f"{week}.json"
        out_cal.parent.mkdir(parents=True, exist_ok=True)
        out_cal.write_text(json.dumps(calendar, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    # Dagsdatan hämtas en gång och återanvänds av Swing (samma tickers och datum som kurssignalerna).
    cache: dict = {}

    def fetch_once(tickers: list[str], start: date, end: date) -> dict:
        key = (tuple(tickers), start, end)
        if key not in cache:
            cache[key] = fetch_bars(tickers, start, end)
        return cache[key]

    # Kursdelen från gårdagskvällens bygge när den är klar; annars hämtas den nu (det som saknas från kvällen).
    evening_price = load_evening(today)
    if evening_price is not None:
        print(f"Kurser {previous_business_day(today)} från kvällens bygge (ingen ny kurshämtning).")
    data = build(today, now, instruments, raw_dirs, calendar, fetch_once, evening_price)
    data["errors"] = errors + calendar_errors(calendar)
    data["retry"] = retry_reasons(data, errors, today)
    add_price_error(data, today)
    res = validate_pruned(data, instruments)
    if res.errors:
        print("Morgonrapporten klarar inte valideringen – skrivs inte:", *res.errors, sep="\n  ", file=sys.stderr)
        return 1
    out = MORNING_DIR / f"{today}.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    tmp.replace(out)
    print(f"Morgonrapport {today}: {len(data['reports_today'])} rapporter/stämmor i dag, "
          f"{sum(len(c['items']) for c in data['news'])} nyheter för {len(data['news'])} bolag, "
          f"insyn {len(data['insider']['companies'])} bolag, "
          f"kurssignaler {len(data['price']['companies'])} bolag, {len(data['errors'])} fel -> {out}")
    # Händelser i sektorn: saknas kvällens fil byggs den nu (samma hämtning som Swing), före Swing
    # ("Föll med kollega" i Översåld med bekräftelse läser händelserna).
    if not (DATA_DIR / "events" / f"{today}.json").exists() and data["price"]["day"]:
        write_events_for(today, date.fromisoformat(data["price"]["day"]), now, instruments, fetch_once)
    if swing_ready(today):
        print(f"Swing {today} finns redan från kvällens bygge.")
    else:
        write_swing(today, now, instruments, fetch_once)
    # Rotationer: saknas kvällens fil byggs den nu (förra handelsdagens stängning).
    if not (DATA_DIR / "rotation" / f"{today}.json").exists() and data["price"]["day"]:
        write_rotation_for(today, date.fromisoformat(data["price"]["day"]), now, instruments, fetch_once)
    # Insynsförsäljning utan dålig nyhet: morgonens FI-hämtning kan ge sena publiceringar (samma hämtning som Swing).
    write_insider_for(today, now, instruments, fetch_once)
    if data["retry"]:
        for e in data["errors"]:
            print(f"FEL: {e}")
        print(f"Ofullständig ({', '.join(data['retry'])}) – nästa inloggning eller upplåsning försöker igen.")
        return 2
    return 0


PRICE_ERROR_PREFIX = "kurser saknas för "


def add_price_error(data: dict, today: date) -> None:
    """Felet när dagsdatan inte är förra handelsdagens (ersätter ett tidigare sådant fel)."""
    data["errors"] = [e for e in data["errors"] if not e.startswith(PRICE_ERROR_PREFIX)]
    if "kurser" in data["retry"]:
        p = data["price"]
        cov = p.get("coverage") or {}
        data["errors"].append(
            f"{PRICE_ERROR_PREFIX}{previous_business_day(today)} ({cov.get('with_expected', 0)} av {cov.get('of', 0)} "
            f"bolag hos Yahoo); dagsdatan gäller {p['day'] or 'ingen dag'}")


def refresh_prices(today: date, now: datetime, fetch_bars: BarFetcher = yahoo_bars) -> int:
    """--bara-kurser: hämtar bara dagsdatan igen (ett batchanrop) och skriver om kursdelen i dagens morgonrapport
    och fliken Swing. För omförsöken var tionde minut när gårdagens kurser saknades (scripts/run_morning.ps1).
    Exit 0 = gårdagens kurser finns nu, 2 = saknas fortfarande, 1 = ingen morgonrapport eller valideringsfel."""
    out = MORNING_DIR / f"{today}.json"
    if not out.exists():
        print(f"Ingen morgonrapport för {today} – kör morning.py först.", file=sys.stderr)
        return 1
    data = json.loads(out.read_text(encoding="utf-8"))
    instruments = load_instruments()
    cache: dict = {}

    def fetch_once(tickers: list[str], start: date, end: date) -> dict:
        key = (tuple(tickers), start, end)
        if key not in cache:
            cache[key] = fetch_bars(tickers, start, end)
        return cache[key]

    data["price"] = yesterday_prices(instruments, today, fetch_once)
    data["retry"] = [r for r in data.get("retry", []) if r != "kurser"]
    if data["price"]["day"] != previous_business_day(today).isoformat():
        data["retry"].append("kurser")
    add_price_error(data, today)
    res = validate_pruned(data, instruments)
    if res.errors:
        print("Morgonrapporten klarar inte valideringen – skrivs inte:", *res.errors, sep="\n  ", file=sys.stderr)
        return 1
    tmp = out.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    tmp.replace(out)
    cov = data["price"]["coverage"]
    print(f"Kurser {today}: dagsdatan gäller {data['price']['day']} ({cov['with_expected']} av {cov['of']} bolag har "
          f"{previous_business_day(today)}), kurssignaler {len(data['price']['companies'])} bolag -> {out}")
    write_swing(today, now, instruments, fetch_once)
    return 2 if "kurser" in data["retry"] else 0


def load_evening(today: date, evening_dir: Path | None = None) -> dict | None:
    """Kursdelen från kvällens bygge för dagens morgonrapport, om den är klar och gäller förra handelsdagen."""
    p = (evening_dir or EVENING_DIR) / f"{today}.json"
    try:
        d = json.loads(p.read_text(encoding="utf-8")) if p.exists() else None
    except (OSError, ValueError):
        return None
    if not d or not d.get("complete") or d["price"].get("day") != previous_business_day(today).isoformat():
        return None
    return d["price"]


def swing_ready(today: date, swing_dir: Path | None = None) -> bool:
    """Finns dagens swingfil redan (från kvällens bygge) med förra handelsdagens stängning?"""
    p = (swing_dir or DATA_DIR / "swing") / f"{today}.json"
    try:
        return p.exists() and json.loads(p.read_text(encoding="utf-8")).get("as_of") == previous_business_day(today).isoformat()
    except (OSError, ValueError):
        return False


def evening(today: date, now: datetime, fetch_bars: BarFetcher = yahoo_bars, evening_dir: Path | None = None,
            write_swing_fn=None, instruments: dict[str, Instrument] | None = None) -> int:
    """--kvall: efter stängningen byggs nästa handelsdags kursdel (kurser och kurssignaler, med dagens stängning),
    swinglistan och utvärderingens uppföljning, med ett batchanrop. Kursdelen sparas i data/morning/kvall/<nästa
    handelsdag>.json och tas av morgonrapporten (load_evening); swingfilen skrivs bara när dagens kurser finns för
    minst 90 % av bolagen (signals.data_day). Exit 0 = klart, 2 = dagens kurser saknas än (nytt försök 21:00, annars
    tar morgonen det), 3 = ingen handelsdag eller före 17:45."""
    if not is_business_day(today) or now.time() < EVENING_EARLIEST:
        print(f"{now:%Y-%m-%d %H:%M}: ingen handelsdag eller före 17:45 – inget kvällsbygge.")
        return 3
    target = next_business_day(today)
    instruments = instruments or load_instruments()
    cache: dict = {}

    def fetch_once(tickers: list[str], start: date, end: date) -> dict:
        key = (tuple(tickers), start, end)
        if key not in cache:
            cache[key] = fetch_bars(tickers, start, end)
        return cache[key]

    price = yesterday_prices(instruments, target, fetch_once)
    complete = price["day"] == today.isoformat()
    out_dir = evening_dir or EVENING_DIR
    out_dir.mkdir(parents=True, exist_ok=True)
    out = out_dir / f"{target}.json"
    tmp = out.with_suffix(".tmp")
    tmp.write_text(json.dumps({"date": target.isoformat(), "built_at": now.isoformat(timespec="seconds"),
                               "complete": complete, "price": price}, ensure_ascii=False, indent=2) + "\n",
                   encoding="utf-8")
    tmp.replace(out)
    cov = price["coverage"]
    print(f"Kväll {today} för {target}: dagsdatan gäller {price['day']} ({cov['with_expected']} av {cov['of']} bolag har "
          f"{today}), kurssignaler {len(price['companies'])} bolag -> {out}")
    if not complete:
        print(f"Dagens kurser ({today}) saknas än hos Yahoo – Swing byggs inte; nytt försök 21:00, annars tar morgonen det.")
        return 2
    # Händelser i sektorn före Swing: "Föll med kollega" i Översåld med bekräftelse läser dagens händelser.
    if write_swing_fn is None:
        write_events_for(target, today, now, instruments, fetch_once)
    (write_swing_fn or write_swing)(target, now, instruments, fetch_once)
    if write_swing_fn is None:
        write_rotation_for(target, today, now, instruments, fetch_once)
        write_insider_for(target, now, instruments, fetch_once)
    return 0


def write_rotation_for(target: date, day: date, now: datetime, instruments: dict[str, Instrument],
                       fetch: BarFetcher) -> None:
    """Vyn Rotationer (scripts/rotation.py) med samma cachade kurshämtning; fel stoppar inte anroparen."""
    import rotation

    try:
        sectors = {x["id"]: x["name"] for x in json.loads((DATA_DIR / "sectors.json").read_text(encoding="utf-8"))}
    except (OSError, ValueError):
        sectors = {}
    rotation.write_rotation(target, day, now, listed(instruments, day), fetch, sectors)


def write_insider_for(target: date, now: datetime, instruments: dict[str, Instrument], fetch: BarFetcher) -> None:
    """Insynsförsäljning utan dålig nyhet (scripts/insider_sell.py): fallen ur insynsregistret de senaste dagarna, med
    Swings cachade kurshämtning (ingen ny hämtning); fel stoppar inte anroparen."""
    import insider_sell
    import swing

    try:
        active = swing.priced(instruments, target)
        tickers = [i.yahoo_ticker for i in active.values()]
        bars = fetch([*tickers, INDEX_TICKER], target - timedelta(days=swing.HISTORY_DAYS), target - timedelta(days=1))
        data = insider_sell.update(now.date(), now, bars, active)
        out = insider_sell.write(data)
        new = sum(c["found_on"] == now.date().isoformat() for c in data["cases"])
        print(f"Insynsförsäljning: {len(data['cases'])} fall de senaste {insider_sell.KEEP_DAYS} dagarna, {new} nya "
              f"i dag -> {out}")
    except Exception as e:  # noqa: BLE001
        print(f"Insynsförsäljningen kunde inte skrivas: {type(e).__name__}: {e}", file=sys.stderr)


def write_events_for(target: date, day: date, now: datetime, instruments: dict[str, Instrument],
                     fetch: BarFetcher) -> None:
    """Händelser i sektorn (scripts/events.py) med Swings cachade kurshämtning (samma tickers och datum, alltså ingen
    ny hämtning); fel stoppar inte anroparen."""
    import events
    import swing

    try:
        active = swing.priced(instruments, target)
        tickers = [i.yahoo_ticker for i in active.values()]
        bars = fetch([*tickers, INDEX_TICKER], target - timedelta(days=swing.HISTORY_DAYS), target - timedelta(days=1))
        idx = [b.day for b in bars.get(INDEX_TICKER, []) if b.day <= day]
        if len(idx) < 2 or idx[-1] != day:
            print(f"Händelser: indexet saknar {day} – byggs inte.", file=sys.stderr)
            return
        import peaks

        events.write_events(target, day, idx[-2], now, bars, active, records=peaks.load_records())
    except Exception as e:  # noqa: BLE001
        print(f"Händelserna kunde inte skrivas: {e}", file=sys.stderr)


def validate_pruned(data: dict, instruments: dict[str, Instrument]):
    """Validerar morgonrapporten; ett bolag som inte klarar valideringen tas bort ur alla listor och sparas i "skipped"
    med orsaken i stället för att stoppa rapporten (validate.prune_invalid). Bara fel som inte gäller ett enskilt bolag
    stoppar den."""
    from validate import prune_invalid

    def lists(d: dict) -> list[list]:
        out = [d["reports_today"], d["news"], d["insider"]["companies"], d["price"]["companies"]]
        return out + [d["short"][k] for k in ("positions", "aggregate")] if "short" in d else out

    res, skipped = prune_invalid(data, lambda d: validate_morning(d, instruments), lists)
    for s in skipped:
        print(f"Morgonrapport: {s['name']} hoppas över (klarar inte valideringen): {s['reason']}", file=sys.stderr)
    return res


def retry_reasons(data: dict, fetch_errors: list[str], today: date) -> list[str]:
    """Varför morgonrapporten ska göras om vid nästa inloggning/upplåsning: "nätverk" när ingen källa
    gick att hämta, "kurser" när Yahoo saknar förra handelsdagens kurser."""
    out = []
    if FETCH_FAILED in fetch_errors:
        out.append("nätverk")
    if data["price"]["day"] != previous_business_day(today).isoformat():
        out.append("kurser")
    return out


def write_swing(today: date, now: datetime, instruments: dict[str, Instrument], fetch: BarFetcher) -> None:
    """Fliken Swing (scripts/swing.py) med morgonrapportens dagsdata. Fel här stoppar inte morgonrapporten."""
    import peaks
    import swing

    try:
        tickers = [i.yahoo_ticker for i in swing.priced(instruments, today).values()]
        bars = fetch([*tickers, INDEX_TICKER], today - timedelta(days=swing.HISTORY_DAYS), today - timedelta(days=1))
        data = swing.build(today, now, instruments, bars, swing.latest_reports(today), peaks.load_records(),
                           swing.upcoming_reports(today), swing.peer_falls(today))
        out = swing.write(data, instruments)
        if out:
            print(swing.summary(data, out))
            write_oversald_news(data, now, instruments)
            # Daglig utvärdering (scripts/swing_eval.py): gårdagens kandidater sparas och tidigare följs upp, med samma
            # hämtning; underlaget går bara till rådatarepot.
            import swing_eval

            print(swing_eval.morning_update(data, bars, instruments, now))
    except Exception as e:  # noqa: BLE001
        print(f"Swing kunde inte skrivas: {e}", file=sys.stderr)


def write_oversald_news(swing_data: dict, now: datetime, instruments: dict[str, Instrument]) -> None:
    """Nyhetskontrollen i Översåld med bekräftelse (scripts/oversald_news.py): pressmeddelandena sedan fallets början
    för swingfilens kandidater; Claudes bedömning görs efteråt (run_oversald_news.ps1). Fel stoppar inte anroparen."""
    import oversald_news

    try:
        data = oversald_news.update(swing_data, now, instruments)
        out = oversald_news.write(data)
        cur = oversald_news.for_swing(data, swing_data["date"])
        need = sum(oversald_news.needs_judgement(c) for c in cur.values())
        print(f"Översåld, nyhetskontroll: {len(cur)} bolag, {need} behöver Claudes bedömning -> {out}")
    except Exception as e:  # noqa: BLE001
        print(f"Nyhetskontrollen (Översåld) kunde inte skrivas: {type(e).__name__}: {e}", file=sys.stderr)


def calendar_errors(calendar: dict | None) -> list[str]:
    return [f"Yahoo: {e}" for e in (calendar or {}).get("errors", [])]


if __name__ == "__main__":
    sys.exit(main())
