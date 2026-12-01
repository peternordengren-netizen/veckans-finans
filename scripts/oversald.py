"""Strategin "Översåld med bekräftelse" för fliken Swing: översålda aktier i långsiktig upptrend, och vilka tecken på
en vändning som finns.

Ett informationsverktyg: etiketterna, bekräftelserna och nivåerna beskriver ett läge och vad som hänt tidigare i
liknande lägen. De är inga uppmaningar.

Priser: justerade som övriga swingmått (scripts/pullback.adjusted). Allt gäller den senaste handelsdagen i serien.

1. Steg 1, "Översåld, väntar på bekräftelse": RSI(2) under RSI2_MAX (10) eller RSI(14) under RSI14_MAX (30) någon av
   de WINDOW_DAYS (5) senaste handelsdagarna (dagen inräknad), och stängningen över 200 dagars MA i dag.
   Fallet: från den högsta toppen (high) de TOP_DAYS (20) handelsdagarna fram till den första översålda dagen i
   fönstret, till i dag; fallets lägsta low = lägsta low sedan toppen.
2. Steg 2, "Översåld, bekräftad": minst MIN_CONFIRMATIONS (2) av bekräftelserna (CONFIRMATIONS), visade med ✓/✗:
   "vandning": stängningen över föregående dags high, eller en hammer eller bullish engulfing (scripts/pullback.py).
   "stod": stängningen högst 1 ATR(14) från en stödzon (tidigare vändpunkter, scripts/levels.py, bara zoner), från
   50 dagars MA eller från 200 dagars MA.
   "volym": en dag i fallet (efter toppen, före i dag) med minst VOLUME_SPIKE (2) gånger snittomsättningen de 20
   dagarna före, och lägre omsättning varje dag efter den.
   "divergens": positiv divergens i RSI(14) de DIVERGENCE_DAYS (20) senaste dagarna: den lägsta stängningen de 5
   senaste dagarna är lägre än den lägsta dagarna 6–20 bakåt, medan RSI(14) på den dagen är högre.
   "ingen_nyhet": inget eget negativt pressmeddelande sedan fallet började (toppens dag): ingen rapport under
   förväntan (rapportutfallen), ingen negativ händelse i sektorn för bolaget (scripts/events.py) och ingen rubrik
   med NEGATIVE_WORDS (vinstvarning, sänkt prognos, nedskrivning, förlorad order m.fl.) bland bolagets egna
   pressmeddelanden. En grov, regelbaserad kontroll; None när den inte kunnat göras (historiken).
3. Nivåer: trigger = dagens high (status under nästa dag: "Bekräftad under dagen" när kursen passerar den, scripts/
   bollinger.py), referens = triggern, stopp = fallets lägsta low, R = referens − stopp. Mål: 20 dagars MA, 2R och
   närmaste motstånd (zoner och medelvärden, scripts/levels.py).
4. Historik (history, scripts/swing_history.py): ett fall per översåld period och bolag (från första dagen i steg 1 till
   den första dagen utan), de senaste HISTORY_YEARS (3) åren. För varje bekräftelse (utom nyhetskontrollen, som saknas
   bakåt): rörelsen mot index efter 3 och 5 dagar från den första dagen bekräftelsen var uppfylld, mot översålda
   perioder utan någon bekräftelse (från första dagen) och alla perioder.
"""

from __future__ import annotations

import re

import levels
import pullback

RSI2_MAX = 10.0
RSI14_MAX = 30.0
WINDOW_DAYS = 5
TOP_DAYS = 20
SUPPORT_ATR = 1.0
VOLUME_SPIKE = 2.0
VOLUME_AVG_DAYS = 20
DIVERGENCE_DAYS = 20
DIVERGENCE_RECENT = 5
MIN_CONFIRMATIONS = 2
TARGET_R = 2.0
MA_TARGET_DAYS = 20
HISTORY_YEARS = 3
HISTORY_HORIZONS = (3, 5)
MIN_BARS = 200
THRESHOLDS = {"rsi2_max": RSI2_MAX, "rsi14_max": RSI14_MAX, "window_days": WINDOW_DAYS, "top_days": TOP_DAYS,
              "support_atr": SUPPORT_ATR, "volume_spike": VOLUME_SPIKE, "volume_avg_days": VOLUME_AVG_DAYS,
              "divergence_days": DIVERGENCE_DAYS, "min_confirmations": MIN_CONFIRMATIONS, "target_r": TARGET_R,
              "ma_target_days": MA_TARGET_DAYS}
