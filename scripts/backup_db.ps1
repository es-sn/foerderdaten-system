<#
.SYNOPSIS
    Taegliches Backup der Foerderdaten-Datenbank (D-01).

.DESCRIPTION
    Erzeugt einen pg_dump im Custom-Format, prueft ihn und raeumt alte Backups auf.

    Ablauf und die Gruende dafuer:
      1. Vorbedingungen pruefen (Zielordner beschreibbar). Laufen Docker oder der
         Postgres-Container nicht, startet das Skript sie selbst und stellt danach den
         vorherigen Zustand wieder her (D-26: vom 07. bis 19.10.2026 brach jede Nacht ab,
         weil der Container um 03:00 aus war).
      2. Dump INNERHALB des Containers nach /tmp erzeugen (-Fc, komprimiert)
      3. Dump mit `pg_restore -l` verifizieren - eine abgeschnittene oder leere Datei
         faellt hier auf, nicht erst bei der Wiederherstellung
      4. Erst danach mit `docker cp` herausholen
      5. Erst nach erfolgreicher Pruefung alte Backups loeschen

    Punkt 5 ist der eigentliche Grund fuer dieses Skript. Die bisher im Betriebshandbuch
    skizzierte Fassung loescht Backups aelter als 30 Tage OHNE zu pruefen, ob das neue
    Backup ueberhaupt zustande kam. Ein Container, der eine Woche nicht laeuft, haette dort
    sieben leere Dateien geschrieben und dabei die letzten guten Backups mitentsorgt.

    Custom-Format statt Plain-SQL: 16 MB statt 37 MB (Stand 09/2026), erlaubt selektives
    Wiederherstellen einzelner Tabellen und laesst sich ohne Einspielen pruefen.

.PARAMETER BackupDir
    Zielordner. Standard: C:\Backups\foerderdaten

.PARAMETER AufbewahrungTage
    Alter, ab dem Backups geloescht werden. Standard: 30. 0 schaltet das Aufraeumen ab.

.PARAMETER Container
    Name des PostgreSQL-Containers. Standard: foerder_postgres

.PARAMETER Datenbanken
    Welche Datenbanken gesichert werden. Standard: alle drei der Instanz.

    `foerderdb` allein reicht nicht: Im selben Container liegen `n8n` (12 Workflows, Stand
    09/2026) und `metabase` (1 Dashboard, 39 Fragen). Die n8n-Workflows sind zwar zusaetzlich
    als JSON in `n8n_workflows/` versioniert, die Metabase-Auswertungen dagegen nirgends -
    sie existieren nur in dieser Datenbank.

.EXAMPLE
    .\scripts\backup_db.ps1
    .\scripts\backup_db.ps1 -BackupDir "E:\Backups" -AufbewahrungTage 14
    .\scripts\backup_db.ps1 -Datenbanken foerderdb

.PARAMETER StartWartezeitSek
    Wie lange das Skript auf Docker bzw. einen gesunden Container wartet. Standard: 180.

.PARAMETER OhneBenachrichtigung
    Keine Windows-Benachrichtigung bei Fehlschlag (z. B. fuer Tests).

.NOTES
    Exit 0 = alle Backups geschrieben und geprueft. Exit 1 = mindestens eines fehlgeschlagen;
    in dem Fall wird NICHTS geloescht und eine Windows-Benachrichtigung erscheint (D-26).
    Die geplante Aufgabe laeuft unter dem angemeldeten Benutzer (Interactive) - nur dann kann
    die Benachrichtigung erscheinen. Verpasste Laeufe holt sie nach (StartWhenAvailable).
    Wiederherstellung siehe documentation/betriebshandbuch.md Abschnitt 6.
#>
[CmdletBinding()]
param(
    [string]$BackupDir = "C:\Backups\foerderdaten",
    [int]$AufbewahrungTage = 30,
    [string]$Container = "foerder_postgres",
    [string]$DbUser = "foerder",
    [string[]]$Datenbanken = @("foerderdb", "n8n", "metabase"),
    [int]$StartWartezeitSek = 180,
    [switch]$OhneBenachrichtigung
)

$ErrorActionPreference = "Stop"

$zeitstempel = Get-Date -Format "yyyyMMdd_HHmmss"
$logPfad     = Join-Path $BackupDir "backup.log"

# Mindestzahl Tabellen je Datenbank - eine Plausibilitaetsschranke gegen halbe Dumps.
$MindestTabellen = @{ "foerderdb" = 10; "n8n" = 5; "metabase" = 20 }

function Write-Log {
    param([string]$Stufe, [string]$Text)
    $zeile = "{0} [{1}] {2}" -f (Get-Date -Format "yyyy-MM-dd HH:mm:ss"), $Stufe, $Text
    Write-Output $zeile
    if (Test-Path $BackupDir) {
        Add-Content -Path $logPfad -Value $zeile -Encoding utf8
    }
}

