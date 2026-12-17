Technisches Konzept — KI-gestütztes Förderdaten-System · Intern

**TECHNISCHES KONZEPT**

KI-gestütztes Förderdaten-System

Abgeleitet aus Fachlichem Konzept v3.0 · Internes Arbeitsdokument

| **Version**    | 1.0                                  |
|----------------|--------------------------------------|
| **Stand**      | April 2026                           |
| **Zielgruppe** | Entwicklungsteam, DevOps, IT-Leitung |
| **Basis**      | Fachliches Konzept v3.0 · April 2026 |

> **Änderungsvermerk 2026-10-20:**
>
> - **Antragsentwurf zurückgebaut (E-13):** Tabellen `antraege`, `antrags_entscheidungen`,
>   `wissensdatenbank_index`, die Spalte `pflichtfelder_antrag` und `ki_kosten_log.antrag_id`
>   sind entfernt (Migration `f2a3b4c5d6e7`). Abschnitte zu AP-15, AP-16 und zum Antrags-Auto-Fill
>   gelten nicht mehr.
> - **Frontend React 19 + Vite statt Next.js (AP-11, 2026-05-27):** eine Single-Page-App ohne
>   Server-Rendering und ohne eigenen Container (`frontend/README.md`). Wo dieses Konzept Next.js, Port
>   3001 oder einen Frontend-Container nennt, ist das der ursprüngliche Plan.
> - **Keine Vektor-Indizes (E-21, 2026-11-18):** Die IVFFlat-Indizes und die Spalte
>   `organisations.kurzbeschreibung_embedding` sind entfernt (Migration `1b2c3d4e5f6a`). Die Index-Tabelle
>   und die IVFFlat-Parameter in Abschnitt 3 beschreiben den ursprünglichen Plan.
> - **Weitere Abweichungen kommen aus dem Architektur-Review (E-14):** Belegprüfung, Konfidenz
>   nach Beleg, Hartfilter und Modellwechsel. Sie stehen in
>   `documentation/architektur_review_umsetzung.md` und werden je Schritt eingearbeitet.

# **Inhaltsverzeichnis**

# **1 Technischer Kontext und Architekturprinzipien**

Dieses technische Konzept übersetzt die fachlichen Anforderungen des Konzepts v3.0 in konkrete
Technologieentscheidungen, Schnittstellen, Datenmodelle und Arbeitspakete. Es richtet sich an das Entwicklungsteam und
die technische Betriebsverantwortung.

## **1.1 Leitprinzipien**

- Self-hosted first: Alle Komponenten laufen auf eigenem VPS. Externe API-Abhängigkeiten werden auf ein Minimum
  reduziert und sind jederzeit durch lokale Alternativen ersetzbar.

- Monorepo, kein Microservice-Chaos: Das System ist ein einzelner Python-/Next.js-Stack auf einem Server — keine
  Kubernetes-Komplexität im MVP.

- KI als Werkzeug, nicht als Blackbox: Jeder KI-generierte Text ist als solcher markiert, editierbar und versioniert.
  Halluzination wird durch strukturierte Prompts und Konfidenz-Scores begrenzt.

- Daten gehören der Stiftung: PostgreSQL als einzige Datenquelle der Wahrheit. Kein Vendor-Lock-in bei Vektordatenbank
  oder Embedding-Modell.

- Progressive Enhancement: MVP liefert echten Mehrwert. Jede Ausbaustufe ergänzt — nichts wird umgebaut.

## **1.2 Stack-Entscheidungen im Überblick**

| **Bereich**          | **Technologie**                                | **Begründung**                                                                         | **Alternative**               |
|----------------------|------------------------------------------------|----------------------------------------------------------------------------------------|-------------------------------|
| Server               | Hetzner CX31 (8 GB) → CX41 (16 GB)             | RAM für Ollama-Modelle; ~20 €/Mo                                                       | AWS EC2, DigitalOcean         |
| Container            | Docker Compose                                 | Einfaches Lifecycle-Management; kein K8s-Overhead                                      | Podman, bare metal            |
| Reverse Proxy        | Caddy                                          | Automatisches HTTPS, einfache Config                                                   | Nginx, Traefik                |
| Datenbank            | PostgreSQL 16 + pgvector                       | Relational + Vektorsuche in einem System                                               | MySQL + Pinecone              |
| Crawler              | Python 3.12 (httpx, Playwright, pdfplumber)    | Robuster als n8n für 50+ heterogene Quellen                                            | Scrapy                        |
| *(Abweichung)*       | Python **3.14** statt 3.12                     | Windows-11-Entwicklungsumgebung; keine Kompatibilitätsprobleme                         | —                             |
| Embedding            | ~~nomic-embed-text (Ollama)~~                  | ~~768-dim~~, kostenlos, self-hosted                                                    | OpenAI text-embedding-3-small |
| *(Abweichung)*       | **bge-m3** via eigenem **bge-service**         | **1024-dim**, dense + sparse; ersetzt nomic (Wechsel 2026-06-07, Migr. `c1d2e3f4a5b6`) | —                             |
| LLM Vorfilter        | llama3.2:3b (Ollama)                           | Günstig, schnell, reicht für Ja/Nein-Klassifikation                                    | qwen2.5:3b                    |
| LLM Extraktion       | qwen2.5:7b (Ollama) + Claude Sonnet (Fallback) | Lokal für 80% der Fälle; API für komplexe                                              | mistral-nemo                  |
| Scheduler            | n8n (self-hosted)                              | Visueller Cron + Webhook-Orchestration                                                 | Celery, APScheduler           |
| Frontend MVP         | Metabase (self-hosted)                         | SQL-Dashboards ohne Frontend-Entwicklung                                               | Redash                        |
| Frontend Vollausbau  | Next.js 15 (App Router)                        | Wizard, Auto-Fill, Echtzeit-Kollaboration                                              | SvelteKit, Nuxt               |
| *(Abweichung AP-11)* | **React 19 + Vite** (kein SSR/App Router)      | Einfacher Stack, kein SSR benötigt; kein eigener Container — statisch ausgeliefert     | —                             |
| Alert-Mail           | Resend.com                                     | 3.000 Mails/Mo gratis; einfache API                                                    | Postmark, SMTP                |
| Backup               | pg_dump → Hetzner Volume                       | Tägliches Snapshot-Backup                                                              | S3-kompatibel                 |

# **2 Datenbankschema**

Das Schema folgt einer strikten Normalisierung. Alle ENUM-Typen werden als PostgreSQL-ENUMs definiert, nicht als
TEXT-Freifelder, um Konsistenz bei Filtern und Abfragen zu gewährleisten.

## **2.1 Tabellen und Spalten**

### **organisations**

| **Spalte**                 | **Typ**         | **Constraint**                | **Beschreibung**                               |
|----------------------------|-----------------|-------------------------------|------------------------------------------------|
| id                         | UUID            | PK, default gen_random_uuid() | Primärschlüssel                                |
| name                       | TEXT            | NOT NULL                      | Offizieller Organisationsname                  |
| rechtsform                 | rechtsform_enum | NOT NULL                      | e_v, ggmbh, gug, stiftung, informell, sonstige |
| region                     | TEXT            | NOT NULL                      | Bundesland oder 'bundesweit'                   |
| themenfelder               | TEXT[]          | NOT NULL, default '{}'        | Array aus Themen-Tags                          |
| zielgruppen                | TEXT[]          |                               | Array aus Zielgruppen-Tags                     |
| kurzbeschreibung           | TEXT            | max 1.000 Zeichen             | Freitext für KI-Matching + Embedding           |
| kurzbeschreibung_embedding | VECTOR(1024)    |                               | bge-m3 Embedding                               |
| website                    | TEXT            |                               | URL, optional                                  |
| gruendungsjahr             | SMALLINT        |                               | Gründungsjahr, optional                        |
| vereinsregister_nr         | TEXT            |                               | Vereinsregisternummer, optional                |
| created_at                 | TIMESTAMPTZ     | NOT NULL, default now()       | Erstellungszeitpunkt                           |
| updated_at                 | TIMESTAMPTZ     | NOT NULL, default now()       | Letztes Update                                 |

### **anfragen**

| **Spalte**              | **Typ**             | **Constraint**                         | **Beschreibung**                                               |
|-------------------------|---------------------|----------------------------------------|----------------------------------------------------------------|
| id                      | UUID                | PK                                     | Primärschlüssel                                                |
| organisations_id        | UUID                | FK → organisations, ON DELETE SET NULL | Verknüpfte Organisation                                        |
| beraterin_id            | UUID                | FK → users                             | Zuständige Beraterin                                           |
| status                  | anfrage_status_enum | NOT NULL, default 'neu'                | neu, in_bearbeitung, wartend, abgeschlossen                    |
| anliegen_freitext       | TEXT                | NOT NULL, max 2.000 Zeichen            | Beschreibung des Anliegens                                     |
| projektidee_freitext    | TEXT                | max 1.000 Zeichen                      | Grobe Projektidee                                              |
| gewuenschter_betrag     | NUMERIC(12,2)       |                                        | Gewünschte Fördersumme                                         |
| foerderart_wunsch       | TEXT[]              |                                        | Array: Zuschuss, Darlehen, etc.                                |
| ki_einschaetzung        | JSONB               |                                        | KI-Vorqualifizierung: Themen, Förderart, Weiterleitungshinweis |
| notizen                 | TEXT                |                                        | Interne Notizen der Beraterin                                  |
| created_at / updated_at | TIMESTAMPTZ         | NOT NULL                               | Zeitstempel                                                    |