LABELS = {"oversald-vantar": "Översåld, väntar på bekräftelse", "oversald-bekraftad": "Översåld, bekräftad"}
CONFIRMATIONS = {
    "vandning": "Stängning över föregående dags high, eller hammer/bullish engulfing",
    "stod": "Kursen inom 1 ATR från en stödzon, 50 MA eller 200 MA",
    "volym": "En dag med minst 2× omsättning i fallet, följd av lägre omsättning",
    "divergens": "Positiv divergens i RSI(14) senaste 20 dagarna",
    "ingen_nyhet": "Inget eget negativt pressmeddelande sedan fallet började",
}
NEGATIVE_WORDS = re.compile(
    r"vinstvarning|resultatvarning|sänk(er|t|ta)\b.{0,40}(prognos|utsikt|mål)|nedskriv|förlor(ar|ad|at)\b.{0,30}"
    r"(order|kund|avtal|kontrakt)|avbryt|avslutar samarbete|rekonstruktion|konkurs|varsel|profit warning|"
    r"lower(s|ed)?\b.{0,30}(guidance|outlook|forecast)|cuts?\b.{0,30}(guidance|outlook|forecast)|impairment|write-?down",
    re.IGNORECASE)


def _sma(c: list[float], i: int, n: int) -> float | None:
    return sum(c[i - n + 1:i + 1]) / n if i >= n - 1 else None


def is_oversold(rsi2: list[float | None], rsi14: list[float | None], k: int) -> bool:
    return (rsi2[k] is not None and rsi2[k] < RSI2_MAX) or (rsi14[k] is not None and rsi14[k] < RSI14_MAX)


def state(days: list, o: list[float], h: list[float], lo: list[float], c: list[float], rsi2: list[float | None],
          rsi14: list[float | None], i: int) -> dict | None:
    """Steg 1 för dag i (punkt 1), eller None (inte översåld i fönstret, under 200 MA eller för kort historik)."""
    if i < MIN_BARS - 1:
        return None
    ma200 = _sma(c, i, 200)
    if c[i] <= ma200:
        return None
    os_days = [k for k in range(i - WINDOW_DAYS + 1, i + 1) if is_oversold(rsi2, rsi14, k)]
    if not os_days:
        return None
    first = os_days[0]
    # Vid lika high den tidigare dagen (toppen före fallet).
    top = max(range(max(0, first - TOP_DAYS), first + 1), key=lambda k: (h[k], -k))
    low_i = min(range(top, i + 1), key=lambda k: (lo[k], -k))
    r = lambda x: round(x, 4) if x is not None else None  # noqa: E731
    return {"first_oversold": days[first].isoformat(), "last_oversold": days[os_days[-1]].isoformat(),
            "top": r(h[top]), "top_day": days[top].isoformat(), "top_index": top,
            "low": r(lo[low_i]), "low_day": days[low_i].isoformat(),
            "open": r(o[i]), "high": r(h[i]), "low_today": r(lo[i]), "close": r(c[i]),
            "prev_open": r(o[i - 1]), "prev_high": r(h[i - 1]), "prev_close": r(c[i - 1]),
            "rsi2": r(rsi2[i]), "rsi14": r(rsi14[i]),
            "ma20": r(_sma(c, i, MA_TARGET_DAYS)), "ma50": r(_sma(c, i, 50)), "ma200": r(ma200)}


