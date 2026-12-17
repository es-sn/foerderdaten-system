# Betriebshandbuch — KI-gestütztes Förderdaten-System

**Stand:** 2026-11-18 · **Zielgruppe:** Systemadministration / technisch verantwortliche Person

> **Laufender Betrieb + Fehlersuche.** Für die **Erstinstallation / Neuaufsetzen** siehe `../SETUP.md`,
> für **Architektur-Regeln** `../CLAUDE.md`.

---

## Inhaltsverzeichnis

1. [Systemübersicht](#1-systemübersicht)
2. [Tägliche Betriebsaufgaben](#2-tägliche-betriebsaufgaben)
3. [Crawler neu starten](#3-crawler-neu-starten)
4. [KI-Pipeline manuell ausführen](#4-ki-pipeline-manuell-ausführen)
5. [Ollama-Modelle aktualisieren](#5-ollama-modelle-aktualisieren)
6. [Datenbankbackup und -wiederherstellung](#6-datenbankbackup-und--wiederherstellung)
7. [Häufige Probleme und Lösungen](#7-häufige-probleme-und-lösungen)
8. [Container-Verwaltung](#8-container-verwaltung)
9. [Schema-Änderungen (Alembic)](#9-schema-änderungen-alembic)
10. [Sicherheit und Zugangsdaten](#10-sicherheit-und-zugangsdaten)
11. [Monitoring und Logs](#11-monitoring-und-logs)
12. [Kuratierter Kern pflegen](#12-kuratierter-kern-pflegen)
13. [Claude-API: Kosten und Ausfall](#13-claude-api-kosten-und-ausfall)
14. [Matching-Qualität messen (Gold-Set)](#14-matching-qualität-messen-gold-set)
15. [Markdown als PDF](#15-markdown-als-pdf)

---

## 1. Systemübersicht

### Dienste und Ports

| Container          | Dienst                | Lokale URL              | Zweck                                                                                  |
|--------------------|-----------------------|-------------------------|----------------------------------------------------------------------------------------|
| `foerder_postgres` | PostgreSQL 16         | `localhost:5432`        | Hauptdatenbank (Förderprogramme, Embeddings)                                           |
| `foerder_ollama`   | Ollama                | `localhost:11434`       | Generativ-Modelle (Vorfilter, Vorqualifizierung, Extraktion)                           |
| `foerder_bge`      | bge-service (BGE-M3)  | `localhost:8002`        | Embeddings dense (1024) + sparse                                                       |
| `foerder_backend`  | FastAPI (Port 8000)   | `http://localhost:8000` | REST-API für Frontend und n8n (Alert-Lauf)                                             |
| `foerder_worker`   | Worker (Port 8001)    | `http://localhost:8001` | n8n-Trigger für Crawler und KI-Pipeline                                                |
| `foerder_n8n`      | n8n                   | `http://localhost:5678` | Cron-Scheduler + Eingabeformulare                                                      |
| `foerder_metabase` | Metabase              | `http://localhost:3000` | Analytische Dashboards                                                                 |
| — (kein Container) | React-Frontend (Vite) | `http://localhost:5173` | Primäre Oberfläche der Beraterinnen; `cd frontend; npm run dev`, Proxy auf das Backend |

⚠️ **Arbeitsspeicher auf dem Entwicklungsrechner (E-09):** Ohne `%USERPROFILE%\.wslconfig`
bekommt die Docker-VM nur die Hälfte des RAM (hier 7,6 GB). Das reicht nicht für `qwen2.5:7b`
(4,5 GB) neben llama, bge und Metabase — Ollama meldet dann „Load failed", und Extraktion wie
Suchprofil-Ableitung fallen **still** auf Claude zurück. Abhilfe: `.wslconfig` mit
`[wsl2]` / `memory=10GB` anlegen, `wsl --shutdown`, Docker Desktop neu starten. **Seit 2026-09-21
eingerichtet** — damit passen alle Dienste und beide Modelle gleichzeitig, aber knapp (~250 MB frei,
~1 GB Swap). Für zusätzliche Modelle (z. B. Cross-Encoder, B-23) Metabase vorher anhalten
(`docker stop foerder_metabase`).

### Datenhaltung

Alle Daten liegen in Docker-Volumes — sie überleben `docker compose down`:

| Volume                  | Inhalt                                           | Kritikalität |
|-------------------------|--------------------------------------------------|--------------|
| `foerder_pg_data`       | Alle Förderprogramme, Organisationen, Embeddings | **KRITISCH** |
| `foerder_ollama_data`   | Heruntergeladene KI-Modelle (~10 GB)             | Mittel       |
| `foerder_n8n_data`      | n8n-Konfiguration + Encryption Key               | **KRITISCH** |
| `foerder_metabase_data` | Metabase-Konfiguration + Dashboards              | Hoch         |

### Wöchentlicher Automatik-Ablauf (n8n)

```
täglich 01:00  daily_antragsstatus → abgelaufene Fristen auf „geschlossen" (D-23)
Mo 02:00       weekly_pipeline     → Crawler + KI-Pipeline (Stufe 1–3)
Mo 06:00       weekly_alerts       → Alert-Engine → E-Mails an Beraterinnen
```

> **Aktivierung auf dem Server (Stand 2026-11-18):** `daily_antragsstatus` sofort (keine KI, keine
> Kosten). `weekly_pipeline` erst nach Erstbefüllung und Laufzeitmessung (C-31), weil jeder Lauf den
> kostenpflichtigen Claude-Fallback auslösen kann. `weekly_alerts` erst mit gültigem Mail-Schlüssel
> (C-07): Er rechnet je aktivem Suchprofil ein volles Matching mit Claude. Die vier `manual_*`
> sind Startknöpfe (Gesamtlauf, Crawler, Extraktion, Embedding) und brauchen keine Aktivierung.
> Prüfen: `docker exec foerder_n8n n8n list:workflow --active=true`.
>
> **Crawl-Turnus (D-14, Stand 2026-11-19):** `weekly_pipeline` crawlt alle Quellen wöchentlich; einen
> Turnus je Quelle gibt es nicht (`quellen.crawl_intervall` ist ungenutzt, Empfehlung 11 in der Systembeschreibung). Wie alt
> der Bestand je Quelle ist, zeigt die Metabase-Frage „Prüfalter je Quelle“ (Sammlung „Foerderdaten —
> Betrieb“, View `v_pruefalter_je_quelle`); im Frontend markiert ein Badge Angaben, die älter als 60 Tage
> sind. Bleibt eine aktive Quelle trotz Wochenlauf alt, ist ihr Crawler ausgefallen (E-02).
>
> **Zeitpläne feuern auf dem GEX45 (E-08, Stand 2026-11-21):** n8n holt verpasste Termine nicht
> nach, darum liefen sie auf dem Laptop nie. Auf dem Server lief der Statuslauf D-23 am 2026-11-21 um
> 01:00 erstmals planmäßig. Ob die Läufe kommen, zeigt `execution_entity`, nicht `list:workflow`:
>
> ```
> docker exec -i foerder_postgres psql -U foerder -d n8n -c 'select w.name, e.mode, e.status, e."startedAt" from execution_entity e left join workflow_entity w on w.id = e."workflowId" order by e."startedAt" desc limit 5;'
> ```
>
> Die Alert-Mails bleiben aus, bis ein Mail-Anbieter gewählt ist (C-07).

**Exporte gegen n8n prüfen (D-05, nach jeder Workflow-Änderung in der Oberfläche):**

```powershell
docker exec foerder_n8n sh -c "rm -rf /tmp/wfexp && mkdir /tmp/wfexp && n8n export:workflow --all --separate --output=/tmp/wfexp"
docker cp foerder_n8n:/tmp/wfexp/. <Zielordner>
```

Danach Knoten, Parameter und Verbindungen gegen `n8n_workflows/` vergleichen. Die DB-Fassung lässt
Standardwerte weg (`weeksInterval: 1`, `specifyBody: keypair`), das ist kein Unterschied.

---

## 2. Tägliche Betriebsaufgaben

### Dienste prüfen

```powershell
# Alle Container-Zustände anzeigen
docker compose ps

# Erwartetes Ergebnis:
# foerder_backend    running
# foerder_bge        running
# foerder_metabase   running (healthy)
# foerder_n8n        running
# foerder_ollama     running
# foerder_postgres   running (healthy)
# foerder_worker     running
```

### n8n-Workflow-Ausführungen prüfen

1. `http://localhost:5678` öffnen
2. → **Executions** (linke Leiste)
3. Letzte Ausführungen prüfen: grün = Erfolg, rot = Fehler
4. Bei Fehlern: auf die rote Ausführung klicken → Fehlerdetails lesen

---

## 3. Crawler neu starten

### Option A — Via n8n (empfohlen für Einzelquellen)

1. `http://localhost:5678` öffnen
2. Workflow **Manual: Crawler** öffnen
3. → **Execute** klicken
4. Logs verfolgen: `docker compose logs -f worker`

### Option B — Via Worker-Endpunkt (für alle Quellen)

```powershell
# Alle registrierten Quellen crawlen
Invoke-RestMethod -Method POST "http://localhost:8001/pipeline/crawler?source=all"

# Nur eine Quelle
Invoke-RestMethod -Method POST "http://localhost:8001/pipeline/crawler?source=dsee"

# Logs live verfolgen
docker compose logs -f worker
```

### Option C — Direkt via Python (Entwicklung)

```powershell
.\.venv\Scripts\Activate.ps1

# Alle verfügbaren Quellen auflisten
python -m crawler.run --list

# Eine Quelle crawlen
python -m crawler.run --source dsee

# Ohne DB-Schreibvorgänge (Testlauf)
python -m crawler.run --source dsee --dry-run
```

### Was passiert beim Crawl?

| Situation                                                                      | Aktion                                                                                                                                        |
|--------------------------------------------------------------------------------|-----------------------------------------------------------------------------------------------------------------------------------------------|
| URL neu                                                                        | INSERT — neues Programm anlegen                                                                                                               |
| URL bekannt, Inhalt unverändert                                                | SKIP — `url_aktiv = True` bestätigen                                                                                                          |
| URL bekannt, Inhalt geändert                                                   | UPDATE — KI-Felder zurücksetzen → KI neu verarbeiten                                                                                          |
| URL nicht mehr vorhanden                                                       | `url_aktiv = False` setzen                                                                                                                    |
| URL gehört einem manuell gepflegten/kuratierten Datensatz (`manuell_gepflegt`) | SKIP — nie überschreiben                                                                                                                      |
| URL gehört einer **anderen** Quelle (D-24)                                     | liegt die URL auf der Domain der crawlenden Quelle: Datensatz wechselt zu ihr (Ursprungsquelle gewinnt); sonst SKIP + Warnung „URL-Kollision" |

Zu Beginn jedes Crawls setzt `schliesse_abgelaufene()` alle Programme mit abgelaufener Frist auf
`geschlossen` (D-23) — unabhängig davon, ob n8n den täglichen Statuslauf geschafft hat.

**Regionaler Zuschnitt (seit 2026-11-17):**

- **Regel:** Nach jedem Crawl bleiben nur Programme mit Region Sachsen, bundesweit, europaweit,
  weltweit oder leerer (unbekannter) Region (`regionen_zugelassen` in `crawler/config.py`).
- **Log:** Es zeigt je Quelle `… Datensätze außerhalb von … ausgefiltert`.
- **Bestand:** Bereits gespeicherte Programme anderer Länder werden beim nächsten Crawl der Quelle
  `url_aktiv = false`.
- **Erweitern:** Wer ein weiteres Land aufnehmen will, ergänzt die Liste. Bei DSEE und
  Engagementpreis gehören zusätzlich `dsee_region_ids` bzw. `dep_region_ids` dazu.

Nach einem Crawl mit neuen/geänderten Programmen muss die KI-Pipeline manuell
oder via n8n ausgeführt werden (siehe Abschnitt 4).

---

## 4. KI-Pipeline manuell ausführen

Die KI-Pipeline besteht aus drei Stufen. Im Normalbetrieb läuft sie automatisch
via n8n nach dem Crawler.

### Alle drei Stufen (normal)

```powershell
# Via Worker-Endpunkt (empfohlen)
Invoke-RestMethod -Method POST "http://localhost:8001/pipeline/ki"

# Oder direkt via Python (Entwicklung)
.\.venv\Scripts\Activate.ps1
python -m ki_pipeline.run --stufe 1   # Vorfilter
python -m ki_pipeline.run --stufe 2   # Extraktion
python -m ki_pipeline.run --stufe 3   # Embedding
```

Seit 2026-09-21 (B-22) bekommt **jedes** aktive Programm ein Embedding, auch vom Vorfilter
verworfene — der Vorfilter steuert nur noch, ob Stufe 2 (Extraktion) läuft. Im Matching zählen
verworfene Programme ohne Claude-Urteil nur halb.

### Nur einzelne Stufen

```powershell
# Stufe 2 — Extraktion neu (z.B. nach Claude-API-Key-Aktivierung)
Invoke-RestMethod -Method POST "http://localhost:8001/pipeline/ki/2"

# Stufe 3 — Embeddings neu berechnen
Invoke-RestMethod -Method POST "http://localhost:8001/pipeline/ki/3"
```

### Stufe 2b — Trägerseiten nachcrawlen (C-06, bei Bedarf)

Für Programme mit `konfidenz_score < 0.70`, die eine Trägerseite in
`begleitdokumente.traeger_webseite` führen (praktisch nur DSEE): Seite holen, Text an die
Beschreibung hängen, **qwen** neu extrahieren. Kein Claude, also kostenlos. Übernommen werden nur
leere Felder und nur bei besserem Ergebnis; `beschreibung` bleibt unverändert.

```powershell
python -m ki_pipeline.stufe2b_nachcrawl --limit 3 --dry-run   # erst ansehen
python -m ki_pipeline.stufe2b_nachcrawl                       # dann schreiben
python -m ki_pipeline.run --stufe 3                           # danach Embeddings nachziehen
```

Rund **4 Minuten je Programm** auf dem Laptop (CPU). Jeder Datensatz wird einzeln committet, ein
Abbruch kostet also nur das laufende Programm. Was schon gelaufen ist, steht in
`begleitdokumente.stufe2b` und wird nicht erneut geholt.

### Stufe 2c — Originalseiten holen (D-19, läuft ohne KI)

Holt für sichtbare Programme mit dünner Beschreibung (< 800 Zeichen) die Seite hinter
`quellen_url` und legt den gesäuberten Text in `seitentext` ab. Kein Sprachmodell, rund
2 Sekunden je Seite. PDFs, Videoplattformen und bloße Domainwurzeln werden vorab aussortiert,
`robots.txt` wird beachtet.

```powershell
python -m ki_pipeline.stufe2c_originalseite --limit 10 --dry-run
python -m ki_pipeline.stufe2c_originalseite
```

⚠️ **Der Seitentext geht derzeit NICHT ins Embedding.** Die bestandsweite Messung vom 2026-09-23
hat das Ranking verschlechtert (interne Auswertung zu D-19, nicht veröffentlicht), darum steht
`embedding_quelle` in `ki_pipeline/config.py` auf `nur_beschreibung`. Wer das umstellt, muss
danach **alle** betroffenen Embeddings neu rechnen:

```sql
UPDATE foerderprogramme SET beschreibung_embedding = NULL, beschreibung_sparse = NULL
WHERE seitentext IS NOT NULL AND url_aktiv AND ersetzt_durch IS NULL;
```

Dann `python -m ki_pipeline.run --stufe 3` — rund 6 Sekunden je Programm, für 672 Programme also
gut eine Stunde. Solange dieser Lauf nicht durch ist, fehlen den betroffenen Programmen die
Embeddings und sie fallen aus der Vektorsuche. Auf dem Laptop hilft es, Ollama vorher zu stoppen.

### Themenfelder aus Seitentexten ergänzen (D-19, GPU-Server)

Füllt Themenfeld-Lücken aus den Seitentexten der Stufe 2c — qwen, kostenlos, aber **3–5 Minuten je
Programm auf der CPU**. Deshalb portionsweise und vorrangig für Sachsen; der Lauf über den ganzen
Bestand (264 Programme mit höchstens einem Themenfeld) gehört auf den GPU-Server.

```powershell
python -m scripts.themenfelder_aus_seitentext --region Sachsen            # Probelauf
python -m scripts.themenfelder_aus_seitentext --region Sachsen --apply
python -m ki_pipeline.run --stufe 3                                       # Embeddings nachziehen
```

Gefundene Werte werden mit den vorhandenen vereinigt, nie ersetzt; Änderungen stehen in
`ki_herkunft.themenfelder`.

### konfidenz_score nachrechnen (C-18, nach Korrekturläufen)

`konfidenz_score` entsteht in der Extraktion und veraltet, sobald Felder anderswo geändert werden (Crawler,
`antragsstatus`-Regel, Normierungen, Korrekturen). Nach solchen Eingriffen nachrechnen:

**Im Normalbetrieb passiert das automatisch:** Der Worker hängt das Nachrechnen an jeden Lauf von
`/pipeline/ki` und `/pipeline/full` an (Logzeile „konfidenz_score nachrechnen abgeschlossen"). Von
Hand nötig ist es nur nach Korrekturen, die an der Pipeline vorbei in die DB schreiben:

```powershell
python -m scripts.konfidenz_nachrechnen           # Probelauf, schreibt nichts
python -m scripts.konfidenz_nachrechnen --apply   # schreiben
```

Kuratierte Datensätze bleiben unberührt. Vorher ein Backup ziehen (Abschnitt 6).

### Einzel-Programm zurücksetzen (z.B. nach Fehlklassifikation)

```sql
-- Im psql oder DBeaver ausführen:
-- 1. Vorfilter zurücksetzen (Programm wird bei Stufe 1 neu klassifiziert)
UPDATE foerderprogramme SET vorfilter_relevant = NULL WHERE id = '<uuid>';

-- 2. KI-Felder zurücksetzen (Programm wird bei Stufe 2+3 neu verarbeitet)
UPDATE foerderprogramme
SET konfidenz_score = NULL,
    beschreibung_embedding = NULL,
    foerderarten = '{}',
    antragsstatus = 'unbekannt'
WHERE id = '<uuid>';
```

Danach die jeweiligen Stufen erneut ausführen.

### Programme mit niedrigem Konfidenz-Score erneut verarbeiten

War Claude ausgefallen (Abschnitt 13), sind Programme mit `konfidenz_score < 0.70` ohne
Fallback geblieben. Danach neu extrahieren:

```sql
-- Betroffene Programme identifizieren
SELECT id, name, konfidenz_score FROM foerderprogramme
WHERE konfidenz_score < 0.70 AND vorfilter_relevant = true
ORDER BY konfidenz_score;

-- KI-Felder zurücksetzen → Stufe 2 verarbeitet sie beim nächsten Lauf neu
UPDATE foerderprogramme
SET konfidenz_score = NULL, beschreibung_embedding = NULL
WHERE konfidenz_score < 0.70 AND vorfilter_relevant = true;
```

Dann: `python -m ki_pipeline.run --stufe 2` und danach `--stufe 3`.

---

## 5. Ollama-Modelle aktualisieren

### Aktuell geladene Modelle prüfen

```powershell
docker exec foerder_ollama ollama list
```

Erwartete Ausgabe:

```
NAME                    ID              SIZE
llama3.2:3b             ...             2.0 GB   # Vorfilter + KI-Vorqualifizierung
qwen2.5:7b              ...             4.7 GB   # Extraktion
```

> **Hinweis:** Embeddings laufen **nicht** mehr über Ollama, sondern über den separaten
> `bge-service` (Container `foerder_bge`, Modell **bge-m3**, 1024-dim). In `ollama list`
> taucht daher **kein** Embedding-Modell auf (Wechsel weg von nomic-embed-text am 2026-06-07).

### Modell aktualisieren

```powershell
# Neueste Version der Ollama-Modelle herunterladen
docker exec foerder_ollama ollama pull llama3.2:3b
docker exec foerder_ollama ollama pull qwen2.5:7b
```

Das Embedding-Modell **bge-m3** liegt im `bge-service` (Image-COPY, kein Ollama-Pull). Nach einer
Änderung am bge-service: `docker compose build bge` + `docker compose up -d --force-recreate bge`.

> **WARNUNG:** Nach einem Embedding-Modell-Update (bge-m3 im bge-service) müssen
> alle Embeddings neu berechnet werden, da eine neue Modellversion andere Vektoren erzeugt:
>
> ```sql
> UPDATE foerderprogramme SET beschreibung_embedding = NULL, beschreibung_sparse = NULL;
> UPDATE suchprofile SET freitext_embedding = NULL, freitext_sparse = NULL;
> ```
> Dann: `python -m ki_pipeline.run --stufe 3`

### Alternatives Extraktionsmodell

Die verbindliche Modellzuordnung steht in `CLAUDE.md`. Zwei Wechsel sind geprüft und bewusst
zurückgestellt (Recherche 2026-06-08, vom Nutzer auf „am Schluss" vertagt):

**Vorfilter (Stufe 1) bleibt `llama3.2:3b`.** Die Aufgabe ist absichtlich fehlertolerant („im Zweifel relevant",
Fail-Open bei Fehlern), ein besseres Modell verbessert nur Grenzfälle.
Wechseln erst bei einem Auslöser: gehäufte JSON-Fehler im Vorfilter-Log, belegte Falschnegative (vgl. B-10) oder ohnehin
geplanter Umbau. Zielmodell dann **`qwen3.5:4b`** (3,4 GB, bestes
Deutsch) — ⚠️ Hybrid-Thinking-Modell, der Aufruf braucht `"think": false`, sonst bricht
`"format": "json"`. Alternative `gemma3:4b`.

**Extraktion (Stufe 2): A/B-Test gegen `qwen2.5:7b` offen.** Kennzahl ist die **Fallback-Quote**
(Anteil mit Claude-Fallback bei Konfidenz < 0,70): gemessen 2026-06-10/11 **~41 %** (339 von 824,
~2 USD), vor allem bei dünn beschriebenen Preisen und Aggregator-Einträgen. Kandidaten, alle
drop-in über `extraktion_model` (`ki_pipeline/config.py`):

| Modell               | Einschätzung                                                                         |
|----------------------|--------------------------------------------------------------------------------------|
| `qwen3:8b`           | geringstes Risiko, gleiche Familie; ⚠️ `"think": false` nötig                        |
| `gemma4:12b`         | Structured Output nativ, größtes Potenzial, ~8–9 GB                                  |
| `mistral-nemo` (12B) | effizient bei Deutsch, ~7 GB                                                         |
| verworfen            | Mistral Small 3.2 (24B, sprengt den Parallelbetrieb), `em_german_mistral` (veraltet) |

Testaufbau (noch nicht gebaut): dieselben ~30 Rohdatensätze durch Baseline und Kandidaten,
Vergleich von Konfidenz, Fallback-Quote und Feldvollständigkeit. Sinnvoll erst auf dem GPU-Server
— auf dem Entwicklungsrechner passt schon `qwen2.5:7b` nur knapp in den Speicher (E-09).
Zweiter Hebel ohne Modellwechsel: `konfidenz_schwellwert` senken.

---

## 6. Datenbankbackup und -wiederherstellung

Eingerichtet am 2026-09-09 (Issue D-01). Skript: **`scripts/backup_db.ps1`**.

### Was gesichert wird

Alle drei Datenbanken der Instanz — `foerderdb` reicht nicht:

| Datenbank   | Inhalt                                                 | sonst noch gesichert?                        |
|-------------|--------------------------------------------------------|----------------------------------------------|
| `foerderdb` | Förderprogramme, Anfragen, Suchprofile, Matching-Läufe | nein                                         |
| `n8n`       | 12 Workflows samt Ausführungshistorie                  | Workflows als JSON in `n8n_workflows/` (Git) |
| `metabase`  | 1 Dashboard, 39 Fragen                                 | **nein — existiert nur hier**                |

Format ist `pg_dump -Fc` (Custom): 22 MB statt 50 MB als Plain-SQL, erlaubt selektives
Wiederherstellen einzelner Tabellen und lässt sich ohne Einspielen prüfen.

### Tägliches Backup (automatisch)

> **Stand 2026-12-10: abgeschaltet** (E-24). Die geplante Aufgabe ist deaktiviert; in `C:\Backups\foerderdaten`
> liegen nur noch die Dumps vom 10.12.2026. Ohne laufende Aufgabe räumt niemand mehr auf — die Dateien enthalten
> personenbezogene Daten und werden mit der Arbeitskopie zum vom Vorstand festgelegten Termin gelöscht.

Geplante Aufgabe **„Foerderdaten DB-Backup"**, täglich 03:00 Uhr, Ziel `C:\Backups\foerderdaten`,
Aufbewahrung 30 Tage (~660 MB). Protokoll: `C:\Backups\foerderdaten\backup.log`.

```powershell
# Status und letzter Lauf (0 = Erfolg)
Get-ScheduledTaskInfo -TaskName "Foerderdaten DB-Backup" |
    Select-Object LastRunTime, LastTaskResult, NextRunTime
Get-Content "C:\Backups\foerderdaten\backup.log" -Tail 10
```

⚠️ Die Aufgabe läuft unter dem angemeldeten Benutzer (kein Admin nötig). Ist der Rechner um
03:00 aus oder niemand angemeldet, holt `-StartWhenAvailable` den Lauf beim nächsten Start nach —
aber nur einmal. **Auf dem späteren Server gehört das in einen Cron-Job als Dienst.**

**Seit 2026-10-20 (D-26):**

- **Docker und Container starten selbst:** Läuft der Postgres-Container nicht, startet das
  Skript ihn, wartet auf „healthy“ (höchstens 180 s, `-StartWartezeitSek`) und stoppt ihn nach
  dem Backup wieder. Läuft Docker Desktop nicht, startet es auch das (`docker desktop start`)
  und beendet es danach. Der vorherige Zustand wird auch bei einem Fehlschlag wiederhergestellt.
  Vorher brach das Skript in diesem Fall ab; vom 07. bis 19.10.2026 entstand so kein einziges
  Backup.
- **Fehlschlag zeigt eine Windows-Benachrichtigung:** Sie bleibt stehen, bis sie weggeklickt
  wird. Ist die Benachrichtigung nicht möglich, erscheint ersatzweise ein `msg`-Fenster. Für Tests
  schaltet `-OhneBenachrichtigung` sie ab.
- **Plausibilitätsgrenze:** `foerderdb` hat seit E-13 nur noch 11 Tabellen im Dump, die Grenze
  steht auf 10. Fällt eine weitere Tabelle weg, `$MindestTabellen` im Skript anpassen.

### Manuelles Backup

```powershell
.\scripts\backup_db.ps1                                    # alle drei, Standardpfad
.\scripts\backup_db.ps1 -BackupDir "E:\Backups"            # anderes Ziel
.\scripts\backup_db.ps1 -Datenbanken foerderdb             # nur die Fachdatenbank
.\scripts\backup_db.ps1 -AufbewahrungTage 0                # nichts löschen
.\scripts\backup_db.ps1 -BackupDir $env:TEMP\t -OhneBenachrichtigung   # Testlauf ohne Meldung
```

Das Skript bricht ab (Exit 1) und **löscht dann nichts**, wenn der Container nicht läuft, `pg_dump`
scheitert, der Dump nicht lesbar ist oder zu wenige Tabellen enthält. Das ist Absicht: Ein stumm
fehlschlagendes Backup, das nebenbei die letzten guten Stände wegräumt, ist schlimmer als gar keins.

### Wiederherstellung (Disaster Recovery)

```powershell
# WARNUNG: Löscht alle aktuellen Daten!
$dump = "C:\Backups\foerderdaten\foerderdb_20260909_030000.dump"

# 1. Dump in den Container kopieren
docker cp $dump foerder_postgres:/tmp/restore.dump

# 2. Bestehende DB leeren (pgvector bleibt als Extension erhalten)
docker exec foerder_postgres psql -U foerder -d foerderdb `
  -c "DROP SCHEMA public CASCADE; CREATE SCHEMA public;"

# 3. Einspielen
docker exec foerder_postgres pg_restore -U foerder -d foerderdb --no-owner /tmp/restore.dump

# 4. Prüfen
docker exec foerder_postgres psql -U foerder -d foerderdb `
  -c "select count(*) from foerderprogramme;"
docker exec foerder_worker python -m alembic current
```

Für `n8n` und `metabase` dieselben Schritte mit der jeweiligen Dump-Datei und `-d n8n` bzw.
`-d metabase`; danach den betroffenen Container neu starten.

### Wiederherstellung testen, ohne etwas zu zerstören

Ein Backup, das nie zurückgespielt wurde, ist kein Backup. Der Test läuft gegen eine
Wegwerf-Datenbank und lässt den Produktivstand unberührt:

```powershell
$dump = (Get-ChildItem "C:\Backups\foerderdaten\foerderdb_*.dump" |
         Sort-Object LastWriteTime -Descending | Select-Object -First 1)
docker cp $dump.FullName foerder_postgres:/tmp/verify.dump
docker exec foerder_postgres psql -U foerder -d foerderdb -c "CREATE DATABASE restore_test;"
docker exec foerder_postgres pg_restore -U foerder -d restore_test --no-owner /tmp/verify.dump

# Vergleichen
docker exec foerder_postgres psql -U foerder -d foerderdb    -t -A -c "select count(*) from foerderprogramme;"
docker exec foerder_postgres psql -U foerder -d restore_test -t -A -c "select count(*) from foerderprogramme;"
# Vektoren müssen 1024 Dimensionen haben
docker exec foerder_postgres psql -U foerder -d restore_test -t -A `
  -c "select vector_dims(beschreibung_embedding) from foerderprogramme where beschreibung_embedding is not null limit 1;"

# Aufräumen
docker exec foerder_postgres psql -U foerder -d foerderdb -c "DROP DATABASE restore_test;"
docker exec foerder_postgres rm -f /tmp/verify.dump
```

Zuletzt durchgeführt am **2026-09-09**: 2.183 Programme, 1.955 Embeddings, `vector_dims` = 1024 —
identisch zum Original. Empfehlung: bei jeder Schema-Migration wiederholen.

### n8n-Konfiguration sichern

Die n8n-Workflows werden als JSON in `n8n_workflows/` gespeichert (Git-Backup).
Das Volume `foerder_n8n_data` enthält zusätzlich den Encryption Key und
gespeicherte Credentials (API-Keys für HTTP-Requests).

```powershell
# n8n-Daten-Volume sichern
docker run --rm -v foerder_n8n_data:/data -v C:\Backups:/backup `
  alpine tar czf /backup/n8n_data_backup.tar.gz /data
```

---

## 7. Häufige Probleme und Lösungen

### Problem: Backend startet nicht (JWT_SECRET Fehler)

```
RuntimeError: SICHERHEIT: JWT_SECRET ist nicht gesetzt...
```

**Lösung:** `JWT_SECRET` in `.env` setzen:

```powershell
python -c "import secrets; print(secrets.token_hex(32))"
# Ausgabe in .env als JWT_SECRET=<ausgabe> eintragen
docker compose restart backend
```

### Problem: Ollama antwortet nicht / Timeout

```
httpx.ConnectError: All connection attempts failed
```

**Ursache:** Ollama-Container läuft nicht oder Modell wird noch geladen.

```powershell
# Ollama-Status prüfen
docker compose ps ollama
docker compose logs ollama --tail 20

# Ollama neu starten
docker compose restart ollama

# Prüfen ob Modelle vorhanden sind
docker exec foerder_ollama ollama list
```

### Problem: KI-Pipeline Extraktion langsam / Timeouts

**Ursache:** qwen2.5:7b benötigt ~90–150 s/Programm auf CPU.

```python
# ki_pipeline/config.py — Timeout erhöhen wenn nötig
extraktion_timeout: int = 360  # Sekunden (Standard: 360)
```

### Problem: Viele Programme mit konfidenz_score < 0.70

**Ursache A:** Claude-API-Key nicht gesetzt → Fallback wird übersprungen.

```powershell
# .env prüfen
Select-String -Path .env -Pattern "CLAUDE_API_KEY"
# Wenn leer: Key von console.anthropic.com eintragen, dann:
docker compose restart backend
```

**Ursache B:** qwen2.5:7b Extraktion qualitativ unzureichend — v. a. bei dünn beschriebenen
Preisen/Aggregatoren. Hebel: `konfidenz_schwellwert` in `ki_pipeline/config.py` senken; ein
Extraktions-Modellwechsel ist ein offener A/B-Test (`betriebshandbuch.md` Abschnitt 5).

### Problem: Matching findet keine Treffer

1. Suchprofil-Themenfelder prüfen: stimmen sie mit Programm-Themenfeldern überein?
2. Region prüfen: `region = 'bundesweit'` überspringt den Regions-Filter
3. Stufe 1 (Harter Filter) zu streng?

```sql
-- Stufe 1: Wie viele Programme passieren den harten Filter? (ohne Region/Antragsberechtigte)
SELECT COUNT(*) FROM foerderprogramme
WHERE url_aktiv = true
  AND antragsstatus IN ('offen', 'unbekannt')
  AND (frist IS NULL OR frist >= CURRENT_DATE)
  AND ersetzt_durch IS NULL;          -- von einem kuratierten Datensatz vertreten → ausgeblendet

-- Themenfelder-Überlapp prüfen (Beispiel):
SELECT name, themenfelder FROM foerderprogramme
WHERE 'Sport und Bewegung' = ANY(themenfelder) AND url_aktiv
LIMIT 10;
```

Seit 2026-09-21 (D-09) fasst das Endranking quellenübergreifende Dubletten (Cosine ≥ 0.85)
zusammen: Ein Programm fehlt dann nicht, sondern steht unter einem anderen Treffer als „Auch
gelistet als".

### Problem: KI-Vorprüfung einer Anfrage liefert kein Ergebnis

Befund 2026-07-12: Die Vorqualifizierung (`POST /anfragen/{id}/ki-vorqualifizierung`) ist **synchron**. Ist
`llama3.2:3b` nicht geladen, dauert der erste Aufruf auf der CPU ~77 s (warm:
1 s). Bricht der Client vorher ab, verwirft FastAPI den Request — der Ollama-Aufruf läuft zu Ende,
aber `ki_einschaetzung` wird nie gespeichert. Nichts hängt dauerhaft.

- **llama nach Pipeline-Läufen nicht entladen** (kein `keep_alive: 0`) — die Vorqualifizierung
  hält es mit `keep_alive: -1` absichtlich im Speicher; kalt ist nur der erste Aufruf nach
  Entladen, Ollama-Neustart oder Rechnerstart.
- Abhilfe im Moment: den Aufruf einfach wiederholen, sobald das Modell geladen ist
  (`docker exec foerder_ollama ollama ps`).
- Gilt für jeden synchronen Ollama-Aufruf auf der CPU. Batch-Läufe nie parallel gegen Ollama
  starten (Stalls, 500er), lange Läufe als ein entkoppelter Prozess.
- Offene Lösungswege: Vorwärmen beim Start (A), Client-Timeout ~150 s (B), asynchroner Endpoint
  mit Polling (C, am saubersten bei mehreren Beraterinnen).

### Problem: Suchprofil-Ableitung dauert 2–3 Minuten

Auf dem Entwicklungsrechner normal (B-28, bewusst akzeptiert): `qwen2.5:7b` rechnet auf der
CPU, das Einlesen des Prompts allein dauert kalt 135–157 s. Der Timeout steht auf 300 s (`suchprofil_timeout` in
`api/config.py`). Kommt das Ergebnis deutlich schneller und steht
`ki_quelle` auf dem Claude-Modell, hat qwen nicht geladen → Speicher prüfen (Abschnitt 1, E-09).

### Problem: n8n-Workflow schlägt fehl (HTTP 401 von Backend)

**Ursache:** Service-Account-Passwort in `.env` nicht korrekt gesetzt.

```powershell
# .env prüfen
Select-String -Path .env -Pattern "FOERDER_API"

# n8n neu starten damit .env-Änderungen übernommen werden
docker compose up -d n8n
```

### Problem: Docker-Container starten nicht (Port belegt)

```powershell
# Belegten Port prüfen
netstat -ano | Select-String ":8000"

# Prozess-ID aus letzter Spalte → Prozess beenden
Stop-Process -Id <PID> -Force
```

---

## 8. Container-Verwaltung

### Alle Dienste starten / stoppen

```powershell
# Starten (Daten bleiben erhalten)
docker compose up -d

# Stoppen (Daten bleiben in Volumes erhalten)
docker compose down

# Komplett zurücksetzen — VORSICHT: löscht alle Volumes und Daten!
docker compose down -v
```

### Einzelne Container neu starten

```powershell
docker compose restart backend    # FastAPI-API
docker compose restart worker     # n8n-Trigger-Service
docker compose restart n8n        # Workflow-Scheduler
docker compose restart postgres   # Datenbank (selten nötig)
docker compose restart ollama     # KI-Modelle
```

### Nach Code-Änderungen

```powershell
# api/main.py oder api/worker.py geändert → Container neu starten
docker compose restart backend
docker compose restart worker

# requirements.txt geändert → Container neu bauen
docker compose build backend worker
docker compose up -d backend worker
```

### Logs verfolgen

```powershell
# Alle Dienste
docker compose logs -f

# Einzelne Dienste
docker compose logs -f backend
docker compose logs -f worker
docker compose logs -f postgres
docker compose logs -f n8n

# Letzte 50 Zeilen (ohne Live-Follow)
docker compose logs backend --tail 50
```

---

## 9. Schema-Änderungen (Alembic)

> **Regel:** Niemals manuelles SQL für Schema-Änderungen — immer Alembic-Migration!

```powershell
.\.venv\Scripts\Activate.ps1

# Aktueller Migrations-Stand
python -m alembic current

# Neue Migration aus Modell-Änderungen erzeugen
python -m alembic revision --autogenerate -m "kurze_beschreibung"
# → Datei in alembic/versions/ prüfen und ggf. manuell anpassen

# Migration anwenden
python -m alembic upgrade head

# Eine Migration zurückrollen (Notfall)
python -m alembic downgrade -1
```

**Basis seit 2026-11-18:** Alle früheren Migrationen sind in `0a1b2c3d4e5f_baseline_uebergabe`
zusammengefasst (E-19). Eine neue, leere DB, etwa auf dem GEX45, baut sich mit `alembic upgrade head`
vollständig auf. Eine DB, die noch auf einer alten Revision steht (`alembic current` zeigt z. B.
`f2a3b4c5d6e7`), wird **nicht** migriert, sondern einmal umgestellt:
`python -m alembic stamp --purge 0a1b2c3d4e5f`. Ein `upgrade head` auf so einer DB bricht mit
„Tabelle existiert bereits“ ab, ohne Daten zu ändern. Vorgehen beim Zusammenfassen: `SETUP.md`, Anhang A.

### Vektor-Index

Seit Migration `1b2c3d4e5f6a` (E-21, 2026-11-18) gibt es **keinen** IVFFlat-Index mehr. Matching und
Dublettenprüfung rechnen die Cosine exakt in Python über die Kandidaten; bei einigen Tausend Programmen ist
das schnell genug. Wer später doch einen Index braucht (etwa bei sehr viel mehr Programmen), legt ihn per
Alembic-Migration an, und zwar erst auf befüllter Tabelle, und setzt `ivfflat.probes` passend: bei
Standard-`probes = 1` fand der alte Index nur rund 35 % der richtigen Treffer.

---

## 10. Sicherheit und Zugangsdaten

### .env — kritische Werte

| Variable             | Beschreibung                             | Länge/Format                    |
|----------------------|------------------------------------------|---------------------------------|
| `JWT_SECRET`         | API-Authentifizierung                    | 64 Hex-Zeichen (256 Bit)        |
| `POSTGRES_PASSWORD`  | Datenbankzugriff                         | 32+ Zeichen                     |
| `N8N_ENCRYPTION_KEY` | n8n-Credentials-Verschlüsselung          | 64 Hex-Zeichen — **NIE ändern** |
| `CLAUDE_API_KEY`     | Claude Sonnet API (Fallback + Reranking) | von console.anthropic.com       |
| `RESEND_API_KEY`     | E-Mail-Versand für Alerts                | von resend.com                  |

### Regeln

1. `.env` niemals in Git committen (steht in `.gitignore`)
2. `N8N_ENCRYPTION_KEY` niemals nach dem ersten Start ändern — macht alle n8n-Credentials unbrauchbar
3. `JWT_SECRET` ändern → alle aktiven Tokens werden ungültig → alle Nutzer müssen neu einloggen
4. Bei Verdacht auf Kompromittierung: `JWT_SECRET` erneuern + alle Passwörter zurücksetzen

### Benutzer verwalten

Konten werden mit **`scripts/nutzer.py`** verwaltet (E-18, seit 2026-11-17). Auf dem Server läuft das
Werkzeug im Backend-Container. Lokal ruft man es statt mit `docker compose exec backend python …` mit
`.venv\Scripts\python.exe scripts\nutzer.py …` auf.

```bash
docker compose exec backend python scripts/nutzer.py anlegen --email <adresse> --name "<Name>"
docker compose exec backend python scripts/nutzer.py anlegen --email <adresse> --name n8n --rolle technik
docker compose exec backend python scripts/nutzer.py passwort --email <adresse> [--erzeugen]
docker compose exec backend python scripts/nutzer.py deaktivieren --email <adresse>
docker compose exec backend python scripts/nutzer.py aktivieren --email <adresse>
docker compose exec backend python scripts/nutzer.py liste
```

- **Passwort:** Ohne `--erzeugen` fragt das Werkzeug das Passwort zweimal verdeckt ab. Mit
  `--erzeugen` erzeugt es ein Zufallspasswort und zeigt es einmal an. Ein Passwort wird nie als
  Argument übergeben, damit es nicht in der Shell-History landet. Länge: 12 Zeichen bis 72 Byte (Grenze von bcrypt).
- **E-Mail:** Sie wird klein geschrieben gespeichert. Der Login normiert die Eingabe genauso.
- **Rollen** (C-30, seit 2026-11-17):
    - `beraterin` ist der Standard. Alle Beraterinnen sehen und bearbeiten alle Fälle, gewollt für
      Vertretungen.
    - `technik` ist das n8n-Konto. Dessen Passwort muss mit `FOERDER_API_PASSWORD` in `.env`
      übereinstimmen.
    - Das `technik`-Konto darf nur `POST /alert/run` aufrufen. Alle anderen Fach-Endpunkte geben
      ihm 403 zurück, weil sie über `get_current_user` in `api/deps.py` laufen.
    - Ein neuer Automatisierungs-Endpunkt nutzt bewusst `get_konto_inkl_technik`. Der Test
      `tests/test_rollen.py` führt die Liste dieser Endpunkte und schlägt bei jedem neuen fehl.
    - Die n8n-Formular-Workflows `form_*` laufen deshalb nicht mehr. Ihre Aufgaben übernimmt das
      Frontend; die Exporte sind seit 2026-11-18 aus dem Repo entfernt.
- **Deaktivieren:** Der Login und `get_current_user` weisen deaktivierte Konten mit 403 ab (C-04).
  Gelöscht werden Konten nicht, weil Anfragen per `beraterin_id` auf sie verweisen.

### Anfrage, Organisation oder Konto löschen (Datenschutz, E-10 M4)

Das Frontend kann Anfragen und Organisationen nicht löschen (DELETE-Endpunkte fehlen, Empfehlung 12 in
`documentation/uebergabe/systembeschreibung.md`). Bis dahin löscht der Betrieb per SQL, auf Anweisung der Stiftung, etwa nach Ablauf der
Löschfrist oder auf eine Löschanfrage hin. Welche Daten wo liegen, beschrieb
`datenschutz_speicherorte.md` (Datenschutz-Unterlage, nicht veröffentlicht).

Vorher ein Backup ziehen (Abschnitt 6). Die IDs stehen in der Adresszeile des Frontends (`/anfragen/<id>`,
`/organisationen/<id>`). Jeder Block läuft in einer Transaktion; schlägt ein Befehl fehl, wird nichts gelöscht.

**Anfrage** mit Suchprofilen, Matching-Läufen, Bewertungen und Merkliste:

```bash
docker exec -i foerder_postgres psql -U foerder -d foerderdb -v id=<anfrage-id> <<'SQL'
\set ON_ERROR_STOP on
BEGIN;
SELECT id, created_at::date, status FROM anfragen WHERE id = :'id';
DELETE FROM merkliste   WHERE anfrage_id = :'id';
DELETE FROM suchprofile WHERE anfrage_id = :'id';
DELETE FROM anfragen    WHERE id = :'id';
COMMIT;
SQL
```

`matching_laeufe` und `matching_feedback` hängen per CASCADE am Suchprofil und verschwinden mit. Im
`ki_kosten_log` bleiben die Kosten stehen, der Bezug zur Anfrage wird leer (SET NULL). Steht beim ersten
`SELECT` keine Zeile, stimmt die ID nicht; die Transaktion löscht dann nichts.

**Organisation:** erst ihre Anfragen wie oben löschen, dann:

```bash
docker exec -i foerder_postgres psql -U foerder -d foerderdb -v id=<organisations-id> <<'SQL'
\set ON_ERROR_STOP on
BEGIN;
SELECT name, (SELECT count(*) FROM anfragen WHERE organisations_id = :'id') AS anfragen FROM organisations WHERE id = :'id';
DELETE FROM suchprofile   WHERE organisations_id = :'id';
DELETE FROM organisations WHERE id = :'id';
COMMIT;
SQL
```

Zeigt `anfragen` mehr als 0, vorher abbrechen (`Strg+C`) und die Anfragen löschen oder bewusst behalten; sonst
bleiben sie ohne Organisation stehen.

**Konto einer Beraterin:** In der Regel nur deaktivieren (oben). Ist eine Löschung verlangt, die Anfragen
von ihr lösen, dann das Konto löschen:

```sql
UPDATE anfragen SET beraterin_id = NULL WHERE beraterin_id = (SELECT id FROM users WHERE email = '<adresse>');
DELETE FROM users WHERE email = '<adresse>';
```

**Fällige Anfragen finden** (monatlich, Löschregelkatalog L1/L2 im Löschkonzept
`datenschutz_vvt_loeschkonzept.md`, nicht veröffentlicht; die Fristen sind ein Vorschlag, nach der
Entscheidung der Stiftung hier anpassen). Die Liste geht an die Fachverantwortung, gelöscht wird erst nach
deren Freigabe:

```bash
docker exec -i foerder_postgres psql -U foerder -d foerderdb <<'SQL'
SELECT a.id, a.status, a.antragsteller_typ, a.updated_at::date AS zuletzt, o.name AS organisation
  FROM anfragen a LEFT JOIN organisations o ON o.id = a.organisations_id
 WHERE a.updated_at < now() - CASE WHEN a.antragsteller_typ = 'ehrenamtlich'
                                   THEN interval '12 months' ELSE interval '24 months' END
 ORDER BY a.updated_at;
SQL
```

**Danach:**

- Die gelöschten Daten stecken noch bis zu 30 Tage in den täglichen Backups (`/srv/backups`) und in der
  Storage Box. Sie verschwinden mit der Rotation; ein Restore in dieser Zeit holt sie zurück. Wird
  zurückgespielt, die Löschungen danach wiederholen.
- Die Löschung im Löschprotokoll der Stiftung festhalten: Datum, ID, Grund, wer gelöscht hat. Keine Inhalte.
- Lokal (Windows) dieselben SQL-Blöcke als PowerShell-Here-String an `docker exec -i … psql` übergeben:
  `$sql = @' … '@; $sql | docker exec -i foerder_postgres psql -U foerder -d foerderdb -v id=<id>`.

### Für Server-Deployment (Hetzner GEX45)

Vor dem Deployment in `.env` ändern:

```
PYTHON_ENV=production   # Deaktiviert CORS * und Swagger-UI
```

Zusätzlich konfigurieren:

- Caddy als Reverse Proxy mit HTTPS unter `https://foerder.example.org` (Entscheidung 2026-11-18):
  Dienst in `docker-compose.server.yml`, Konfiguration `docker/caddy/Caddyfile`. Nach Änderungen in
  `frontend/` das Frontend neu bauen (Befehl in der Server-Anleitung, Schritt 11); Caddy liefert
  `frontend/dist` direkt aus und braucht keinen Neustart. Zertifikate liegen im Volume `caddy_data`.

Schritt-für-Schritt-Anleitung für den GEX45: `documentation/uebergabe/gex45_einrichtung.md`
(Issue E-16).

- Firewall: nur Port 22, 80 und 443 nach außen öffnen, alle anderen nur intern; `fail2ban` für SSH (Server-Anleitung
  Schritt 5, Prüfung `sudo fail2ban-client status sshd`)
- NVIDIA-GPU für Ollama über `docker-compose.server.yml` (`COMPOSE_FILE` in `.env`)

**Betrieb des GEX45 (aufgebaut 2026-11-19):**

- **Zugang:** nur per SSH-Schlüssel mit eigenem Konto (`ssh gex45` über `~\.ssh\config`, Anleitung Schritt 1),
  kein Root-Login. Root nur über `sudo`, die KVM-Konsole im Hetzner Robot oder das Rescue-System.
- **Neue verwaltende Person:** Konto und Schlüssel (Schritt 3), Gruppen `docker` und `foerder`, eigener Deploy-Key
  und `safe.directory` (Schritt 8).
- **Repo** `/srv/foerder/app`, Gruppe `foerder` mit setgid; `.env` hat 640. Alle Geheimnisse liegen im
  Passwortmanager; `N8N_ENCRYPTION_KEY` nie ändern, sonst sind die n8n-Zugangsdaten unlesbar.
- **n8n und Metabase** nur über den Tunnel `ssh -N -L 5678:127.0.0.1:5678 -L 3000:127.0.0.1:3000 gex45`.
- **Wochenlauf** nur im n8n des Servers aktiv, nicht zusätzlich auf dem Entwicklungsrechner.
- **Backup:** täglich 3 Uhr `pg_dump` von foerderdb, n8n und metabase nach `/srv/backups` (Verzeichnis 2750,
  Dateien `rw-r-----` durch `umask 027` im Cron). Probe-Restore: Schritt 10. Kopie außer Haus (Storage Box) offen.
- **System:** Ubuntu 24.04 LTS bleibt, kein `do-release-upgrade`. `/boot/efi` liegt nur auf `nvme0n1`: Fällt diese
  Platte aus, braucht der Neustart das Rescue-System (Schritt 2).

### Zielserver: Hardware-Empfehlung (Stand 2026-10-15)

**Empfehlung: Hetzner GEX45**, laut Pressemitteilung vom 01.09.2026 € 214/Monat + € 209
Einrichtung netto (brutto € 254,66 + € 248,71), keine Mindestlaufzeit. Ausstattung: NVIDIA RTX PRO
4000 Blackwell SFF mit **24 GB VRAM**, Intel i5-13500, **64 GB RAM**, 2 × 512 GB NVMe. **Standort nur Helsinki (HEL1,
EU)**, AV-Vertrag nach Art. 28 DSGVO möglich. Geplant ist ein
Pilot über drei Monate bis Mitte Januar 2027.

**Betriebssystem: Ubuntu 24.04 LTS (base)** (Empfehlung 2026-11-13).

- **Treiber und Toolkit:** Für die Blackwell-GPU braucht es den NVIDIA-Treiber ab Serie 570 mit
  den offenen Kernelmodulen (`nvidia-driver-5xx-open`) und dazu das NVIDIA Container Toolkit. Für
  Ubuntu LTS sind beide am besten unterstützt; dasselbe gilt für Docker und Ollama.
- **Nicht 26.04:** Ubuntu 26.04 ist noch jung, Treiber- und Toolkit-Pakete kommen dort erfahrungsgemäß
  später.
- **Nicht das Nextcloud-Image:** Es bringt fremde Dienste mit.
- **Platten:** Die beiden NVMe als Software-RAID 1 einrichten. `installimage` im Rescue-System macht
  das standardmäßig.

Die frühere Empfehlung GEX44 (Mai 2026: 20 GB VRAM, € 184/Monat, Standort Deutschland) ist
laut Vergleichsseiten nicht mehr bestellbar.

| Szenario            | Modelle                       | Spitzenbedarf VRAM |
|---------------------|-------------------------------|--------------------|
| A — heutige Modelle | `llama3.2:3b` + `qwen2.5:7b`  | ~8–9 GB            |
| B — größere Modelle | `llama3.1:8b` + `qwen2.5:14b` | ~15,8 GB           |

Beide passen auf 24 GB. Zusätzlich braucht der **bge-service** ~2–2,5 GB **RAM** dauerhaft (auf
dem Entwicklungsrechner hat genau diese Kombination einmal das Backend per OOM beendet). Auf
dem Server bge-m3 auf der **CPU** lassen — Embeddings sind nicht zeitkritisch, und das VRAM
bleibt den Generativmodellen.

**Auf dem Server nachmessen** (Entscheidung 2026-09-21): Die lokalen Laufzeiten sind CPU-Werte
und auf dem Laptop bewusst akzeptiert — Suchprofil-Ableitung (B-28, gleiche drei Anfragen kalt und
warm, `scripts/messe_suchprofil.py`) und Extraktions-A/B-Test erst dort bewerten. Der
Cross-Encoder (B-23) wird seit dem Feature-Freeze 2026-11-17 nicht mehr gemessen. Er steht als
Empfehlung in der Systembeschreibung und bräuchte die GPU, der `bge-service` läuft hier auf der CPU. Ebenfalls vor dem
Go-live: die Server-IP gegen foerderdatenbank.de testen, falls diese Quelle je gebaut wird (`quellen_referenz.md`).

**Gemessen bei der Erstbefüllung 2026-11-19** (Einzelheiten C-31): Crawl aller Quellen 4 min; Vorfilter 0,7 s,
Extraktion 7,0 s (davon etwa 4 s qwen auf der GPU, Rest Claude-Fallback) und Embedding 1,07 s je Programm auf
der CPU. 1.154 Programme extrahiert, 750 Claude-Fallbacks für 8,39 $. Ein kompletter Neuaufbau dauert damit
rund 2,5 Stunden; der Wochenlauf extrahiert nur Neues und Geändertes.

**Suchprofil-Ableitung auf der GPU** (gemessen 2026-11-20, B-28): kalt 7,4 s (davon 1,4 s Laden), warm 4,0 s,
statt 2–3 Minuten auf dem Laptop. Der Server setzt `SUCHPROFIL_TIMEOUT=60` in `.env`: Hängt Ollama, übernimmt
Claude nach einer Minute statt nach fünf. Auf dem Laptop bleiben 300 s (Standard in `api/config.py`).

---

## 11. Monitoring und Logs

### Einfacher System-Check

```powershell
# Container-Status
docker compose ps

# Backend API-Status
Invoke-RestMethod "http://localhost:8000/health"

# Worker-Status
Invoke-RestMethod "http://localhost:8001/health"

# Datenbank-Statistiken
docker exec foerder_postgres psql -U foerder -d foerderdb -c "
SELECT
  COUNT(*) as gesamt,
  COUNT(*) FILTER (WHERE vorfilter_relevant = true) as relevant,
  COUNT(*) FILTER (WHERE konfidenz_score >= 0.70) as hohe_konfidenz,
  COUNT(*) FILTER (WHERE beschreibung_embedding IS NOT NULL) as mit_embedding,
  COUNT(*) FILTER (WHERE url_aktiv = false) as inaktiv
FROM foerderprogramme;"
```

### Wichtige Log-Meldungen

| Meldung                                            | Bedeutung                                                                                                                                                                                                                                                                                                                           |
|----------------------------------------------------|-------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| `Application startup complete`                     | Backend/Worker erfolgreich gestartet ✅                                                                                                                                                                                                                                                                                             |
| `SICHERHEIT: JWT_SECRET ist nicht gesetzt`         | .env-Problem → Backend startet nicht ❌                                                                                                                                                                                                                                                                                             |
| `Stufe 1 (Harter Filter): N Treffer`               | Matching läuft normal ✅                                                                                                                                                                                                                                                                                                            |
| `Claude-Fallback für '…'`                          | qwen2.5:7b Konfidenz zu niedrig → Claude ✅                                                                                                                                                                                                                                                                                         |
| `Claude-Fallback API-Fehler`, `… Claude-Fehler`    | Key, Guthaben oder Workspace-Limit prüfen (Abschnitt 13) ⚠️                                                                                                                                                                                                                                                                         |
| `HTTP-Fehler (Ollama)`, `Load failed` (Ollama-Log) | Ollama nicht erreichbar oder Modell passt nicht in den Speicher (E-09) ❌                                                                                                                                                                                                                                                           |
| `KI-Reranking unvollständig`                       | Claude hat einzelne Programme nicht bewertet (B-26, selten) ⚠️                                                                                                                                                                                                                                                                      |
| `URL-Kollision: … nicht überschrieben`             | zwei Quellen liefern dieselbe URL, Aggregator bleibt außen vor (D-24) ✅                                                                                                                                                                                                                                                            |
| `Dublette zusammengefasst`                         | Matching führt ein Programm unter einem gleichwertigen aus anderer Quelle (D-09) ✅                                                                                                                                                                                                                                                 |
| `konfidenz_score nachrechnen abgeschlossen`        | Abschluss jedes Pipeline-Laufs, hält den Score am Inhalt (C-18) ✅                                                                                                                                                                                                                                                                  |
| `Verdacht auf Prompt Injection in/auf …`           | Crawl-Text oder live geholte Seite enthält eine Anweisungsformulierung (C-16). Der Text wird trotzdem verarbeitet, im Prompt ist er als Fremdtext abgegrenzt. Seite ansehen und die KI-Felder dieses Programms (Vorfilter, Extraktion) prüfen; die Meldung wiederholt sich bei jedem Crawl, solange der Text auf der Seite steht ⚠️ |

### Log-Rotation

Bereits konfiguriert (D-04): Rotation **pro Service in `docker-compose.yml`** via YAML-Anchor
`x-logging: &default-logging` (`json-file`, `max-size 10m` × `max-file 5` → ~50 MB/Container), an allen
Services. Greift bei Container-Neuanlage (`docker compose up -d`). **Neue Services** brauchen ebenfalls
`logging: *default-logging`, sonst wachsen ihre Logs unbegrenzt.

---

## 12. Kuratierter Kern pflegen

Seit 2026-09-16 (D-21). Kuratierte Programme liegen als **eine Markdown-Datei je Programm** unter
`kuratiert/` (Format und Pflichtfelder: `kuratiert/FORMAT.md`, Übersicht:
`kuratiert/sachsen/_INDEX.md`, erzeugt von `scripts/kuratiert_skelett_sab.py`). Die Programmdateien
selbst sind nicht veröffentlicht. **Die Datei ist die Quelle, die Datenbank wird daraus
abgeleitet** — Korrekturen immer in der Datei, nie direkt in der DB.

```powershell
# Import (Quelle „Kuratiert (Fachbereich)") — überschreibt die DB-Fassung jedes Laufs
python -m crawler.run --source kuratiert
# Index nach Änderungen neu erzeugen
.\.venv\Scripts\python.exe scripts\kuratiert_skelett_sab.py --index
```

Was der Import setzt:

- `manuell_gepflegt = true` — kein Web-Crawler überschreibt diese Datensätze mehr.
- `ersetzt_durch` an den Crawler-Datensätzen, die der kuratierte vertritt (Sensoren und bestätigte
  Dubletten, Frontmatter `sensor.url` und `dubletten`). Sie bleiben im Bestand, werden weiter gecrawlt und
  melden so Änderungen an der Quellseite, erscheinen aber **nicht** im Matching.
- Dateien mit Fehlern (z. B. Taxonomiewert nicht in `utils/taxonomie.py`) werden **nicht**
  importiert und am Ende gemeldet.

`geprueft_von` / `geprueft_am` setzt nur der Fachbereich. Einen Crawler-Datensatz von Hand
stilllegen, den ein besserer vertritt: `ersetzt_durch` auf dessen `id` setzen — rücknehmbar mit
`NULL`.

**Fristen nach Stichtagen nachziehen (Pflegeaufgabe, monatlich, seit 2026-11-17, C-26).** Die
Statusregel kennt keine wiederkehrenden Stichtage.

- **Was passiert:** Ist die Frist einer kuratierten Datei verstrichen, setzen der Import und
  `daily_antragsstatus` das Programm auf „geschlossen“. Das Matching blendet es dann aus, auch
  wenn die Richtlinie jährlich wiederkehrende Stichtage hat (z. B. FRL GeZus Teil 2 B:
  31.03. und 30.09.).
- **Abgelaufene Fristen finden:** Der Import meldet sie selbst als
  `frist … abgelaufen, antragsstatus 'offen' → 'geschlossen'`.
- **Je Meldung:**
    - Nennt die Richtlinie einen wiederkehrenden Stichtag, trägt man im Frontmatter `frist` den
      nächsten Termin ein, mit Beleg, z. B. `# nächster Stichtag [R Teil 2 B VI]`. Dazu
      `version` hochzählen und den Satz zum nächsten Stichtag im Text anpassen.
    - Ist das Programm wirklich zu Ende oder die nächste Runde noch nicht bekannt, bleibt es bei
      „geschlossen“.
- **Danach:** Den Import erneut laufen lassen.

---

## 13. Claude-API: Kosten und Ausfall

Jeder Claude-Aufruf schreibt eine Zeile in `ki_kosten_log` (Modell und Preise zentral in
`utils/claude_kosten.py`).

```powershell
# Kosten je Monat und Aufruftyp
"SELECT date_trunc('month', created_at)::date AS monat, aufruf_typ, count(*) AS aufrufe,
        round(sum(kosten_usd)::numeric, 2) AS usd
   FROM ki_kosten_log GROUP BY 1, 2 ORDER BY 1 DESC, 4 DESC;" |
  docker exec -i foerder_postgres psql -U foerder -d foerderdb
```

**Auswertung 2026-11-18** (`ki_kosten_log`, 2026-05-27 bis 2026-11-04, alles Sonnet 4.6): 2.713 Aufrufe,
**74,66 $**. Knapp die Hälfte (36,48 $) entfiel auf drei Messtage mit Gold-Set-Läufen (2026-09-09, 09-16, 10-20).

| Aufruf                     | Aufrufe | Kosten         | je Aufruf                                                                |
|----------------------------|---------|----------------|--------------------------------------------------------------------------|
| Reranking (Matching)       | 936     | 58,83 $ (79 %) | 6,3 ct; je Matching-Lauf im Mittel **0,10 $** (0,02–0,18 $)              |
| Fallback-Extraktion        | 1.605   | 13,06 $ (17 %) | 0,8 ct; meiste Kosten bei Engagementpreis und Deutschem Stiftungszentrum |
| Eignungsprüfung            | 41      | 0,99 $         | 2,4 ct                                                                   |
| Suchprofil-Ableitung       | 45      | 0,59 $         | 1,3 ct                                                                   |
| Projektidee schärfen       | 38      | 0,54 $         | 1,4 ct                                                                   |
| Org- und Programm-Autofill | 32      | 0,43 $         | 1,2–1,9 ct                                                               |

Monate: Mai 0,76 $, Juni 7,86 $, Juli 1,84 $, August 1,31 $, September 39,84 $ (Messphase), Oktober 18,97 $,
November bis 04.11. 4,07 $ (Extraktionslauf für C-31: 494 Programme).

**Hochrechnung Pilot (Sonnet 4.6):**

- Ein Beratungsfall (Suchprofil, 1–3 Matchings, Eignungsprüfung, Schärfen, Autofill): etwa 0,15–0,40 $;
  bei 100 Fällen im Monat etwa 15–40 $. Ein unverändertes Suchprofil wird nicht neu gerankt (Cache).
- Erstbefüllung des GEX45 gemessen 2026-11-19: 1.333 Programme, 750 Claude-Fallbacks (65 %), **8,39 $**
  (C-31). Wochenlauf danach: wenige $.
- **Alert-Lauf** (`weekly_alerts`): ein volles Matching je aktivem Suchprofil und Woche, etwa 0,43 $ je Profil
  und Monat, bei 50 aktiven Profilen rund 21 $. Vor dem Einschalten (C-07) ein Monatslimit im
  Anthropic-Workspace setzen und nicht mehr benötigte Suchprofile deaktivieren.
- Sonnet 5.5 (A8a): Grundpreis ein Drittel niedriger, aber rund 30 % mehr Tokens; ohne Denken netto etwa
  13 % günstiger, mit `effort: low` kommen Denk-Tokens dazu. Wert nach der A8a-Messung hier eintragen.

**Grundsatz (seit 2026-09-13):** Die API ist für die Produktionspfade da — Reranking,
Eignungsprüfung, Fallback-Extraktion, Autofill. Analyse, Kuratierung, Prompt-Arbeit und
Stichproben laufen über das Claude-Abo in einer Claude-Code-Sitzung, nicht über API-Skripte.
Vor jedem Lauf, der die API trifft (`--mit-ki`, Pipeline mit Fallback), die geschätzten Kosten
nennen und erst auf ausdrücklichen Auftrag starten. Abo-Arbeit erscheint nicht in `ki_kosten_log`.

⚠️ **Ein Ausfall kracht nicht, er fällt still zurück (C-15).** Guthaben leer (`credit balance is too low`) oder
Workspace-Monatslimit erreicht (`reached your specified
workspace API usage limits … regain access on …`) — in beiden Fällen laufen alle Funktionen
weiter, nur ohne Claude: Matching ohne Reranking, Extraktion ohne Fallback, Suchprofil ohne
Fallback. So erkennen:

- Matching-Seite zeigt „⚠ ohne KI-Bewertung" statt „✦ KI-Reranking aktiv".
- Backend-Log: `… Claude-Fehler: Error code: 400` mit einem der beiden Texte.
- `ki_kosten_log` bekommt keine neuen Zeilen, obwohl gematcht wird.
- Im Gold-Set-Lauf: `ki_faelle_geprueft` < Anzahl Fälle (Abschnitt 14).

Behebung: Guthaben bzw. Limit in der Anthropic-Console prüfen — **am Workspace, zu dem der
Schlüssel gehört** (am 2026-09-09 hing das Limit an einem anderen Workspace).

### KI-Vorfall: erkennen, abschalten, informieren (E-12)

Welche Modelle wofür laufen: `documentation/uebergabe/ki_inventar.md`. Ein **KI-Vorfall** ist zum Beispiel:

- Eine KI-Bewertung hat zu einer falschen Empfehlung an einen Verein geführt (Programm eingestellt, Verein nicht
  antragsberechtigt, Frist falsch).
- Verdacht auf Prompt Injection: Log-Meldung `Verdacht auf Prompt Injection`, oder Ergebnisse folgen erkennbar
  einer Anweisung aus einem gecrawlten Text.
- Personendaten sind an Claude gegangen, die dort nicht hingehören (Namen, Telefonnummern, Gesundheitsangaben).
- Kostensprung im `ki_kosten_log`, oder eine KI-Stufe liefert über Tage auffällig schlechte Werte.

**1. Belege sichern** (vor jeder Änderung): Anfrage-ID bzw. Programm-ID, Zeitpunkt, Screenshot der Anzeige,
Ausschnitt aus `docker compose logs backend worker`, passende Zeilen aus `ki_kosten_log`. Keine Inhalte in Tickets
oder Mails kopieren, nur IDs.

**2. Abschalten, was den Vorfall verursacht:**

| Was                                    | Wie                                                                                             | Folge                                                                                                                    |
|----------------------------------------|-------------------------------------------------------------------------------------------------|--------------------------------------------------------------------------------------------------------------------------|
| Claude ganz                            | `CLAUDE_API_KEY=` in `.env` leeren, dann `docker compose up -d --force-recreate backend worker` | Matching ohne Reranking, Extraktion und Suchprofil ohne Fallback, Eignungsprüfung, Autofill und Schärfen nicht verfügbar |
| Claude sofort, ohne Server-Zugang      | Schlüssel in der Anthropic Console deaktivieren                                                 | wie oben; danach einen neuen Schlüssel anlegen                                                                           |
| Wochenlauf (Crawl + KI-Pipeline)       | `weekly_pipeline` in der n8n-Oberfläche auf inaktiv stellen                                     | Bestand wird nicht mehr aktualisiert                                                                                     |
| Alert-Mails                            | `weekly_alerts` in n8n auf inaktiv stellen                                                      | keine Mails an die Beraterinnen                                                                                          |
| Lokale Modelle (Vorfilter, Extraktion) | Wochenlauf aus (oben); im Notfall `docker compose stop ollama`                                  | Crawl läuft weiter, neue Programme bleiben unverarbeitet                                                                 |
| Ein fehlerhaftes Programm              | Abschnitt 4, „Einzel-Programm zurücksetzen“, oder `url_aktiv = false`                           | Programm erscheint nicht mehr im Matching                                                                                |

Wieder einschalten erst, wenn die Ursache behoben ist; für Claude danach einen Gold-Set-Lauf (Abschnitt 14,
Kosten vorher nennen).

**3. Informieren:**

- Fachverantwortung: immer, am selben Tag.
- Beraterinnen: wenn sie mit dem Ergebnis gearbeitet haben oder eine Funktion fehlt.
- Datenschutzverantwortliche der Stiftung: sofort, wenn Personendaten betroffen sind. Sie prüft die Meldepflicht an
  die Aufsichtsbehörde (Art. 33 DS-GVO, binnen 72 Stunden ab Kenntnis).
- Betroffener Verein: wenn ihn eine falsche Empfehlung oder ein PDF erreicht hat; die Beraterin meldet sich mit der
  korrigierten Auskunft.

Die Rollen sind noch nicht vergeben (E-11); bis dahin übernimmt die Projektleitung.

**4. Beheben und festhalten:** Ursache als Issue festhalten (IDs, keine Fallinhalte), dazu
ein Eintrag im Vorfallprotokoll der Stiftung: Datum, was passiert ist, wer informiert wurde, was abgeschaltet und
wann wieder eingeschaltet wurde.

### Modell wechseln (E-14 Schritt 2.4)

⚠️ **Sonnet 4.6 wird nicht vor dem 17.02.2027 abgeschaltet.** Danach fallen alle Claude-Aufrufe
still aus (siehe oben). Vor der Übergabe auf Sonnet 5.5 umstellen.

Das Modell steht in `.env` als `CLAUDE_MODELL`, erlaubt sind `claude-sonnet-4-6` (Standard) und
`claude-sonnet-5-5`. Ein unbekannter Wert verhindert den Start von Backend und Worker.

```powershell
# in .env: CLAUDE_MODELL=claude-sonnet-5-5   (Rückweg: claude-sonnet-4-6)
docker compose up -d --force-recreate backend worker
```

Was sich mit Sonnet 5.5 ändert, steuert `utils/claude_aufruf.py` selbst:

- **Ohne `temperature`:** Sonnet 5.5 lehnt sie ab.
- **`effort`:** `low` für alle Aufrufe, `medium` für „Projektidee schärfen“.
- **`max_tokens`:** um 30 % plus 2.000 Tokens Denkreserve angehoben.
- **Preise:** im Kostenlog mit 2 $ / 10 $ je 1 Mio. Tokens.

Derselbe Text zählt auf Sonnet 5.5 rund 30 % mehr Tokens. Die Richtwerte oben verschieben sich
deshalb. Bei einer Verweigerung schreibt das Log die Kategorie mit (`Kategorie cyber` usw.).

**Messung vor dem Umschalten** (schlanke Variante, Entscheidung 2026-11-17, ≈ 10 $, Auftrag der
Projektleitung abwarten): Gold-Set mit `CLAUDE_MODELL=claude-sonnet-5-5`, 3 Läufe, gegen die
gespeicherte Baseline vom 2026-10-20; dazu ein Live-Test aller 8 Aufrufe (≈ 0,30 $) und eine
Sichtprüfung der Eignungsprüfung an 3–5 bekannten Fällen. Umschalten, wenn Recall und MRR
mindestens gleich sind.

```powershell
docker compose exec -e CLAUDE_MODELL=claude-sonnet-5-5 backend python scripts/matching_eval.py --mit-ki --wiederholungen 3
```

---

## 14. Matching-Qualität messen (Gold-Set)

`scripts/matching_eval.py` misst das Matching gegen die belegten Fälle in
`scripts/matching_goldset.json` (Stand 2026-09-21: 26 Fälle, 51 wertbare Soll-Programme). Das Gold-Set
besteht aus echten Beratungsfällen und ist nicht veröffentlicht; ein eigenes Set im selben Format angeben.

```powershell
.\.venv\Scripts\python.exe scripts\matching_eval.py                 # Schnell-Modus, kostenlos, ~1 Min.
.\.venv\Scripts\python.exe scripts\matching_eval.py --ausfuehrlich  # je Fall alle Soll-Programme
.\.venv\Scripts\python.exe scripts\matching_eval.py --fall <fall-id>
.\.venv\Scripts\python.exe scripts\matching_eval.py --mit-ki        # mit Claude: ~2,80 USD, ~40 Min.
.\.venv\Scripts\python.exe scripts\matching_eval.py --speichern     # Ergebnis als neue Baseline
# seit E-14 Schritt 1a (2026-10-20):
.\.venv\Scripts\python.exe scripts\matching_eval.py --goldset scripts\goldset_pilot.json   # anderes Gold-Set (eigene Baselines)
.\.venv\Scripts\python.exe scripts\matching_eval.py --mit-ki --wiederholungen 3            # dreifach, mit Streuung; fragt nach Kosten
.\.venv\Scripts\python.exe scripts\matching_eval.py --suchprofil-ki                        # Suchprofil aus Anfragetext ableiten
# seit E-14 Maßnahme 8 (2026-10-20), nur zum Messen — die Produktion ändert sich nicht:
.\.venv\Scripts\python.exe scripts\matching_eval.py --variante rrf             # Stufe-3-Sortierung: gewichtet | vektor | rrf | normiert
.\.venv\Scripts\python.exe scripts\embedding_variante.py                       # Programm-Embeddings ohne Labels in output\eval\ (~2¼ Std. CPU, DB bleibt unverändert)
.\.venv\Scripts\python.exe scripts\matching_eval.py --embedding-cache          # Stufe 3 mit diesen Embeddings statt der gespeicherten
.\.venv\Scripts\python.exe scripts\matching_eval.py --suchtext-mit-labels      # Suchtext mit Labelzeile wie der Programmtext
.\.venv\Scripts\python.exe scripts\matching_eval.py --mit-ki --rerank-pakete 1  # Reranking als ein Aufruf wie vor Maßnahme 9 (Standard seit 2026-10-21: 5 Pakete); kostet Geld
```

- **Reranking-Pakete (seit 2026-10-21):** `MATCHING_RERANK_PAKETE` (Standard 5) verteilt das
  Claude-Fenster auf 5 gleichzeitige Aufrufe: ≈ 15 s statt ≈ 57 s je Matching, ≈ 0,12 statt
  0,10 $. Zurück auf einen Aufruf mit `MATCHING_RERANK_PAKETE=1` in `.env`, danach Backend neu
  starten. Das `ki_kosten_log` hat dann 5 Zeilen `reranking` je Matching.
- **Fortschrittsanzeige:** `GET /matching/fortschritt` liest den Stand aus dem Speicher des
  API-Prozesses. Das setzt **einen** uvicorn-Worker voraus (so in `docker-compose.yml`). Mit
  `--workers N` bliebe die Anzeige oft leer; dann gehört der Stand in DB oder Redis.
- `matching_eval_baseline_ki.json` (2026-10-20) misst noch 1 Paket. Vor dem nächsten
  Vergleich mit Claude neu schreiben: `--mit-ki --wiederholungen 3 --speichern` (≈ 9,60 $).

- Vor und nach jeder Änderung am Matching messen; verglichen wird gegen
  `matching_eval_baseline.json` bzw. `matching_eval_baseline_ki.json`. Ein anderes Gold-Set
  bekommt eigene Baselines (`<name>_baseline.json`, `<name>_baseline_ki.json`).
- **Recall@50** steht nur im Schnell-Modus: Soll-Programme im Claude-Fenster nach Stufe 3. Was
  dort fehlt, findet auch Claude nicht.
- **Wiederholungen:** `--wiederholungen N` (Standard 3 mit `--mit-ki`, sonst 1). Die Ausgabe
  zeigt den Mittelwert mit [min–max] und listet Fälle, deren Recall@20 zwischen den Läufen kippt.
  Ein Unterschied zählt erst, wenn er in allen Läufen gleich ausfällt. Mit `--mit-ki` nennt das
  Skript die geschätzten Kosten und fragt nach (`--ja` überspringt das).
- **Vergleich Fall für Fall:** Die Baseline speichert seit 2026-10-20 die Werte je Fall. Der
  Vergleich listet Gewinne (+) und Verluste (−) nach Recall@20 und reziprokem Rang. Ältere
  Baselines haben keine Werte je Fall; nach dem nächsten `--speichern` sind sie da.
- **Soll-Einträge:** Sie benennen ein Programm per `foerderprogramm_id` (exakt, für den Export
  aus den Bewertungen des Fachteams) oder per `muster`.
- **`--suchprofil-ki`:** Braucht je Fall ein Feld `anfrage`. Die Ableitung kann den
  Claude-Fallback auslösen, also Kosten verursachen. Mit dieser Option gibt es keinen
  Baseline-Vergleich und kein `--speichern`.
- **Varianten (`--variante`, `--embedding-cache`, `--suchtext-mit-labels`):** Sie messen gegen
  die Baseline der eingestellten Sortierung (`matching_stufe3_modus`, Standard `gewichtet`) und
  verweigern `--speichern`. Eine Variante geht erst in Produktion, wenn das Gold-Set des
  Fachteams sie bestätigt hat (`architektur_review_umsetzung.md`, Maßnahme 8). Der
  Embedding-Cache ist eine Momentaufnahme: Nach einem Crawl mit neuen Programmen neu erzeugen,
  sonst fehlen diese in Stufe 3 (das Eval warnt).
- `--mit-ki` **nur nach Kostenfreigabe**. Lange Läufe per `Start-Process` mit Umleitung in
  eine Datei starten, nicht im Vordergrund.
- Bei einem KI-Lauf zuerst `ki_faelle_geprueft` ansehen: Liegt der Wert unter der Fallzahl,
  ist Claude ausgefallen und die Messung eine Mischmessung (Abschnitt 13). `--speichern`
  verweigert eine solche KI-Baseline selbst.
- MRR-Unterschiede unter etwa 0,06 sind bei 26 Fällen Rauschen.

## 15. Markdown als PDF

`scripts/md2pdf.py` erzeugt aus einer Markdown-Datei ein inhaltsgleiches PDF (fpdf2, Arial aus `C:\Windows\Fonts`, A4).

```powershell
.\.venv\Scripts\python.exe scripts\md2pdf.py documentation\X.md --fusszeile "Titel"
```
