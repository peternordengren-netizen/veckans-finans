"""Nyhetskontrollen i strategin "Översåld med bekräftelse" (scripts/oversald.py): har bolaget ett eget negativt
pressmeddelande sedan fallet började?

Ett informationsverktyg: bedömningen är Claudes tolkning av pressmeddelandena och ingen uppmaning.

- Fallen: varje bolag med Översåld med bekräftelse i dagens swingfil (väntande och bekräftade), id = <ticker>-<toppens
  dag>. Pressmeddelandena: bolagets egna (MFN, Cision, bolagets webbplats; rutinmeddelanden räknas inte,
  scripts/events.company_news) från toppens dag (fallets början) till nu.
- Utan pressmeddelanden behövs ingen bedömning: "ingen negativ nyhet" enligt regeln (label RULE_LABEL).
- Med pressmeddelanden bedömer Claude (Sonnet, /oversald-nyheter via scripts/run_oversald_news.ps1) "ingen negativ
  nyhet" eller "negativ nyhet" med en menings motivering, märkt "Claudes tolkning" (samma regler som
  Insynsförsäljning, scripts/insider_sell.judgement_errors). Kommer nya pressmeddelanden görs bedömningen om.
- "negativ nyhet" utesluter bolaget ur strategin: sidan visar det som uteslutet och notisen vid Bollingerkontrollerna
  tar inte med det.

Utfil: data/oversald/news.json (fallen i den senaste swingfilen och de senaste KEEP_DAYS dagarna).
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import date, datetime, time, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parent))

from insider_sell import CLASSES, JUDGEMENT_LABEL, judgement_errors  # noqa: E402
from validate import DATA_DIR, RAW_DIR  # noqa: E402

TZ = ZoneInfo("Europe/Stockholm")
NEWS_DIR = DATA_DIR / "oversald"
NEWS_FILE = NEWS_DIR / "news.json"
CLAUDE_FILE = NEWS_DIR / "news.claude.json"
KEEP_DAYS = 30
RULE_LABEL = "Regel: inga egna pressmeddelanden"
RULE_REASON = "Inga egna pressmeddelanden sedan fallet började."


def load(path: Path | None = None) -> dict:
    p = path or NEWS_FILE
    try:
        return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {"cases": []}
    except (OSError, ValueError):
        return {"cases": []}


def write(data: dict, path: Path | None = None) -> Path:
    p = path or NEWS_FILE
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    tmp.replace(p)
    return p


def _rule(now: datetime) -> dict:
    return {"class": "ingen negativ nyhet", "reason": RULE_REASON, "label": RULE_LABEL, "source": "regel",
            "news_urls": [], "judged_at": now.isoformat(timespec="seconds")}


def update(swing: dict, now: datetime, instruments: dict, raw_dirs: list[Path] | None = None,
           path: Path | None = None, news_fn=None) -> dict:
    """Fallen ur swingfilen med pressmeddelandena sedan toppen; befintliga bedömningar behålls (och görs om när
    pressmeddelandena ändrats). news_fn(instruments, since, until) ersätter events.company_news i test."""
    import events

    raw_dirs = raw_dirs or [RAW_DIR, DATA_DIR / "morning" / "raw"]
    fetch = news_fn or (lambda inst, since, until: events.company_news(raw_dirs, inst, since, until))
    old = {c["id"]: c for c in load(path).get("cases", [])}
    keep_from = (now.date() - timedelta(days=KEEP_DAYS)).isoformat()
    cases = {i: c for i, c in old.items() if c.get("swing_date", "") >= keep_from}
    for co in swing.get("companies", []):
        o = co.get("oversald")
        if not o or co["ticker"] not in instruments:
            continue
        top_day = o["state"]["top_day"]
        cid = f"{co['ticker']}-{top_day}"
        since = datetime.combine(date.fromisoformat(top_day), time(0, 0), TZ)
        news = fetch({co["ticker"]: instruments[co["ticker"]]}, since, now).get(co["ticker"], [])
        prev = cases.get(cid) or {}
        c = {"id": cid, "ticker": co["ticker"], "name": co["name"], "top_day": top_day,
             "swing_date": swing["date"], "first_seen": prev.get("first_seen", swing["date"]),
             "news_since": since.isoformat(), "news": news, "judgement": prev.get("judgement")}
        urls = sorted(n["url"] for n in news)
        if not news and (c["judgement"] is None or c["judgement"].get("news_urls")):
            c["judgement"] = _rule(now)  # inga pressmeddelanden: ingen bedömning behövs
        elif news and c["judgement"] is not None and c["judgement"].get("news_urls") != urls:
            c["judgement"] = None  # nya pressmeddelanden: bedöms om
        cases[cid] = c
    return {"schema_version": 1, "generated_at": now.isoformat(timespec="seconds"), "swing_date": swing.get("date"),
            "cases": sorted(cases.values(), key=lambda c: (c["swing_date"], c["name"]), reverse=True)}


def needs_judgement(c: dict) -> bool:
    return c.get("judgement") is None and bool(c.get("news"))


def excluded(c: dict | None) -> bool:
    """Uteslutet ur strategin: negativ nyhet enligt Claude."""
    return bool(c) and (c.get("judgement") or {}).get("class") == "negativ nyhet"


def for_swing(data: dict, swing_date: str) -> dict[str, dict]:
    """Fallen för en swingfil, per ticker."""
    return {c["ticker"]: c for c in data.get("cases", []) if c.get("swing_date") == swing_date}


def check_judgements(data: dict, claude: dict) -> list[str]:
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
                          "source": "claude", "news_urls": sorted(n["url"] for n in c.get("news", [])),
                          "judged_at": now.isoformat(timespec="seconds")}


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8")
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    g = p.add_mutually_exclusive_group(required=True)
    g.add_argument("--behover-bedomning", action="store_true", help="exit 0 om något fall behöver Claudes bedömning")
    g.add_argument("--kontrollera", action="store_true", help="kontrollerar Claudes fil data/oversald/news.claude.json")
    g.add_argument("--klar", action="store_true", help="godkänd bedömning in i data/oversald/news.json")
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


__all__ = ["CLASSES", "update", "needs_judgement", "excluded", "for_swing"]

if __name__ == "__main__":
    sys.exit(main())