function Show-Fehlermeldung {
    # D-26: Ein Fehlschlag stand bisher nur im Log - zwei Wochen ohne Backup fielen niemandem auf.
    param([string]$Text)
    if ($OhneBenachrichtigung) { return }
    $titel = "Foerderdaten: Datenbank-Backup fehlgeschlagen"
    try {
        [Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType = WindowsRuntime] | Out-Null
        [Windows.Data.Xml.Dom.XmlDocument, Windows.Data.Xml.Dom.XmlDocument, ContentType = WindowsRuntime] | Out-Null
        $t1 = [Security.SecurityElement]::Escape($titel)
        $t2 = [Security.SecurityElement]::Escape($Text)
        $t3 = [Security.SecurityElement]::Escape("Log: $logPfad")
        # scenario='reminder': bleibt stehen, bis sie weggeklickt wird - ein Backup-Fehler soll
        # nicht nach fuenf Sekunden unbemerkt im Infocenter verschwinden.
        $xml = New-Object Windows.Data.Xml.Dom.XmlDocument
        $xml.LoadXml("<toast scenario='reminder'><visual><binding template='ToastGeneric'>" +
                     "<text>$t1</text><text>$t2</text><text>$t3</text></binding></visual>" +
                     "<actions><action content='OK' arguments='ok' activationType='system'/></actions></toast>")
        # App-ID der Windows PowerShell - ohne registrierte ID zeigt Windows keine Benachrichtigung
        $appId = "{1AC14E77-02E7-4E5D-B744-2EB1AE5198B7}\WindowsPowerShell\v1.0\powershell.exe"
        [Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier($appId).Show(
            [Windows.UI.Notifications.ToastNotification]::new($xml))
    } catch {
        Write-Log "WARN" "Windows-Benachrichtigung nicht moeglich ($($_.Exception.Message)) - Ersatz per msg.exe"
        try { & msg.exe $env:USERNAME "$titel`n$Text" } catch { Write-Log "WARN" "Auch msg.exe fehlgeschlagen." }
    }
}

function Wait-Bedingung {
    param([scriptblock]$Bedingung, [int]$Sekunden)
    $ende = (Get-Date).AddSeconds($Sekunden)
    while ((Get-Date) -lt $ende) {
        if (& $Bedingung) { return $true }
        Start-Sleep -Seconds 5
    }
    return (& $Bedingung)
}

function Test-DockerLaeuft {
    docker info *> $null
    return ($LASTEXITCODE -eq 0)
}

function Test-ContainerGesund {
    $status = docker inspect -f "{{.State.Health.Status}}" $Container 2>$null
    return ($LASTEXITCODE -eq 0 -and $status -eq "healthy")
}

# ── 1. Vorbedingungen ────────────────────────────────────────────────
if (-not (Test-Path $BackupDir)) {
    New-Item -ItemType Directory -Force -Path $BackupDir | Out-Null
}
Write-Log "INFO" "Backup gestartet -> $BackupDir ($($Datenbanken -join ', '))"

$dockerGestartet = $false
$containerGestartet = $false
$exitCode = 1
$fehlerGrund = $null

try {
    # Docker und Container bei Bedarf selbst starten (D-26). Was das Skript startet, stoppt es
    # danach wieder - der Rechner soll nachts nicht dauerhaft Docker laufen lassen.
    if (-not (Test-DockerLaeuft)) {
        Write-Log "INFO" "Docker laeuft nicht - starte Docker Desktop."
        docker desktop start --timeout $StartWartezeitSek *> $null
        if (-not (Wait-Bedingung { Test-DockerLaeuft } $StartWartezeitSek)) {
            throw "Docker Desktop ist nach $StartWartezeitSek s nicht bereit."
        }
        $dockerGestartet = $true
    }

    $laeuft = docker ps --filter "name=$Container" --filter "status=running" --format "{{.Names}}"
    if ($laeuft -ne $Container) {
        Write-Log "INFO" "Container '$Container' laeuft nicht - starte ihn fuer das Backup."
        docker start $Container | Out-Null
        if ($LASTEXITCODE -ne 0) { throw "Container '$Container' liess sich nicht starten." }
        $containerGestartet = $true
    }
    if (-not (Wait-Bedingung { Test-ContainerGesund } $StartWartezeitSek)) {
        throw "Container '$Container' ist nach $StartWartezeitSek s nicht 'healthy'."
    }

    # ── 2. Je Datenbank: erzeugen, pruefen, herausholen ──────────────────
    $geschrieben = @()
    $fehler = @()

    foreach ($db in $Datenbanken) {
        $dateiname     = "${db}_$zeitstempel.dump"
        $zielPfad      = Join-Path $BackupDir $dateiname
        $containerPfad = "/tmp/$dateiname"

        function Invoke-DbAbbruch {
            param([string]$Grund)
            Write-Log "FEHLER" "[$db] $Grund"
            # Angefangene Datei nicht liegen lassen: sie saehe sonst aus wie ein gueltiges Backup.
            if (Test-Path $zielPfad) { Remove-Item $zielPfad -Force }
            try { docker exec $Container rm -f $containerPfad 2>$null | Out-Null } catch {}
            $script:fehler += $db
        }

        # -Fc: Custom-Format. Der Dump entsteht im Container und wird erst nach der Pruefung
        # herausgeholt - so entsteht auf dem Host nie eine halbfertige Datei.
        docker exec $Container pg_dump -U $DbUser -Fc -f $containerPfad $db
        if ($LASTEXITCODE -ne 0) { Invoke-DbAbbruch "pg_dump fehlgeschlagen (Exit $LASTEXITCODE)."; continue }

        # pg_restore -l liest das Inhaltsverzeichnis. Eine leere, abgeschnittene oder
        # beschaedigte Datei scheitert hier - ohne dass etwas eingespielt werden muss.
        $toc = docker exec $Container pg_restore -l $containerPfad
        if ($LASTEXITCODE -ne 0) { Invoke-DbAbbruch "Dump nicht lesbar (pg_restore -l)."; continue }

        $tabellen = ($toc | Select-String -Pattern "TABLE DATA" -SimpleMatch).Count
        $mindest = $MindestTabellen[$db]
        if (-not $mindest) { $mindest = 1 }
        if ($tabellen -lt $mindest) {
            Invoke-DbAbbruch "Nur $tabellen Tabellen im Dump - erwartet mindestens $mindest."
            continue
        }

        docker cp "${Container}:$containerPfad" $zielPfad
        if ($LASTEXITCODE -ne 0) { Invoke-DbAbbruch "docker cp fehlgeschlagen."; continue }
        docker exec $Container rm -f $containerPfad | Out-Null

        if (-not (Test-Path $zielPfad)) { Invoke-DbAbbruch "Zieldatei wurde nicht angelegt."; continue }
        $groesseMB = [math]::Round((Get-Item $zielPfad).Length / 1MB, 2)
        if ((Get-Item $zielPfad).Length -lt 100KB) {
            Invoke-DbAbbruch "Backup ist nur $groesseMB MB gross - das ist zu klein."
            continue
        }

        Write-Log "OK" "[$db] $dateiname ($groesseMB MB, $tabellen Tabellen)"
        $geschrieben += $db
    }

    # ── 3. Aufraeumen - nur wenn ALLE Datenbanken gesichert wurden ───────
    # Solange auch nur eine fehlschlaegt, bleiben alte Backups stehen. Lieber Platz
    # verbrauchen als den letzten guten Stand loeschen.
    if ($fehler.Count -gt 0) {
        throw "Fehlgeschlagen: $($fehler -join ', ') - alte Backups wurden NICHT geloescht."
    }

    if ($AufbewahrungTage -gt 0) {
        $grenze = (Get-Date).AddDays(-$AufbewahrungTage)
        $alte = Get-ChildItem -Path $BackupDir -Filter "*.dump" |
                Where-Object { $_.LastWriteTime -lt $grenze }
        foreach ($datei in $alte) {
            Remove-Item $datei.FullName -Force
            Write-Log "INFO" "Geloescht (aelter als $AufbewahrungTage Tage): $($datei.Name)"
        }
    }

    $bestand = @(Get-ChildItem -Path $BackupDir -Filter "*.dump")
    $belegtMB = [math]::Round((($bestand | Measure-Object -Property Length -Sum).Sum) / 1MB, 1)
    Write-Log "OK" "Fertig. $($geschrieben.Count) Datenbank(en) gesichert, $($bestand.Count) Datei(en) im Ordner, $belegtMB MB belegt."
    $exitCode = 0
}
catch {
    $fehlerGrund = $_.Exception.Message
    Write-Log "FEHLER" "$fehlerGrund Abbruch, nichts geloescht."
}
finally {
    # ── 4. Vorherigen Zustand wiederherstellen ───────────────────────
    if ($containerGestartet) {
        docker stop $Container | Out-Null
        if ($LASTEXITCODE -eq 0) { Write-Log "INFO" "Container '$Container' wieder gestoppt." }
        else { Write-Log "WARN" "Container '$Container' liess sich nicht stoppen." }
    }
    if ($dockerGestartet) {
        docker desktop stop --timeout $StartWartezeitSek *> $null
        if ($LASTEXITCODE -eq 0) { Write-Log "INFO" "Docker Desktop wieder beendet." }
        else { Write-Log "WARN" "Docker Desktop liess sich nicht beenden." }
    }
}

if ($exitCode -ne 0) {
    Show-Fehlermeldung $fehlerGrund
}
exit $exitCode
