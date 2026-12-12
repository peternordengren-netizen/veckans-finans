# Kvällens bygge (scripts/morning.py --kvall): nästa handelsdags kurser och kurssignaler, swinglistan och
# utvärderingens uppföljning, Rotationer, Händelser i sektorn (med Claudes bedömning, run_events.ps1) och
# Insynsförsäljning utan dålig nyhet (med Claudes bedömning, run_insider.ps1), med dagens
# stängning. Morgonen tar sedan bara nyheter, insyn, rapportutfall, konsensus
# och det som saknas från kvällen.
#
# Anropas av run_update.ps1 efter eftermiddagskörningen (17:45) och av den schemalagda uppgiften VeckansFinansKvall
# 21:00 (nytt försök). Gör ingenting
# - på börsens stängda dagar eller före 17:45 (en uppgift som tas igen nästa morgon: morgonflödet tar det då);
#   då avslutas den tyst, utan rad i loggen,
# - när kvällens bygge redan är klart (data\morning\kvall\<nästa handelsdag>.json med "complete": true).
# Exit 2 från morning.py (dagens kurser saknas än hos Yahoo) loggas; 21:00 försöker igen, därefter morgonen.
# Bygger sidan när något skrevs (-Build). Logg i logs\evening\<datum>.log.
#
# Manuellt: powershell -NoProfile -File scripts\run_evening.ps1 [-Build]

param(
    [switch]$Build
)

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root
[Console]::OutputEncoding = [Text.Encoding]::UTF8
$env:PYTHONIOENCODING = "utf-8"
$Py = ".venv\Scripts\python.exe"
$LogDir = Join-Path $Root "logs\evening"
New-Item -ItemType Directory -Force $LogDir | Out-Null
$Today = Get-Date -Format "yyyy-MM-dd"
$RunLog = Join-Path $LogDir "$Today.log"
function Log([string]$Text) {
    $line = "{0:yyyy-MM-dd HH:mm:ss} {1}" -f (Get-Date), $Text
    Add-Content -Path $RunLog -Value $line -Encoding UTF8
    Write-Output $line
}

# Före 17:45 eller på börsens stängda dagar (t.ex. när 21:00-uppgiften tas igen nästa morgon): avsluta tyst, utan logg.
if ((Get-Date).TimeOfDay -lt [timespan]"17:45") { Write-Output "Före 17:45 - inget kvällsbygge."; exit 0 }
& cmd.exe /c "$Py scripts\bollinger.py --handelsdag >nul 2>&1"
if ($LASTEXITCODE -eq 3) { Write-Output "Börsen är stängd i dag - inget kvällsbygge."; exit 0 }

# Redan klart i kväll? (nästa handelsdags fil från kvällen med complete = true)
$check = & cmd.exe /c "$Py scripts\morning.py --kvall-klar 2>nul"
if ($LASTEXITCODE -eq 0) { Write-Output "Kvällens bygge är redan klart ($check) - inget att göra."; exit 0 }

Log "Kvällsbygge startar"
# Claudes inloggning: påminnelse de sista 7 dagarna före utgången (scripts/claude_limit.ps1 Test-ClaudeLogin). Fel
# här stoppar aldrig kvällsbygget.
try {
    . (Join-Path $PSScriptRoot "claude_limit.ps1")
    Test-ClaudeLogin | ForEach-Object { Log $_ }
} catch {
    Log "Påminnelsen om Claudes inloggning kunde inte kontrolleras: $_"
}
& cmd.exe /c "$Py scripts\morning.py --kvall 2>&1" | ForEach-Object { Log "  $_" }
$code = $LASTEXITCODE
Log ("morning.py --kvall: exit $code" + $(switch ($code) {
    2 { " - dagens kurser saknas än; nytt försök 21:00, annars tar morgonen det" }
    3 { " - ingen handelsdag eller före 17:45" }
    default { "" }
}))
# Händelser i sektorn: Claudes bedömning (bolagsspecifik eller branschgemensam); inget körs utan händelser.
# Insynsförsäljning utan dålig nyhet: Claudes bedömning av nyheterna (run_insider.ps1); inget körs utan fall.
if ($code -eq 0) {
    & powershell.exe -NoProfile -ExecutionPolicy Bypass -File (Join-Path $PSScriptRoot "run_events.ps1") |
        ForEach-Object { Log "  $_" }
    & powershell.exe -NoProfile -ExecutionPolicy Bypass -File (Join-Path $PSScriptRoot "run_insider.ps1") |
        ForEach-Object { Log "  $_" }
    # Översåld med bekräftelse: Claudes nyhetskontroll (run_oversald_news.ps1); inget körs utan pressmeddelanden.
    & powershell.exe -NoProfile -ExecutionPolicy Bypass -File (Join-Path $PSScriptRoot "run_oversald_news.ps1") |
        ForEach-Object { Log "  $_" }
}
if ($Build -and ($code -eq 0 -or $code -eq 2)) {
    $BuildLog = Join-Path $LogDir "$Today-build.log"
    & cmd.exe /c "npm run build > `"$BuildLog`" 2>&1"
    Log "npm run build: exit $LASTEXITCODE (logg: $BuildLog)"
}
Log "Klart"
exit 0
