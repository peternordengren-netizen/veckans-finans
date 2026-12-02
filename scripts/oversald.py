"""Strategin "Översåld med bekräftelse" för fliken Swing: översålda aktier i långsiktig upptrend, och vilka tecken på
en vändning som finns.

Ett informationsverktyg: etiketterna, bekräftelserna och nivåerna beskriver ett läge och vad som hänt tidigare i
liknande lägen. De är inga uppmaningar.

Priser: justerade som övriga swingmått (scripts/pullback.adjusted). Allt gäller den senaste handelsdagen i serien.

1. Steg 1, "Översåld, väntar på bekräftelse": RSI(2) under RSI2_MAX (10) eller RSI(14) under RSI14_MAX (30) någon av
   de WINDOW_DAYS (5) senaste handelsdagarna (dagen inräknad), och stängningen över 200 dagars MA i dag.
   Fallet: från den högsta toppen (high) de TOP_DAYS (20) handelsdagarna fram till den första översålda dagen i
   fönstret, till i dag; fallets lägsta low = lägsta low sedan toppen.
2. Steg 2, "Översåld, bekräftad" (skärpt 2026-12-02): vändningen är ett krav, och därutöver minst en av de övriga
   bekräftelserna (CONFIRMATIONS, visade med ✓/✗):
   "vandning" (krav): någon dag efter den första översålda dagen, till och med i dag, stängde över föregående dags
   high eller var en hammer eller bullish engulfing (scripts/pullback.py).
   "stod": någon dag från den första översålda dagen nuddade low en stödnivå och stängningen låg över den: 50 eller
   200 dagars MA den dagen, eller den övre kanten av en stödzon (tidigare vändpunkter fram till toppen,
   scripts/levels.py).
   "volym": snittomsättningen dagarna efter fallets botten (lägsta low) under snittet för de VOLUME_AVG_DAYS (20)
   dagarna fram till och med botten; kräver minst en dag efter botten.
   "divergens": positiv divergens i RSI(14) de DIVERGENCE_DAYS (20) senaste dagarna: den lägsta stängningen de 5
   senaste dagarna är lägre än den lägsta dagarna 6–20 bakåt, medan RSI(14) på den dagen är högre.
   "stigande_volym" (sedan 2026-12-02): stigande stängningar med ökande volym (scripts/rising.py) från fallets topp.
   Nyhetskontrollen (scripts/oversald_news.py): Claude (Sonnet) läser bolagets egna pressmeddelanden sedan fallet
   började (toppens dag) och bedömer "ingen negativ nyhet" eller "negativ nyhet"; utan pressmeddelanden behövs ingen
   bedömning. Ett negativt pressmeddelande utesluter bolaget ur strategin (sidan och notisen); swingfilen bär bara
   kursvillkoren.
3. Nivåer: trigger = dagens high (status under nästa dag, scripts/bollinger.py: "Bekräftad under dagen" när kursen
   passerar den och minst en av de övriga bekräftelserna redan är uppfylld, annars "Vändning under dagen"), referens
   = triggern, stopp = fallets lägsta low, R = referens − stopp. Mål: 20 dagars MA, 2R och närmaste motstånd (zoner
   och medelvärden, scripts/levels.py).
4. Historik (history, scripts/swing_history.py): ett fall per översåld period och bolag (från första dagen i steg 1 till
   den första dagen utan), de senaste HISTORY_YEARS (3) åren: alla perioder från första dagen, bekräftade från den
   första dagen med vändning och minst en övrig, ej bekräftade, och vändning med var och en av de övriga.
   Nyhetskontrollen saknas bakåt.
"""

from __future__ import annotations

import levels
import pullback

RSI2_MAX = 10.0
RSI14_MAX = 30.0
WINDOW_DAYS = 5
TOP_DAYS = 20
VOLUME_AVG_DAYS = 20
DIVERGENCE_DAYS = 20
DIVERGENCE_RECENT = 5
TARGET_R = 2.0
MA_TARGET_DAYS = 20
HISTORY_YEARS = 3
HISTORY_HORIZONS = (3, 5)
MIN_BARS = 200
THRESHOLDS = {"rsi2_max": RSI2_MAX, "rsi14_max": RSI14_MAX, "window_days": WINDOW_DAYS, "top_days": TOP_DAYS,
              "volume_avg_days": VOLUME_AVG_DAYS, "divergence_days": DIVERGENCE_DAYS,
              "required": "vandning", "min_others": 1, "target_r": TARGET_R,
              "ma_target_days": MA_TARGET_DAYS}
LABELS = {"oversald-vantar": "Översåld, väntar på bekräftelse", "oversald-bekraftad": "Översåld, bekräftad"}
CONFIRMATIONS = {
    "vandning": "Krav: stängning över föregående dags high, eller hammer/bullish engulfing, efter den översålda dagen",
    "stod": "Nuddade en stödzon, 50 MA eller 200 MA och stängde över",
    "volym": "Omsättningen efter fallets botten under 20-dagarssnittet",
    "divergens": "Positiv divergens i RSI(14) senaste 20 dagarna",
    "stigande_volym": "Stigande stängningar med ökande volym (minst 2 av 3, omsättning över fallets och minst 20-dagarssnittet)",
}
OTHERS = ("stod", "volym", "divergens", "stigande_volym")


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
            "first_index": first, "top": r(h[top]), "top_day": days[top].isoformat(), "top_index": top,
            "low": r(lo[low_i]), "low_day": days[low_i].isoformat(), "low_index": low_i,
            "open": r(o[i]), "high": r(h[i]), "low_today": r(lo[i]), "close": r(c[i]),
            "prev_open": r(o[i - 1]), "prev_high": r(h[i - 1]), "prev_close": r(c[i - 1]),
            "rsi2": r(rsi2[i]), "rsi14": r(rsi14[i]),
            "ma20": r(_sma(c, i, MA_TARGET_DAYS)), "ma50": r(_sma(c, i, 50)), "ma200": r(ma200)}