def confirmations(st: dict, h: list[float], lo: list[float], c: list[float], v: list[float],
                  rsi14: list[float | None], i: int, atr: float | None, support_atr: float | None,
                  negative_news: bool | None) -> dict[str, bool | None]:
    """Bekräftelserna (punkt 2). support_atr = avståndet till närmaste stödzon i ATR (levels.summary, bara zoner);
    negative_news = eget negativt pressmeddelande sedan toppen (None = okänt)."""
    p = {"open": st["open"], "high": st["high"], "low": st["low_today"], "close": st["close"],
         "prev_open": st["prev_open"], "prev_close": st["prev_close"]}
    reversal = c[i] > h[i - 1] or pullback.is_hammer(p) or pullback.is_engulfing(p)
    near_ma = atr is not None and any(m is not None and abs(c[i] - m) <= SUPPORT_ATR * atr
                                      for m in (st["ma50"], st["ma200"]))
    support = near_ma or (support_atr is not None and support_atr <= SUPPORT_ATR)
    top = st["top_index"]
    volume = False
    for k in range(max(top + 1, VOLUME_AVG_DAYS), i):
        avg = sum(v[k - VOLUME_AVG_DAYS:k]) / VOLUME_AVG_DAYS
        if avg > 0 and v[k] >= VOLUME_SPIKE * avg and all(v[j] < v[k] for j in range(k + 1, i + 1)):
            volume = True
            break
    div = False
    early = range(i - DIVERGENCE_DAYS + 1, i - DIVERGENCE_RECENT + 1)
    recent = range(i - DIVERGENCE_RECENT + 1, i + 1)
    if early.start >= 0:
        l1 = min(early, key=lambda k: c[k])
        l2 = min(recent, key=lambda k: c[k])
        div = (c[l2] < c[l1] and rsi14[l1] is not None and rsi14[l2] is not None and rsi14[l2] > rsi14[l1])
    return {"vandning": bool(reversal), "stod": bool(support), "volym": volume, "divergens": bool(div),
            "ingen_nyhet": None if negative_news is None else not negative_news}


def confirmed(conf: dict[str, bool | None]) -> bool:
    return sum(x is True for x in conf.values()) >= MIN_CONFIRMATIONS


def labels(st: dict | None, conf: dict[str, bool | None] | None) -> list[str]:
    if st is None:
        return []
    return ["oversald-bekraftad"] if conf and confirmed(conf) else ["oversald-vantar"]


def levels_of(st: dict, atr: float | None, resistance: dict | None) -> dict:
    """Nivåerna (punkt 3): trigger och referens = dagens high, stopp = fallets lägsta low, mål = 20 MA, 2R och närmaste
    motstånd (levels.summary, nedre kanten; övre när stängningen ligger inne i zonen)."""
    ref, stop = st["high"], st["low"]
    risk = ref - stop
    r = lambda x: round(x, 4) if x is not None else None  # noqa: E731
    res = levels.resistance_edge(resistance) if resistance else None
    return {"trigger": r(ref), "ref": r(ref), "stop": r(stop),
            "risk_pct": round(risk / ref * 100, 2) if ref and risk > 0 else None,
            "risk_atr": round(risk / atr, 2) if atr and risk > 0 else None,
            "ma20": st["ma20"], "r2": r(ref + TARGET_R * risk) if risk > 0 else None,
            "resistance": r(res), "resistance_kind": resistance.get("kind") if resistance else None,
            "resistance_r": round((res - ref) / risk, 2) if res is not None and risk > 0 else None}


def negative_news(ticker: str, since: str, news: dict[str, list[dict]], reports: dict[str, dict],
                  negative_events: dict[str, list[str]]) -> bool:
    """Eget negativt pressmeddelande sedan `since` (toppens dag, ISO-datum): rapport under förväntan, negativ händelse i
    sektorn eller en rubrik med NEGATIVE_WORDS (punkt 2, "ingen_nyhet")."""
    rep = reports.get(ticker)
    if rep and rep.get("verdict") == "under" and rep.get("published", "")[:10] >= since:
        return True
    if any(d >= since for d in negative_events.get(ticker, [])):
        return True
    return any(n["published"][:10] >= since and NEGATIVE_WORDS.search(n.get("title") or "")
               for n in news.get(ticker, []))


