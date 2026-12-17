# Förderdaten-System — Projektkontext für Claude Code

> **WICHTIG — Shell-Pflicht:** Windows 11. Verwende IMMER das `PowerShell`-Tool für Shell-Befehle —
> NIEMALS `Bash` (nicht verfügbar, schlägt immer fehl). Pfadtrennzeichen `\`, nicht `/`.

## Sprache

Antworte immer auf **Deutsch** (Erklärungen, Code-Kommentare, Fehler, Vorschläge).
Übliche technische Begriffe dürfen englisch bleiben.

## Was das System macht

Internes, self-hosted Beratungswerkzeug für Stiftungsberaterinnen: Förderprogramme sammeln,
KI-gestützt extrahieren und passende Programme für Vereine finden — **kein öffentliches SaaS-Portal**.
Oberflächen: **React-Frontend** (primäre UI), **Metabase** (analytische Dashboards),
**n8n** (Crawler-Trigger + Alert-Workflows).

## Leitplanken und Nachschlagewerke

- Fachliches Konzept (User Stories, Personas, MVP, Workflow): `documentation/foerderdaten_system_fachliches_konzept_v3.md`
- Technisches Konzept (Architektur, Datenmodell, API, KI-Pipeline, Arbeitspakete): `documentation/foerderdaten_system_technisches_konzept_v1.md`
- **Architektur-Referenz** (Betriebsdetails, Projektbaum, Schema, Quellenliste, Taxonomie-Werte,
  Matching-Details): `documentation/architektur_referenz.md`
- Projektstatus + Arbeitspakete: `README.md` · Empfehlungen: `documentation/uebergabe/systembeschreibung.md`
- Betrieb, Läufe, Fehlersuche: `documentation/betriebshandbuch.md` · Eigenheiten je Quelle:
  `documentation/quellen_referenz.md` · Stand des Architektur-Reviews: `documentation/architektur_review_umsetzung.md`

Vor größeren Änderungen prüfen, ob die Aufgabe in den Konzepten schon beschrieben ist. Änderungen an
Architektur, Datenmodell, Matching, Crawling- oder KI-Pipeline oder MVP-Scope nicht stillschweigend
vornehmen — Abweichungen explizit benennen und begründen.

## Technischer Stack (lokal, Windows 11)

Python 3.14, FastAPI, SQLAlchemy (sync für Alembic, async für API), Alembic; venv `.venv/`.
Dienste als Docker-Container: PostgreSQL 16 + pgvector (`foerder_postgres`:5432),
**bge-service** (`foerder_bge`:8002, Embeddings), **Ollama** (`foerder_ollama`:11434, Generativ),
n8n:5678, Metabase:3000. Claude Sonnet API in 8 Aufrufen: Reranking, Eignungsprüfung, Org- und
Programm-Autofill, Projektidee schärfen sowie als Fallback für Extraktion, Suchprofil-Ableitung und
Vorqualifizierung. Standard `claude-sonnet-4-6`; Umschalten über `CLAUDE_MODELL` in `.env`, auf
`claude-sonnet-5-5` erst nach der Messung (A8a, `architektur_review_umsetzung.md`).

- `bge_service_url` und `embedding_dim=1024` liegen in `ki_pipeline/config.py` UND `api/config.py` —
  **nie hardcoden**
- bge-service-Code wird NICHT gemountet → nach Änderung `docker compose build bge` + `up -d --force-recreate bge`
- Neue Services brauchen `logging: *default-logging` in `docker-compose.yml`, sonst wachsen die Logs unbegrenzt
- Ports, Modellzuordnung, `max_length`-Fallstrick, Sparse-Status → Architektur-Referenz

## Datenbankschema

10 Tabellen (Liste + `ki_herkunft`-Struktur → Architektur-Referenz). Regeln:

- Alle Embeddings `VECTOR(1024)` — immer bge-m3, nie andere Dimension
- UUID als Primary Key überall
- Schema-Änderungen **immer** als Alembic-Migration — kein manuelles SQL. Seit 2026-11-18 gibt es eine
  Basis-Migration (`0a1b2c3d4e5f`, E-19); neue Migrationen bauen darauf auf. Zusammenfassen: SETUP Anhang A
- `ki_ursprung=true` in `ki_herkunft` ist unveränderlich — `merge_ki_herkunft()` erzwingt das bei jedem PATCH

## Crawler-Architektur-Regeln

- `RawRecord` = DTO Crawler↔DB (Feldliste → Architektur-Referenz)
- `foerderarten` ist im RawRecord IMMER `[]` — die KI (Stufe 2) befüllt es
- `themenfelder` liefert der Crawler direkt aus DSEE-Engagementbereichen (normiert);
  qwen überschreibt sie NICHT (nur Lückenfüller)
- `antragsstatus` wird **regelbasiert** in `db_writer._leite_antragsstatus` abgeleitet
  (Frist + Rolling-Keywords), kein LLM
- `region` heißt überall `region` (nicht `regionen`)
- Quellen sind in `crawler/registry.py` registriert; nur `dsee` hat Vorfilter-Skip, alle anderen
  laufen mit aktivem KI-Vorfilter. Neue Quelle via `/crawler`-Skill anlegen.
- Regionaler Zuschnitt (2026-11-17): Nach jedem Crawl bleiben nur Sachsen, bundesweit, europa- und
  weltweit aktiv (`regionen_zugelassen` in `crawler/config.py`); leere Region bleibt
- **Kuratierter Kern** (`kuratiert/`, D-21): eine Markdown-Datei je Programm nach `kuratiert/FORMAT.md`,
  befüllt mit dem Skill `/kuratieren`, Inhalt nur aus Ursprungsquellen mit Beleg. Der Import-Crawler
  `kuratiert` liest **jede** `.md` dort — Recherche-Notizen gehören nach `recherche/` (beides in dieser Fassung nicht enthalten). Ein kuratierter
  Datensatz ersetzt die Crawler-Fassung desselben Programms per `ersetzt_durch`
- Eigenheiten je Quelle → `documentation/quellen_referenz.md` (bei neuer Quelle dort ergänzen),
  Bestandszahlen → `README.md`

## KI-Architektur-Regeln

- **Vorfilter** (`llama3.2:3b`): nur JSON `{relevant: bool, reason: str}`
- **Extraktion** (`qwen2.5:7b`): strukturiertes JSON; `konfidenz_score` regelbasiert; bei < 0.70
  automatisch Claude-Fallback. Die Belegprüfung (`utils/belegpruefung.py`) setzt KI-Werte für Betrag,
  Frist, Quote und Region ohne Fundstelle im Text auf null (Vermerk in `ki_anmerkung`); die Konfidenz
  zählt nur belegte Felder. Crawler-Felder werden nicht geprüft
- **KI-Vorqualifizierung** (`llama3.2:3b`, `keep_alive:-1`): JSON `{themenfelder, zielgruppe,
  foerderart, weiterleitungshinweis}`; Claude-Fallback; Ergebnis → `anfragen.ki_einschaetzung`
- **Eignungsprüfung** (Claude Sonnet only): Ampel je Programm — Präzision hat Vorrang.
  PDF-Export ohne zweiten Claude-Aufruf (Frontend schickt Ergebnisse im Body). Feste Regeln in Python
  gehen Claude vor (`wende_feste_regeln_an`: verstrichene Frist, Mindestbetrag über Wunschbetrag);
  ausgelassene Programme erscheinen als `nicht_geprueft`. Das PDF geht nie automatisch an den Verein,
  erst nach Bestätigung durch das Fachteam
- **Embeddings**: immer bge-m3 via bge-service, nie über Ollama
- **KI-generierte Felder IMMER markieren, niemals halluzinieren** — fehlende Daten null/leer lassen,
  nicht erraten
- **Fremdtext (Crawl-Beschreibungen, live geholte Seiten, Freitext aus Anfragen und Organisationsprofilen)
  nie roh in einen Prompt** — immer durch
  `utils/prompt_schutz.fremdtext()`, und `FREMDTEXT_HINWEIS` in den System-Prompt (C-16). Bei
  `llama3.2:3b` reicht das nicht: dort entscheidet die Regel in `_vorentscheidung` vor dem Modell
- Alle Claude-Modellnamen + Preise zentral in `utils/claude_kosten.py` (nie hardcoden);
  jeder Claude-Aufruf schreibt in `ki_kosten_log`
- Claude-Aufrufe laufen über `utils/claude_aufruf.frage` / `frage_async` mit einem Pydantic-Modell
  als Antwortschema (Structured Outputs, E-14). Kein JSON aus dem Prompt erbitten und reparieren.
  Antwortmodelle ohne Wertgrenzen, Grenzen im Code klemmen.
- Unit-Tests unter `tests/`: `.venv\Scripts\python.exe -m pytest` (ohne Netz und DB)

### Kontrollierte Taxonomien — zentral in `utils/taxonomie.py`, nie hardcoden

Wertelisten und Normierungsfunktionen → Architektur-Referenz. Zwei Fallstricke, die beim Arbeiten
mit den Listen jedes Mal zählen:

- ⚠️ Zwei Themenfelder tragen ein Komma im Namen (`Kultur, Medien und Musik`,
  `Umwelt-/Naturschutz, Klimaschutz und Tierschutz`) — sie bleiben je EIN Wert, darum ist der
  `THEMENFELDER_PROMPT`-Separator `" | "` und nicht das Komma.
- ⚠️ Zielgruppen haben ZWEI Achsen: `ANTRAGSBERECHTIGTE` (Org-Typ, wer darf beantragen) vs.
  Demografie (wem nützt es). NUR der Org-Typ filtert in Matching-Stufe 1;
  **Demografie darf NIE ausschließen.**

Das Frontend spiegelt jede Liste manuell in `frontend/src/constants/taxonomie.ts` — synchron halten;
`tests/test_taxonomie.py` schlägt fehl, wenn die Listen auseinanderlaufen.

## Fachliche Kernbegriffe

- **Suchprofil:** Konfigurationsobjekt mit Filterparametern für eine Beratungsanfrage
- **Matching:** 4-stufig — Harter Filter (SQL) → Tag-Overlap (Jaccard) → Vektorsuche → KI-Reranking.
  Gewichtung und Trefferzahlen → Architektur-Referenz
- **Konfidenz-Score:** float 0.0–1.0, regelbasiert aus befüllten Feldern — keine KI-Selbstbewertung
- **Beraterin:** interne Nutzerin (Stiftungsmitarbeiterin), nicht öffentlich

## Arbeitspakete

Stand aller AP → **`README.md`** (dort mitpflegen, nicht hier). Das System ist reine
Rechercheanwendung: Antragsentwurf (AP-15) und Wissensdatenbank (AP-16) sind zurückgebaut (E-13).
Offen/übersprungen: AP-17–23.

**Feature-Freeze seit 2026-11-17 (E-17):** keine neuen Funktionen, nur Betrieb, Übergabe und Ordnung
im Repo. Seit 2026-12-07 nicht in Betrieb (Vorstandsentscheidung).

## Code-Regeln

- Type Hints überall (Python 3.14)
- Konfiguration via pydantic-settings aus `.env` — kein `os.getenv` direkt
- Kommentare nur wenn das WARUM nicht offensichtlich ist — kein Was-Kommentar
- Fehler nie stillschweigend schlucken — immer mit Python `logging` loggen
- Kein Code für hypothetische Zukunfts-Features — nur was das aktuelle AP verlangt
- Kurze Funktionen, sinnvolle Namen — kein Overengineering
- Änderungen an Betrieb, Wochenlauf, Containern oder Routineskripten ziehen
  `documentation/betriebshandbuch.md` in derselben Änderung nach (E-06)

## Doku sparsam lesen (Tokenverbrauch)

- Nie eine ganze Datei lesen, wenn ein Ausschnitt reicht: erst nach dem Bezeichner suchen, dann gezielt lesen.
- Konzeptdokumente und Architektur-Referenz sind Nachschlagewerke, nicht vorab laden.