def _candle(o: list[float], h: list[float], lo: list[float], c: list[float], k: int) -> dict:
    return {"open": o[k], "high": h[k], "low": lo[k], "close": c[k], "prev_open": o[k - 1], "prev_close": c[k - 1]}


def support_levels(h: list[float], lo: list[float], top: int, atr: float | None) -> list[float]:
    """Stödzonernas övre kanter ur vändpunkterna fram till toppen (scripts/levels.py), under toppen."""
    if not atr:
        return []
    zs = levels.zones(levels.pivots(h, lo, top), atr)
    return [z["high"] for z in zs if z["high"] < h[top]]


def confirmations(st: dict, o: list[float], h: list[float], lo: list[float], c: list[float], v: list[float],
                  rsi14: list[float | None], i: int, atr: float | None) -> dict[str, bool]:
    """Bekräftelserna (punkt 2) för dag i, ur tillståndet (state) och kurserna."""
    first, top, bottom = st["first_index"], st["top_index"], st["low_index"]
    reversal = any(c[k] > h[k - 1] or pullback.is_hammer(_candle(o, h, lo, c, k))
                   or pullback.is_engulfing(_candle(o, h, lo, c, k)) for k in range(first + 1, i + 1))
    zone_tops = support_levels(h, lo, top, atr)
    support = False
    for k in range(first, i + 1):
        mas = [m for m in (_sma(c, k, 50), _sma(c, k, 200)) if m is not None]
        if any(lo[k] <= x < c[k] for x in mas + zone_tops):
            support = True
            break
    volume = False
    if bottom < i and bottom >= VOLUME_AVG_DAYS - 1:
        avg = sum(v[bottom - VOLUME_AVG_DAYS + 1:bottom + 1]) / VOLUME_AVG_DAYS
        after = v[bottom + 1:i + 1]
        volume = avg > 0 and sum(after) / len(after) < avg
    div = False
    early = range(i - DIVERGENCE_DAYS + 1, i - DIVERGENCE_RECENT + 1)
    recent = range(i - DIVERGENCE_RECENT + 1, i + 1)
    if early.start >= 0:
        l1 = min(early, key=lambda k: c[k])
        l2 = min(recent, key=lambda k: c[k])
        div = (c[l2] < c[l1] and rsi14[l1] is not None and rsi14[l2] is not None and rsi14[l2] > rsi14[l1])
    import rising

    rv = rising.rising_volume(c, v, i, top)
    return {"vandning": bool(reversal), "stod": support, "volym": bool(volume), "divergens": bool(div),
            "stigande_volym": bool(rv and rv["ok"])}


def others_ok(conf: dict[str, bool | None]) -> bool:
    """Minst en av de övriga bekräftelserna (stöd, volym, divergens)."""
    return any(conf.get(k) is True for k in OTHERS)


def confirmed(conf: dict[str, bool | None]) -> bool:
    """Bekräftad: vändningen (krav) och minst en av de övriga."""
    return conf.get("vandning") is True and others_ok(conf)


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


# --- Historik ------------------------------------------------------------------------

HISTORY_GROUPS = {
    "alla": "Alla översålda perioder (från första dagen)",
    "bekraftad": "Bekräftade: vändning och minst en övrig (från första dagen båda var uppfyllda)",
    "ej_bekraftad": "Aldrig bekräftade (från första dagen)",
    "vandning": "Vändning (från första dagen med vändning)",
    "vandning_stod": "Vändning och stöd",
    "vandning_volym": "Vändning och lägre omsättning efter botten",
    "vandning_divergens": "Vändning och divergens",
    "vandning_stigande_volym": "Vändning och stigande stängningar med ökande volym",
}


def history_outcomes(cases_by_stock: list[tuple[list, list[float], list[dict]]], idx: dict) -> dict[str, dict]:
    """Rörelsen mot index efter HISTORY_HORIZONS dagar per grupp (HISTORY_GROUPS): från den första dagen i perioden
    (alla, ej bekräftade), den första dagen som bekräftad, den första dagen med vändning och den första dagen med
    vändning och respektive övrig bekräftelse. cases_by_stock: (dagar, justerade stängningar, fallen ur
    history_cases) per bolag."""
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
            if k["confirmed"] is None:
                add("ej_bekraftad", days, c, k["start"])
            else:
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
    """Ett fall per översåld period för ett bolag (punkt 4): första dagen i steg 1, den första dagen med vändning, med
    vändning och var och en av de övriga bekräftelserna, och den första dagen som bekräftad."""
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
        conf = confirmations(st, o, h, lo, c, v, rsi14, i, atr)
        hits = {"vandning": conf["vandning"]} | {f"vandning_{k}": conf["vandning"] and conf[k] for k in OTHERS}
        for k, ok in hits.items():
            if ok and k not in cur["first"]:
                cur["first"][k] = i
        if cur["confirmed"] is None and confirmed(conf):
            cur["confirmed"] = i
    if cur:
        out.append(cur)
    return out
