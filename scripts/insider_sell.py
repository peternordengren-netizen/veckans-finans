"""Strategin "Insynsförsäljning utan dålig nyhet" i fliken Swing: insynspersoners avyttringar som följts av en svag
kurs, och om bolaget samtidigt haft en negativ nyhet.

Ett informationsverktyg: fallen beskriver vad som hänt och är inga uppmaningar.

a) Fall: en insynsperson har avyttrat aktier i bolaget för minst MIN_SEK (2 Mkr), summerat per person och
   publiceringsdag, och kursen har gått minst MOVE_PP (2) procentenheter sämre än index (OMX Stockholm PI) från
   publiceringen till dagen efter. Kursen före publiceringen = stängningen närmast före (samma dag om publiceringen
   skedde efter 17:30), kursen efter = stängningen första handelsdagen efter publiceringsdagen (fallets dag).
   Uteslutna: transaktioner kopplade till aktieprogram, korrigeringar ("Korrigering" = Ja), status annan än Aktuell,
   annat än aktier och SEK, och bolag med ett pågående uppköpsbud (bid_target i veckosammanfattningarna de senaste
   BID_WEEKS veckorna). Flera personer samma dag i samma bolag = ett fall.
b) Bedömning (Claude, Sonnet, /insynsforsaljning via scripts/run_insider.ps1): bolagets egna pressmeddelanden från
   NEWS_BEFORE_DAYS (5) dagar före till NEWS_AFTER_DAYS (3) dagar efter publiceringsdagen läses och fallet bedöms som
   "ingen negativ nyhet" eller "negativ nyhet", med en menings motivering, märkt "Claudes tolkning". Före fönstrets slut
   är bedömningen preliminär och görs om när fönstret är komplett eller nya pressmeddelanden kommit.
   Strategins fall = "ingen negativ nyhet".
c) Larm i notisen vid Bollingerkontrollen 09:20 (scripts/bollinger.py) för fall som hittades i gårdagens kvällsbygge
   eller dagens morgon.
d) Historiken (history, scripts/swing_history.py): insynsregistret de senaste HISTORY_YEARS (3) åren
   (data/raw/fi_historik, hämtat en gång med fi_fetch.py --historik, och de dagliga hämtningarna), samma regler utan
   uppköpsbuden; kursen mot index efter 1, 3, 5 och 20 handelsdagar från fallets dag, med och utan ett stort fall
   (minst BIG_FALL_ATR (3) gånger ATR mot index en handelsdag i nyhetsfönstret, utom dagarna för fallets egen rörelse)
   som grov ersättning för nyhetskontrollen.

Utfil: data/insider/cases.json (fallen de senaste KEEP_DAYS dagarna, med bedömningarna).
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import date, datetime, time, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parent))

from prices import INDEX_TICKER  # noqa: E402
from validate import DATA_DIR, RAW_DIR  # noqa: E402

TZ = ZoneInfo("Europe/Stockholm")
INSIDER_DIR = DATA_DIR / "insider"
CASES_FILE = INSIDER_DIR / "cases.json"
CLAUDE_FILE = INSIDER_DIR / "cases.claude.json"
MIN_SEK = 2_000_000
MOVE_PP = 2.0
NEWS_BEFORE_DAYS = 5
NEWS_AFTER_DAYS = 3
BID_WEEKS = 12
KEEP_DAYS = 60
LOOKBACK_DAYS = 14  # publiceringar så här många dagar bakåt prövas i drift
CLOSE = time(17, 30)
HORIZONS = (1, 3, 5, 20)
HISTORY_YEARS = 3
BIG_FALL_ATR = 3.0
CLASSES = ("ingen negativ nyhet", "negativ nyhet")
JUDGEMENT_LABEL = "Claudes tolkning"
FORBIDDEN = re.compile(r"\b(köp|sälj|kursmål|rekommend)", re.IGNORECASE)
HISTORY_SUBDIR = "fi_historik"
THRESHOLDS = {"min_sek": MIN_SEK, "move_pp": MOVE_PP, "news_before_days": NEWS_BEFORE_DAYS,
              "news_after_days": NEWS_AFTER_DAYS, "bid_weeks": BID_WEEKS}


# --- Insynsregistret ----------------------------------------------------------------------------------


def _row_key(r: dict) -> tuple:
    return (r.get("published"), r.get("isin"), r.get("person"), r.get("transaction_date"), r.get("volume"),
            r.get("price"), r.get("nature"), r.get("status"))


def load_rows(raw_dirs: list[Path], start: date, end: date) -> list[dict]:
    """Insynsraderna publicerade start..end ur rådatan: de dagliga filerna (<vecka>/fi/insyn-<dag>.json) och historiken
    (fi_historik/insyn-*.json); samma rad i flera filer räknas en gång."""
    seen, out = set(), []
    for raw in raw_dirs:
        files = sorted(raw.glob("20[0-9][0-9]-W[0-9][0-9]/fi/insyn-*.json")) + sorted((raw / HISTORY_SUBDIR).glob("insyn-*.json"))
        for p in files:
            try:
                rows = json.loads(p.read_text(encoding="utf-8")).get("rows", [])
            except (OSError, ValueError):
                continue
            for r in rows:
                d = r.get("published_date") or ""
                if not start.isoformat() <= d <= end.isoformat():
                    continue
                k = _row_key(r)
                if k in seen:
                    continue
                seen.add(k)
                out.append(r)
    return out


def sales(rows: list[dict], instruments: dict) -> list[dict]:
    """Avyttringar per (bolag, publiceringsdag), med personerna som avyttrat minst MIN_SEK (a)."""
    isin_to_ticker = {isin: t for t, i in instruments.items() for isin in i.isin}
    per: dict[tuple[str, str], dict[str, dict]] = {}
    for r in rows:
        if (r.get("nature") != "Avyttring" or r.get("instrument_type") != "Aktie" or r.get("share_program")
                or r.get("status") != "Aktuell" or r.get("correction") == "Ja" or r.get("currency") != "SEK"):
            continue
        t = isin_to_ticker.get(r.get("isin"))
        if t is None or not r.get("volume") or not r.get("price"):
            continue
        g = per.setdefault((t, r["published_date"]), {})
        p = g.setdefault(r["person"], {"person": r["person"], "position": r.get("position") or "",
                                       "closely_associated": r.get("closely_associated") or "", "value_sek": 0.0,
                                       "volume": 0.0, "published": r["published"], "transaction_dates": set()})
        p["value_sek"] += r["volume"] * r["price"]
        p["volume"] += r["volume"]
        p["published"] = min(p["published"], r["published"])
        p["transaction_dates"].add(r["transaction_date"])
    out = []
    for (t, day), persons in per.items():
        big = [p for p in persons.values() if p["value_sek"] >= MIN_SEK]
        if not big:
            continue
        out.append({"ticker": t, "name": instruments[t].namn, "sector": instruments[t].sektor,
                    "published_date": day, "published": min(p["published"] for p in big),
                    "value_sek": round(sum(p["value_sek"] for p in big)),
                    "persons": [{**{k: v for k, v in p.items() if k != "transaction_dates"},
                                 "value_sek": round(p["value_sek"]), "transaction_dates": sorted(p["transaction_dates"])}
                                for p in sorted(big, key=lambda p: -p["value_sek"])]})
    return sorted(out, key=lambda s: (s["published_date"], s["name"]))


def _published_at(s: str) -> datetime:
    """FI:s publiceringstid ("2026-10-05 22:21:01", svensk tid)."""
    return datetime.fromisoformat(s.replace("T", " ")[:19]).replace(tzinfo=TZ)


def price_move(b: list, ib: list, published: datetime) -> dict | None:
    """Kursen mot index från publiceringen till dagen efter (a): referens = stängningen närmast före publiceringen,
    slut = stängningen första handelsdagen efter publiceringsdagen. None utan kurser."""
    pd = published.date()
    after_close = published.timetz().replace(tzinfo=None) >= CLOSE
    idx = {x.day: x.adj_close for x in ib}
    ref = next((x for x in reversed(b) if x.day < pd or (x.day == pd and after_close)), None)
    end = next((x for x in b if x.day > pd), None)
    if ref is None or end is None or ref.day not in idx or end.day not in idx or not ref.adj_close:
        return None
    move = end.adj_close / ref.adj_close - 1
    imove = idx[end.day] / idx[ref.day] - 1
    return {"ref_day": ref.day.isoformat(), "day": end.day.isoformat(), "move_pct": round(move * 100, 2),
            "vs_index_pp": round((move - imove) * 100, 2)}


def detect(sale_list: list[dict], bars: dict, instruments: dict, under_offer: set[str] = frozenset()) -> list[dict]:
    """Fallen (a) bland avyttringarna: minst MOVE_PP procentenheter sämre än index, utan pågående uppköpsbud."""
    ib = bars.get(INDEX_TICKER) or []
    out = []
    for s in sale_list:
        if s["ticker"] in under_offer:
            continue
        b = bars.get(instruments[s["ticker"]].yahoo_ticker) or []
        m = price_move(b, ib, _published_at(s["published"]))
        if m is None or m["vs_index_pp"] > -MOVE_PP:
            continue
        out.append({**s, "id": f"{s['ticker']}-{s['published_date']}", **m})
    return out


# --- Drift: fallen, nyheterna och bedömningen -----------------------------------------------------------


def news_window(published_date: str) -> tuple[datetime, datetime]:
    d = date.fromisoformat(published_date)
    return (datetime.combine(d - timedelta(days=NEWS_BEFORE_DAYS), time(0, 0), TZ),
            datetime.combine(d + timedelta(days=NEWS_AFTER_DAYS), time(23, 59, 59), TZ))


def bid_targets_recent(today: date, weeks_dir: Path | None = None) -> set[str]:
    """Bolag som är målbolag för ett uppköpsbud eller en avnotering enligt veckosammanfattningarna de senaste BID_WEEKS
    veckorna (validate.bid_targets)."""
    from validate import bid_targets

    d = weeks_dir or DATA_DIR / "weeks"
    out: set[str] = set()
    for k in range(BID_WEEKS + 1):
        y, w, _ = (today - timedelta(weeks=k)).isocalendar()
        p = d / f"{y}-W{w:02d}.json"
        try:
            out |= bid_targets(json.loads(p.read_text(encoding="utf-8"))) if p.exists() else set()
        except (OSError, ValueError, KeyError):
            continue
    return out


def load(path: Path | None = None) -> dict:
    p = path or CASES_FILE
    try:
        return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {"cases": []}
    except (OSError, ValueError):
        return {"cases": []}


def write(data: dict, path: Path | None = None) -> Path:
    p = path or CASES_FILE
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    tmp.replace(p)
    return p


def update(today: date, now: datetime, bars: dict, instruments: dict, raw_dirs: list[Path] | None = None,
           path: Path | None = None, under_offer: set[str] | None = None) -> dict:
    """Fallen med publiceringar de senaste LOOKBACK_DAYS dagarna; befintliga fall behåller bedömning och
    found_on, nyheterna i fönstret räknas om. Fall äldre än KEEP_DAYS tas bort."""
    import events

    raw_dirs = raw_dirs or [RAW_DIR, DATA_DIR / "morning" / "raw"]
    old = {c["id"]: c for c in load(path).get("cases", [])}
    rows = load_rows(raw_dirs, today - timedelta(days=LOOKBACK_DAYS), today)
    offer = bid_targets_recent(today) if under_offer is None else under_offer
    found = detect(sales(rows, instruments), bars, instruments, offer)
    cases = {c["id"]: c for c in old.values() if c["day"] >= (today - timedelta(days=KEEP_DAYS)).isoformat()}
    for c in found:
        prev = cases.get(c["id"]) or {}
        cases[c["id"]] = {**c, "found_on": prev.get("found_on", today.isoformat()),
                          "judgement": prev.get("judgement")}
    for c in cases.values():
        since, until = news_window(c["published_date"])
        news = events.company_news(raw_dirs, {c["ticker"]: instruments[c["ticker"]]}, since, min(until, now)) \
            if c["ticker"] in instruments else {}
        c["news_window"] = [since.isoformat(), until.isoformat()]
        c["window_complete"] = now >= until
        c["news"] = news.get(c["ticker"], [])
    data = {"schema_version": 1, "generated_at": now.isoformat(timespec="seconds"), "thresholds": dict(THRESHOLDS),
            "under_offer": sorted(offer), "cases": sorted(cases.values(), key=lambda c: (c["day"], c["name"]),
                                                         reverse=True)}
    return data


def needs_judgement(c: dict) -> bool:
    """Ingen bedömning, eller en preliminär som ska göras om (fönstret komplett eller nya pressmeddelanden)."""
    j = c.get("judgement")
    if j is None:
        return True
    urls = sorted(n["url"] for n in c.get("news", []))
    return (c.get("window_complete") and not j.get("window_complete")) or urls != j.get("news_urls", [])


def judgement_errors(j: dict) -> list[str]:
    errors = []
    if j.get("class") not in CLASSES:
        errors.append(f"class ska vara {' eller '.join(repr(c) for c in CLASSES)}")
    reason = (j.get("reason") or "").strip()
    if not reason or len(re.findall(r"[.!?](\s|$)", reason)) != 1 or not reason.endswith((".", "!", "?")):
        errors.append("motiveringen ska vara en mening")
    if len(reason) > 300:
        errors.append("motiveringen är längre än 300 tecken")
    if FORBIDDEN.search(reason):
        errors.append("motiveringen innehåller en uppmaning (köp, sälj, kursmål eller rekommendation)")
    if j.get("label") != JUDGEMENT_LABEL:
        errors.append(f'label ska vara "{JUDGEMENT_LABEL}"')
    return errors


def check_judgements(data: dict, claude: dict) -> list[str]:
    """En bedömning per fall som behöver det (id), med giltig klass och en menings motivering."""
    want = {c["id"] for c in data["cases"] if needs_judgement(c)}
    got = {j.get("id"): j for j in claude.get("judgements", [])}
    errors = [f"bedömning saknas för {i}" for i in sorted(want - set(got))]
    errors += [f"bedömning för ett fall som inte behöver det: {i}" for i in sorted(set(got) - want)]
    for i in sorted(want & set(got)):
        errors += [f"{i}: {x}" for x in judgement_errors(got[i])]
    return errors


def merge_judgements(data: dict, claude: dict, now: datetime) -> None:
    got = {j["id"]: j for j in claude["judgements"]}
    for c in data["cases"]:
        j = got.get(c["id"])
        if j is None:
            continue
        c["judgement"] = {"class": j["class"], "reason": j["reason"].strip(), "label": JUDGEMENT_LABEL,
                          "window_complete": bool(c.get("window_complete")),
                          "news_urls": sorted(n["url"] for n in c.get("news", [])),
                          "judged_at": now.isoformat(timespec="seconds")}


def in_strategy(c: dict) -> bool:
    """Strategins fall: Claude bedömde "ingen negativ nyhet" (preliminärt eller med komplett fönster)."""
    return (c.get("judgement") or {}).get("class") == "ingen negativ nyhet"


# --- Notisen (09:20) ----------------------------------------------------------------------------------


def _mkr(v: float) -> str:
    """Miljoner kronor med en decimal, avrundat som sidan (events.fmt1)."""
    from events import fmt1

    return f"{fmt1(v / 1e6, sign=False)} Mkr"


def notice_text(data: dict | None, today: date) -> str:
    """Larmet vid 09:20: fall som hittades i gårdagens kvällsbygge eller i dag (found_on), utom de som Claude
    bedömt som "negativ nyhet"; tomt utan nya fall."""
    from events import fmt1
    from workdays import non_business_days

    if not data:
        return ""
    prev = today - timedelta(days=1)
    while prev.weekday() >= 5 or prev in non_business_days(prev.year):
        prev -= timedelta(days=1)
    since = prev.isoformat()
    new = [c for c in data.get("cases", []) if c.get("found_on", "") >= since
           and (c.get("judgement") or {}).get("class") != "negativ nyhet"]
    if not new:
        return ""
    parts = []
    for c in new[:3]:
        p = c["persons"][0]
        who = p["position"] or "insynsperson"
        j = c.get("judgement")
        kind = (f"{j['class']} enligt Claude{'' if j.get('window_complete') else ', preliminärt'}" if j
                else "Claudes bedömning saknas än")
        parts.append(f"{c['name']} ({who}, {_mkr(c['value_sek'])}, {fmt1(c['vs_index_pp'])} pe mot index till "
                     f"{c['day'][8:10].lstrip('0')}/{c['day'][5:7].lstrip('0')}; {kind})")
    more = f" och {len(new) - 3} till" if len(new) > 3 else ""
    return "Insynsförsäljning utan dålig nyhet, nytt fall: " + "; ".join(parts) + more + "."


# --- Historiken (d) -----------------------------------------------------------------------------------


def history(bars: dict, instruments: dict, rows: list[dict], years: int = HISTORY_YEARS) -> dict:
    """d) Fallen i insynsregistret de senaste `years` åren (utan uppköpsbuden, som saknas bakåt), kursen mot index
    efter HORIZONS dagar från fallets dag, för alla och uppdelat på med och utan stort fall i nyhetsfönstret."""
    from events import atr_pct, outcome_stats

    ib = bars.get(INDEX_TICKER) or []
    if not ib or not rows:
        return {}
    last = ib[-1].day
    first = last - timedelta(days=365 * years)
    idx = {x.day: x.adj_close for x in ib}
    cases = detect(sales([r for r in rows if r["published_date"] >= first.isoformat()], instruments), bars,
                   instruments)
    groups = {g: {str(h): [] for h in HORIZONS} for g in ("all", "without_big_fall", "with_big_fall")}
    n_big = 0
    used = []
    for c in cases:
        b = bars.get(instruments[c["ticker"]].yahoo_ticker) or []
        pos = {x.day: k for k, x in enumerate(b)}
        i = pos.get(date.fromisoformat(c["day"]))
        if i is None:
            continue
        lo, hi = news_window(c["published_date"])
        ref_day = date.fromisoformat(c["ref_day"])
        big = False
        for k in range(1, len(b)):
            # Fallets egen rörelse (från referensdagen till fallets dag) räknas inte: den är svag per definition.
            if not lo.date() <= b[k].day <= hi.date() or ref_day < b[k].day <= b[i].day:
                continue
            a = atr_pct(b, k - 1)
            if a is None or b[k].day not in idx or b[k - 1].day not in idx or not b[k - 1].adj_close:
                continue
            rel = ((b[k].adj_close / b[k - 1].adj_close - 1) - (idx[b[k].day] / idx[b[k - 1].day] - 1)) * 100
            if rel <= -BIG_FALL_ATR * a:
                big = True
                break
        n_big += big
        used.append(c)
        g = "with_big_fall" if big else "without_big_fall"
        for h in HORIZONS:
            if i + h >= len(b) or b[i + h].day not in idx or b[i].day not in idx:
                continue
            v = round(((b[i + h].adj_close / b[i].adj_close - 1) - (idx[b[i + h].day] / idx[b[i].day] - 1)) * 100, 4)
            groups["all"][str(h)].append(v)
            groups[g][str(h)].append(v)
    days = sorted(c["day"] for c in used)
    return {
        "period": {"start": first.isoformat(), "end": last.isoformat()},
        "first_case": days[0] if days else None, "last_case": days[-1] if days else None,
        "thresholds": {**THRESHOLDS, "big_fall_atr": BIG_FALL_ATR}, "horizons": list(HORIZONS),
        "cases": len(used), "with_big_fall": n_big, "companies": len({c["ticker"] for c in used}),
        "groups": {g: {h: outcome_stats(v) for h, v in hs.items()} for g, hs in groups.items()},
        "rough": True,
        "note": "Grov jämförelse: insynsregistret (hämtat en gång från FI) och dagens bevakningslista; uppköpsbud kan "
                "inte uteslutas bakåt. Ett stort fall (minst 3 ATR mot index en handelsdag från 5 dagar före till 3 "
                "dagar efter publiceringen, utom dagarna för fallets egen rörelse) ersätter nyhetskontrollen grovt; "
                "fönstret slutar efter fallets dag, så uppdelningen bygger delvis på kursen efteråt. Andelen = andelen som gick bättre än index (positivt). "
                "Fallen överlappar i tid. Utan courtage.",
    }


# --- Kommandoraden ------------------------------------------------------------------------------------


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8")
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    g = p.add_mutually_exclusive_group(required=True)
    g.add_argument("--behover-bedomning", action="store_true", help="exit 0 om något fall behöver Claudes bedömning")
    g.add_argument("--kontrollera", action="store_true", help="kontrollerar Claudes fil data/insider/cases.claude.json")
    g.add_argument("--klar", action="store_true", help="godkänd bedömning in i data/insider/cases.json")
    args = p.parse_args(argv)
    data = load()
    if args.behover_bedomning:
        return 0 if any(needs_judgement(c) for c in data["cases"]) else 1
    if not CLAUDE_FILE.exists():
        print(f"{CLAUDE_FILE} saknas", file=sys.stderr)
        return 1
    claude = json.loads(CLAUDE_FILE.read_text(encoding="utf-8"))
    errors = check_judgements(data, claude)
    for e in errors:
        print(f"FEL: {e}")
    if errors:
        return 1
    if args.kontrollera:
        print("Bedömningarna är godkända.")
        return 0
    merge_judgements(data, claude, datetime.now(TZ))
    write(data)
    CLAUDE_FILE.unlink()
    print(f"Bedömningarna är sparade ({len(claude['judgements'])} fall).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
