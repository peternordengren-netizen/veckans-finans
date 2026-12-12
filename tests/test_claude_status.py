"""Tester för Claudes användningsgräns (scripts/claude_status.py) och kvotraden i hälsokontrollen."""

import json
import sys
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import claude_status  # noqa: E402
import health_check  # noqa: E402

TZ = ZoneInfo("Europe/Stockholm")
NOW = datetime(2026, 10, 26, 7, 30, 13, tzinfo=TZ)
# Svaret som stoppade W43 måndag 07:30 (förkortat).
LIMIT = {"type": "result", "is_error": True, "num_turns": 1, "api_error_status": 429,
         "api_error": "usage_limit_reached", "result": "You've hit your weekly limit · resets 8am (Europe/Stockholm)",
         "duration_ms": 527, "usage": {"output_tokens": 0}, "total_cost_usd": 0}
OK = {"type": "result", "is_error": False, "num_turns": 24, "result": "Klart.", "duration_ms": 300000,
      "usage": {"output_tokens": 20000}, "total_cost_usd": 0.9}


def test_aterstallningstid():
    assert claude_status.reset_time("resets 8am (Europe/Stockholm)", NOW) == datetime(2026, 10, 26, 8, 0, tzinfo=TZ)
    # Efter klockslaget: nästa dag.
    later = datetime(2026, 10, 26, 9, 0, tzinfo=TZ)
    assert claude_status.reset_time("resets 8am (Europe/Stockholm)", later) == datetime(2026, 10, 27, 8, 0, tzinfo=TZ)
    assert claude_status.reset_time("resets 8:30pm", NOW) == datetime(2026, 10, 26, 20, 30, tzinfo=TZ)
    assert claude_status.reset_time("resets Oct 27, 8am (Europe/Stockholm)", NOW) == datetime(2026, 10, 27, 8, 0, tzinfo=TZ)
    assert claude_status.reset_time("något annat", NOW) is None


def test_kvotstopp_skriver_status_och_raknas_inte(tmp_path, capsys):
    status = tmp_path / "status" / "claude-limit.json"
    out = tmp_path / "w43.json"
    out.write_text(json.dumps(LIMIT), encoding="utf-8")
    assert claude_status.check(out, "veckosammanfattning 2026-W43", NOW, status) == claude_status.EXIT_LIMIT
    printed = capsys.readouterr().out.splitlines()
    assert printed == ["Claudes användningsgräns nådd – försöker igen efter 08:00", "RESET_AT 2026-10-26T08:00+01:00"]
    s = json.loads(status.read_text(encoding="utf-8"))
    assert (s["reset_at"], s["source"]) == ("2026-10-26T08:00+01:00", "veckosammanfattning 2026-W43")
    assert "AKTIV" in claude_status.status(NOW, status)
    # En lyckad körning efteråt tar bort statusen.
    out.write_text(json.dumps(OK), encoding="utf-8")
    assert claude_status.check(out, "veckosammanfattning 2026-W43", NOW, status) == 0
    assert not status.exists()
    # Ett oläsbart svar är inget kvotstopp.
    out.write_text("inte json", encoding="utf-8")
    assert claude_status.check(out, "x", NOW, status) == 0


def test_meddelande_med_datum_om_inte_i_dag():
    assert claude_status.limit_message(datetime(2026, 10, 27, 8, 0, tzinfo=TZ), NOW) == \
        "Claudes användningsgräns nådd – försöker igen efter 27/10 08:00"
    assert claude_status.limit_message(None, NOW).endswith("efter återställningen")


def test_halsokontrollens_kvotrad(tmp_path):
    logs = tmp_path / "logs"
    (logs / "weekly").mkdir(parents=True)
    (logs / "weekly" / "2026-W43.json").write_text(json.dumps(LIMIT), encoding="utf-8")
    (logs / "morning").mkdir()
    (logs / "morning" / "2026-10-26-rapportutfall-1.json").write_text(json.dumps(OK), encoding="utf-8")
    status = tmp_path / "claude-limit.json"
    now = datetime.now(TZ)  # loggfilerna har dagens ändringstid
    name, state, detail = health_check.quota_row(now, logs, status)
    assert state == health_check.UNKNOWN and "kvotstopp" in detail and "1 körningar" in detail
    status.write_text(json.dumps({"hit_at": "x", "reset_at": None, "source": "test"}), encoding="utf-8")
    assert health_check.quota_row(now, logs, status)[1] == health_check.FAIL


