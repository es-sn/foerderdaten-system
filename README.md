# Förderdaten-System

> **Nicht in Betrieb · keine Pflege · kein Support.** Die Engagementstiftung Sachsen hat das System 2026 in einem
> geförderten Projekt entwickelt und im Testbetrieb erprobt. Am 07.12.2026 hat der Vorstand entschieden, es nicht
> zu betreiben. Der Code steht unter der MIT-Lizenz zur Nachnutzung bereit (siehe `LICENSE`). Was gebaut wurde,
> wie gut es funktioniert und was eine Nachnutzung zuerst angehen sollte, steht in
> [`documentation/uebergabe/systembeschreibung.md`](documentation/uebergabe/systembeschreibung.md).
>
> Nicht enthalten sind Beratungsfälle, Briefings, Testdaten, die Issue-Historie, das Logo der Stiftung
> und alle Inhalte zu Förderprogrammen (kuratierte Programmdateien, Recherche-Notizen). `kuratiert/`
> enthält nur das Format; der Import-Crawler läuft auch mit leerem Ordner.
> Issue-Kennungen wie `E-17` oder `B-21` in Code und Doku verweisen auf diese interne Historie.

Internes, self-hosted Beratungswerkzeug für Stiftungsberaterinnen: Förderprogramme sammeln,
KI-gestützt extrahieren und passende Programme für Vereine finden — **kein öffentliches SaaS-Portal**.

**Stand:** 2026-12-17 (letzter Entwicklungsstand 2026-11-18) ·
8 Crawler-Quellen plus Import kuratierter Programmdateien (`kuratiert/`, Dateien nicht enthalten) ·
regionaler Zuschnitt: Sachsen, bundesweit, europa- und weltweit · Embeddings über eigenen **bge-service**
(BGE-M3, dense; Sparse-Infrastruktur gebaut, per Default aus) · Themenfeld-Taxonomie 14 + Förderart-Set 7.
Ein frisch aufgesetztes System startet mit leerer Datenbank; die Crawler bauen den Bestand auf.

- **React-Frontend** (`frontend/`, Port 5173) — primäre UI: Fall-Workspace, CRUD, Matching, Merkliste,
  KI-Vorqualifizierung, Eignungsprüfung + PDF
- **Metabase** (Port 3000) — analytische Dashboards (Kennzahlen, Kosten, Datenqualität)
- **n8n** (Port 5678) — Zeitpläne (Antragsstatus, Wochenlauf, Alert-Lauf) und Startknöpfe für Crawler und Pipeline

---

## Dokumentation

| Dokument                                                                                         | Zweck                                                                                                     |
|--------------------------------------------------------------------------------------------------|-----------------------------------------------------------------------------------------------------------|
| **[SETUP.md](SETUP.md)**                                                                         | System von Grund auf neu aufsetzen (lokal und Kurzfassung Server)                                         |
| **[documentation/uebergabe/ki_inventar.md](documentation/uebergabe/ki_inventar.md)** | KI-Inventar: welche Modelle wofür, mit Model Cards (E-12) |
| **[documentation/uebergabe/gex45_einrichtung.md](documentation/uebergabe/gex45_einrichtung.md)** | Zielserver GEX45 Schritt für Schritt einrichten                                                           |
| **[CLAUDE.md](CLAUDE.md)**                                                                       | Architektur-Leitplanken, Datenmodell, KI-/Crawler-/Matching-Regeln                                        |
| **[documentation/betriebshandbuch.md](documentation/betriebshandbuch.md)**                       | Laufender Betrieb + Fehlersuche (Crawl/Pipeline neu starten, Backup/Restore, Troubleshooting, Monitoring) |
| **[documentation/quellen_referenz.md](documentation/quellen_referenz.md)**                       | Eigenheiten und Mapping-Entscheidungen je Crawler-Quelle, geprüfte und verworfene Quellen                 |
| `documentation/architektur_referenz.md`                                                          | Betriebsdetails, Schema, Taxonomie-Werte, Matching-Details                                                |
| `documentation/architektur_review_umsetzung.md`                                                  | Was aus dem Review umgesetzt ist, je Maßnahme; offener Modellwechsel (A8a)                                |
| `documentation/foerderdaten_system_fachliches_konzept_v3.md`                                     | Fachliches Konzept (User Stories, Personas, MVP, Workflow)                                                |
| `documentation/foerderdaten_system_technisches_konzept_v1.md`                                    | Technisches Konzept (Architektur, Datenmodell, API, KI-Pipeline)                                          |
| `documentation/uebergabe/systembeschreibung.md`                                                 | Systembeschreibung: Ergebnis, Messwerte, Grenzen, Empfehlungen                                                           |
| `frontend/README.md`                                                                             | Frontend starten, bauen, prüfen                                                                           |
| `kuratiert/FORMAT.md`                                                                            | Format der kuratierten Programm-Dateien                                                                   |

