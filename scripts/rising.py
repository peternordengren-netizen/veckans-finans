"""Bekräftelsen "Stigande stängningar med ökande volym" för strategierna i fliken Swing (Pullback i trend, Rekyl efter
Bollingerutbrott och Översåld med bekräftelse, där det finns ett fall att jämföra med).

Ett informationsverktyg: bekräftelsen beskriver kursen och omsättningen de senaste dagarna och är ingen uppmaning.

Uppfylld när minst MIN_UP (2) av de UP_DAYS (3) senaste stängningarna (justerade) är högre än dagen före, och
omsättningen var och en av de dagarna är
- högre än snittomsättningen under fallet (dagarna efter toppen till och med fallets botten, den lägsta
  stängningen sedan toppen), och
- minst lika med snittet för de AVG_DAYS (20) handelsdagarna före de tre senaste.
Toppen anges av strategin: Pullback i trend = högsta high de stop_days dagarna (som stoppet), Rekyl efter
Bollingerutbrott = högsta high sedan utbrottsdagen, Översåld med bekräftelse = fallets topp. Utan fall (botten =
toppen) är bekräftelsen inte uppfylld.
"""

from __future__ import annotations

UP_DAYS = 3
MIN_UP = 2
AVG_DAYS = 20
TEXT = "Stigande stängningar med ökande volym"
THRESHOLDS = {"up_days": UP_DAYS, "min_up": MIN_UP, "avg_days": AVG_DAYS}


def rising_volume(c: list[float], v: list[float], i: int, top: int) -> dict | None:
    """Bekräftelsen för dag i med fallets topp på index top: {"ok", "up_days", "up_volume_min", "decline_volume",
    "avg20"}; None med för kort historik."""
    if i < AVG_DAYS + UP_DAYS or top < 0 or top > i:
        return None
    bottom = min(range(top, i + 1), key=lambda k: (c[k], -k))
    decline = [v[k] for k in range(top + 1, bottom + 1)]
    up = [k for k in range(i - UP_DAYS + 1, i + 1) if c[k] > c[k - 1]]
    base = v[i - UP_DAYS - AVG_DAYS + 1:i - UP_DAYS + 1]
    avg20 = sum(base) / len(base)
    decl = sum(decline) / len(decline) if decline else None
    ok = (len(up) >= MIN_UP and decl is not None
          and all(v[k] > decl and v[k] >= avg20 for k in up))
    r = lambda x: round(x, 1) if x is not None else None  # noqa: E731
    return {"ok": bool(ok), "up_days": len(up), "up_volume_min": r(min((v[k] for k in up), default=None)),
            "decline_volume": r(decl), "avg20": r(avg20)}


def top_since(h: list[float], start: int, i: int) -> int:
    """Index för den högsta high från start till och med i (vid lika den senaste, som pullback.stop_level)."""
    return max(range(max(0, start), i + 1), key=lambda k: (h[k], k))
