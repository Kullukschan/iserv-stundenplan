# Klassenbuch-Vermittler: Start beim Hochfahren, ohne dass sich jemand anmelden muss.
# Wird von Vermittler-einrichten.bat mit Administratorrechten aufgerufen.
#
# Was das Skript macht:
#   1. Python suchen (muss "für alle Benutzer" installiert sein, sonst sieht das SYSTEM-Konto es nicht)
#   2. vermittler.ini prüfen und nur noch für Administratoren und SYSTEM lesbar machen (enthält das Dienstkonto-Passwort)
#   3. Aufgabe "Klassenbuch-Vermittler" anlegen: startet 30 s nach dem Hochfahren als SYSTEM, ohne Anmeldung,
#      ohne Zeitlimit, startet nach einem Absturz neu und wird alle 5 Minuten geprüft (läuft schon -> nichts passiert)
#   4. Windows-Firewall: eingehende Verbindungen auf dem Port erlauben (nur Domäne/Privat)
#   5. Schnellstart von Windows ausschalten, sonst gilt ein "Herunterfahren" nicht als echter Neustart
#      und die Aufgabe beim Hochfahren würde nicht ausgelöst.

param([switch]$Entfernen)
$ErrorActionPreference = "Stop"
$Name = "Klassenbuch-Vermittler"
$Ordner = Split-Path -Parent $PSScriptRoot
$Skript = Join-Path $Ordner "klassenbuch_vermittler.py"
$Ini = Join-Path $Ordner "vermittler.ini"

function Schritt($t) { Write-Host ""; Write-Host "== $t" -ForegroundColor Cyan }

if ($Entfernen) {
  Schritt "Aufgabe und Firewall-Regel entfernen"
  Unregister-ScheduledTask -TaskName $Name -Confirm:$false -ErrorAction SilentlyContinue
  Get-NetFirewallRule -DisplayName $Name -ErrorAction SilentlyContinue | Remove-NetFirewallRule
  Write-Host "Entfernt. Die Daten im Ordner $Ordner bleiben erhalten."
  exit 0
}

Schritt "Python suchen"
$py = $null
foreach ($k in @(@("py", "-3"), @("python"))) {
  $c = Get-Command $k[0] -ErrorAction SilentlyContinue
  if ($c) {
    try {
      $argsPy = @($k | Select-Object -Skip 1) + @("-c", "import sys; print(sys.executable)")
      $p = & $c.Source @argsPy
      if ($p -and (Test-Path $p.Trim())) { $py = $p.Trim(); break }
    } catch { }
  }
}
if (-not $py) { throw "Python 3 wurde nicht gefunden. Bitte von python.org installieren und dabei 'Install for all users' und 'Add to PATH' ankreuzen." }
if ($py -like "*\Users\*" -or $py -like "*\WindowsApps\*") {
  throw "Python liegt unter $py (nur für einen Benutzer). Das SYSTEM-Konto kann es dort nicht zuverlässig starten. Bitte Python mit 'Install for all users' neu installieren (landet dann unter C:\Program Files\Python3xx)."
}
$ver = & $py -c "import sys; print('%d.%d' % sys.version_info[:2])"
Write-Host "Gefunden: $py (Python $ver)"
if ([version]$ver -lt [version]"3.9") { throw "Python $ver ist zu alt, mindestens 3.9 wird gebraucht." }

Schritt "Einstellungen prüfen"
if (-not (Test-Path $Ini)) { throw "vermittler.ini fehlt. Bitte vermittler-vorlage.ini kopieren, in vermittler.ini umbenennen und ausfüllen." }
& $py $Skript --pruefen
if ($LASTEXITCODE -ne 0) { throw "Die Prüfung ist fehlgeschlagen (siehe oben). Bitte vermittler.ini korrigieren." }
$port = 8443
$m = Select-String -Path $Ini -Pattern '^\s*port\s*=\s*(\d+)' | Select-Object -First 1
if ($m) { $port = [int]$m.Matches[0].Groups[1].Value }

Schritt "vermittler.ini schützen (nur Administratoren und SYSTEM)"
& icacls $Ini /inheritance:r /grant:r "*S-1-5-32-544:(F)" "*S-1-5-18:(F)" | Out-Null
Write-Host "erledigt"

Schritt "Aufgabe '$Name' anlegen"
$aktion = New-ScheduledTaskAction -Execute $py -Argument "`"$Skript`"" -WorkingDirectory $Ordner
$beimStart = New-ScheduledTaskTrigger -AtStartup
$beimStart.Delay = "PT30S"
$waechter = New-ScheduledTaskTrigger -Once -At (Get-Date).Date -RepetitionInterval (New-TimeSpan -Minutes 5)
$konto = New-ScheduledTaskPrincipal -UserId "SYSTEM" -LogonType ServiceAccount -RunLevel Highest
$einst = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable `
  -ExecutionTimeLimit ([TimeSpan]::Zero) -RestartCount 999 -RestartInterval (New-TimeSpan -Minutes 1) `
  -MultipleInstances IgnoreNew
Unregister-ScheduledTask -TaskName $Name -Confirm:$false -ErrorAction SilentlyContinue
Register-ScheduledTask -TaskName $Name -Action $aktion -Trigger @($beimStart, $waechter) -Principal $konto -Settings $einst `
  -Description "Klassenbuch-Vermittler: startet beim Hochfahren ohne Anmeldung. Ordner: $Ordner" | Out-Null
Write-Host "Aufgabe angelegt (Start 30 Sekunden nach dem Hochfahren, Prüfung alle 5 Minuten)."

Schritt "Firewall: Port $port freigeben"
Get-NetFirewallRule -DisplayName $Name -ErrorAction SilentlyContinue | Remove-NetFirewallRule
New-NetFirewallRule -DisplayName $Name -Direction Inbound -Protocol TCP -LocalPort $port -Action Allow -Profile Domain,Private | Out-Null
Write-Host "erledigt"

Schritt "Windows-Schnellstart ausschalten"
& powercfg /hibernate off
Write-Host "erledigt (Ruhezustand/Schnellstart aus, damit jedes Hochfahren ein echter Start ist)"

Schritt "Jetzt starten"
Start-ScheduledTask -TaskName $Name
Start-Sleep -Seconds 8
$info = Get-ScheduledTask -TaskName $Name | Get-ScheduledTaskInfo
Write-Host "Status: $((Get-ScheduledTask -TaskName $Name).State), letzter Start: $($info.LastRunTime)"
$log = Get-ChildItem (Join-Path $Ordner "protokoll") -Filter "vermittler-*.log" -ErrorAction SilentlyContinue | Sort-Object LastWriteTime | Select-Object -Last 1
if ($log) { Write-Host ""; Get-Content $log.FullName -Tail 8 }
Write-Host ""
Write-Host "Fertig. Ab jetzt startet der Vermittler bei jedem Hochfahren von selbst, auch ohne Anmeldung." -ForegroundColor Green
