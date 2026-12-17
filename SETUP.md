# SETUP — Förderdaten-System neu aufsetzen

Schritt-für-Schritt-Anleitung, um das System auf einem frischen Windows-11-Rechner von Grund auf
lauffähig zu machen. Den **Zielserver (Hetzner GEX45, Linux mit GPU)** beschreibt
`documentation/uebergabe/gex45_einrichtung.md`, Schritt 11 hier fasst ihn zusammen. Für den **laufenden Betrieb +
Fehlersuche** siehe `documentation/betriebshandbuch.md`, für **Architektur-Leitplanken** `CLAUDE.md`.

**Stand:** 2026-11-18

> **Shell:** Alle Befehle in **PowerShell** (Windows). Pfadtrennzeichen `\`.

---

## 0. Voraussetzungen

- **Docker Desktop** (Compose v2)
- **Python 3.14** + venv
- **Node.js** — Vollpfad `C:\Program Files\nodejs\` (für das Frontend)
- Git

---

## 1. Repository + `.env`

```powershell
git clone https://github.com/es-sn/foerderdaten-system.git
cd foerderdaten-system
cp .env.example .env   # danach mit echten Werten befüllen
```

Vor dem ersten Start in `.env` setzen:

| Variable                                     | Beschreibung                                  | Format / Quelle                                            |
|----------------------------------------------|-----------------------------------------------|------------------------------------------------------------|
| `POSTGRES_PASSWORD`                          | Datenbankzugriff                              | starkes Passwort, 32+ Zeichen                              |
| `JWT_SECRET`                                 | API-Authentifizierung                         | `python -c "import secrets; print(secrets.token_hex(32))"` |
| `N8N_ENCRYPTION_KEY`                         | n8n-Credentials-Verschlüsselung               | `token_hex(32)` — **nie ändern**                           |
| `CLAUDE_API_KEY`                             | Claude Sonnet (Fallback, Reranking, Eignung)  | console.anthropic.com                                      |
| `CLAUDE_MODELL`                              | Claude-Modell, Standard `claude-sonnet-4-6`   | Umschalten auf `claude-sonnet-5-5` erst nach Messung (A8a) |
| `RESEND_API_KEY` / `RESEND_FROM_EMAIL`       | Mailversand der Alerts (optional)             | Anbieter noch offen (C-07); Code spricht Resend an     |
| `FOERDER_API_EMAIL` / `FOERDER_API_PASSWORD` | technik-Konto für den Alert-Lauf in n8n       | siehe Schritt 5/7                                          |
| `PYTHON_ENV`                                 | `development` (lokal) / `production` (Server) | Server: deaktiviert CORS `*` + Swagger                     |
| `CORS_ORIGINS`                               | erlaubte Frontend-Adressen (nur Server)       | JSON-Array, z. B. `["https://<subdomain>"]`                |

> **`.env` niemals committen** — steht in `.gitignore`. `N8N_ENCRYPTION_KEY` nach dem ersten Start
> nie ändern (macht alle gespeicherten n8n-Credentials unbrauchbar).

---

## 2. Docker-Dienste starten

```powershell
docker compose up -d
```

Startet 7 Container: `postgres`, `ollama`, `bge`, `n8n`, `metabase`, `backend`, `worker`.

> **bge-service (Embeddings):** Eigener Container `foerder_bge` (Port 8002) — liefert dense (1024) **und**
> sparse. Der **erste Start lädt das BGE-M3-Modell (~2 GB) ins Volume `foerder_bge_data`**; Fortschritt
> mit `docker compose logs -f bge` verfolgen, bis „Service ist bereit" erscheint (~3–4 min nach Download).

Dienste + PostgreSQL-Erweiterungen prüfen:

```powershell
docker compose ps   # alle "running (healthy)"
docker exec foerder_postgres psql -U foerder -d foerderdb -c "SELECT extname FROM pg_extension;"
# Erwartet: vector, uuid-ossp, pg_trgm
```

---

## 3. Ollama-Modelle laden (einmalig)

```powershell
docker exec foerder_ollama ollama pull llama3.2:3b   # Vorfilter + KI-Vorqualifizierung
docker exec foerder_ollama ollama pull qwen2.5:7b    # Extraktion
docker exec foerder_ollama ollama list               # prüfen
```

> Das Embedding-Modell **bge-m3** liegt im bge-service (Image-COPY, kein Ollama-Pull) — taucht in
> `ollama list` **nicht** auf. Ein Extraktions-Modellwechsel (Stufe 2) ist ein zurückgestellter A/B-Test
> (`betriebshandbuch.md` Abschnitt 5).

---

## 4. Python-Umgebung + Datenbankschema

```powershell
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt

