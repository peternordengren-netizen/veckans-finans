# Claudes användningsgräns i de schemalagda körningarna. Dot-sourcas av run_weekly.ps1,
# run_results.ps1, run_morning.ps1 och run_update.ps1.
#
# - Test-ClaudeLimit: läser Claudes JSON-svar med scripts/claude_status.py. Vid "usage_limit_reached"
#   returneras texten att logga och återställningstiden; statusfilen data/status/claude-limit.json
#   (som sidan visar) skrivs av claude_status.py.
# - Utloggad (sedan 2026-12-12): claude_status.py svarar med exit 4 vid ett inloggningsfel och skriver
#   data/status/claude-auth.json (sidan visar en gul varning). Raden "NOTIFY" (högst var tredje timme) ger direkt en
#   Windows-notis "Claude utloggad – kör claude auth login" (Show-ClaudeAuthToast). Test-ClaudeLimit returnerar då
#   Auth = $true; skripten fortsätter som förut.
# - Test-ClaudeLogin (sedan 2026-12-12, anropas av run_morning.ps1 och run_evening.ps1): claude_status.py login läser
#   loginExpiresAt ur `claude auth status`; de sista 7 dagarna visas en Windows-notis (högst en per dag) och
#   påminnelsen returneras för loggen. Sidan visar samma påminnelse i gult (data/status/claude-login.json).
# - Register-ClaudeRetry: registrerar (eller ersätter) en engångsuppgift fem minuter efter
#   återställningen som kör samma skript igen, så att "försöker igen efter <tid>" stämmer även om
#   ingen inloggning eller upplåsning sker. Samma inställningar som de andra uppgifterna: dold,
#   bara när användaren är inloggad, utan förhöjd behörighet, väcker datorn på nätström.

$LimitMarkerSuffix = "räknas inte som försök (Claudes användningsgräns)"

function Test-ClaudeLimit([string]$JsonOut, [string]$Source) {
    $lines = @(& cmd.exe /c ".venv\Scripts\python.exe scripts\claude_status.py check `"$JsonOut`" --kalla `"$Source`" 2>&1")
    $code = $LASTEXITCODE
    $limit = $code -eq 3
    $reset = $null
    $notify = $false
    $text = @()
    foreach ($l in $lines) {
        if ($l -match '^RESET_AT (.+)$') { $reset = [DateTimeOffset]::Parse($Matches[1]) }
        elseif ($l -eq 'NOTIFY') { $notify = $true }
        else { $text += $l }
    }
    if ($code -eq 4 -and $notify) { Show-ClaudeAuthToast $Source }
    [pscustomobject]@{ Limit = $limit; Auth = ($code -eq 4); Lines = $text; ResetAt = $reset }
}

function Show-ClaudeAuthToast([string]$Source) {
    # Windows-notis direkt när en schemalagd Claude-körning stoppats av inloggningen.
    Show-ClaudeToast "Claude utloggad – kör claude auth login" "De schemalagda Claude-stegen stoppas tills du loggat in igen ($Source)."
}

function Test-ClaudeLogin {
    # Påminnelse de sista 7 dagarna före inloggningens utgång: notis (högst en per dag) och rader för loggen.
    $lines = @(& cmd.exe /c ".venv\Scripts\python.exe scripts\claude_status.py login 2>&1")
    $code = $LASTEXITCODE
    $text = @($lines | Where-Object { $_ -ne "NOTIFY" })
    if ($lines -contains "NOTIFY") {
        Show-ClaudeToast "Claudes inloggning går ut snart – kör claude auth login" ($text -join " ")
    }
    if ($code -eq 5) { return $text }
    return @()
}

function Show-ClaudeToast([string]$Title, [string]$Body) {
    # Windows-notis på samma sätt som run_bollinger.ps1 (Windows PowerShells eget app-id). Fel här stoppar aldrig
    # körningen.
    try {
        [Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType = WindowsRuntime] | Out-Null
        [Windows.Data.Xml.Dom.XmlDocument, Windows.Data.Xml.Dom.XmlDocument, ContentType = WindowsRuntime] | Out-Null
        $esc = { param($t) [Security.SecurityElement]::Escape($t) }
        $xml = @"
<toast activationType="protocol" launch="http://localhost:4321/veckans-finans/">
  <visual>
    <binding template="ToastGeneric">
      <text>$(& $esc $Title)</text>
      <text>$(& $esc $Body)</text>
    </binding>
  </visual>
</toast>
"@
        $doc = New-Object Windows.Data.Xml.Dom.XmlDocument
        $doc.LoadXml($xml)
        $appId = "{1AC14E77-02E7-4E5D-B744-2EB1AE5198B7}\WindowsPowerShell\v1.0\powershell.exe"
        [Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier($appId).Show(
            [Windows.UI.Notifications.ToastNotification]::new($doc))
    } catch {
        Write-Output "Notisen kunde inte visas: $_"
    }
}

function Register-ClaudeRetry([string]$TaskName, [string]$Script, [string]$ScriptArgs, $ResetAt) {
    if ($null -eq $ResetAt) { return "Ingen återställningstid i Claudes svar - nästa inloggning, upplåsning eller schemalagda körning försöker igen." }
    $at = $ResetAt.LocalDateTime.AddMinutes(5)
    $root = Split-Path -Parent $PSScriptRoot
    $conhost = Join-Path $env:WINDIR "System32\conhost.exe"
    $ps = Join-Path $env:WINDIR "System32\WindowsPowerShell\v1.0\powershell.exe"
    # Via driftkopian (scripts\drift.ps1), som de övriga schemalagda uppgifterna; körs detta i arbetskopian
    # (för hand) pekar omförsöket ändå på driftkopian.
    $driftRoot = if ($root -match '-drift$') { $root } else { "$root-drift" }
    $action = New-ScheduledTaskAction -Execute $conhost -WorkingDirectory $driftRoot `
        -Argument "--headless `"$ps`" -NoProfile -ExecutionPolicy Bypass -File `"$(Join-Path $driftRoot 'scripts\drift.ps1')`" -Script $Script $ScriptArgs"
    $trigger = New-ScheduledTaskTrigger -Once -At $at
    $trigger.StartBoundary = $at.ToString("yyyy-MM-dd'T'HH:mm:ss")  # lokal tid utan förskjutning
    $trigger.EndBoundary = $at.AddDays(2).ToString("yyyy-MM-dd'T'HH:mm:ss")
    $principal = New-ScheduledTaskPrincipal -UserId "$env:USERDOMAIN\$env:USERNAME" -LogonType Interactive -RunLevel Limited
    # Tas bort av Schemaläggaren en dag efter att utlösaren gått ut, så att engångsuppgifterna inte samlas på hög.
    $settings = New-ScheduledTaskSettingsSet -WakeToRun -StartWhenAvailable -ExecutionTimeLimit (New-TimeSpan -Hours 2) `
        -MultipleInstances IgnoreNew -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries `
        -DeleteExpiredTaskAfter (New-TimeSpan -Days 1)
    try {
        Register-ScheduledTask -TaskName $TaskName -Force -Action $action -Trigger $trigger -Principal $principal `
            -Settings $settings -Description "Veckans finans: nytt försök efter att Claudes användningsgräns återställts." | Out-Null
        return ("Nytt försök schemalagt {0:yyyy-MM-dd HH:mm} ({1})." -f $at, $TaskName)
    } catch {
        return "Kunde inte schemalägga ett nytt försök ($TaskName): $_"
    }
}