### **suchprofile**

| **Spalte**              | **Typ**       | **Constraint**         | **Beschreibung**                                  |
|-------------------------|---------------|------------------------|---------------------------------------------------|
| id                      | UUID          | PK                     | Primärschlüssel                                   |
| anfrage_id              | UUID          | FK → anfragen          | Verknüpfte Anfrage                                |
| organisations_id        | UUID          | FK → organisations     | Verknüpfte Organisation                           |
| themenfelder            | TEXT[]        | NOT NULL               | Suchparameter: Themenfelder                       |
| foerderarten            | TEXT[]        |                        | Zuschuss, Aktionsfonds, Preis, etc.               |
| region                  | TEXT          |                        | Bundesland oder 'bundesweit'                      |
| betrag_min / betrag_max | NUMERIC(12,2) |                        | Förderhöhe-Fenster                                |
| projektphase            | TEXT          |                        | Pilot, Skalierung, Strukturförderung, etc.        |
| freitext_beschreibung   | TEXT          | max 2.000 Zeichen      | Semantische Suche: Was soll das Projekt bewirken? |
| freitext_embedding      | VECTOR(1024)  |                        | Embedding des Freitexts                           |
| alert_aktiv             | BOOLEAN       | NOT NULL, default true | Wöchentliche Alerts ein/aus                       |
| ki_konfidenz            | JSONB         |                        | Konfidenz-Indikator je Feld bei KI-Ableitung      |
| created_at / updated_at | TIMESTAMPTZ   | NOT NULL               | Zeitstempel                                       |

### **foerderprogramme**

| **Spalte**              | **Typ**            | **Constraint**            | **Beschreibung**                                         |
|-------------------------|--------------------|---------------------------|----------------------------------------------------------|
| id                      | UUID               | PK                        | Primärschlüssel                                          |
| quellen_id              | UUID               | FK → quellen              | Crawling-Quelle                                          |
| name                    | TEXT               | NOT NULL                  | Offizieller Programmname                                 |
| foerdergeber            | TEXT               | NOT NULL                  | Name der fördernden Stelle                               |
| beschreibung            | TEXT               |                           | Paraphrasierter Beschreibungstext                        |
| beschreibung_embedding  | VECTOR(1024)       |                           | bge-m3 Embedding der Beschreibung                        |
| foerderarten            | TEXT[]             | NOT NULL, default '{}'    | Zuschuss, Darlehen, Preis, etc.                          |
| themenfelder            | TEXT[]             | NOT NULL, default '{}'    | Themen-Tags (KI-extrahiert)                              |
| zielgruppen             | TEXT[]             | NOT NULL, default '{}'    | e_v, ggmbh, Einzelperson, etc.                           |
| region                  | TEXT[]             | NOT NULL, default '{}'    | Bundesland-Array oder ['bundesweit']                     |
| betrag_min / betrag_max | NUMERIC(12,2)      |                           | Förderbetragsrahmen                                      |
| frist                   | DATE               |                           | Bewerbungsschluss                                        |
| antragsstatus           | antragsstatus_enum | NOT NULL, default 'offen' | offen, geschlossen, laufend, unbekannt                   |
| pflichtfelder_antrag    | JSONB              |                           | Strukturierte Pflichtfelder für Wizard (aus Begleitdok.) |
| begleitdokumente        | JSONB              |                           | Array: {name, url, typ} — Richtlinien, Formulare         |
| konfidenz_score         | FLOAT              | CHECK 0.0–1.0             | KI-Extraktionssicherheit                                 |
| inhalts_hash            | TEXT               | UNIQUE                    | SHA-256 des Rohseiteninhalts (Änderungserkennung)        |
| letzter_crawl           | TIMESTAMPTZ        |                           | Letzter erfolgreicher Crawl                              |
| created_at / updated_at | TIMESTAMPTZ        | NOT NULL                  | Zeitstempel                                              |

### **antraege + antrags_entscheidungen**

| **Spalte**                 | **Typ**            | **Constraint**        | **Beschreibung**                                                         |
|----------------------------|--------------------|-----------------------|--------------------------------------------------------------------------|
| id                         | UUID               | PK                    | Primärschlüssel Antrag                                                   |
| anfrage_id                 | UUID               | FK → anfragen         | Verknüpfte Anfrage                                                       |
| organisations_id           | UUID               | FK → organisations    | Antragstellende Organisation                                             |
| foerderprogramm_id         | UUID               | FK → foerderprogramme | Ziel-Förderprogramm                                                      |
| status                     | antrag_status_enum | NOT NULL              | entwurf, in_pruefung, freigegeben, eingereicht                           |
| inhalt                     | JSONB              | NOT NULL              | Strukturierte Antragsfelder je Förderprogramm                            |
| version                    | INTEGER            | NOT NULL, default 1   | Versionsnummer (erhöht bei jeder Speicherung)                            |
| versionshistorie           | JSONB              |                       | Array vorheriger Versionen {version, inhalt, gespeichert_von, timestamp} |
| kommentare                 | JSONB              |                       | Array: {text, autor, timestamp, sichtbar_fuer_verein}                    |
| autofill_quellen           | JSONB              |                       | Welche Felder wurden wie befüllt (Profil/Wissensdatenbank/KI)            |
| — antrags_entscheidungen — |                    |                       | 1:1 verknüpft mit antraege.id                                            |
| entscheid                  | entscheid_enum     |                       | bewilligt, abgelehnt, zurueckgezogen, ausstehend                         |
| entscheid_datum            | DATE               |                       | Datum des Bescheids                                                      |
| bewilligter_betrag         | NUMERIC(12,2)      |                       | Bei Bewilligung                                                          |
| ablehnungsgrund_kategorie  | TEXT               |                       | formaler_fehler, passung, budget, frist, sonstiges                       |
| ablehnungsgrund_freitext   | TEXT               |                       | Freitext-Begründung                                                      |

### **wissensdatenbank_index**

| **Spalte**         | **Typ**      | **Constraint**        | **Beschreibung**                                          |
|--------------------|--------------|-----------------------|-----------------------------------------------------------|
| id                 | UUID         | PK                    | Primärschlüssel                                           |
| antrag_id          | UUID         | FK → antraege, UNIQUE | 1:1 mit Antrag                                            |
| volltext_embedding | VECTOR(1024) |                       | Embedding des gesamten Antragstexts                       |
| schlagworte        | TEXT[]       |                       | KI-extrahierte Schlüsselthemen                            |
| foerdergeber_id    | TEXT         |                       | Normierter Fördergeber-Name (für Lookup)                  |
| themenfelder       | TEXT[]       |                       | Kopie aus Förderprogramm (denormalisiert für Performance) |
| entscheid_status   | TEXT         |                       | bewilligt │ abgelehnt │ ausstehend                        |
| indexiert_am       | TIMESTAMPTZ  | NOT NULL              | Zeitpunkt der Indexierung                                 |

## **2.2 Indizes**

| **Index**                                 | **Typ**             | **Zweck**                                         |
|-------------------------------------------|---------------------|---------------------------------------------------|
| foerderprogramme.themenfelder             | GIN                 | Tag-Array-Overlap-Suche (&&-Operator)             |
| foerderprogramme.region                   | GIN                 | Regions-Filter                                    |
| foerderprogramme.zielgruppen              | GIN                 | Zielgruppen-Filter                                |
| foerderprogramme.antragsstatus            | B-Tree              | Status-Filter (offen/geschlossen)                 |
| foerderprogramme.frist                    | B-Tree              | Frist-Sortierung und -Filter                      |
| foerderprogramme.beschreibung_embedding   | IVFFlat (lists=100) | Vektorsuche — erst ab 1.000+ Einträgen aktivieren |
| wissensdatenbank_index.volltext_embedding | IVFFlat (lists=50)  | Wissensdatenbank-Ähnlichkeitssuche                |
| suchprofile.freitext_embedding            | IVFFlat (lists=20)  | Profil-zu-Programm-Matching                       |
| antraege.organisations_id, status         | B-Tree (Compound)   | Organisations-Antragsübersicht                    |

# **3 KI-Pipeline und Prompt-Design**

## **3.1 Crawling-Pipeline (wöchentlich, Montag 03:00 Uhr)**

Die Pipeline ist dreistufig und kostenoptimiert. Nur bei inhaltlicher Änderung werden KI-API-Calls ausgelöst.

- n8n Cron-Trigger startet Python-Script crawl_all.py

- Für jede konfigurierte Quelle: HTTP-Request (httpx) oder Playwright-Session

- SHA-256 Hash des Rohseiteninhalts wird mit gespeichertem Hash verglichen

- Identisch → Übersprungen. Kein API-Call, kein DB-Update.

- Geändert → Weiterleitung an KI-Pipeline Stufe 1 (Vorfilter)

- Vorfilter (llama3.2:3b): Ist die Änderung inhaltlich relevant für Förderprogramme? → Ja/Nein

- Nein → Hash in DB aktualisieren, Ende. Ja → Weiterleitung an Extraktion

- Extraktion: qwen2.5:7b (lokal) → Falls Konfidenz < 0.70: Claude Sonnet (API-Fallback)