# Svaret när inloggningen gått ut (2026-12-08, förkortat).
AUTH = {"type": "result", "is_error": True, "num_turns": 1, "api_error_status": None, "terminal_reason": "api_error",
        "result": "Failed to authenticate: this login reached its time limit and cannot be renewed. Run `claude auth "
                  "login` to sign in again", "duration_ms": 309, "usage": {"output_tokens": 0}, "total_cost_usd": 0}


def test_utloggad_skriver_status_och_notis_hogst_var_tredje_timme(tmp_path, capsys):
    from datetime import timedelta

    limit = tmp_path / "status" / "claude-limit.json"
    auth = tmp_path / "status" / "claude-auth.json"
    out = tmp_path / "events.json"
    out.write_text(json.dumps(AUTH), encoding="utf-8")
    assert claude_status.check(out, "Händelser 2026-12-09", NOW, limit, auth) == claude_status.EXIT_AUTH
    assert capsys.readouterr().out.splitlines() == [claude_status.AUTH_MESSAGE, "NOTIFY"]
    s = json.loads(auth.read_text(encoding="utf-8"))
    assert s["since"] == s["notified_at"] == NOW.isoformat(timespec="seconds") and s["source"] == "Händelser 2026-12-09"
    assert not limit.exists()  # inget kvotstopp
    # En timme senare: ingen ny notis, men senast uppdateras och "sedan" står kvar.
    later = NOW + timedelta(hours=1)
    assert claude_status.check(out, "Översåld", later, limit, auth) == claude_status.EXIT_AUTH
    assert capsys.readouterr().out.splitlines() == [claude_status.AUTH_MESSAGE]
    s2 = json.loads(auth.read_text(encoding="utf-8"))
    assert s2["since"] == s["since"] and s2["last_at"] == later.isoformat(timespec="seconds")
    # Efter tre timmar: notis igen.
    assert claude_status.check(out, "Översåld", NOW + timedelta(hours=3), limit, auth) == claude_status.EXIT_AUTH
    assert "NOTIFY" in capsys.readouterr().out
    assert "UTLOGGAD" in claude_status.auth_status(auth)
    # En lyckad körning tar bort utloggningen.
    out.write_text(json.dumps(OK), encoding="utf-8")
    assert claude_status.check(out, "Översåld", NOW + timedelta(hours=4), limit, auth) == 0
    assert not auth.exists() and "inloggad" in claude_status.auth_status(auth)


def test_kvotstopp_ar_ingen_utloggning():
    assert not claude_status.is_auth_error(LIMIT) and claude_status.is_limit(LIMIT)
    assert claude_status.is_auth_error(AUTH) and not claude_status.is_auth_error(OK)



def test_paminnelse_sju_dagar_innan_inloggningen_gar_ut(tmp_path):
    from datetime import timedelta

    f = tmp_path / "status" / "claude-login.json"
    auth = {"loggedIn": True, "authMethod": "claude.ai", "loginExpiresAt": "2027-01-08T09:21:26.394Z"}
    # Mer än 7 dagar kvar: ingen påminnelse, men utgången sparas.
    assert claude_status.login_check(auth, datetime(2026, 12, 12, 10, 0, tzinfo=TZ), f) == (0, [])
    assert json.loads(f.read_text(encoding="utf-8"))["expires_at"] == "2027-01-08T09:21:26+00:00"
    # 7 dagar kvar: påminnelse och notis, men bara en notis per dag.
    day = datetime(2027, 1, 1, 10, 30, tzinfo=TZ)
    code, lines = claude_status.login_check(auth, day, f)
    assert code == claude_status.EXIT_LOGIN_SOON
    assert lines == ["Claudes inloggning går ut 8/1 10:21 (om 7 dagar) – kör claude auth login", "NOTIFY"]
    assert claude_status.login_check(auth, day + timedelta(hours=8), f)[1] == [lines[0]]
    assert claude_status.login_check(auth, day + timedelta(days=1), f)[1][-1] == "NOTIFY"
    assert "i morgon" in claude_status.login_check(auth, datetime(2027, 1, 7, 9, 0, tzinfo=TZ), f)[1][0]
    # Ny inloggning: långt kvar igen, ingen påminnelse.
    renewed = {**auth, "loginExpiresAt": "2027-02-05T09:00:00Z"}
    assert claude_status.login_check(renewed, datetime(2027, 1, 7, 9, 0, tzinfo=TZ), f) == (0, [])
    # Utloggad eller oläsbart svar: ingen påminnelse här (utloggningen har egen varning).
    assert claude_status.login_check({"loggedIn": False, "loginExpiresAt": None}, day, f) == (0, [])
    assert claude_status.login_check(None, day, f) == (0, [])
    assert json.loads(f.read_text(encoding="utf-8"))["expires_at"] is None