**API-Referenz:** Swagger-UI unter `http://localhost:8000/docs` (nur bei `PYTHON_ENV=development`).

---

## Architektur (Container)

| Container          | Dienst                   | Port  | Zweck                                                        |
|--------------------|--------------------------|-------|--------------------------------------------------------------|
| `foerder_postgres` | PostgreSQL 16 + pgvector | 5432  | Hauptdatenbank (Programme, Embeddings)                       |
| `foerder_ollama`   | Ollama                   | 11434 | Generativ-Modelle (Vorfilter, Vorqualifizierung, Extraktion) |
| `foerder_bge`      | bge-service (BGE-M3)     | 8002  | Embeddings dense (1024) + sparse                             |
| `foerder_backend`  | FastAPI                  | 8000  | REST-API für Frontend + n8n                                  |
| `foerder_worker`   | FastAPI                  | 8001  | Trigger für Crawler + KI-Pipeline                            |
| `foerder_n8n`      | n8n                      | 5678  | Zeitpläne und Startknöpfe                                    |
| `foerder_metabase` | Metabase                 | 3000  | Analytische Dashboards                                       |

Das Frontend hat keinen Container: `npm run build` erzeugt `frontend/dist`, auf dem Server liefert es ein
Reverse Proxy aus (vorgesehen: Caddy, E-16).

**Pipeline:** Crawler (8 Quellen + kuratiert) → KI-Pipeline (Stufe 1 Vorfilter · 2 Extraktion mit
Belegprüfung und Claude-Fallback · 3 Embedding) → 4-stufiges Matching (Harter Filter → Jaccard →
Vektorsuche → KI-Reranking in 5 Paketen). Details: `CLAUDE.md`. Vorgesehene Zeitpläne in n8n: täglich
01:00 Antragsstatus, Mo 02:00 Wochenlauf, Mo 06:00 Alert-Lauf; welcher wann aktiviert wird, steht in
SETUP Schritt 7.

---

## Projektstatus