# Alle Tabellen anlegen (Baseline-Migration):
python -m alembic upgrade head
```

Auf einem neuen Rechner nach `git clone` immer ausführen. Schema-Änderungen später **immer** als
Alembic-Migration (`python -m alembic revision --autogenerate -m "…"` → prüfen → `upgrade head`),
niemals manuelles SQL.

---

## 5. Konten anlegen

Konten verwaltet `scripts/nutzer.py` (E-18). Passwörter werden verdeckt abgefragt oder mit
`--erzeugen` zufällig erzeugt, nie als Argument übergeben.

```powershell
.\.venv\Scripts\python.exe scripts\nutzer.py anlegen --email <adresse> --name "<Name>" --erzeugen
.\.venv\Scripts\python.exe scripts\nutzer.py anlegen --email <FOERDER_API_EMAIL> --name n8n --rolle technik
.\.venv\Scripts\python.exe scripts\nutzer.py liste
```

- Je Beraterin ein Konto; alle sehen alle Fälle (C-30).
- Das technik-Konto nutzt n8n für den Alert-Lauf; sein Passwort ist `FOERDER_API_PASSWORD` aus `.env`.
  Es darf nur `POST /alert/run` aufrufen.
- Das erste Konto legt `scripts/nutzer.py` an.

---

## 6. Metabase einrichten (einmalig)

1. `http://localhost:3000` → Setup-Wizard (Sprache, Admin-Account mit **starkem** Passwort)
2. Datenbank hinzufügen: Typ `PostgreSQL`, Host `postgres` (**nicht** `localhost`!), Port `5432`,
   Datenbank `foerderdb`, Benutzer/Passwort aus `.env`

---

## 7. n8n einrichten + Workflows importieren (einmalig)

1. `http://localhost:5678` → Owner-Account anlegen · Settings → Timezone `Europe/Berlin`
2. Workflows importieren (liegen in PostgreSQL, nicht im Image):

```powershell
# Zeitpläne
docker exec foerder_n8n n8n import:workflow --input=/home/node/workflows/daily_antragsstatus.json
docker exec foerder_n8n n8n import:workflow --input=/home/node/workflows/weekly_pipeline.json
docker exec foerder_n8n n8n import:workflow --input=/home/node/workflows/weekly_alerts.json
# Startknöpfe (manuell, brauchen keine Aktivierung)
docker exec foerder_n8n n8n import:workflow --input=/home/node/workflows/manual_pipeline.json
docker exec foerder_n8n n8n import:workflow --input=/home/node/workflows/manual_crawler.json
docker exec foerder_n8n n8n import:workflow --input=/home/node/workflows/manual_ki_stufe2.json
docker exec foerder_n8n n8n import:workflow --input=/home/node/workflows/manual_ki_stufe3.json
```

