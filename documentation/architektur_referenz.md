# Architektur-Referenz — Förderdaten-System

> **Nachschlagewerk für Claude Code — nur öffnen, wenn gezielt danach gesucht wird.**
> Hier stehen Aufzählungen und Betriebsdetails, die zu selten gebraucht werden, um in jeder
> Sitzung geladen zu werden. Die **Verbote und Verhaltensregeln** stehen weiterhin in `CLAUDE.md`;
> diese Datei ergänzt sie, ersetzt sie nicht.
>
> Verbindliche Quellen bleiben der Code selbst: Taxonomien `utils/taxonomie.py`, Schema `db/`,
> Quellen `crawler/registry.py`, AP-Stand `README.md`.

---

## Stack — Betriebsdetails

**bge-service** (Container `foerder_bge`, 127.0.0.1:8002, Code in `bge-service/`)

- Eigener FastAPI-Service mit BGE-M3 (FlagEmbedding), liefert **dense (1024) UND sparse** über
  `POST /embed` (Ollama kann nur dense). URL zentral als `bge_service_url` in `ki_pipeline/config.py`
  UND `api/config.py`, Dimension `embedding_dim=1024`. Lokal `http://localhost:8002`,
  im Docker-Netz `http://bge:8002`.
- ⚠️ `encode(max_length=8192)` — FlagEmbeddings Default ist effektiv 512 und würde lange Texte
  abschneiden.
- Code wird NICHT gemountet (COPY im Dockerfile) → nach Änderung
  `docker compose build bge` + `docker compose up -d --force-recreate bge`.
- Sparse-Spalten (`foerderprogramme.beschreibung_sparse`, `suchprofile.freitext_sparse`) existieren,
  aber Hybrid-Suche (Stufe 3, `hybrid_aktiv`) bleibt dauerhaft `False` — auf diesem Korpus verworfen (Memory
  `project_hybrid_search`).

**Ollama** (Container `foerder_ollama`, 127.0.0.1:11434) — hält nur Generativ-Modelle, kein bge-m3 mehr

- `llama3.2:3b` — Vorfilter + KI-Vorqualifizierung (`keep_alive:-1` → bleibt im RAM)
- `qwen2.5:7b` — KI-Extraktion (Hauptmodell)
- Extraktions-Modellwechsel ist ein zurückgestellter A/B-Test → `betriebshandbuch.md` Abschnitt 5

**Weitere Dienste**