| Arbeitspaket                                      | Status                                                           |
|---------------------------------------------------|------------------------------------------------------------------|
| AP-01 Infrastruktur (Docker, Dienste)             | ✓ Abgeschlossen                                                 |
| AP-02 Datenbankschema + Alembic                   | ✓ Abgeschlossen (seit 2026-11-18 eine Basis-Migration, E-19)    |
| AP-03 Python-Crawler                              | ✓ Abgeschlossen                                                 |
| AP-04 KI-Extraktions-Pipeline                     | ✓ Abgeschlossen (Stufe 1–3, dazu 2b/2c manuell)                 |
| AP-05 FastAPI Backend + Worker                    | ✓ Abgeschlossen                                                 |
| AP-06 4-stufiges Matching                         | ✓ Abgeschlossen                                                 |
| AP-07 Metabase-Dashboard                          | ✓ Abgeschlossen                                                 |
| AP-07.1 n8n-Eingabeformulare                      | ✗ Zurückgebaut (2026-11-17/18, C-30; Eingabe nur im Frontend)   |
| AP-08 Alert-Engine                                | ◐ Engine fertig, Mailversand noch nicht eingerichtet (C-07)      |
| AP-09 Weitere Crawler                             | ✓ 8 Quellen + Import kuratierter Dateien                        |
| AP-10 Pilot-Test und Stabilisierung               | ✓ Abgeschlossen (2026-05-25/26)                                 |
| AP-11 React-Frontend                              | ✓ Abgeschlossen                                                 |
| AP-12 KI-Vorqualifizierung + Eignungsprüfung      | ✓ Abgeschlossen                                                 |
| AP-13 KI Auto-Fill Organisationsprofil            | ✓ Abgeschlossen                                                 |
| AP-14 KI-Suchprofil-Ableitung + Projektidee       | ✓ Abgeschlossen; Förder-Strategie (US-4.2) ausgebaut 2026-11-18 |
| AP-15 Antrag-Wizard mit Auto-Fill                 | ✗ Zurückgebaut (2026-10-20, E-13)                               |
| AP-24 Antragsteller-Typ                           | ✓ Abgeschlossen (2026-07-02)                                    |
| AP-25 Eigenanteil/Förderquote (Programmseite)     | ✓ Abgeschlossen (2026-07-02)                                    |
| AP-27 Kuratierte Programm-Direkteingabe (Phase 1) | ✓ Abgeschlossen (2026-07-02); Phase 2 (PDF) nicht umgesetzt     |
| Matching-Qualität (Fix A/B/C) + Lernschleife      | ✓ Abgeschlossen                                                 |
| bge-service (Embeddings dense + sparse)           | ✓ Abgeschlossen                                                 |
| Architektur-Review KI-Pipeline (E-14, E-20)       | ◐ Umgesetzt bis auf den Modellwechsel (A8a, offen)               |

Entfallen: AP-16 (Antragswissensdatenbank) mit dem Antragsentwurf; das System ist reine
Rechercheanwendung. Offen/übersprungen: AP-17–23. Empfehlungen für eine Nachnutzung →
`documentation/uebergabe/systembeschreibung.md`.

---

## Häufige Befehle

```powershell
# Dienste
docker compose up -d                 # alle starten
docker compose down                  # stoppen (Daten bleiben in Volumes)
docker compose ps                    # Status
docker compose logs -f backend       # Logs (backend|worker|postgres|n8n|bge)
docker compose restart backend       # nach Python-Änderung neu starten (Code ist eingebunden)

# Backup (alle drei Datenbanken, 30 Tage) – Details im Betriebshandbuch
powershell -ExecutionPolicy Bypass -File scripts\backup_db.ps1

# Datenbank-Shell
docker exec -it foerder_postgres psql -U foerder -d foerderdb

# Tests (ohne Netz und DB)
.\.venv\Scripts\python.exe -m pytest

# Frontend (Entwicklung)
cd frontend; & "C:\Program Files\nodejs\npm.cmd" run dev
```

Erstinstallation, Modelle laden, Migrationen, Crawler/Pipeline-Läufe → **[SETUP.md](SETUP.md)**.

---

## Sicherheitshinweise

- **`.env` niemals committen** — bereits in `.gitignore`
- **`N8N_ENCRYPTION_KEY` niemals ändern** — macht alle gespeicherten n8n-Credentials unbrauchbar
- **`n8n_workflows/`** nach jeder Änderung in n8n neu exportieren und committen (D-05)
- Server: `PYTHON_ENV=production` (Swagger aus, CORS nur für `CORS_ORIGINS`), Reverse Proxy mit HTTPS,
  Admin-Oberflächen nur per SSH-Tunnel — siehe `documentation/uebergabe/gex45_einrichtung.md`

---

## Lizenz

MIT, siehe [`LICENSE`](LICENSE).