3. In der n8n-UI aktivieren (Toggle auf „Active"), und zwar schrittweise:
    - `daily_antragsstatus` sofort: reine Regel, keine KI, keine Kosten.
    - `weekly_pipeline` erst nach der Erstbefüllung und den Laufzeitmessungen (C-31), weil jeder
      Lauf den kostenpflichtigen Claude-Fallback auslösen kann.
    - `weekly_alerts` erst mit gültigem Mail-Schlüssel (C-07) und echten Suchprofilen; er rechnet je
      aktivem Suchprofil ein volles Matching mit Claude.

> Eingaben laufen ausschließlich über das React-Frontend (Schritt 8). Die früheren n8n-Formulare
> sind seit 2026-11-17 stillgelegt (C-30) und am 2026-11-18 aus dem Repo entfernt.

---

## 8. Frontend (React)

```powershell
cd frontend
& "C:\Program Files\nodejs\npm.cmd" ci            # einmalig, nach package-lock.json
& "C:\Program Files\nodejs\npm.cmd" run dev        # Entwicklung → http://localhost:5173
& "C:\Program Files\nodejs\npm.cmd" run build      # Produktion → frontend/dist/
```

Vite proxyt `/api/*` an `http://localhost:8000` und entfernt dabei das Präfix (kein CORS-Problem).
Mehr in `frontend/README.md`. Node.js immer über den Vollpfad
`C:\Program Files\nodejs\` aufrufen — PATH-Änderungen greifen im Claude-Code-Terminal nicht.

---

## 9. Erste Datenbefüllung (Crawler + KI-Pipeline)

```powershell
.\.venv\Scripts\Activate.ps1

python -m crawler.run --list            # 9 registrierte Quellen anzeigen
python -m crawler.run --source all      # alle Quellen crawlen (--dry-run zum Testen)

python -m ki_pipeline.run --stufe 1     # Vorfilter (llama3.2:3b)
python -m ki_pipeline.run --stufe 2     # Extraktion (qwen2.5:7b + Claude-Fallback)
python -m ki_pipeline.run --stufe 3     # Embedding (bge-m3, 1024-dim)
```

Registrierte Quellen: `dsee` (Vorfilter-Skip), `engagementpreis`, `foerderalternativen`,
`foerderfinder_dias`, `dsz`, `deutsches_hilfswerk`, `sigu`, `sab` und `kuratiert` (liest `kuratiert/`; in dieser Fassung nur `FORMAT.md`, also kein Import).
`--source <key>` filtert je Stufe auf eine Quelle. Nach jedem Crawl gilt der regionale Zuschnitt (Sachsen, bundesweit,
europa- und weltweit; `regionen_zugelassen` in `crawler/config.py`).

- **Dauer und Kosten des Erstaufbaus:** auf der CPU über einen Tag, die Extraktion je Programm mehrere
  Minuten. Auf dem GEX45 (GPU) dauerte der komplette Neuaufbau rund 2,5 Stunden (C-31, Systembeschreibung). Was qwen nicht sicher liest, geht an Claude:
  für den ganzen Bestand etwa 10–20 $, vorher freigeben.
- **Danach** laufen nur neue oder geänderte Programme (`inhalts_hash`).
- **Stufe 2b und 2c** (Trägerseite nachcrawlen, Originalseite holen) laufen nur von Hand, siehe
  Betriebshandbuch.
- Crawler-Parameter stehen in `crawler/config.py`, **nicht** in `.env`.

> **Metabase nach Migrationen mit Views:** „Sync database schema now" ausführen, damit
> `v_matching_trichter` / `v_programm_signale` als Tabellen erscheinen.

---

## 10. Worker-Container (n8n-Trigger)

Der `worker` (Port 8001) stellt HTTP-Endpunkte bereit, über die n8n Crawler/Pipeline auslöst.
Läuft dauerhaft aus `docker compose up -d`. Endpunkte (antworten mit **202 Accepted**, Task im
Hintergrund → `docker compose logs -f worker`):

| Endpunkt                                                                     | Zweck                                         |
|------------------------------------------------------------------------------|-----------------------------------------------|
| `POST /pipeline/crawler?source=all`                                          | Crawler                                       |
| `POST /pipeline/ki` · `/pipeline/ki/1` · `/pipeline/ki/2` · `/pipeline/ki/3` | KI-Pipeline (alle / Stufe 1 / 2 / 3)          |
| `POST /pipeline/full?source=all`                                             | Crawler + KI in einem Lauf                    |
| `POST /pipeline/status`                                                      | abgelaufene Fristen schließen (täglich, D-23) |

Von Windows testbar unter `http://localhost:8001`; n8n erreicht ihn intern über `http://worker:8001`.
Nach Änderung an `api/worker.py`: `docker compose restart worker` (uvicorn lädt die Datei nur beim
Start). Änderungen in `crawler/`/`ki_pipeline/` brauchen keinen Neustart (per subprocess importiert).

---

## 11. Zielserver (Hetzner GEX45) — Kurzfassung

Die vollständige Anleitung mit Befehlen und Prüfungen je Schritt steht in
`documentation/uebergabe/gex45_einrichtung.md` (Issue E-16). Der Server startet ohne Altdaten.

1. **Zugang absichern:** eigener SSH-Schlüssel je Person, Admin-Benutzer, Root- und Passwort-Login aus,
   Firewall nur 22/80/443, automatische Updates, RAID prüfen.
2. **GPU:** NVIDIA-Treiber (offene Kernelmodule, ab 570) und NVIDIA Container Toolkit;
   Ollama bekommt die GPU über `docker-compose.server.yml`, bge-m3 bleibt auf der CPU.
3. **Repo und `.env`:** Deploy-Key nur lesend, Klon ohne Sparse-Checkout,
   `PYTHON_ENV=production`, neue Geheimnisse, `CORS_ORIGINS`.
4. **Stack:** `docker compose up -d --build`, `docker compose exec backend alembic upgrade head`,
   Modelle per `ollama pull` (Schritt 3), Konten per `scripts/nutzer.py` (Schritt 5), n8n-Workflows (Schritt 7).
5. **Mailversand** für die Alerts einrichten, Anbieter offen (C-07).
6. **Frontend unter `https://foerder.example.org`** (Entscheidung 2026-11-18): DNS-Eintrag auf den Server,
   Frontend im Node-Container bauen, Caddy aus `docker-compose.server.yml` liefert `frontend/dist` aus,
   reicht `/api` ohne Präfix an das Backend weiter und holt das Zertifikat selbst (`docker/caddy/Caddyfile`).
7. **Erstbefüllung** per Worker (Crawler, dann KI-Pipeline) nach Freigabe der Kosten, dabei für C-31
   messen.
8. **Backup:** täglicher Cron mit `pg_dump` aller drei Datenbanken, dazu eine Kopie außerhalb des Servers.
   `scripts/backup_db.ps1` ist die Windows-Fassung für den Entwicklungsrechner.

Admin-Oberflächen (Metabase, n8n, API) sind nur über einen SSH-Tunnel erreichbar.

```bash
# Updates einspielen
git pull && docker compose up -d --build
docker compose exec backend alembic upgrade head   # bei Schema-Änderungen
```

---

## Anhang A — Migrations-Konsolidierung (Squash)

Wenn die Einzel-Migrationen zu zahlreich werden, datenerhaltend zusammenfassen. Bisher zweimal:
2026-06-16 (15 → `b36ae9f965cf`) und 2026-11-18 vor der Übergabe (12 → `0a1b2c3d4e5f_baseline_uebergabe`). **
`autogenerate` allein reicht NICHT** — nach dem Generieren von Hand ergänzen, was nicht im ORM-Modell
steht:

1. **Extensions** (`vector`/`uuid-ossp`/`pg_trgm`) via `op.execute` am Anfang von `upgrade()`.
2. Die 3 Views `v_matching_trichter`, `v_programm_signale`, `v_pruefalter_je_quelle` samt `COMMENT ON VIEW`.
3. CHECK-Regeln aus `op.create_check_constraint` (zuletzt `ck_anfragen_antragsteller_typ`,
   `ck_suchprofile_antragsteller_typ`).
4. Namen von Constraints, die eine Migration ausdrücklich vergeben hat (zuletzt
   `fk_foerderprogramme_ersetzt_durch`); autogenerate vergibt sonst den Postgres-Standardnamen.
5. `import pgvector.sqlalchemy` im Dateikopf.

Welche Punkte fehlen, zeigt der Schemavergleich in Schritt 3. Die Zeilen `COMMENT ON SCHEMA public` und
`REVOKE USAGE ON SCHEMA public` dort sind eine Folge von `DROP SCHEMA`/`CREATE SCHEMA` und kein Fehler;
die Spaltenreihenfolge weicht ebenfalls ab, darum zeilenweise sortiert vergleichen.

```powershell
# 0. Referenz-Schema der echten DB sichern
docker exec foerder_postgres pg_dump -U foerder -d foerderdb --schema-only --no-owner > schema_ist.sql
# 1. Saubere Test-DB (echte DB unberührt)
docker exec foerder_postgres psql -U foerder -d postgres -c "CREATE DATABASE foerderdb_baseline OWNER foerder;"
docker exec foerder_postgres psql -U foerder -d foerderdb_baseline -c "CREATE EXTENSION IF NOT EXISTS vector; CREATE EXTENSION IF NOT EXISTS \"uuid-ossp\"; CREATE EXTENSION IF NOT EXISTS pg_trgm;"
# 2. Alte Skripte weg, eine Baseline gegen die leere Test-DB generieren
Remove-Item alembic\versions\*.py
$env:POSTGRES_URL = "postgresql://…@localhost:5432/foerderdb_baseline"
python -m alembic revision --autogenerate -m "baseline_konsolidiert"
#    → danach Extensions + Views + pgvector-Import von Hand ergänzen
# 3. Verifizieren: Test-DB allein aus Baseline aufbauen, Diff muss inhaltlich leer sein
docker exec foerder_postgres psql -U foerder -d foerderdb_baseline -c "DROP SCHEMA public CASCADE; CREATE SCHEMA public;"
python -m alembic upgrade head
python -m alembic check          # "No new upgrade operations detected" = Modell == DB
docker exec foerder_postgres pg_dump -U foerder -d foerderdb_baseline --schema-only --no-owner > schema_baseline.sql
git diff --no-index schema_ist.sql schema_baseline.sql
# 4. Echte DB datenerhaltend umstellen (NICHT neu aufsetzen!) — POSTGRES_URL wieder auf foerderdb
docker exec foerder_backend python -m alembic stamp --purge 0a1b2c3d4e5f
# 5. Aufräumen
docker exec foerder_postgres psql -U foerder -d postgres -c "DROP DATABASE foerderdb_baseline WITH (FORCE);"
```

Bei mehreren DBs (Server + lokal) muss jede einzeln gestampt werden.

---

## Anhang B — Wichtige Config-Dateien

- `crawler/config.py` — Crawler-Parameter (Seiten, Worker, Timeouts, `dsee_region_ids=[43]`,
  `vorfilter_skip_quellen={"dsee"}`, `regionen_zugelassen`, SAB-Kategorien) — **nicht** in `.env`.
- `ki_pipeline/config.py` — Modell-Namen (`vorfilter_model`, `extraktion_model`, `embedding_model=bge-m3`,
  `embedding_dim=1024`, `vorqualifizierung_model`), `konfidenz_schwellwert=0.70`, Timeouts.
- `api/config.py` — API-seitige Werte (Suchprofil-Modell und -Timeout, Matching-Varianten,
  Reranking-Pakete); `bge_service_url`, `embedding_model` und `embedding_dim` müssen mit
  `ki_pipeline/config.py` übereinstimmen.
- `utils/claude_kosten.py` — Claude-Modelle und Preise; Auswahl über `CLAUDE_MODELL` in `.env`.
- `.env` — nur Secrets + Infrastruktur-Verbindungen.