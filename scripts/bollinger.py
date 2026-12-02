"""Bollingerkontroll under handelsdagen: bolag vid eller över det övre Bollingerbandet, och inom 1 % under det, och
läget för strategikandidaterna i fliken Swing.

Körs av scripts/run_bollinger.ps1 (schemalagd vardagar 09:20 och 13:20, utan Claude), som visar en Windows-notis
om strategikandidaterna och bygger om sidan (fliken Swing). Listorna över alla bolag ("over", "near") sparas i
filen men visas inte sedan 2026-11-11. Ett informationsverktyg: listan beskriver var kursen ligger
mot bandet och är ingen uppmaning.

- Kurserna: ett batchanrop till Yahoo (scripts/signals.yahoo_bars) för alla bolag i instruments.csv. Dagens senaste
  kurs är fördröjd ca 15 minuter (Yahoo). Ett bolag utan kurs i dag (ingen handel än) räknas inte.
- Övre bandet (upper_band): medelvärdet av de 20 senaste stängningskurserna plus 2 standardavvikelser (populationens,
  som i Bollingers definition). Under dagen är den aktuella kursen den tjugonde, efter de 19 senaste stängningarna;
  i fliken Swing (scripts/swing.py) gårdagens stängning efter de 19 före. Under dagen används faktiska kurser
  (dagens kurs är inte justerad); i Swing justerade stängningar som övriga mått.
- "Vid eller över": kursen ≥ övre bandet. "Inom 1 %": kursen under bandet men högst NEAR_PCT % under.
- Pullback-kandidater ("pullback"): bolagen med en etikett ur strategin Pullback i trend i dagens swingfil
  (data/swing/<datum>.json). För dem räknas båda banden med dagens kurs (position()): läget mellan banden
  (%B = (kurs − undre) / (övre − undre); 0 = undre bandet, 1 = övre) och avståndet till övre bandet i R,
  (övre − kurs) / (referens − stopp) med referens och stopp ur swingfilen. ⚠ "vid eller över" när kursen ≥ övre
  bandet. Saknas dagens swingfil blir avsnittet null.
- Status i dag ("today" per pullback-kandidat, day_status): ur samma hämtning, dagens high, low och senaste kurs mot
  swingfilens nivåer. Triggernivån är gårdagens high (pullback.state.high), R = referens − stopp (strategins R).
  I prioritetsordning:
    "below_stop"  Ogiltig: under stopp        dagens low under stoppet
    "below_ma50"  Ogiltig: under 50 MA        senaste kursen under 50 dagars MA (gårdagens)
    "late"        Sen: mer än 1R över trigger senaste kursen över triggernivån + 1 R
    "triggered"   Trigger bruten              dagens high över triggernivån
    "waiting"     Väntar på trigger           dagens high högst triggernivån
  Dagens high och low gäller hela dagen fram till kontrollen, så "trigger bruten" och "under stopp" står kvar
  resten av dagen. Tiden då triggern först sågs (trigger_seen_at) är den kontroll där det syntes första gången;
  den exakta tiden är okänd. Kurserna är fördröjda ca 15 minuter.
- Samma avsnitt ("bbrekyl") för strategin Rekyl efter Bollingerutbrott (scripts/bbrekyl.py): kandidaterna med en
  etikett ur den strategin, läget mot banden med strategins referens och stopp, och status i dag med triggernivån
  gårdagens high och gårdagens 50 MA ur strategins fönster.
- Samma avsnitt ("vcp") för Momentum-utbrott (VCP, scripts/vcp.py), med pivoten som triggernivå. När dagens high
  passerat pivoten (och ingen status med högre prioritet gäller) delas "triggered" upp efter dagens omsättning
  hittills mot normalt vid samma tid (vcp_day_status): "pivot_broken" (Pivot bruten) vid minst breakout_volume (1,5)
  gånger, "pivot_broken_low_vol" (Pivot bruten, låg volym) under det, "pivot_broken_no_vol" (Pivot bruten, volym
  saknas) utan 15-minutersdata. Avsnittet har då "breakout_volume" (saknas i kontrollfiler före 2026-11-11).
  Under stoppet ("below_stop") för en kandidat med etiketten Nära pivot ("label" i today) och dagens high högst
  pivoten blir "base_broken" (Basen bruten nedåt); "Ogiltig: under stopp" gäller bara när pivoten brutits (Utbrott,
  eller dagens high över pivoten).
- Larm ur Swing-utvärderingen ("eval_alerts", scripts/swing_eval.alerts_notice): dagens kandidater som liknar minst tre
  nyligen lyckade fall, och marknadstecken (andelen bolag över 50 MA, sektorvolym, skifte i marknadsläget). Bygger på
  gårdagens stängning (morgonens sammanställning för dagens swingfil), så samma larm står vid båda kontrollerna;
  null utan sammanställning för dagens swingfil.
- Händelser i sektorn ("events", scripts/events.notice_text): gårdagens stora bolagsrörelser med eget pressmeddelande
  eller rapport, Claudes bedömning och kollegorna som följde med; samma vid båda kontrollerna; null utan händelsefil.
- Negativa händelser under dagen ("intraday_events", scripts/events.intraday): bolag som fallit minst 3 ATR mot index
  med dagens kurs och har ett eget pressmeddelande (eller rapport) sedan förra handelsdagens stängning, och kollegorna
  som fallit minst 2 procentenheter mot index utan egen nyhet. Pressmeddelandena: morgonens lokala hämtning och
  rådatarepot (run_bollinger.ps1 hämtar det med git pull före kontrollen; inga egna anrop till MFN eller Cision),
  "news_until" = senaste hämtningen per källa. Larmar först i notisen. Indexet hämtas i samma batchanrop.
- Insynsförsäljning utan dålig nyhet ("insider", scripts/insider_sell.notice_text): bara vid kontrollen före
  INSIDER_NOTICE_BEFORE (12:00, alltså 09:20): fall som hittades i gårdagens kvällsbygge eller i dag, utom de Claude
  bedömt som "negativ nyhet". Larmar i notisen.
- Dagens omsättning hittills mot normalt vid samma tid ("today.volume", för Rekyl efter Bollingerutbrott och VCP):
  ett batchanrop till Yahoo med 15-minutersstaplar för strategins kandidater (de senaste INTRADAY_DAYS kalender-
  dagarna). Hittills = summan av dagens staplar; normalt = snittet för de VOLUME_PROFILE_DAYS senaste handelsdagarna
  av summan av staplarna som börjar senast vid samma klockslag som dagens sista stapel ("until"). Dagens sista stapel
  kan vara ofullständig, så kvoten är något låg strax efter en ny stapel. Fördröjd ca 15 minuter som övriga kurser.
  Är det normala fram till klockslaget under MIN_NORMAL_VOLUME aktier jämförs inte: ratio null och "too_low" (sidan:
  "för låg omsättning för jämförelse"). Valideringen godtar avrundningen av so_far och normal (heltal).
- Ett bolag som inte klarar valideringen stoppar aldrig kontrollen: det tas bort ur avsnitten och listorna och sparas
  i "skipped" med orsaken (validate.prune_invalid), och filen och notisen skrivs för övriga.
  Går timdatan inte att hämta saknas jämförelsen (statusen påverkas inte).
- Ändringar sedan föregående kontroll samma dag (data/bollinger/<datum>-<hhmm>.json): "changes" och texten
  "notice" till Windows-notisen. Vid dagens första kontroll räknas alla som väntande innan.

Skriver data/bollinger/<datum>-<hhmm>.json (git-ignorerad).

Användning:
    python scripts/bollinger.py                # kontrollen nu
    python scripts/bollinger.py --handelsdag   # bara kontrollen av börsdag: exit 0 = handelsdag, 3 = inte
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import momentum  # noqa: E402
from morning import is_business_day  # noqa: E402
from prices import INDEX_TICKER  # noqa: E402
from signals import BarFetcher, yahoo_bars  # noqa: E402
from validate import DATA_DIR, Instrument, listed, load_instruments  # noqa: E402

STOCKHOLM = ZoneInfo("Europe/Stockholm")
BOLLINGER_DIR = DATA_DIR / "bollinger"
PERIOD = 20
WIDTH = 2.0
NEAR_PCT = 1.0
# Kalenderdagar dagsdata: 20 dagar räcker för banden, men RSI(14) med Wilders utjämning och Stoch RSI behöver lång
# historik för att bli samma som morgonens swingfil (samma period som scripts/swing.HISTORY_DAYS). Ett batchanrop.
FETCH_DAYS = 400
DELAY_NOTE = "Kurserna från Yahoo är fördröjda ca 15 minuter."
INTRADAY_DAYS = 35  # kalenderdagar med 15-minutersstaplar (minst 20 handelsdagar före i dag)
VOLUME_PROFILE_DAYS = 20
MIN_PROFILE_DAYS = 5
# Under så många aktier i normal omsättning fram till klockslaget jämförs inte omsättningen hittills ("för låg
# omsättning för jämförelse"): tidigt på morgonen i ett bolag med liten handel blir kvoten slumpmässig.
MIN_NORMAL_VOLUME = 1000
# Status i dag för pullback-kandidaterna (day_status), i prioritetsordning. Beskrivande, inga uppmaningar.
TODAY_STATUS = {
    "below_stop": "Ogiltig: under stopp",
    "below_ma50": "Ogiltig: under 50 MA",
    "late": "Sen: mer än 1R över trigger",
    "triggered": "Trigger bruten",
    # Momentum-utbrott (VCP): pivoten bruten, uppdelat efter omsättningen hittills mot normalt (vcp_day_status).
    "pivot_broken": "Pivot bruten",
    "pivot_broken_low_vol": "Pivot bruten, låg volym",
    "pivot_broken_no_vol": "Pivot bruten, volym saknas",
    # Momentum-utbrott (VCP): under sista rekylens low innan pivoten brutits.
    "base_broken": "Basen bruten nedåt",
    "waiting": "Väntar på trigger",
    # Översåld med bekräftelse (oversald_day_status): kursen över gårdagens high (vändningen) med eller utan en övrig
    # bekräftelse sedan tidigare, eller inte än.
    "confirmed_intraday": "Bekräftad under dagen",
    "reversal_intraday": "Vändning under dagen, väntar på stöd, volym eller divergens",
    "os_waiting": "Under gårdagens high",
}
INVALID = {"below_stop", "below_ma50", "base_broken"}


def bands(values: list[float], n: int = PERIOD, k: float = WIDTH) -> tuple[float, float] | None:
    """(undre, övre) Bollingerband för de n sista värdena (medel ∓ k populationsstandardavvikelser), None om färre än n."""
    if len(values) < n:
        return None
    last = values[-n:]
    mean, sd = statistics.fmean(last), statistics.pstdev(last)
    return mean - k * sd, mean + k * sd


def upper_band(values: list[float], n: int = PERIOD, k: float = WIDTH) -> float | None:
    """Övre Bollingerbandet för de n sista värdena (medel + k populationsstandardavvikelser), None om färre än n."""
    b = bands(values, n, k)
    return b[1] if b else None


def position(price: float, lower: float, upper: float, ref: float, stop: float) -> dict:
    """En pullback-kandidats läge mot banden: %B (0 = undre bandet, 1 = övre; utanför banden under 0 eller över 1),
    avståndet från kursen till övre bandet i R (R = referens − stopp; negativt över bandet) och om kursen är vid
    eller över övre bandet."""
    risk = ref - stop
    return {
        "price": round(price, 4), "lower": round(lower, 4), "upper": round(upper, 4),
        "pct_b": round((price - lower) / (upper - lower), 2) if upper > lower else None,
        "upper_r": round((upper - price) / risk, 2) if risk > 0 else None,
        "at_upper": price >= upper,
    }


def position_errors(p: dict, where: str) -> list[str]:
    """Läget räknas om ur kurs och band (avrundade värden, så med marginal); R kan inte räknas om här."""
    errors = []
    if p["lower"] > p["upper"]:
        errors.append(f"{where}: undre bandet {p['lower']} ligger över övre {p['upper']}")
    if p["at_upper"] != (p["price"] >= p["upper"]):
        errors.append(f"{where}: kursen {p['price']} mot övre bandet {p['upper']} stämmer inte med \"vid eller över\"")
    if p["pct_b"] is not None and p["upper"] > p["lower"]:
        if abs(p["pct_b"] - (p["price"] - p["lower"]) / (p["upper"] - p["lower"])) > 0.011:
            errors.append(f"{where}: %B {p['pct_b']} stämmer inte med kursen och banden")
    if p["upper_r"] is not None and (p["upper_r"] > 0 if p["at_upper"] else p["upper_r"] < 0):
        errors.append(f"{where}: avståndet {p['upper_r']} R har fel tecken mot \"vid eller över\"")
    return errors


# Strategierna med status i dag: nyckeln i swingfilen ("strategies" och per bolag) och avsnittet i kontrollfilen.
STRATEGY_KEYS = ("pullback", "bbrekyl", "vcp", "oversald")


def strategy_candidates(swing: dict | None, key: str) -> list[dict]:
    """Bolagen med en etikett ur strategin key och nivåer i swingfilen. Översåld med bekräftelse: utan bolag som
    Claudes nyhetskontroll bedömt ha ett negativt pressmeddelande (scripts/oversald_news.py)."""
    if not swing:
        return []
    labels = set((swing.get("strategies") or {}).get(key, {}).get("labels", []))
    out = [c for c in swing["companies"] if labels & set(c["labels"]) and (c.get(key) or {}).get("levels")]
    if key == "oversald" and out:
        out = [c for c in out if c["ticker"] not in oversald_excluded(swing)]
    return out


def oversald_excluded(swing: dict) -> set[str]:
    """Bolag som är uteslutna ur Översåld med bekräftelse (negativ nyhet enligt Claude) för swingfilen; fel här
    stoppar aldrig kontrollen."""
    try:
        import oversald_news

        cases = oversald_news.for_swing(oversald_news.load(), swing.get("date", ""))
        return {t for t, c in cases.items() if oversald_news.excluded(c)}
    except Exception as exc:  # noqa: BLE001
        print(f"Nyhetskontrollen (Översåld) kunde inte läsas: {type(exc).__name__}", file=sys.stderr)
        return set()


def pullback_candidates(swing: dict | None) -> list[dict]:
    """Bolagen med en etikett ur strategin Pullback i trend och nivåer i swingfilen."""
    return strategy_candidates(swing, "pullback")


def _trigger_ma50(c: dict, key: str) -> tuple[float | None, float | None]:
    """Triggernivån (gårdagens high) och gårdagens 50 MA ur strategins sparade tillstånd."""
    st = c[key].get("state") or {}
    if key == "bbrekyl":
        d = (st.get("days") or [{}])[-1]
        return d.get("high"), d.get("ma50")
    if key == "vcp":
        return st.get("pivot"), st.get("ma50")  # Momentum-utbrott: triggernivån är pivoten
    return st.get("high"), st.get("ma50")


def load_previous(today: date, now: datetime, directory: Path | None = None) -> dict | None:
    """Föregående kontroll samma dag (senaste data/bollinger/<datum>-<hhmm>.json före now), eller None."""
    directory = directory or BOLLINGER_DIR
    earlier = sorted(p for p in directory.glob(f"{today.isoformat()}-[0-9][0-9][0-9][0-9].json")
                     if p.stem[-4:] < f"{now:%H%M}")
    if not earlier:
        return None
    try:
        return json.loads(earlier[-1].read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def load_swing(today: date) -> dict | None:
    """Dagens swingfil (data/swing/<datum>.json), eller None."""
    p = DATA_DIR / "swing" / f"{today.isoformat()}.json"
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None


def day_status(high: float, low: float, price: float, trigger: float, ref: float, stop: float, ma50: float) -> str:
    """Pullback-kandidatens status i dag (nyckel i TODAY_STATUS), i prioritetsordning: under stoppet, under 50 MA,
    mer än 1 R (referens − stopp) över triggernivån, trigger bruten, väntar."""
    if low < stop:
        return "below_stop"
    if price < ma50:
        return "below_ma50"
    if price > trigger + (ref - stop):
        return "late"
    if high > trigger:
        return "triggered"
    return "waiting"


def vcp_day_status(base: str, volume: dict | None, min_ratio: float, label: str | None = None,
                   pivot_broken: bool = False) -> str:
    """Status i dag för Momentum-utbrott (VCP): "triggered" (pivoten bruten) delas upp efter omsättningen hittills mot
    normalt vid samma tid; under stoppet innan pivoten brutits (etiketten Nära pivot, dagens high högst pivoten) blir
    "base_broken"; övriga statusar oförändrade."""
    if base == "below_stop" and label == "vcp-nara-pivot" and not pivot_broken:
        return "base_broken"
    if base != "triggered":
        return base
    if not volume or volume.get("ratio") is None:
        return "pivot_broken_no_vol"  # saknas, eller för låg omsättning för jämförelse
    return "pivot_broken" if volume["ratio"] >= min_ratio else "pivot_broken_low_vol"


def oversald_day_status(high: float, low: float, trigger: float, stop: float, others_ok: bool = True) -> str:
    """Status i dag för Översåld med bekräftelse: under fallets lägsta low (stoppet); när dagens high passerat
    gårdagens high (triggern, en vändning) "Bekräftad under dagen" om minst en av de övriga bekräftelserna (stöd,
    volym, divergens) redan är uppfylld i swingfilen, annars "Vändning under dagen"; annars under gårdagens high.
    50 MA gäller inte (översålda aktier ligger ofta under)."""
    if low < stop:
        return "below_stop"
    if high > trigger:
        return "confirmed_intraday" if others_ok else "reversal_intraday"
    return "os_waiting"


def today_row(bar, c: dict, now: datetime, prev: dict | None, key: str = "pullback") -> dict | None:
    """Status i dag för en kandidat ur dagens dagsrad (high, low, senaste kurs) och swingfilens nivåer; None utan
    nivåer. prev: kandidatens "today" i föregående kontroll samma dag (för tiden då triggern först sågs)."""
    lv = c[key]["levels"]
    high_y, ma50 = _trigger_ma50(c, key)
    if high_y is None or ma50 is None:
        return None
    # Statusen räknas på de avrundade värdena som sparas, så att valideringen får samma utfall (ett high som bara
    # skiljer sig från triggernivån i femte decimalen räknas som på nivån).
    r = lambda x: round(x, 4)  # noqa: E731
    high, low, price, trigger = r(bar.high), r(bar.low), r(bar.close), r(high_y)
    others = None
    if key == "oversald":
        import oversald

        others = oversald.others_ok(c[key].get("confirmations") or {})
        s = oversald_day_status(high, low, trigger, lv["stop"], others)
    else:
        s = day_status(high, low, price, trigger, lv["ref"], lv["stop"], ma50)
    seen = None
    if high > trigger:
        seen = (prev or {}).get("trigger_seen_at") or now.isoformat(timespec="seconds")
    return {"high": high, "low": low, "price": price, "trigger": trigger, "ref": lv["ref"],
            "stop": lv["stop"], "ma50": ma50, "status": s, "trigger_seen_at": seen,
            **({"others_ok": others} if others is not None else {})}


def status_changes(rows: list[dict], prev_rows: dict[str, dict] | None) -> list[dict]:
    """Kandidater vars status ändrats sedan föregående kontroll ({ticker, name, from, to}). Utan föregående kontroll
    (dagens första) räknas alla som väntande innan; saknades kandidaten i den föregående är from None."""
    out = []
    for r in rows:
        if not r.get("today"):
            continue
        if prev_rows is None:
            before = "waiting"
        else:
            before = ((prev_rows.get(r["ticker"]) or {}).get("today") or {}).get("status")
        if before != r["today"]["status"]:
            out.append({"ticker": r["ticker"], "name": r["name"], "from": before, "to": r["today"]["status"]})
    return sorted(out, key=lambda c: c["name"])


def _lower(key: str) -> str:
    text = TODAY_STATUS[key]
    return text[0].lower() + text[1:]


def status_notice(changes: list[dict], since: str | None, max_names: int = 8) -> str:
    """Notisens rad om status i dag: ändringarna sedan föregående kontroll (eller sedan morgonen)."""
    when = f"sedan kl. {datetime.fromisoformat(since):%H:%M}" if since else "sedan morgonen"
    if not changes:
        return f"Status i dag: inga ändringar {when}."
    parts = [f"{c['name']} {_lower(c['from']) + ' → ' if c['from'] else ''}{_lower(c['to'])}" for c in changes]
    more = f" och {len(parts) - max_names} till" if len(parts) > max_names else ""
    return f"Status i dag, ändringar {when}: " + "; ".join(parts[:max_names]) + more + "."


def status(price: float, upper: float, near_pct: float = NEAR_PCT) -> str | None:
    """"over" (vid eller över bandet), "near" (högst near_pct % under) eller None."""
    if price >= upper:
        return "over"
    if price >= upper * (1 - near_pct / 100):
        return "near"
    return None


def volume_vs_normal(df, yahoo_ticker: str, today: date, days: int = VOLUME_PROFILE_DAYS) -> dict | None:
    """Dagens omsättning hittills mot normalt vid samma tid, ur en tabell med 15-minutersstaplar grupperad per ticker
    (se modulbeskrivningen). None utan staplar i dag eller med färre än MIN_PROFILE_DAYS tidigare dagar."""
    try:
        sub = df[yahoo_ticker].dropna(subset=["Volume"])
    except KeyError:
        return None
    by_day: dict[date, list[tuple]] = {}
    for idx, r in sub.iterrows():
        ts = idx.tz_convert("Europe/Stockholm") if getattr(idx, "tzinfo", None) else idx
        by_day.setdefault(ts.date(), []).append((ts.time(), float(r["Volume"])))
    todays = by_day.get(today)
    if not todays:
        return None
    until = max(t for t, _ in todays)
    so_far = sum(v for _, v in todays)
    past = sorted(d for d in by_day if d < today)[-days:]
    if len(past) < MIN_PROFILE_DAYS:
        return None
    normal = sum(sum(v for t, v in by_day[d] if t <= until) for d in past) / len(past)
    if normal < MIN_NORMAL_VOLUME:
        return {"so_far": round(so_far), "normal": round(normal), "ratio": None, "too_low": True,
                "until": until.strftime("%H:%M"), "days": len(past)}
    return {"so_far": round(so_far), "normal": round(normal), "ratio": round(so_far / normal, 2),
            "until": until.strftime("%H:%M"), "days": len(past)}


def intraday_15m(tickers: list[str], today: date):
    """15-minutersstaplar för tickers (ett batchanrop), eller None om hämtningen misslyckas."""
    import yfinance as yf

    try:
        return yf.download(tickers, start=(today - timedelta(days=INTRADAY_DAYS)).isoformat(),
                           end=(today + timedelta(days=1)).isoformat(), interval="15m", group_by="ticker",
                           auto_adjust=False, actions=False, threads=True, progress=False)
    except Exception as exc:  # noqa: BLE001 - jämförelsen får aldrig stoppa kontrollen
        print(f"15-minutersdatan kunde inte hämtas: {type(exc).__name__}", file=sys.stderr)
        return None


def check(today: date, now: datetime, instruments: dict[str, Instrument], fetch: BarFetcher,
          swing: dict | None = None, previous: dict | None = None, intraday=intraday_15m,
          events_check=None, insider: dict | None = None) -> dict:
    """previous: föregående kontroll samma dag (load_previous), för statusändringarna. intraday: hämtar
    15-minutersstaplar för omsättningen hittills (Rekyl efter Bollingerutbrott). events_check: negativa händelser i
    sektorn under dagen (standard intraday_events)."""
    # Avnoterade bolag hoppas över (instruments.csv).
    active = listed(instruments, today)
    tickers = {i.yahoo_ticker: t for t, i in active.items()}
    # Indexet i samma batchanrop (för händelserna under dagen, rörelsen mot index).
    bars = fetch([*tickers, INDEX_TICKER], today - timedelta(days=FETCH_DAYS), today)
    over, near, missing = [], [], []
    today_bands: dict[str, tuple[float, float, float]] = {}  # ticker -> (kurs, undre, övre)
    today_bars = {}  # ticker -> dagens dagsrad (high, low, senaste kurs)
    today_closes = {}  # ticker -> justerade stängningar t.o.m. gårdagen och dagens kurs (RSI och Stoch RSI)
    for yt, t in tickers.items():
        b = bars.get(yt, [])
        if not b or b[-1].day != today:
            missing.append(t)
            continue
        price = b[-1].close
        bb = bands([x.close for x in b[:-1]][-(PERIOD - 1):] + [price])
        if bb is None:
            missing.append(t)
            continue
        today_bands[t] = (price, *bb)
        today_bars[t] = b[-1]
        today_closes[t] = [x.adj_close for x in b[:-1]] + [price]
        upper = bb[1]
        st = status(price, upper)
        if st:
            row = {"ticker": t, "name": instruments[t].namn, "price": round(price, 4), "upper": round(upper, 4),
                   "vs_upper_pct": round((price / upper - 1) * 100, 2)}
            (over if st == "over" else near).append(row)
    for rows in (over, near):
        rows.sort(key=lambda r: -r["vs_upper_pct"])
    sections = {key: strategy_section(key, swing, previous, today_bands, today_bars, now, today_closes)
                if swing is not None
                else None for key in STRATEGY_KEYS}
    # Omsättningen hittills mot normalt, för Rekyl efter Bollingerutbrott och Momentum-utbrott (VCP) (ett extra
    # batchanrop, bara med deras kandidater).
    bb_rows = [r for key in ("bbrekyl", "vcp") for r in (sections.get(key) or {}).get("rows", []) if r.get("today")]
    if bb_rows:
        yt = {r["ticker"]: instruments[r["ticker"]].yahoo_ticker for r in bb_rows if r["ticker"] in instruments}
        df = intraday(sorted(set(yt.values())), today) if yt else None
        for r in bb_rows:
            r["today"]["volume"] = volume_vs_normal(df, yt[r["ticker"]], today) if df is not None and r["ticker"] in yt \
                else None
    vs = sections.get("vcp")
    if vs:
        # Pivot bruten: med eller utan volymkravet (omsättningen hittills mot normalt), sedan ändringarna på nytt.
        import vcp

        vs["breakout_volume"] = vcp.THRESHOLDS["breakout_volume"]
        vlabel = {c["ticker"]: next((x for x in c["labels"] if x in vcp.LABELS), None)
                  for c in (swing or {}).get("companies", [])}
        for r in vs["rows"]:
            td = r.get("today")
            if td:
                td["label"] = vlabel.get(r["ticker"])
                td["status"] = vcp_day_status(td["status"], td.get("volume"), vs["breakout_volume"], td["label"],
                                              td["high"] > td["trigger"])
        prev = (previous or {}).get("vcp")
        prev_rows = {r["ticker"]: r for r in prev["rows"]} if prev and prev.get("swing_date") == vs["swing_date"] else None
        vs["changes"] = status_changes(vs["rows"], prev_rows)
        vs["notice"] = status_notice(vs["changes"], vs["status_since"])
    return {
        "date": today.isoformat(),
        "checked_at": now.isoformat(timespec="seconds"),
        "delay_note": DELAY_NOTE,
        "thresholds": {"period": PERIOD, "width": WIDTH, "near_pct": NEAR_PCT},
        "checked": len(tickers) - len(missing),
        "missing": len(missing),
        "over": over,
        "near": near,
        "pullback": sections["pullback"],
        "bbrekyl": sections["bbrekyl"],
        "vcp": sections["vcp"],
        "oversald": sections["oversald"],
        "eval_alerts": eval_alerts(swing),
        "events": events_notice(swing),
        "intraday_events": (events_check or intraday_events)(today, now, bars, active),
        "insider": insider_notice(today, now) if insider is None else insider,
    }


INSIDER_NOTICE_BEFORE = 12  # timme: larmet om Insynsförsäljning bara vid morgonens kontroll (09:20)


def insider_notice(today: date, now: datetime) -> dict | None:
    """Larmet om nya fall i Insynsförsäljning utan dålig nyhet (scripts/insider_sell.py), bara vid kontrollen före
    INSIDER_NOTICE_BEFORE; fel här stoppar aldrig kontrollen."""
    if now.hour >= INSIDER_NOTICE_BEFORE:
        return None
    try:
        import insider_sell

        text = insider_sell.notice_text(insider_sell.load(), today)
        return {"notice": text} if text else None
    except Exception as exc:  # noqa: BLE001
        print(f"Insynsförsäljningen kunde inte läsas: {type(exc).__name__}: {exc}", file=sys.stderr)
        return None


def intraday_events(today: date, now: datetime, bars: dict, instruments: dict[str, Instrument]) -> dict | None:
    """Negativa händelser i sektorn under dagen (scripts/events.py intraday), med pressmeddelandena som hunnit hämtas;
    fel här stoppar aldrig kontrollen."""
    try:
        import events
        import peaks

        return events.intraday(today, now, bars, instruments, records=peaks.load_records())
    except Exception as exc:  # noqa: BLE001
        print(f"Händelserna under dagen kunde inte räknas: {type(exc).__name__}: {exc}", file=sys.stderr)
        return None


def eval_alerts(swing: dict | None) -> dict | None:
    """Larmen ur Swing-utvärderingen för dagens swingfil (se modulbeskrivningen); fel här stoppar aldrig kontrollen."""
    if swing is None:
        return None
    try:
        import swing_eval

        return swing_eval.alerts_notice(swing_eval.load_summary(), swing.get("date"))
    except Exception as exc:  # noqa: BLE001
        print(f"Swing-utvärderingens larm kunde inte läsas: {type(exc).__name__}", file=sys.stderr)
        return None


def events_notice(swing: dict | None) -> dict | None:
    """Händelser i sektorn för dagens swingfil (scripts/events.py, data/events/<datum>.json); fel här stoppar aldrig
    kontrollen."""
    if swing is None:
        return None
    try:
        import events

        data = events.load(swing.get("date"))
        if data is None:
            return None
        return {"count": len(data["events"]), "notice": events.notice_text(data)}
    except Exception as exc:  # noqa: BLE001
        print(f"Händelserna kunde inte läsas: {type(exc).__name__}", file=sys.stderr)
        return None


def strategy_section(key: str, swing: dict, previous: dict | None, today_bands: dict, today_bars: dict,
                     now: datetime, today_closes: dict | None = None) -> dict:
    """Avsnittet för en strategi: kandidaterna med dagens kurs, läget mot banden, status i dag och ändringarna sedan
    föregående kontroll samma dag (samma swingfil)."""
    prev = (previous or {}).get(key)
    if prev and prev.get("swing_date") != swing["date"]:
        prev = None  # en annan swingfil: andra kandidater och nivåer
    prev_rows = {r["ticker"]: r for r in prev["rows"]} if prev else None
    rows = []
    for c in strategy_candidates(swing, key):
        if c["ticker"] not in today_bands:
            continue  # ingen kurs i dag: kolumnen visar swingfilens läge
        lv = c[key]["levels"]
        price, lower, upper = today_bands[c["ticker"]]
        prev_today = ((prev_rows or {}).get(c["ticker"]) or {}).get("today")
        rows.append({"ticker": c["ticker"], "name": c["name"], **position(price, lower, upper, lv["ref"], lv["stop"]),
                     "today": today_row(today_bars[c["ticker"]], c, now, prev_today, key),
                     # RSI(14) och Stoch RSI med dagens kurs (scripts/momentum.py); påverkar inte status eller rang.
                     "momentum": momentum.snapshot(today_closes[c["ticker"]]) if today_closes and c["ticker"] in today_closes
                     else None})
    rows.sort(key=lambda r: (not r["at_upper"], r["upper_r"] if r["upper_r"] is not None else 1e9))
    since = previous["checked_at"] if prev else None
    changes = status_changes(rows, prev_rows)
    return {"swing_date": swing["date"], "candidates": len(strategy_candidates(swing, key)), "rows": rows,
            "status_since": since, "changes": changes, "notice": status_notice(changes, since)}


def momentum_errors(m: dict | None, where: str) -> list[str]:
    """RSI och Stoch RSI mellan 0 och 100, och varningen stämmer med gränserna (scripts/momentum.warn)."""
    if not m:
        return []
    errors = [f"{where}: {k} {m[k]} ligger utanför 0–100" for k in ("rsi14", "stoch_k", "stoch_d")
              if m[k] is not None and not 0 <= m[k] <= 100]
    if m["warn"] != momentum.warn(m["rsi14"], m["stoch_k"]):
        errors.append(f"{where}: varningen för RSI/Stoch RSI stämmer inte med värdena")
    return errors


def volume_errors(vol: dict | None, where: str) -> list[str]:
    """Omsättningen hittills mot normalt: kvoten stämmer med so_far och normal (som är avrundade till heltal, så kvoten
    får ligga mellan de avrundade gränserna), och ingen kvot under MIN_NORMAL_VOLUME."""
    if not vol:
        return []
    if vol.get("ratio") is None:
        ok = vol.get("too_low") and vol["normal"] < MIN_NORMAL_VOLUME + 0.5
        return [] if ok else [f"{where}: omsättningen hittills saknar kvot utan att det normala är för lågt"]
    if vol["normal"] < MIN_NORMAL_VOLUME - 0.5:
        return [f"{where}: omsättningen hittills jämförs trots för låg normal omsättning ({vol['normal']})"]
    lo = max(vol["so_far"] - 0.5, 0) / (vol["normal"] + 0.5)
    hi = (vol["so_far"] + 0.5) / (vol["normal"] - 0.5)
    if not lo - 0.006 <= vol["ratio"] <= hi + 0.006:
        return [f"{where}: omsättningen hittills mot normalt stämmer inte med siffrorna"]
    return []


def prune(data: dict) -> tuple[list[str], list[dict]]:
    """Validerar kontrollen; ett bolag som inte klarar valideringen tas bort ur strategiavsnitten och listorna och
    sparas i "skipped" (validate.prune_invalid), och ändringarna och notiserna räknas om utan det. Returnerar (fel som
    kvarstår, överhoppade bolag)."""
    from validate import Result, prune_invalid

    def lists(d: dict) -> list[list]:
        return [d[k]["rows"] for k in STRATEGY_KEYS if d.get(k)] + [d["over"], d["near"]]

    def after_remove(d: dict) -> None:
        for k in STRATEGY_KEYS:
            sec = d.get(k)
            if sec:
                kept = {r["ticker"] for r in sec["rows"]}
                sec["changes"] = [c for c in sec["changes"] if c["ticker"] in kept]
                sec["notice"] = status_notice(sec["changes"], sec["status_since"])

    res, skipped = prune_invalid(data, lambda d: Result(errors=validate(d)), lists, after_remove)
    return res.errors, skipped


def validate(data: dict) -> list[str]:
    """Statusen räknas om ur pris och band; listorna får inte överlappa. Pullback-kandidaternas läge räknas om."""
    errors = []
    for key, sec, r in [(key, data.get(key), r) for key in STRATEGY_KEYS for r in (data.get(key) or {}).get("rows", [])]:
        errors += position_errors(r, r["name"])
        errors += momentum_errors(r.get("momentum"), r["name"])
        td = r.get("today")
        if td:
            expected = oversald_day_status(td["high"], td["low"], td["trigger"], td["stop"], td.get("others_ok", True)) \
                if key == "oversald" \
                else day_status(td["high"], td["low"], td["price"], td["trigger"], td["ref"], td["stop"], td["ma50"])
            if key == "vcp" and "breakout_volume" in sec:
                expected = vcp_day_status(expected, td.get("volume"), sec["breakout_volume"], td.get("label"),
                                          td["high"] > td["trigger"])
            if td["status"] != expected:
                errors.append(f"{r['name']}: status {td['status']!r} stämmer inte med dagens kurser (väntat {expected!r})")
            if (td["trigger_seen_at"] is not None) != (td["high"] > td["trigger"]):
                errors.append(f"{r['name']}: tiden för bruten trigger stämmer inte med dagens high mot triggernivån")
            errors += volume_errors(td.get("volume"), r["name"])
    for key in ("over", "near"):
        for r in data[key]:
            if status(r["price"], r["upper"], data["thresholds"]["near_pct"]) != key:
                errors.append(f"{r['name']}: {r['price']} mot bandet {r['upper']} hör inte till {key!r}")
    both = {r["ticker"] for r in data["over"]} & {r["ticker"] for r in data["near"]}
    if both:
        errors.append(f"i båda listorna: {sorted(both)}")
    return errors


def main(argv: list[str] | None = None, fetch: BarFetcher = yahoo_bars, now: datetime | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8")
    p = argparse.ArgumentParser()
    p.add_argument("--handelsdag", action="store_true", help="kontrollera bara om i dag är en handelsdag")
    args = p.parse_args(argv)
    now = now or datetime.now(STOCKHOLM)
    today = now.date()
    if args.handelsdag:
        return 0 if is_business_day(today) else 3
    if not is_business_day(today):
        print(f"{today} är ingen handelsdag – ingen Bollingerkontroll.")
        return 3
    data = check(today, now, load_instruments(), fetch, load_swing(today), load_previous(today, now))
    errors, skipped = prune(data)
    for s_ in skipped:
        print(f"Hoppar över {s_['name']} (klarar inte valideringen): {s_['reason']}", file=sys.stderr)
    if errors:
        print("Bollingerkontrollen klarar inte valideringen – skrivs inte:", *errors, sep="\n  ", file=sys.stderr)
        return 1
    if data["checked"] == 0:
        print("Inga kurser för i dag från Yahoo – ingen Bollingerkontroll skrivs.", file=sys.stderr)
        return 2
    out = BOLLINGER_DIR / f"{today}-{now:%H%M}.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    pb = data["pullback"]
    pb_text = (f", pullback-kandidater vid eller över {sum(r['at_upper'] for r in pb['rows'])} av {len(pb['rows'])}"
               if pb else ", ingen swingfil för i dag (inga pullback-kandidater)")
    print(f"Bollinger {now:%Y-%m-%d %H:%M}: {data['checked']} bolag, vid eller över övre bandet "
          f"{len(data['over'])}, inom 1 % {len(data['near'])}{pb_text} -> {out}")
    if pb:
        print(pb["notice"])
    if data.get("bbrekyl"):
        print("Rekyl efter Bollingerutbrott: " + data["bbrekyl"]["notice"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