- PostgreSQL 16 + pgvector 0.8.2 — Container `foerder_postgres` (127.0.0.1:5432)
- n8n (127.0.0.1:5678, PG-DB "n8n") · Metabase (127.0.0.1:3000)
    - ⚠️ Metabase-Fragen liegen **nur** im Volume `foerder_metabase_data`, nicht im Repo. Was eine
      Frage auswertet, gehört deshalb in eine View (Alembic-Migration) — die Frage darauf ist dann
      in Minuten neu gebaut. Vorhanden: `v_matching_trichter`, `v_programm_signale`,
      `v_pruefalter_je_quelle` (D-14, Migration `d0e1f2a3b4c5`; Frage „Prüfalter je Quelle" in der
      Sammlung „Foerderdaten — Betrieb").
- Claude Sonnet API — Fallback-Extraktion (Konfidenz < 0.70), Eignungsprüfung, Matching-Reranking;
  Key in `.env` als `CLAUDE_API_KEY`
- **Log-Rotation:** neue Services brauchen `logging: *default-logging` in `docker-compose.yml`
  (json-file 10m×5), sonst wachsen Container-Logs unbegrenzt. Greift erst bei `docker compose up -d`.

---

## Projektstruktur

```
foerderdaten-system/
├── api/           # FastAPI Backend, uvicorn:8000 (worker.py → n8n-Trigger, uvicorn:8001)
├── crawler/       # BaseCrawler, Quellen-Module, Registry, db_writer, CLI
├── ki_pipeline/   # KI-Pipeline Stufe 1–3: Vorfilter, Extraktion, Embedding, CLI
├── db/            # SQLAlchemy-Modelle (10 Tabellen) + Session
├── utils/         # taxonomie.py (zentrale Vokabulare), claude_kosten.py (Modelle/Preise/Logging)
├── alembic/       # Datenbankmigrationen
├── docker/        # postgres/init.sql — pgvector, uuid-ossp, pg_trgm
├── n8n_workflows/ # Workflow-Exports (Git-Backup)
├── documentation/ # Fachliches + Technisches Konzept, Betriebshandbuch, diese Referenz, uebergabe/
├── Dockerfile     # python:3.14-slim, Code per Volume-Mount → kein Rebuild bei Änderungen
├── docker-compose.yml · requirements.txt
└── .env           # Credentials — niemals committen
```

Frontend-Betrieb: `cd frontend && npm run dev` → :5173 (Node.js-Vollpfad `C:\Program Files\nodejs\`).
Backend-Neustart nach Python-Änderung: `docker restart foerder_backend`.

---

## Datenbankschema (10 Tabellen, AP-02)

`organisations`, `users`, `anfragen`, `quellen`, `foerderprogramme`, `suchprofile`, `merkliste`,
`matching_feedback`, `matching_laeufe` (persistierte Ergebnisse + Fingerprint-Cache),
`ki_kosten_log` (Claude-Token/Kosten je Aufruf; FK je nach `aufruf_typ`:
`foerderprogramm_id | suchprofil_id | anfrage_id | organisations_id`).

`antraege`, `antrags_entscheidungen` und `wissensdatenbank_index` sind mit dem Antragsentwurf
entfallen (E-13, Migration `f2a3b4c5d6e7`). Das System ist reine Rechercheanwendung.

Ähnlichkeitsmaß ist durchgängig die Cosine Distance (0 = identisch, 2 = entgegengesetzt);
Ein Vektor-Index existiert seit 2026-11-18 nicht mehr (Migration `1b2c3d4e5f6a`, E-21).

⚠️ **Berechnet wird sie an zwei Stellen unterschiedlich** — das ist eine bewusste Entscheidung,
keine Inkonsistenz:

| Ort                                                | Wie                                                                                           | Warum                                                                                                                                                                  |
|----------------------------------------------------|-----------------------------------------------------------------------------------------------|------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| Matching Stufe 3 (`api/matching/engine.py`)        | **Python/numpy** (`_cosine`) über alle Stufe-1-Kandidaten; der IVFFlat-Index bleibt ungenutzt | exakter Recall + volle Kontrolle über `0.4·tag + 0.6·vektor`. IVFFlat liefert bei Default `probes=1` nur ~35 % Recall@20 (Issue B-06, Memory `project_ivfflat_recall`) |
| Projektideen-Strategiesuche (ausgebaut 2026-11-18) | nutzte als einzige den pgvector-Operator `<=>` und damit den Index                            | Mit dem Ausbau sind beide IVFFlat-Indizes entfernt (E-21); `<=>` nutzt heute niemand                                                                                   |

Beide rechnen identisch — geprüft. Der Unterschied liegt allein darin, ob exakt über alle
Kandidaten oder approximativ über den Index gesucht wird. Der Python-Weg skaliert linear mit dem
Bestand: bei 367 Stufe-1-Kandidaten dauern Stufe 1–3 rund 840 ms (gemessen 2026-08-31);
seit B-20 sind es typisch ~950 Kandidaten und rund 1.150 ms (gemessen 2026-09-09).

**KI-Herkunftsverfolgung** — `ki_herkunft` JSONB in `organisations` + `suchprofile`, nullable.
Struktur pro Feld `{ki_ursprung, manuell_bearbeitet, ki_zeitpunkt?, konfidenz?, ki_quelle?}`.
`ki_ursprung=true` ist unveränderlich — `merge_ki_herkunft()` (`api/schemas/ki_herkunft.py`) erzwingt
das bei jedem PATCH. `manuell_bearbeitet=true` → Frontend blendet KiBadge aus.
Details siehe Memory `project_ki_herkunft`.

---

## Crawler

**`RawRecord`** = DTO Crawler↔DB: `titel`, `foerdergeber`, `quellen_url`, `beschreibung`, `region`,
`themenfelder`, `foerderarten`, `zielgruppen`, `betrag_max`, `frist`, `extra`.

- `frist` (date|None) aus strukturierten Datumsfeldern; Rohtext → `extra["bewerbungsfrist_text"]`.
- `extra` → Spalte `begleitdokumente` (JSONB).
- `inhalts_hash` umfasst titel, foerdergeber, beschreibung, betrag_max, frist, region, themenfelder,
  foerderarten, zielgruppen → Änderung = UPDATE.
- **Multi-Region DSEE:** `crawler/config.py dsee_region_ids` (43=Sachsen, 44=Sachsen-Anhalt,
  46=Thüringen seit 2026-09-11); Vereinigung beim Crawl, Deaktivierung nur wenn in KEINER aktiven Region mehr vorhanden.
  Region-Parsing bindestrich-bewusst (Sachsen ≠ Sachsen-Anhalt).

**Registrierte Quellen** — maßgeblich ist `crawler/registry.py` (`CRAWLERS`), Bestandszahlen führt
`README.md`. Stand 2026-09-01: **9 aktive Quellen, 2172 Programme** (1966 davon KI-relevant).

`dsee` (kuratiert, Multi-Region, **einzige Quelle mit Vorfilter-Skip**), `engagementpreis`,
`foerderalternativen`, `foerderfinder_dias`, `dsz`, `deutsches_hilfswerk`
(erster API-Crawler), `sigu` (WordPress-Aggregator, Sitemap-Enumeration), `sab` (Sächsische
Aufbaubank).

Alle außer `dsee` sind konzeptionelle Grenzfälle (Preise/Aggregatoren) mit **aktivem KI-Vorfilter** —
daher NICHT in `vorfilter_skip_quellen`. Quellenspezifische Eigenheiten (Mapping, Encoding, Dedup,
Config-Blöcke) je Crawler in `quellen_referenz.md` + im Modul-Code. Dazu seit D-21 die Quelle
`kuratiert` (Import der Markdown-Dateien, eigener Schreibweg, `betriebshandbuch.md` Abschnitt 12).

---

## Kontrollierte Taxonomien — Wertelisten

Verbindlich ist `utils/taxonomie.py`. Das Frontend spiegelt jede Liste manuell in
`frontend/src/constants/taxonomie.ts` (synchron halten). Bestand re-normieren via
`python -m scripts.normalisiere_<achse> --apply`.

- **Themenfelder** (`THEMENFELDER`) = DSEE-Engagementbereiche, **14, verbatim**.
  Normierung `normalisiere_themenfelder()`, Prompt-Form `THEMENFELDER_PROMPT`.
- **Förderarten** (`FOERDERARTEN`, 7): Zuschuss, Aktionsfonds, Darlehen, Sachleistung, Beratung,
  Stipendium, Preisgelder. `FOERDERARTEN_PROMPT` + `normalisiere_foerderarten()` in allen KI-Modulen.
- **Regionen:** `BUNDESLAENDER` (16 pur, exakter Listen-Filter) vs. `REGIONEN`
  (= bundesweit + 16, Feld `region` in Org/Suchprofil).
- **Zielgruppen:** `ANTRAGSBERECHTIGTE` (Org-Typ) und Demografie (`ZIELGRUPPEN_DEMOGRAFIE`),
  Normierung `normalisiere_zielgruppen()`.
- **Antragsteller-Typ** (`ANTRAGSTELLER_TYPEN`: `organisation | ehrenamtlich | initiative`) liegt auf
  `anfragen`/`suchprofile`, NICHT auf `organisations`. `_antragsberechtigte_labels`
  (`api/matching/engine.py`) bildet daraus das Hartfilter-Set — so filtert eine Anfrage auch OHNE
  verknüpfte Org korrekt.

---

## Matching und Konfidenz — Details

**Harter Filter (Stufe 1)** lässt `antragsstatus` **`offen` und `unbekannt`** durch (`_STATUS_IM_MATCHING`,
seit 2026-09-09 → B-20); `geschlossen` fliegt raus. Dazu `url_aktiv`, Frist nicht abgelaufen, Region,
Antragsberechtigten-Achse und `betrag_min`. Region: Bei einem Bundesland im Suchprofil kommen Programme
dieses Landes, bundesweite und seit 2026-10-21 auch Programme **ohne Region** durch (C-27; die
Extraktion verwirft unbelegte KI-Regionen, unbekannt heißt nicht „anderes Land“).

**Vorfilter im Matching (seit 2026-09-21 → B-22):** kein Ausschlusskriterium mehr. Alle aktiven
Programme mit Beschreibung werden eingebettet, auch vom Vorfilter verworfene; die Extraktion (qwen/
Claude) bleibt an den Vorfilter gebunden. Verworfene Programme betreten das Claude-Fenster ohne
Abschlag — dort urteilt Claude selbst. Ohne Claude-Urteil (Schnell-Modus, KI-Fehler) zählt ihr
Endscore nur halb (`_MALUS_VORFILTER_VERWORFEN = 0.5`), damit Nominierungs- und Ortspreise keine
geprüften Treffer verdrängen.

**Dubletten im Endranking (seit 2026-09-21 → D-09):** Zwei Treffer aus verschiedenen Quellen mit
Beschreibungs-Cosine ≥ 0.85 (`_DUBLETTEN_SCHWELLE`) werden zusammengefasst: der besser gereihte
bleibt, der andere steht in seinem Feld `auch_gelistet`. Mit Claude geschieht das vor dem Kürzen
auf 20. Reine Anzeige — der Bestand bleibt unverändert; dauerhaft stilllegen geht über
`ersetzt_durch`.

**4-stufiger Trichter:** Harter Filter (SQL) → Tag-Overlap (Jaccard) → Vektorsuche (Top-50) →
KI-Reranking. **Claude bewertet die Top-50 der Stufe 3** (`_CLAUDE_FENSTER`, seit 2026-09-09 → B-21;
zuvor 20), ausgegeben werden davon die besten 20 (`_TOP_N_STUFE4`). Gold-Set-Messung: Recall@20
41,2 % (ohne Stufe 4) → 52,9 %, Median-Laufzeit 89 s. Seit 2026-10-21 bewertet Claude das Fenster
in 5 gleichzeitigen Paketen zu je 10, zufällig verteilt (`matching_rerank_pakete`, E-14 Maßnahme 9):
≈ 15 s statt ≈ 57 s; Stand für die Fortschrittsanzeige über `GET /matching/fortschritt`. KI aktiv → genau 20 Treffer
(alle mit `ki_score`); kein API-Key oder
KI-Fehler → bis 50 Treffer. Endranking-Gewichtung `0.8·ki + 0.2·vektor`; Sparse beeinflusst nur
Recall, nicht das Endranking (Memory `project_matching_trichter`).
Die Stufe-3-Sortierung ist umschaltbar (`matching_stufe3_modus`, Standard `gewichtet` =
`0.4·tag + 0.6·vektor`; `vektor`/`rrf`/`normiert` nur zum Messen, E-14 Maßnahme 8 →
`architektur_review_umsetzung.md`).

**Konfidenz-Score** — float 0.0–1.0, regelbasiert aus befüllten Feldern, keine KI-Selbstbewertung:
`foerderarten` und `antragsstatus` je +0.20, `themenfelder`/`zielgruppen`/`region` je +0.15,
`frist`/`betrag` +0.15. Unter 0.70 → automatischer Claude-Fallback.