# --- Historik ------------------------------------------------------------------------

HISTORY_GROUPS = {
    "alla": "Alla översålda perioder (från första dagen)",
    "utan_bekraftelse": "Översålda utan någon bekräftelse (från första dagen)",
    "bekraftad": "Bekräftade, minst två (från första dagen med två)",
    "vandning": CONFIRMATIONS["vandning"],
    "stod": CONFIRMATIONS["stod"],
    "volym": CONFIRMATIONS["volym"],
    "divergens": CONFIRMATIONS["divergens"],
}


def history_outcomes(cases_by_stock: list[tuple[list, list[float], list[dict]]], idx: dict) -> dict[str, dict]:
    """Rörelsen mot index efter HISTORY_HORIZONS dagar per grupp (HISTORY_GROUPS): från den första dagen i perioden
    (alla, utan bekräftelse), den första dagen med minst två bekräftelser, och den första dagen varje bekräftelse var
    uppfylld. cases_by_stock: (dagar, justerade stängningar, fallen ur history_cases) per bolag."""
    vals: dict[str, dict[int, list[float]]] = {g: {h: [] for h in HISTORY_HORIZONS} for g in HISTORY_GROUPS}
    counts = {g: 0 for g in HISTORY_GROUPS}

    def add(g: str, days: list, c: list[float], i: int) -> None:
        counts[g] += 1
        for h in HISTORY_HORIZONS:
            if i + h < len(c) and days[i] in idx and days[i + h] in idx and c[i]:
                vals[g][h].append(((c[i + h] / c[i] - 1) - (idx[days[i + h]] / idx[days[i]] - 1)) * 100)

    for days, c, cases in cases_by_stock:
        for k in cases:
            add("alla", days, c, k["start"])
            if not k["first"]:
                add("utan_bekraftelse", days, c, k["start"])
            if k["confirmed"] is not None:
                add("bekraftad", days, c, k["confirmed"])
            for key, i in k["first"].items():
                if key in vals:
                    add(key, days, c, i)
    out = {}
    for g in HISTORY_GROUPS:
        row: dict = {"cases": counts[g]}
        for h in HISTORY_HORIZONS:
            v = vals[g][h]
            n = len(v)
            p = sum(x > 0 for x in v) / n if n else None
            row[str(h)] = {"n": n, "better": round(p, 4) if p is not None else None,
                           "ci": round(1.96 * (p * (1 - p) / n) ** 0.5, 4) if n > 1 else None,
                           "mean": round(sum(v) / n, 3) if n else None}
        out[g] = row
    return out


def history_cases(days: list, o: list[float], h: list[float], lo: list[float], c: list[float], v: list[float],
                  atr_pct: list[float | None], start: int, end: int) -> list[dict]:
    """Ett fall per översåld period för ett bolag (punkt 4): första dagen i steg 1 och den första dagen varje
    bekräftelse (utom nyhetskontrollen) var uppfylld, och den första dagen med minst två."""
    from swing import rsi

    rsi2, rsi14 = rsi(c, 2), rsi(c, 14)
    out, cur = [], None
    for i in range(max(start, MIN_BARS), end + 1):
        st = state(days, o, h, lo, c, rsi2, rsi14, i)
        if st is None:
            if cur:
                out.append(cur)
            cur = None
            continue
        if cur is None:
            cur = {"start": i, "first": {}, "confirmed": None}
        atr = atr_pct[i] / 100 * c[i] if atr_pct[i] is not None else None
        zs = levels.summary(h, lo, c[i], i, atr, None, None, None, zones_only=True) if atr else None
        sup = (zs or {}).get("support")
        conf = confirmations(st, h, lo, c, v, rsi14, i, atr, sup["dist_atr"] if sup else None, None)
        for k, ok in conf.items():
            if ok and k not in cur["first"]:
                cur["first"][k] = i
        if cur["confirmed"] is None and confirmed(conf):
            cur["confirmed"] = i
    if cur:
        out.append(cur)
    return out