- Strukturierter JSON-Output wird validiert und in foerderprogramme geschrieben

- Embedding der Beschreibung wird per bge-m3 (bge-service) erzeugt und in pgvector gespeichert

- Änderungsprotokoll wird geschrieben

- Alert-Engine prüft: Matcht neues/geändertes Programm ein aktives Suchprofil?

## **3.2 Prompt-Templates**

### **Vorfilter-Prompt (llama3.2:3b)**

| **Vorfilter-Prompt** System: "Du bist ein Klassifikator. Antworte nur mit JSON: {relevant: true/false, reason: string}"  User: "Der folgende Webseiteninhalt hat sich verändert. Handelt es sich bei der Änderung um relevante Informationen zu einem Förderprogramm, einer Stiftungsausschreibung oder einem Förderwettbewerb? Inhalt: [CONTENT_DIFF]" |
|---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|

### **Extraktions-Prompt (qwen2.5:7b / Claude Sonnet)**

| **Extraktions-Prompt** System: "Du bist ein Datenextraktor für Förderprogramme. Antworte AUSSCHLIESSLICH mit validem JSON. Keine Erklärungen."  User: "Extrahiere alle verfügbaren Informationen aus dem folgenden Förderprogram-Text und gib sie als JSON zurück: {   name: string,   foerdergeber: string,   beschreibung: string (paraphrasiert, max. 400 Wörter),   foerderarten: string[],   themenfelder: string[],   zielgruppen: string[],   region: string[],   betrag_min: number│null,   betrag_max: number│null,   frist: string│null (ISO 8601),   pflichtfelder_antrag: {feld: string, beschreibung: string}[]│null,   konfidenz_score: number (0.0-1.0) }  Inhalt: [CONTENT]" |
|----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|

### **Matching-Ranking-Prompt (Claude Sonnet, Top-20-Reranking)**

| **Matching-Ranking-Prompt** System: "Du bewertest die Passung von Förderprogrammen zu einem Organisationsprofil. Antworte mit JSON-Array."  User: "Organisation: [ORG_PROFIL_JSON] Projektbeschreibung: [PROJEKT_JSON]  Bewerte folgende Förderprogramme und gib je ein Rating (0-100) sowie eine ein-Satz-Begründung zurück: [PROGRAMME_JSON_ARRAY]" |
|-------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|

## **3.3 Embedding-Strategie**

- Modell: bge-m3 (1024 Dimensionen, via eigenem bge-service; ersetzt nomic-embed-text seit 2026-06-07)

- Embeddings werden erzeugt für: foerderprogramme.beschreibung, suchprofile.freitext_beschreibung,
  organisations.kurzbeschreibung, wissensdatenbank_index.volltext (Gesamtantragstext)

- Ähnlichkeitsmaß: Cosine Distance (pgvector <=> Operator)

- **Abweichung in der Umsetzung (vermerkt 2026-08-31, → Issue B-06):** Das Ähnlichkeitsmaß ist wie
  entworfen die Cosine Distance, aber **Matching-Stufe 3 berechnet sie in Python/numpy**
  (`_cosine` in `api/matching/engine.py`) über alle Stufe-1-Kandidaten — der `<=>`-Operator und
  damit der IVFFlat-Index werden dort **nicht** genutzt. Grund: exakter Recall und volle Kontrolle
  über die Gewichtung `0.4·tag + 0.6·vektor`; IVFFlat liefert bei Default `probes=1` nur ~35 %
  Recall@20. Der Entwurf ist damit im Maß erfüllt, im Ausführungsort nicht. Nach `<=>` suchte
  nur die Projektideen-Strategiesuche; sie ist seit 2026-11-18 ausgebaut (US-4.2).
  Preis der Entscheidung: die Laufzeit skaliert linear mit dem Bestand — bei 367 Stufe-1-Kandidaten
  brauchen Stufe 1–3 rund 840 ms (gemessen 2026-08-31), gegenüber < 100 ms bei ~1.000 Vektoren im Juli.

- IVFFlat-Index Parameter: lists = sqrt (Anzahl Einträge / 10). Im MVP (3.000 Einträge): lists=17, Probes=3. Vollausbau
  (15.000): lists=38, Probes=5.

- Fallback bei fehlendem Embedding: Volltextsuche via PostgreSQL tsvector

# **4 API-Design (Backend)**

Das Backend ist eine FastAPI-Anwendung (Python 3.14 — Abweichung vom geplanten 3.12). Alle Endpunkte sind JSON-basiert,
authentifiziert per JWT und für die interne Nutzung ausgelegt. Keine öffentliche API im MVP.

## **4.1 Endpunkt-Übersicht**

| **Methode** | **Endpunkt**                             | **Stories** | **Beschreibung**                                                  |
|-------------|------------------------------------------|-------------|-------------------------------------------------------------------|
| POST        | GET /anfragen                            | US-1.3      | Liste aller Anfragen mit Filter & Paginierung                     |
| POST        | POST /anfragen                           | US-1.1      | Neue Anfrage anlegen                                              |
| PATCH       | PATCH /anfragen/{id}                     | US-1.3      | Anliegen, Projektidee, Betrag, Status, Notizen, Org aktualisieren |
| PATCH       | PATCH /suchprofile/{id}                  | US-3.1      | Suchprofil-Parameter aktualisieren (inkl. alert_aktiv)            |
| POST        | POST /anfragen/{id}/ki-vorqualifizierung | US-1.2      | KI-Vorqualifizierung auslösen                                     |
| GET         | GET /organisationen/{id}                 | US-2.1      | Organisationsprofil abrufen                                       |
| POST        | POST /organisationen                     | US-2.1      | Neue Organisation anlegen                                         |
| PATCH       | PATCH /organisationen/{id}               | US-2.1      | Organisationsprofil aktualisieren                                 |
| POST        | POST /organisationen/autofill            | US-2.2      | URL → KI-Profil-Extraktion                                        |
| GET         | GET /organisationen/{id}/history         | US-2.3      | Anfragen- und Antragshistorie                                     |
| POST        | POST /suchprofile                        | US-3.1      | Suchprofil anlegen                                                |
| POST        | POST /suchprofile/ableiten               | US-3.2      | KI-Suchprofil aus Anfrage+Profil ableiten                         |
| POST        | POST /matching                           | US-5.1      | 4-stufiges Matching ausführen                                     |
| POST        | POST /matching/freitext                  | US-5.2      | Semantische Freitextsuche                                         |
| POST        | POST /matching/vergleich                 | US-5.3      | Bis zu 5 Programme vergleichen + KI-Kommentar                     |
| POST        | POST /merkliste                          | US-5.4      | Förderprogramm merken                                             |
| POST        | POST /eignungspruefung                   | US-1.4      | Eignungsprüfung auslösen                                          |
| POST        | POST /antraege                           | US-6.1      | Neuen Antrag (Wizard) starten                                     |
| PATCH       | PATCH /antraege/{id}                     | US-6.2      | Antrag speichern (Auto-Save)                                      |
| POST        | POST /antraege/{id}/export               | US-6.3      | Export als .docx oder .pdf                                        |
| POST        | POST /antraege/{id}/qualitaet            | US-6.4      | KI-Qualitätsprüfung auslösen                                      |
| PATCH       | PATCH /antraege/{id}/entscheidung        | US-7.2      | Förderentscheid nacherfassen                                      |
| POST        | POST /wissensdatenbank/suche             | US-7.3      | Ähnliche frühere Anträge finden                                   |

## **4.2 Matching-Algorithmus im Detail**

Das 4-stufige Matching läuft sequenziell. Jede Stufe kann Ergebnisse ausschließen oder priorisieren:

- Harter Filter (SQL WHERE): region && suchprofil.region AND zielgruppen-Berechtigung AND antragsstatus = 'offen'
  AND (frist IS NULL OR frist >= CURRENT_DATE) AND (betrag_max IS NULL OR betrag_max >= suchprofil.betrag_min)
    - **Zielgruppen-Berechtigung achsenbewusst (Fix C, 2026-06-08):** `zielgruppen` mischt Org-Typ (wer darf
      beantragen) und Demografie (wem nützt es). Nur der Org-Typ filtert nach Rechtsform. Ein Programm passt, wenn
      zielgruppen leer ist, KEINEN Antragsberechtigten-Typ nennt (nur Demografie → kein Constraint) oder einen zur
      Rechtsform passenden Org-Typ enthält. Vorher schloss jeder nicht-leere Demografie-Tag (z. B. „Jugendliche")
      Vereine hart aus — gemessen 106 Programme fälschlich (~45 %); nach Fix nur noch 14 (echte Org-Typ-Konflikte).
      Vokabular + Rechtsform-Mapping (`ANTRAGSBERECHTIGTE`, `RECHTSFORM_ZU_ANTRAGSBERECHTIGTE`) zentral in
      `utils/taxonomie.py`; Bestand re-normiert via `scripts/normalisiere_zielgruppen.py`.

- Tag-Matching (Jaccard): Score = |programme.themenfelder && suchprofil.themenfelder| / |programme.themenfelder ||
  suchprofil.themenfelder| — **nur Scoring, kein Ausschluss** (seit 2026-06-08, Fix A). Früher hartes Tor (≥ 0.1), das ~
  51 % der Kandidaten verwarf, bevor die Vektorsuche sie sah (Befund M1). Wurzelursache war: die
  Programm-Tags entstanden per Crawler-Freitext (142 verschiedene Werte), die Suchprofil-Tags aus einem
  kontrollierten 11er-Enum — kein gemeinsames Vokabular. **Fix B (umgesetzt 2026-06-08):** kontrollierte
  Taxonomie zentral in `utils/taxonomie.py` (Single Source of Truth), Crawler-Extraktionsprompt geschlossen +
  Output normiert (`normalisiere_themenfelder()`, Synonym-Mapping), Bestand re-normiert (112/303 Programme,
  Skript `scripts/normalisiere_themenfelder.py`). Suchprofil/Autofill/Frontend nutzen dieselbe Quelle.
  Granularität (11 → ~20–30) bleibt offene fachliche Entscheidung; Kandidat-Bucket: Internationales/Entwicklung.

- Vektor-Ähnlichkeit (pgvector): 1 - (beschreibung_embedding <=> freitext_embedding) ≥ 0.50 (bge-m3-kalibriert) —
  Top 50 nach kombiniertem Score; fängt die Tag-Fehlschläge semantisch ab.
  ⚠️ **Umgesetzt nicht per `<=>`, sondern als Python-Cosine über alle Stufe-1-Kandidaten**
  (vermerkt 2026-08-31, Begründung in Abschnitt 3.3 und Issue B-06). Schwellwert und Top-50-Logik
  gelten unverändert.

- KI-Reranking (Claude Sonnet): Top 20 werden mit Organisations- und Projektprofil verglichen. Ausgabe: rating 0–100 +
  ein-Satz-Begründung. Finales Ranking = 0.4 × tag_score + 0.3 × vektor_score + 0.3 × ki_score. Ausgabegröße: genau 20
  Treffer wenn KI erfolgreich (alle mit ki_score); bis 50 wenn kein API-Key oder KI-Fehler. Kandidaten aus
  Stufe-3-Position 21–50 werden nach KI nicht mehr eingemischt — nur die bewerteten 20 werden ausgegeben.

## **4.3 Lernschleife / Implizite Relevanz-Signale**

**Problem.** Das Matching ist bislang statisch. Wenn eine Beraterin ein Programm auf die Merkliste setzt,
einen Antrag stellt oder dieser bewilligt wird, fließt diese Information nicht in die Ranking-Logik zurück.
Nach 6 Monaten Betrieb weiß das System genauso wenig wie am ersten Tag.

**Ausgangslage (geprüft 2026-06-07).** Die Rohsignale werden bereits erfasst, ein `popularity_score`-Feld
existiert jedoch **nicht** — weder Spalte noch Aggregations- noch Ranking-Logik. Vorhandene Signale je
Förderprogramm, vom schwachen zum starken:

| Signal                | Quelle                                           | Stärke    | Anmerkung                                                                   |
|-----------------------|--------------------------------------------------|-----------|-----------------------------------------------------------------------------|
| Auf Merkliste gesetzt | `merkliste`                                      | schwach   | **zirkulär** — spiegelt v. a., was das Ranking ohnehin in den Top-20 zeigte |
| Antrag gestellt       | `antraege`                                       | mittel    | bewusste Auswahl der Beraterin                                              |
| **Bewilligt**         | `antrags_entscheidungen.entscheid = 'bewilligt'` | **stark** | echter Wahrheitswert, am wenigsten zirkulär                                 |
| Abgelehnt             | `antrags_entscheidungen.entscheid = 'abgelehnt'` | Kontext   | Negativsignal                                                               |

**Drei Fallen** (zwingend zu beachten, sonst verschlechtert die Lernschleife das Matching):

- **F1 — Popularitäts-Bias (rich-get-richer):** Beliebte Programme ranken höher → werden öfter gewählt →
  bekommen mehr Boost. Nischenprogramme mit perfekter Passung verlieren systematisch. Gegenmittel:
  Log-Skala, Zeit-Decay, Deckelung des Boosts.
- **F2 — „Ähnliche Anfragen":** Ein globaler Popularity-Score boostet generisch beliebte Programme
  unabhängig von der Passung und senkt die Precision für spezielle Anliegen. Korrekt ist ein auf
  Anfrage-Ähnlichkeit gescopter Boost (über die vorhandenen Embeddings) — deutlich aufwändiger als die
  naive Variante.
- **F3 — Zirkularität & Kaltstart:** Die Merkliste verstärkt die bestehende Reihenfolge, statt sie zu
  korrigieren. Das stärkere, weniger zirkuläre Signal ist die Antragsentscheidung. Bei Pilotstart ist das
  Signal nahezu null (Messung 2026-06-07: nur 4 von 303 Programmen haben überhaupt ein Signal) — eine
  Ranking-Integration vor Datenaufbau optimiert für nicht vorhandene Daten.

**Zwei-Phasen-Ansatz** (Philosophie: erst messen, dann eingreifen):

- **Phase 1 — nur messen (umgesetzt, Migration `e5f6a7b8c9d0`):** View `v_programm_signale` aggregiert
  je Förderprogramm `merkliste_count` (+ 90-Tage-Fenster), `antrag_count`, `bewilligt_count`,
  `abgelehnt_count` sowie ein provisorisch gewichtetes `signal_roh` (1/3/5). Der View greift **nicht**
  ins Ranking ein — er macht das Signal nur in Metabase sichtbar, um im Pilot zu beobachten, ob und welches
  Signal entsteht. Analog dazu misst View `v_matching_trichter` (Migration `d4e5f6a7b8c9`) die
  Stufen-Durchlassquoten.
- **Phase 2 — gedämpft ins Ranking (nach Pilot, datenbasiert kalibriert):** Ein kleiner `popularity_boost`
  im kombinierten Score von `api/matching/engine.py`, der nur *nudgen*, nie dominieren darf (dieselbe Lehre
  wie die Gewichtungs-Schwäche M2). Log-skaliert + zeit-gedämpft (F1), ähnlichkeits-gescoped und auf
  Antrag/Bewilligung gewichtet statt nur Merkliste (F2/F3), und für die Beraterin transparent („oft gewählt bei
  ähnlichen Anliegen") statt Black-Box-Bump.

**Explizites Feedback (umgesetzt, Migration `f6a7b8c9d0e1`).** Das implizite Popularitätssignal ist
„gratis", aber konfundiert (F3). Das saubere Primärsignal ist ein explizites Relevanz-Urteil der
Beraterin (👍 relevant / 👎 nicht_relevant je Treffer), erfasst in Tabelle `matching_feedback`:
eine Stimme je (Suchprofil, Programm, Beraterin), Toggle zum Zurückziehen. Die Score-Spalten
(`tag/vektor/ki/gesamt_score`) sind ein Snapshot des bewerteten Treffers — so lässt sich ohne Join
auswerten, ob z. B. `ki_score` Relevanz vorhersagt (Precision@20, Score-Verteilung relevant vs.
nicht_relevant). Endpunkte: `POST/GET/DELETE /matching/feedback`. Button-Paar je Treffer auf der
Matching-Ergebnisseite. Die implizite Popularität ergänzt dies als Sekundärsignal — beide speisen
dieselbe Lernschleife, deren Ranking-Integration (Phase 2) erst nach dem Pilot erfolgt.

# **5 Infrastruktur und Deployment**

## **5.1 docker-compose.yml Dienste**

| **Service**       | **Image**            | **Ports / Volumes**          | **Abhängigkeiten**     |
|-------------------|----------------------|------------------------------|------------------------|
| postgres          | postgres:16-alpine   | 5432, volume: pg_data        | —                      |
| ollama            | ollama/ollama        | 11434, volume: ollama_models | —                      |
| backend           | ./backend (FastAPI)  | 8000, volume: uploads        | postgres, ollama       |
| n8n               | n8nio/n8n            | 5678, volume: n8n_data       | postgres, backend      |
| metabase          | metabase/metabase    | 3000                         | postgres               |
| caddy             | caddy:2-alpine       | 80, 443                      | backend, metabase, n8n |
| frontend (Ausbau) | ./frontend (Next.js) | 3001                         | backend                |

## **5.2 Umgebungsvariablen (.env)**

| **Pflicht-Umgebungsvariablen** POSTGRES_URL=postgresql://user:pass@postgres:5432/foerderdb OLLAMA_BASE_URL=http://ollama:11434 CLAUDE_API_KEY=sk-ant-... RESEND_API_KEY=re_... JWT_SECRET=<32-char-random> PYTHON_ENV=production CRAWL_SCHEDULE=0 3 * * 1 |
|-----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|

## **5.3 Backup-Strategie**

- Täglicher pg_dump um 02:00 Uhr → komprimiert nach /backup/postgres/{datum}.sql.gz

- Backup-Volume auf Hetzner Volume (separates Block-Storage, ~1 €/Mo/10 GB)

- Retention: 7 Tage täglich, 4 Wochen wöchentlich

- n8n Workflow-Export wöchentlich als JSON → Git-Repository

- Hetzner Server-Snapshot monatlich (~1 €/Mo)

- Restore-Test: Monatlich manuell auf Staging-Umgebung

## **5.4 Monitoring**

- Uptime: Hetzner eigenes Monitoring + optionaler UptimeRobot (kostenlos)

- PostgreSQL: pg_stat_statements Extension aktivieren → langsame Queries identifizieren

- Disk-Space-Alert via n8n-Cron: Wenn /backup > 80% → E-Mail-Alert

- Ollama-Modell-Verfügbarkeit: Health-Check-Endpoint im Backend

# **6 Arbeitspakete**

Die Arbeitspakete sind in drei Phasen gegliedert: MVP (Wochen 1–6), Ausbaustufe 1 (Wochen 7–14), Ausbaustufe 2 (Wochen
15+). Jedes Arbeitspaket trägt ein Kürzel (AP-XX), ist einer Phase zugeordnet und referenziert die zugehörigen User
Stories.

| **Hinweis zu Aufwandsschätzungen** Aufwandsschätzungen in Entwickler-Tagen (PT = Personentag). Basis: 1 Entwickler. Parallelisierung durch 2 Entwickler möglich ab AP-03. |
|---------------------------------------------------------------------------------------------------------------------------------------------------------------------------|

## **Phase 1 — MVP (Wochen 1–6)**

| **AP-01  ****Infrastruktur ****&**** Basis-Setup** Technische Grundlage für alle weiteren APs |
|-----------------------------------------------------------------------------------------------|
| **User Stories**                                                                              | — |
| **Aufgaben**                                                                                  | Hetzner CX31 provisionieren (Ubuntu 24.04). Docker + Docker Compose installieren. Caddy-Reverse-Proxy konfigurieren + HTTPS für interne Domain. Docker Compose mit postgres:16-alpine + pgvector-Extension starten. Ollama-Service starten und Modelle ziehen: llama3.2:3b, qwen2.5:7b (Embeddings laufen über den separaten bge-service mit bge-m3, nicht über Ollama). n8n starten und Basis-Konfiguration. Umgebungsvariablen im .env definieren und absichern (chmod 600). Backup-Script für pg_dump einrichten. Git-Repository initialisieren. |
| **Abhängigkeiten**                                                                            | Keine |
| **Lieferergebnis**                                                                            | Laufender VPS, erreichbare Dienste, pg_dump-Backup |
| **Aufwand**                                                                                   | 3 PT |
| **Priorität**                                                                                 | M · MVP-Blocker |

| **AP-02  ****Datenbankschema und Migrationen** Vollständiges Schema aus Kap. 2 |
|--------------------------------------------------------------------------------|
| **User Stories**                                                               | — |
| **Aufgaben**                                                                   | PostgreSQL ENUM-Typen definieren (rechtsform_enum, anfrage_status_enum, antragsstatus_enum, antrag_status_enum, entscheid_enum). Alle Tabellen gemäß Schema anlegen (organisations, anfragen, suchprofile, foerderprogramme, quellen, antraege, antrags_entscheidungen, wissensdatenbank_index, merkliste, users). pgvector-Extension aktivieren und VECTOR(1024)-Spalten definieren. Alle Indizes anlegen (GIN für Arrays, B-Tree für Status/Frist, IVFFlat erst nach Datenimport). Alembic als Migrations-Framework einrichten. Seed-Daten: 1 Admin-User, 3 Test-Quellen. |
| **Abhängigkeiten**                                                             | AP-01 |
| **Lieferergebnis**                                                             | Vollständiges Schema, Migrations-History, laufende pgvector-Extension |
| **Aufwand**                                                                    | 2 PT |
| **Priorität**                                                                  | M · MVP-Blocker |

| **AP-03  ****Python-Crawler — Basisimplementierung** Wöchentlicher Crawl-Lauf für 3 Startquellen |
|--------------------------------------------------------------------------------------------------|
| **User Stories**                                                                                 | — |
| **Aufgaben**                                                                                     | Python-Projekt-Struktur: crawler/, ki_pipeline/, api/, utils/. Basis-Crawler httpx + BeautifulSoup für statische Seiten implementieren. Playwright-Wrapper für JavaScript-lastige Seiten (foerderdatenbank.de). SHA-256 Hash-Vergleich: Inhalt identisch → skip. Robots.txt-Prüfung für jede Quelle. Rate-Limiting: max. 1 Request/Sekunde pro Domain. Fehler-Handling: Retry (3×), Dead-Letter-Queue (fehlgeschlagene URLs in DB). n8n-Cron-Trigger: Montag 03:00 → Python-Script über n8n-Execute. Startquellen implementieren: foerderdatenbank.de (Bund), DSEE Förderdatenbank, Aktion Mensch. |
| **Abhängigkeiten**                                                                               | AP-01, AP-02 |
| **Lieferergebnis**                                                                               | Laufender wöchentlicher Crawl, ~500–1.000 erste Einträge |
| **Aufwand**                                                                                      | 5 PT |
| **Priorität**                                                                                    | M · MVP |

| **AP-04  ****KI-Extraktions-Pipeline** Vorfilter + strukturierte Extraktion + Embedding |
|-----------------------------------------------------------------------------------------|
| **User Stories**                                                                        | US-5.1 (Datenbasis) |
| **Aufgaben**                                                                            | Vorfilter-Funktion: llama3.2:3b via Ollama-API, Prompt aus Kap. 3.2, Output-Validierung (JSON). Haupt-Extraktion: qwen2.5:7b lokal. Konfidenz-Check: Falls Score < 0.70 → Claude Sonnet API-Fallback. Embedding-Funktion: bge-m3 via bge-service, Output VECTOR(1024). Ergebnis-Validierung: Pflichtfelder vorhanden? Konfidenz-Score plausibel? Schreib-Funktion: INSERT oder UPDATE in foerderprogramme inkl. Embedding. Änderungsprotokoll in foerderprogramm_aenderungen. Fehler-Handling: API-Timeout, Rate Limit → Retry mit Backoff. |
| **Abhängigkeiten**                                                                      | AP-03 |
| **Lieferergebnis**                                                                      | Vollständig befüllte foerderprogramme-Tabelle mit Embeddings und Konfidenz-Scores |
| **Aufwand**                                                                             | 5 PT |
| **Priorität**                                                                           | M · MVP |

| **AP-05  ****FastAPI Backend — Kern-Endpunkte** REST-API für Anfragen, Organisationen, Suchprofile |
|----------------------------------------------------------------------------------------------------|
| **User Stories**                                                                                   | US-1.1, US-1.3, US-2.1, US-3.1, US-5.4 |
| **Aufgaben**                                                                                       | FastAPI-App-Skeleton mit Middleware: CORS, JWT-Auth (python-jose), Request-Logging. Pydantic-Modelle für alle Entitäten. Endpunkte implementieren: GET/POST/PATCH /anfragen, POST/PATCH /organisationen, GET /organisationen/{id}, GET /organisationen/{id}/history, GET/POST/PATCH/DELETE /suchprofile, GET/POST/DELETE /merkliste. Datenbank-Session-Management (SQLAlchemy async). Input-Validierung und Error-Handling (422, 404, 500). Health-Check Endpoint GET /health. |
| **Abhängigkeiten**                                                                                 | AP-02 |
| **Lieferergebnis**                                                                                 | Laufende FastAPI-App, alle MVP-Endpunkte testen via curl/Postman |
| **Aufwand**                                                                                        | 6 PT |
| **Priorität**                                                                                      | M · MVP |

| **AP-06  ****4-stufiges Matching-System** Kernfunktion des Systems |
|--------------------------------------------------------------------|
| **User Stories**                                                   | US-5.1 |
| **Aufgaben**                                                       | Stufe 1 — Harter Filter: SQL WHERE mit ARRAY-Overlap (&&), Status-Check, Frist-Check, Betrag-Filter. Stufe 2 — Tag-Matching: Jaccard-Score berechnen, Schwellwert 0.1. Stufe 3 — Vektorsuche: pgvector Cosine Distance (<=>), Top-50 nach kombiniertem Score (40% Tag, 60% Vektor). Stufe 4 — KI-Reranking: Top-20 mit Claude Sonnet bewerten, finales Ranking (40/30/30 Gewichtung). POST /matching Endpunkt: Input Suchprofil-ID, Output priorisierte Trefferliste mit Passungsgrad + Begründung. Performance-Ziel: < 5 Sekunden Gesamtlaufzeit. |
| **Abhängigkeiten**                                                 | AP-04, AP-05 |
| **Lieferergebnis**                                                 | Funktionierendes Matching mit Testergebnissen, Performance-Messung dokumentiert |
| **Aufwand**                                                        | 5 PT |
| **Priorität**                                                      | M · MVP |

| **AP-07  ****Metabase-Dashboard (MVP-Frontend)** Nutzbare Suchoberfläche ohne Frontend-Entwicklung |
|----------------------------------------------------------------------------------------------------|
| **User Stories**                                                                                   | US-1.3, US-5.1, US-5.4 |
| **Aufgaben**                                                                                       | Metabase mit PostgreSQL verbinden. Dashboard 1: Anfragen-Übersicht (Status, Datum, Organisation, Filter). Dashboard 2: Förderprogramm-Suche (Freitext + Dropdown-Filter für Region, Thema, Förderart, Status). Dashboard 3: Merkliste je Anfrage (Status-Badges). Metabase-Authentifizierung: Eigene User-Accounts für Beraterinnen. Direktlinks aus Anfragen-Dashboard in Organisationsprofil-Ansicht. Frist-Ampel: Grün >60 Tage, Gelb 14–60 Tage, Rot <14 Tage. |
| **Abhängigkeiten**                                                                                 | AP-05, AP-06 |
| **Lieferergebnis**                                                                                 | Lauffähiges Metabase-Dashboard, intern erreichbar über HTTPS |
| **Aufwand**                                                                                        | 3 PT |
| **Priorität**                                                                                      | M · MVP |

| **AP-08  ****Alert-Engine** Wöchentliche Frist- und Neu-Programm-Alerts |
|-------------------------------------------------------------------------|
| **User Stories**                                                        | US-5.5 |
| **Aufgaben**                                                            | n8n-Workflow: Montag nach Crawl-Lauf → Query alle aktiven Suchprofile → Matching gegen neue/geänderte Programme der letzten 7 Tage → Treffer-Liste pro Beraterin aggregieren. E-Mail-Template via Resend: Programm-Name, Fördergeber, Frist, Passungsgrad, Direktlink zu Metabase. Opt-out: suchprofile.alert_aktiv = false → diese Profile überspringen. Fehler-Handling: Resend-API-Fehler → Retry + Slack-Benachrichtigung (optional). |
| **Abhängigkeiten**                                                      | AP-06, AP-07 |
| **Lieferergebnis**                                                      | Wöchentliche Alert-E-Mails an Beraterinnen mit Test-Nachweis |
| **Aufwand**                                                             | 2 PT |
| **Priorität**                                                           | M · MVP |

| **AP-09  ****Weitere Crawler (MVP-Quellen Ausbau)** Von 3 auf 8–10 Quellen |
|----------------------------------------------------------------------------|
| **User Stories**                                                           | — |
| **Aufgaben**                                                               | Zusätzliche Quellen implementieren: Sparkassenstiftungen.de (statisch), betterplace.org (API-basiert), DSEE Kleinstförderprogramm, Bundesamt für Familie (BMFSFJ) Aktionsfonds, Deutsche Stiftung für Engagement und Ehrenamt (DSEE). PDF-Crawler: pdfplumber-Integration für Quellen, die Richtlinien nur als PDF bereitstellen. Quellen-Konfiguration in DB: quellen-Tabelle mit {url, typ: static│js│api│pdf, crawl_intervall, robots_txt_geprüft}. Logging: Crawl-Protokoll pro Quelle (Erfolg, Fehler, Anzahl neuer Einträge). |
| **Abhängigkeiten**                                                         | AP-03, AP-04 |
| **Lieferergebnis**                                                         | 8–10 aktive Crawling-Quellen, ~2.000–5.000 Förderprogramme in DB |
| **Aufwand**                                                                | 4 PT |
| **Priorität**                                                              | M · MVP-Ende |

| **AP-10  ****Pilot-Test und Stabilisierung** Erste interne Nutzung mit realem Beratungsfall |
|---------------------------------------------------------------------------------------------|
| **User Stories**                                                                            | Alle MVP-Stories |
| **Aufgaben**                                                                                | 1 realer Beratungsfall vollständig durch das System führen. Feedback der Beraterin dokumentieren. Performance-Messung: Matching < 5 Sek., Dashboard-Ladezeit < 2 Sek. Bug-Fixing auf Basis Pilot-Feedback. IVFFlat-Index aktivieren (erst jetzt: genug Daten vorhanden). Dokumentation: README, Betriebshandbuch (Crawler neu starten, Modelle updaten, Backup-Restore). Sicherheits-Audit: Passwörter, JWT-Secret, .env-Datei-Berechtigungen prüfen. |
| **Abhängigkeiten**                                                                          | AP-01 bis AP-09 |
| **Lieferergebnis**                                                                          | Abnahme-Protokoll MVP, Betriebshandbuch, Issue-Liste für Ausbaustufe 1 |
| **Aufwand**                                                                                 | 3 PT |
| **Priorität**                                                                               | M · MVP-Abschluss |

## **Phase 2 — Ausbaustufe 1 (Wochen 7–14)**

Ausbaustufe 1 liefert die KI-gestützten Komfort-Features und das vollwertige Next.js-Frontend als Ablösung von Metabase
für die Beratungsworkflows.

| **AP-11  ****Next.js Frontend — Grundgerüst und Auth** Ablösung Metabase für komplexe Workflows |
|-------------------------------------------------------------------------------------------------|
| **User Stories**                                                                                | US-1.1, US-1.3, US-2.1, US-3.1 |
| **Aufgaben**                                                                                    | Next.js 15 App-Router initialisieren. Tailwind CSS + shadcn/ui Komponenten-Bibliothek. JWT-basierte Authentifizierung (NextAuth.js). Layout: Sidebar-Navigation (Anfragen, Organisationen, Suchprofile, Förderprogramme, Anträge). Responsive Design für Desktop. Seiten implementieren: Anfragen-Dashboard, Anfrage-Detailansicht, Organisations-Profil-Formular, Suchprofil-Konfiguration. Alle Formulare mit React Hook Form + Zod-Validierung. API-Client-Schicht: Axios mit JWT-Interceptor. |
| **Abhängigkeiten**                                                                              | AP-05, AP-10 |
| **Lieferergebnis**                                                                              | Laufendes Next.js-Frontend, alle MVP-Seiten implementiert |
| **Aufwand**                                                                                     | 8 PT |
| **Priorität**                                                                                   | S · Ausbaustufe 1 |

| **AP-12  ****KI-Vorqualifizierung und Eignungsprüfung** US-1.2 und US-1.4 |
|---------------------------------------------------------------------------|
| **User Stories**                                                          | US-1.2, US-1.4 |
| **Aufgaben**                                                              | POST /anfragen/{id}/ki-vorqualifizierung: Freitext → Claude Sonnet → JSON {themenfelder, zielgruppe, foerderart, weiterleitungshinweis}. POST /eignungspruefung: Organisation + Top-10-Treffer → Prüfung Rechtsform/Region gegen Ausschlusskriterien → Ampel-Output. Frontend: Vorqualifizierungs-Karte in Anfrage-Detailansicht (editierbar). Eignungsprüfungs-Ansicht: Ampel pro Programm + ein-Satz-Begründung. PDF-Export der Eignungsprüfung (react-pdf oder puppeteer). |
| **Abhängigkeiten**                                                        | AP-05, AP-06, AP-11 |
| **Lieferergebnis**                                                        | Funktionsfähige Vorqualifizierung und Eignungsprüfung im Frontend |
| **Aufwand**                                                               | 5 PT |
| **Priorität**                                                             | S · Ausbaustufe 1 |

| **AP-13  ****KI Auto-Fill Organisationsprofil** US-2.2 |
|--------------------------------------------------------|
| **User Stories**                                       | US-2.2 |
| **Aufgaben**                                           | POST /organisationen/autofill: URL-Input → Playwright crawlt Seite → Claude Sonnet extrahiert Profil-Felder → JSON mit Konfidenz pro Feld. Frontend: URL-Eingabefeld im Org-Formular → Lade-Spinner → Felder mit KI-Vorschlag füllen → Badge «KI-Vorschlag» + Editierbarkeit. Halluzinations-Schutz: Unbekannte Felder bleiben leer, nie erraten. |
| **Abhängigkeiten**                                     | AP-05, AP-11 |
| **Lieferergebnis**                                     | URL-Import im Frontend funktionsfähig, Konfidenz-Badges sichtbar |
| **Aufwand**                                            | 3 PT |
| **Priorität**                                          | S · Ausbaustufe 1 |

| **AP-14  ****KI-Suchprofil-Ableitung und Projektideen-Schärfung** US-3.2, US-4.1, US-4.2 |
|------------------------------------------------------------------------------------------|
| **User Stories**                                                                         | US-3.2, US-4.1, US-4.2 |
| **Aufgaben**                                                                             | POST /suchprofile/ableiten: Anfrage-Freitext + Org-Profil → Claude Sonnet → Suchprofil-JSON mit Konfidenz-Indikatoren. POST /projektideen/schaerfen: Freitext-Impuls → strukturierte Projektbeschreibung (Titel, Kurzbeschreibung 150W, Zielgruppe, Maßnahmen, Wirkung, Laufzeit, Budget). POST /projektideen/strategie: Projektbeschreibung → Einschätzung Förderarten, Ausschlussgründe, DB-Beispiele. Frontend: Konfidenz-Farb-Badges in Suchprofil-Formular. Projektideen-Entwicklungs-Seite mit Freitext-Eingabe und strukturiertem Output. |
| **Abhängigkeiten**                                                                       | AP-05, AP-11 |
| **Lieferergebnis**                                                                       | KI-gestützte Suchprofil-Ableitung und Projektideen-Schärfung im Frontend |
| **Aufwand**                                                                              | 6 PT |
| **Priorität**                                                                            | S · Ausbaustufe 1 |

| **AP-15  ****Antrag-Wizard mit Auto-Fill** US-6.1, US-6.2 |
|-----------------------------------------------------------|
| **User Stories**                                          | US-6.1, US-6.2 |
| **Aufgaben**                                              | POST /antraege: Förderprogramm-ID + Anfrage-ID → Wizard-Initialisierung. Wizard-Engine: Pflichtfelder aus foerderprogramme.pflichtfelder_antrag als Step-Konfiguration. Auto-Fill-Logik: Feld in Org-Profil vorhanden? → Übernehmen. Feld in Wissensdatenbank vorhanden? → Vorschlagen. Sonst: KI-generieren via Claude Sonnet + Prompt mit Begleitdokumenten. Frontend: Multi-Step-Wizard mit Fortschrittsanzeige, Auto-Fill-Badge «Automatisch befüllt». Auto-Save: PATCH /antraege/{id} alle 30 Sekunden bei Änderungen. Inline-Kommentar-Funktion pro Abschnitt. Status-Workflow mit UI-Bestätigung. |
| **Abhängigkeiten**                                        | AP-06, AP-11, AP-16 |
| **Lieferergebnis**                                        | Vollständiger Antrag-Wizard mit Auto-Fill und Auto-Save |
| **Aufwand**                                               | 10 PT |
| **Priorität**                                             | S · Ausbaustufe 1 — größtes Einzelarbeitspaket |

| **AP-16  ****Antragswissensdatenbank — Grundfunktion** US-7.1, US-7.2, US-7.3 |
|-------------------------------------------------------------------------------|
| **User Stories**                                                              | US-7.1, US-7.2, US-7.3 |
| **Aufgaben**                                                                  | Trigger: Bei Status-Wechsel auf 'eingereicht' → automatisch wissensdatenbank_index befüllen. Volltext-Embedding: Gesamten Antragstext als Embedding via bge-m3 (bge-service) → wissensdatenbank_index.volltext_embedding. PATCH /antraege/{id}/entscheidung: Entscheidung + Ablehnungsgrund speichern. POST /wissensdatenbank/suche: Ähnliche Anträge per Vektor-Ähnlichkeit + Filter (Fördergeber, Organisation, Themenfeld). Wizard-Integration: Beim Start neuer Antrag → Wissensdatenbank prüfen → Treffer als «Aus früheren Anträgen verfügbar» anbieten. Warnhinweis bei Übernahme aus abgelehnten Anträgen. |
| **Abhängigkeiten**                                                            | AP-02, AP-15 |
| **Lieferergebnis**                                                            | Antragswissensdatenbank aktiv, Folgeantrag-Vorschläge im Wizard sichtbar |
| **Aufwand**                                                                   | 5 PT |
| **Priorität**                                                                 | S · Ausbaustufe 1 |

| **AP-17  ****Antrag-Export (.docx und .pdf)** US-6.3 |
|------------------------------------------------------|
| **User Stories**                                     | US-6.3 |
| **Aufgaben**                                         | Backend: POST /antraege/{id}/export?format=docx│pdf. DOCX: python-docx-Bibliothek, Deckblatt mit Org-Name, Projektname, Förderprogramm, Datum. Neutrales Stiftungs-Layout ohne System-Branding. PDF: Konvertierung via LibreOffice Headless aus DOCX. Frontend: Export-Button in Antrags-Freigabe-Ansicht, Download-Dialog. |
| **Abhängigkeiten**                                   | AP-15 |
| **Lieferergebnis**                                   | Downloadbarer DOCX/PDF-Export für jeden abgeschlossenen Antrag |
| **Aufwand**                                          | 3 PT |
| **Priorität**                                        | S · Ausbaustufe 1 |

| **AP-18  ****Semantische Freitextsuche und Treffer-Vergleich** US-5.2, US-5.3 |
|-------------------------------------------------------------------------------|
| **User Stories**                                                              | US-5.2, US-5.3 |
| **Aufgaben**                                                                  | POST /matching/freitext: Freitext → Embedding → pgvector-Suche → Kombination mit aktiven Profil-Filtern. Frontend: Suchfeld in Förderprogramm-Suche. Vergleichs-Ansicht: Checkbox-Auswahl (max. 5), POST /matching/vergleich → Tabelle + KI-Kurzbewertung je Programm. Mobile-Responsiveness der Vergleichstabelle. |
| **Abhängigkeiten**                                                            | AP-06, AP-11 |
| **Lieferergebnis**                                                            | Freitextsuche und Vergleichsfunktion im Frontend |
| **Aufwand**                                                                   | 4 PT |
| **Priorität**                                                                 | S · Ausbaustufe 1 |

## **Phase 3 — Ausbaustufe 2 (Wochen 15+)**

Ausbaustufe 2 enthält Features, die erst sinnvoll sind, wenn die Wissensdatenbank eine ausreichende Menge archivierter
Anträge enthält (Richtwert: 50+ Anträge).

| **AP-19  ****Schreibstil-Referenz aus Wissensdatenbank** US-7.4 |
|-----------------------------------------------------------------|
| **User Stories**                                                | US-7.4 |
| **Aufgaben**                                                    | Beim Antrag-Generieren: Wissensdatenbank nach bewilligten Anträgen für denselben Fördergeber abfragen. Stilanalyse-Prompt: Claude Sonnet analysiert 2–3 bewilligte Anträge → extrahiert typische Struktur, Länge, Formulierungsstil. Neuer Antrag wird mit diesen Stil-Hinweisen generiert. Transparenz: Referenz-Anträge werden in der UI ausgewiesen (anonymisiert auf Org-Ebene). Opt-out: Toggle «Ohne Stil-Referenz generieren». |
| **Abhängigkeiten**                                              | AP-15, AP-16 |
| **Lieferergebnis**                                              | Stil-Referenz-Funktion im Antrag-Wizard, nur bei ≥5 bewilligten Anträgen aktiv |
| **Aufwand**                                                     | 5 PT |
| **Priorität**                                                   | K · Ausbaustufe 2 |

| **AP-20  ****Ablehnungsmuster-Analyse** US-7.5 |
|------------------------------------------------|
| **User Stories**                               | US-7.5 |
| **Aufgaben**                                   | Auswertungs-Query: Ablehnungsquote je Fördergeber, je Themenfeld, je Rechtsform. Mindestdatenmenge: Erst aktivieren wenn ≥50 Anträge mit Entscheid in Wissensdatenbank. Dashboard-Widget: Ablehnungsquoten-Tabelle mit Trends. Wizard-Hinweis: Wenn für denselben Fördergeber ein abgelehnter Antrag existiert → Warnhinweis mit dokumentiertem Ablehnungsgrund. Aggregierte Musteranalyse: KI identifiziert häufige Schwächen über alle Ablehnungen. |
| **Abhängigkeiten**                             | AP-16, AP-11 |
| **Lieferergebnis**                             | Ablehnungsmuster-Dashboard, Wizard-Warnhinweise bei bekannten Problemfällen |
| **Aufwand**                                    | 5 PT |
| **Priorität**                                  | K · Ausbaustufe 2 — erst ab 50 archivierten Anträgen |

| **AP-21  ****KI-Qualitätsprüfung Antrag** US-6.4 |
|--------------------------------------------------|
| **User Stories**                                 | US-6.4 |
| **Aufgaben**                                     | POST /antraege/{id}/qualitaet: Vollständigkeitsprüfung (alle Pflichtfelder befüllt?), Wirkungslogik-Check (Claude Sonnet: Ist der Wirkungspfad nachvollziehbar?), Sprachprüfung (zu vage, zu technisch, fehlende Konkretheit). Output: Ampel-Bewertung (grün/gelb/rot) je Abschnitt + konkreter Verbesserungshinweis. Verbesserungsvorschläge als übernehmbare Textbausteine. |
| **Abhängigkeiten**                               | AP-15 |
| **Lieferergebnis**                               | Qualitätsprüfung in Antrag-Abschlussansicht, Ampel-Dashboard |
| **Aufwand**                                      | 5 PT |
| **Priorität**                                    | K · Ausbaustufe 2 |

| **AP-22  ****Mehrfach-Suchprofile und Vergleich** US-3.3 |
|----------------------------------------------------------|
| **User Stories**                                         | US-3.3 |
| **Aufgaben**                                             | Unbegrenzte Suchprofile pro Organisation + Anfrage. Frontend: Suchprofil-Verwaltungsseite mit Liste aller Profile. Vergleichsansicht: Ergebnisse zweier Suchprofile nebeneinander (Side-by-Side-Layout). Profil-Vorlagen: Gespeicherte Profile als Vorlage für neue Anfragen nutzbar. |
| **Abhängigkeiten**                                       | AP-11, AP-06 |
| **Lieferergebnis**                                       | Mehrfach-Suchprofile und Vergleichsansicht im Frontend |
| **Aufwand**                                              | 4 PT |
| **Priorität**                                            | K · Ausbaustufe 2 |

| **AP-23  ****Weitere Crawler-Quellen (Vollausbau)** Skalierung auf 30–50 Quellen |
|----------------------------------------------------------------------------------|
| **User Stories**                                                                 | — |
| **Aufgaben**                                                                     | Weitere Quellen anbinden: stiftungssuche.de (12.000 Stiftungsporträts, aufwändig: je Einzelseite), Bürgerstiftungen-Verzeichnis, Volksbank-/Sparkassenstiftungen regional, Corporate-Giving-Seiten ausgewählter Unternehmen, EU-Förderportale (ec.europa.eu). Horizontales Skalieren: Crawler parallel für mehrere Quellen. Rate-Limiting-Strategie pro Domain dokumentieren. VPS-Upgrade auf CX41 (16 GB RAM) für parallele Playwright-Sessions. |
| **Abhängigkeiten**                                                               | AP-09 |
| **Lieferergebnis**                                                               | 30–50 aktive Quellen, 10.000–15.000 Förderprogramme in DB |
| **Aufwand**                                                                      | 10 PT |
| **Priorität**                                                                    | K · Ausbaustufe 2 — langfristig |

## **6.X Gesamtübersicht aller Arbeitspakete**

| **AP**                  | **Titel**                               | **Phase**        | **Prio** | **PT** | **Abhängig von** |
|-------------------------|-----------------------------------------|------------------|----------|--------|------------------|
| AP-01                   | Infrastruktur & Basis-Setup             | MVP Woche 1      | M        | 3      | —                |
| AP-02                   | Datenbankschema und Migrationen         | MVP Woche 1      | M        | 2      | AP-01            |
| AP-03                   | Python-Crawler — Basisimplementierung   | MVP Woche 2      | M        | 5      | AP-01,02         |
| AP-04                   | KI-Extraktions-Pipeline                 | MVP Woche 2–3    | M        | 5      | AP-03            |
| AP-05                   | FastAPI Backend — Kern-Endpunkte        | MVP Woche 2–3    | M        | 6      | AP-02            |
| AP-06                   | 4-stufiges Matching-System              | MVP Woche 3–4    | M        | 5      | AP-04,05         |
| AP-07                   | Metabase-Dashboard (MVP-Frontend)       | MVP Woche 4      | M        | 3      | AP-05,06         |
| AP-08                   | Alert-Engine                            | MVP Woche 4–5    | M        | 2      | AP-06,07         |
| AP-09                   | Weitere Crawler (8–10 Quellen)          | MVP Woche 4–5    | M        | 4      | AP-03,04         |
| AP-10                   | Pilot-Test und Stabilisierung           | MVP Woche 6      | M        | 3      | AP-01–09         |
| AP-11                   | Next.js Frontend — Grundgerüst          | Stufe 1 Wo 7–8   | S        | 8      | AP-05,10         |
| AP-12                   | KI-Vorqualifizierung + Eignungsprüfung  | Stufe 1 Wo 7–8   | S        | 5      | AP-05,06,11      |
| AP-13                   | KI Auto-Fill Organisationsprofil        | Stufe 1 Wo 8     | S        | 3      | AP-05,11         |
| AP-14                   | KI-Suchprofil-Ableitung + Projektideen  | Stufe 1 Wo 8–9   | S        | 6      | AP-05,11         |
| AP-15                   | Antrag-Wizard mit Auto-Fill             | Stufe 1 Wo 9–11  | S        | 10     | AP-06,11,16      |
| AP-16                   | Antragswissensdatenbank — Grundfunktion | Stufe 1 Wo 9–10  | S        | 5      | AP-02,15         |
| AP-17                   | Antrag-Export (.docx und .pdf)          | Stufe 1 Wo 11    | S        | 3      | AP-15            |
| AP-18                   | Semantische Freitextsuche + Vergleich   | Stufe 1 Wo 11–12 | S        | 4      | AP-06,11         |
| AP-19                   | Schreibstil-Referenz (Wissensdatenbank) | Stufe 2 ab Wo 15 | K        | 5      | AP-15,16         |
| AP-20                   | Ablehnungsmuster-Analyse                | Stufe 2 ab Wo 15 | K        | 5      | AP-16,11         |
| AP-21                   | KI-Qualitätsprüfung Antrag              | Stufe 2 ab Wo 15 | K        | 5      | AP-15            |
| AP-22                   | Mehrfach-Suchprofile und Vergleich      | Stufe 2 ab Wo 15 | K        | 4      | AP-11,06         |
| AP-23                   | Weitere Crawler-Quellen (30–50)         | Stufe 2 laufend  | K        | 10     | AP-09            |
| **Gesamt Personentage** | **104 PT**                              | **MVP: 33 PT**   |

# **7 Offene technische Entscheidungen und Risiken**

| **#** | **Thema**                                                                                           | **Priorität**            | **Empfehlung / Entscheidungsbedarf**                                                                                                                                                                                |
|-------|-----------------------------------------------------------------------------------------------------|--------------------------|---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| T1    | ~~Embedding-Modell-Qualität für Deutsche Fördertexte — nomic-embed-text vs. multilingual-e5-large~~ | ~~Kritisch~~ ✅ erledigt | **Entschieden (2026-06-07):** Wechsel auf **bge-m3** (1024-dim, mehrsprachig, dense+sparse) via eigenem bge-service, Migration `c1d2e3f4a5b6`. Ersetzt nomic-embed-text; multilingual-e5-large nicht mehr relevant. |
| T2    | qwen2.5:7b Extraktionsqualität — reicht es für deutsche Fördertexte?                                | Hoch                     | In AP-04 messen: 50 Extraktion-Ergebnisse manuell prüfen. Falls Konfidenz < 0.70 in > 30% der Fälle → API-Budget erhöhen                                                                                            |
| T3    | Playwright auf CX31 (4 GB RAM) — Memory-Limit bei parallelen Sessions                               | Hoch                     | Max. 2 parallele Playwright-Sessions im MVP. Upgrade auf CX41 (8 GB) vor Vollausbau AP-23                                                                                                                           |
| T4    | Next.js vs. Metabase langfristig — wann ist der Wechsel sinnvoll?                                   | Mittel                   | Metabase reicht für MVP. Wechsel zu Next.js ab AP-11, wenn Wizard-Komplexität (Antrag, Auto-Fill) Metabase übersteigt                                                                                               |
| T5    | DSGVO: Vereinsdaten auf Hetzner VPS                                                                 | Mittel                   | Auftragsverarbeitungsvertrag (AVV) mit Hetzner abschließen. Datenschutzfolgenabschätzung (DSFA) für Antragsdaten-Archivierung prüfen                                                                                |
| T6    | Antrag-Versionierung — JSONB-Array vs. eigene Tabelle                                               | Mittel                   | MVP: JSONB-Array (einfach, ausreichend). Ab AP-15 evaluieren ob separate antrag_versionen-Tabelle nötig (> 10 Versionen pro Antrag erwartet?)                                                                       |
| T7    | IVFFlat vs. HNSW Index für pgvector                                                                 | Niedrig                  | MVP mit IVFFlat (einfacher). Bei > 100.000 Einträgen HNSW evaluieren (bessere Recall, höherer Speicher)                                                                                                             |

# **8 Technisches Glossar**

| **Begriff**          | **Erklärung**                                                                                                                                                                        |
|----------------------|--------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| pgvector             | PostgreSQL-Extension für Vektordaten. Unterstützt IVFFlat und HNSW Indizes für approximative Nearest-Neighbor-Suche.                                                                 |
| IVFFlat              | Inverted File Flat — pgvector-Indextyp für approximative Vektorsuche. Parameter lists=N: Anzahl Cluster. probes=M: Anzahl zu durchsuchender Cluster.                                 |
| bge-m3               | Open-Source Embedding-Modell (BAAI), 1024 Dimensionen, mehrsprachig, liefert dense + sparse Vektoren. Self-hosted via eigenem bge-service. Ersetzt seit 2026-06-07 nomic-embed-text. |
| ~~nomic-embed-text~~ | *(ersetzt durch bge-m3)* Open-Source Embedding-Modell, 768 Dimensionen, optimiert für English und Europäische Sprachen. War via Ollama self-hosted.                                  |
| Ollama               | Framework zum lokalen Betrieb quantisierter LLMs und Embedding-Modelle. REST-API-kompatibel.                                                                                         |
| llama3.2:3b          | Meta Llama 3.2 mit 3 Milliarden Parametern. Quantisiert (Q4_K_M). ~2 GB RAM. Für Klassifikationsaufgaben ausreichend.                                                                |
| qwen2.5:7b           | Alibaba Qwen 2.5 mit 7 Milliarden Parametern. Quantisiert (Q4_K_M). ~4.5 GB RAM. Stark in strukturierter JSON-Extraktion.                                                            |
| FastAPI              | Python Web-Framework für REST-APIs. Automatische OpenAPI-Dokumentation, async-native, Pydantic-Validierung.                                                                          |
| Alembic              | Python-Datenbank-Migrations-Framework für SQLAlchemy. Versions-History aller Schema-Änderungen.                                                                                      |
| Docker Compose       | Orchestrierung mehrerer Docker-Container via YAML-Datei. Services, Volumes, Netzwerke in einer Datei.                                                                                |
| Caddy                | Web-Server und Reverse Proxy mit automatischer HTTPS-Zertifikat-Verwaltung (Let's Encrypt).                                                                                          |
| n8n                  | Open-Source Workflow-Automatisierung. Visueller Builder, Cron-Scheduler, Webhooks, HTTP-Requests.                                                                                    |
| Jaccard-Score        | Ähnlichkeitsmaß für Mengen: │A ∩ B│ / │A ∪ B│. Hier: Überlappung von Tag-Arrays.                                                                                                     |
| Cosine Distance      | Abstandsmaß für Vektoren: 1 − cos(θ). Pgvector-Operator <=>. Wertebereich 0 (identisch) bis 2 (entgegengesetzt).                                                                     |
| JWT                  | JSON Web Token. Zustandsloser Authentifizierungs-Token. Enthält Claims (User-ID, Rolle) signiert mit Secret.                                                                         |
| pdfplumber           | Python-Bibliothek zur Textextraktion aus PDF-Dateien. Unterstützt Tabellen-Extraktion und Layoutanalyse.                                                                             |
| GIN-Index            | Generalized Inverted Index. PostgreSQL-Indextyp für Array-Spalten. Ermöglicht schnelle &&-Operator-Abfragen.                                                                         |
