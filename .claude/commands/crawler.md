---
description: Neuen Förderdaten-Crawler erstellen — Relevanz prüfen, Quelle analysieren, BaseCrawler-Implementierung, Registry + Config, testen
---

# Neuer Crawler — Schritt-für-Schritt

Erstelle einen neuen Crawler für eine Förderdaten-Quelle. Antworte immer auf **Deutsch**.
Alle Shell-Befehle in **PowerShell** (kein Bash). Python: `.\.venv\Scripts\python.exe`.

**Quelle (falls als Argument übergeben):** $ARGUMENTS

Wenn keine Quelle/URL übergeben wurde, frage zuerst nach der Start-URL der Quelle.

## Architektur-Vertrag (verbindlich — nicht abweichen)

Jeder Crawler folgt demselben Muster wie `crawler/dsee.py`:

- erbt von `BaseCrawler` (`crawler/base.py`), implementiert `quelle_info` (property) + `crawl()`.
- `crawl()` gibt `list[RawRecord]` zurück — das DTO zwischen Scraping- und DB-Schicht.
- **Jeder Crawler ist eigenständig** — im ersten Schritt keine Optimierungen, kein geteilter
  Code über Quellen hinweg außer `BaseCrawler`/`RawRecord` und `utils/taxonomie.py`.
- Schreiben in die DB erledigt `crawler/db_writer.py` (INSERT/UPDATE/SKIP über `quellen_url` +
  `inhalts_hash`) — **nicht** im Crawler selbst schreiben.
- ⚠️ **`db_writer` dedupliziert NICHT innerhalb eines Laufs** (INSERT ohne `flush`). Kann die
  Quelle dieselbe `quellen_url` mehrfach liefern (z. B. mehrere überlappende Auflistungen auf
  einer Seite, Programm unter mehreren Rubriken), **muss der Crawler vor der Rückgabe nach
  `quellen_url` deduplizieren** — Listen-Felder (`region`, `themenfelder`) dabei vereinigen,
  sonst Unique-Constraint-Fehler beim Commit. Referenz: `_dedupe()` in
  `crawler/foerderalternativen.py`.

### RawRecord-Felder (`crawler/base.py`)

| Feld | Typ | Regel |
|---|---|---|
| `titel` | `str` | Pflicht |
| `foerdergeber` | `str` | Pflicht — der Geber, nicht die administrierende Stelle |
| `quellen_url` | `str` | Pflicht — Natural Key für INSERT/UPDATE-Erkennung. Hat die Quelle keine eindeutige URL pro Eintrag (alle Einträge teilen eine Seiten-URL): externen Ziel-Link bevorzugen, sonst `seite#anchor`-Fragment als Fallback |
| `beschreibung` | `str \| None` | Volltext/Kurztext |
| `region` | `list[str]` | Feld heißt `region` (nicht `regionen`); Bundesländer bindestrich-bewusst parsen (Sachsen ≠ Sachsen-Anhalt) |
| `themenfelder` | `list[str]` | **DSEE-16-Set** aus `utils/taxonomie.py`, normiert via `normalisiere_themenfelder()`; passt die Quelle nicht ins Vokabular → leer lassen + Rohwert in `extra` |
| `foerderarten` | `list[str]` | **IMMER `[]`** — KI-Stufe-2 befüllt. Quellenspezifische Förderart-Slugs gehören in `extra` |
| `zielgruppen` | `list[str]` | Org-Typ vs. Demografie (zwei Achsen, `utils/taxonomie.py`); via `normalisiere_zielgruppen()` |
| `betrag_max` | `float \| None` | Höchstbetrag aus Freitext (vgl. `_parse_betrag_max`) |
| `frist` | `date \| None` | aus strukturiertem Datum; Rohtext nach `extra["bewerbungsfrist_text"]` (→ regelbasierter `antragsstatus` in db_writer) |
| `extra` | `dict` | quellenspezifische Felder (Trägerkontakt, Links, Roh-Slugs) → landet in `begleitdokumente` (JSONB) |

## Schritt 0 — Relevanzprüfung (Gate, VOR jeder technischen Analyse)

Bevor du die Quelle technisch analysierst, kläre ob sie für die Stiftung (internes Beratungswerkzeug
einer **Engagementstiftung Sachsen**, Zielgruppe = **gemeinnützige Vereine**) überhaupt Mehrwert
bringt. Vier Prüfungen, jede mit dokumentiertem Ergebnis — eine ungeeignete Quelle erkennt man hier,
nicht erst nach dem Bau.

1. **Antragsberechtigte (K.-o.-Kriterium).** Hol die Übersichts- + 1–2 Detailseiten (`WebFetch`) und
   prüfe: *Wer darf Anträge stellen?* Sind es überwiegend **Kommunen / Unternehmen / Hochschulen /
   öffentliche Träger** und gemeinnützige Vereine nur *Zielgruppe* oder *Umsetzungspartner* (nicht
   Zuwendungsempfänger), dann greift der harte Filter in Matching-Stufe 1
   (`RECHTSFORM_ZU_ANTRAGSBERECHTIGTE`) und die Quelle liefert kaum Treffer → **nicht bauen**.
   Referenz-Absage: EU-Strukturfonds Sachsen, [[project-europa-foerdert-sachsen]].
2. **Region/Thema passt.** Region soll **Sachsen** sein (oder bundesweit verfügbar); das Thema in der
   DSEE-16-Taxonomie (`utils/taxonomie.py`) abbildbar mit Engagement-/Gemeinwohlbezug. Reine
   Wirtschafts-, Forschungs- oder Infrastrukturförderung ohne diesen Bezug → raus.
3. **Overlap gegen die DB (Doppel-Crawl vermeiden).** Die Aggregatoren `dsee` (DSEE-Förderdatenbank,
   Region [43,44]) und `foerderfinder_dias` (Digitalagentur Sachsen) ziehen viele sächsische
   *Landesprogramme* bereits ein. Prüfe, ob die Kernprogramme der Quelle schon im Bestand sind:
   ```powershell
   docker exec foerder_postgres psql -U foerder -d foerderdb -c "SELECT f.name, f.foerdergeber, q.name AS quelle FROM foerderprogramme f JOIN quellen q ON f.quellen_id=q.id WHERE f.name ILIKE '%<stichwort>%' OR f.foerdergeber ILIKE '%<geber>%' ORDER BY q.name;"
   ```
   Sind die Programme bereits (auf Übersichtsebene) vorhanden → nur bauen, wenn die Originalquelle
   *deutlich* mehr Detailtiefe liefert; sonst niedrige Priorität / nicht bauen.
4. **Fristen-Charakter.** Call-basierte Programme mit festen, teils bereits abgelaufenen Fristen
   (Strukturfonds-Logik) bringen schwankenden Nutzen; fortlaufende/rollierende Förderung ist
   wertvoller. Kein K.-o., aber in die Empfehlung aufnehmen.

**Gate-Entscheidung (Freigabe einholen, bevor Schritt 1 startet):**

- **Relevant** → weiter mit Schritt 1.
- **Nicht relevant / weitgehend abgedeckt** → **KEIN Crawler.** Trag die Quelle stattdessen in
  `documentation/quellen_referenz.md` → „Geprüft, aber nicht gebaut" ein (Quelle, Prüfdatum,
  Absage-Grund, ggf. ein klein kuratierbarer Teilbereich). So wird dieselbe Quelle nicht erneut
  bewertet.
- **Grenzfall** (teils relevant, z. B. Aggregator mit Verein- *und* Nicht-Verein-Mix) → Bau ist OK,
  aber Quelle **NICHT** in `vorfilter_skip_quellen` eintragen, damit der KI-Vorfilter je Eintrag
  aussortiert (vgl. `engagementpreis`, `foerderalternativen`).

**Ausgabe von Schritt 0:** kurzes Relevanz-Urteil (relevant / nicht relevant / Grenzfall) mit
Begründung zu allen vier Prüfungen, dann Freigabe einholen.

## Schritt 1 — Quelle analysieren (vor jedem Code)

1. **Robots/TOS prüfen:** Hole `<host>/robots.txt`. Unterscheide dabei: Ein **allgemeines**
   Crawl-Verbot (`User-agent: *` → `Disallow: /`) → stoppen und Nutzer informieren. Sind dagegen
   **nur KI-Trainings-Bots namentlich** gesperrt (GPTBot, ClaudeBot, anthropic-ai … ohne
   `User-agent: *`-Regel), ist das ein Betreiber-Vorbehalt gegen KI-Training, kein technisches
   Crawl-Verbot für ein internes Aggregations-Tool — mit Browser-User-Agent zulässig, den
   Vorbehalt aber im Abschlussbericht + in `documentation/quellen_referenz.md` dokumentieren.
2. **Quellentyp bestimmen** (`QuelleInfo.typ`): `static` (Server-HTML, requests+bs4 reicht) ·
   `js` (Inhalt erst durch JavaScript — requests bekommt nur Loader) · `api` (JSON-Endpoint) · `pdf`.
   Schneller Test:
   ```powershell
   .\.venv\Scripts\python.exe -c "import requests; r=requests.get('<URL>', headers={'User-Agent':'Mozilla/5.0'}, timeout=20); print(r.status_code, len(r.text)); print(r.text[:1500])"
   ```
   Sind die Förderprogramm-Titel im Rohtext? → `static`. Nur Loader/leeres Gerüst? → `js` (Playwright nötig).
   Kaputte Umlaute im Rohtext (`F�rderung`) = fehlender charset-Header → requests rät latin-1;
   im Crawler `response.encoding = "utf-8"` setzen (vgl. `_get_page` in `engagementpreis.py`).
3. **Bot-Schutz erkennen:** Radware/Cloudflare/perfdrive-Redirects → headed Browser + ggf. Mensch-im-Loop
   nötig; das bricht das unbeaufsichtigte Modell. Vor Implementierung mit dem Nutzer klären
   (vgl. zurückgestellte Quelle in [[project-foerderdatenbank-crawler]]).
4. **Listen-/Pagination-Muster** finden: Wie sieht die Übersichtsseite aus, wie die Detail-Links,
   wie wird geblättert? (DSEE: `/p{n}`-Links, Max-Seite aus Pagination ausgelesen.) **Sonderfall
   Single-Page:** Manche Quellen sind *eine* kuratierte Seite mit allen Einträgen, ohne
   Paginierung und ohne Detailseiten (vgl. `foerderalternativen.py`) — dann entfallen Detail-Fetch
   und ThreadPool, der Crawl lädt eine Seite und parst alle Einträge daraus.
5. **Detailseiten-Struktur auf RawRecord mappen:** 1–2 Detailseiten (bei Single-Page: 1–2 Einträge)
   ansehen, jedes RawRecord-Feld einer HTML-Stelle zuordnen. Tabelle erstellen:
   *RawRecord-Feld → HTML-Selektor → Hinweis*.

**Ausgabe von Schritt 1:** eine kurze Analyse + die Mapping-Tabelle, dann Freigabe einholen,
bevor Code geschrieben wird (Regel: Umsetzung erst nach Freigabe).

## Schritt 2 — Crawler-Datei anlegen

Lege `crawler/<quelle>.py` an. Orientiere dich strukturell an `crawler/dsee.py`:

- `BASE_URL`, `_HEADERS`, Session mit `Retry`/`HTTPAdapter`, optional `_RateLimiter`.
- Reine Parsing-Hilfsfunktionen (`_text_or_none`, Label→Wert, Datum, Betrag) — klein und benannt.
- `_parse_detail_page(...) -> RawRecord` baut das DTO; `foerderarten=[]`, Roh-Slugs nach `extra`.
- Klasse `class <Quelle>Crawler(BaseCrawler)` mit `quelle_info`-property und `crawl()`.
- Konstruktor nimmt **nur Parameter aus `CrawlerSettings`** entgegen (keine Hardcodes, kein `os.getenv`).
- Fehler **nie schlucken** — mit `logging` protokollieren; Fehlerquote loggen wie DSEE.
- Type Hints überall. Kommentare nur fürs WARUM.
- Bei `js`-Quellen: Playwright (`channel="chrome"`) statt requests. Playwright ist seit 2026-11-18 nicht mehr in `requirements.txt` (kein Crawler braucht es); für eine `js`-Quelle erst wieder aufnehmen und die Images neu bauen. Bisher ist keine `js`-Quelle im Bestand (die Förderdatenbank des Bundes ist wegen Bot-Schutz zurückgestellt, `quellen_referenz.md`).

## Schritt 3 — Config-Block ergänzen (`crawler/config.py`)

Pro Quelle einen Block mit Standardwerten (Timeout, Rate-Limit, Worker, quellenspezifische Parameter).
**Crawler-Parameter gehören in `config.py`, nicht in `.env`** (`.env` nur Secrets). Beispiel:

```python
# <Quelle>-Förderdatenbank
<quelle>_timeout: int = 20
<quelle>_rate_limit_sec: float = 1.0
<quelle>_workers: int = 2
```

Falls die Quelle kuratiert ist (~99 % Passrate), erwäge sie in `vorfilter_skip_quellen` aufzunehmen
(spart ~30 s/Programm). Unstrukturierte Quellen **nicht** eintragen.

## Schritt 4 — In Registry eintragen (`crawler/registry.py`)

Factory-Funktion ergänzen und im `CRAWLERS`-Dict registrieren — der Schlüssel ist der `--source`-Name:

```python
from crawler.<quelle> import <Quelle>Crawler

def _<quelle>(settings: CrawlerSettings) -> BaseCrawler:
    return <Quelle>Crawler(
        timeout=settings.<quelle>_timeout,
        rate_limit_sec=settings.<quelle>_rate_limit_sec,
        workers=settings.<quelle>_workers,
    )

CRAWLERS: dict[str, CrawlerFactory] = {
    "dsee": _dsee,
    "<quelle>": _<quelle>,
}
```

## Schritt 5 — Testen

1. **Registrierung prüfen:**
   ```powershell
   .\.venv\Scripts\python.exe -m crawler.run --list
   ```
2. **Dry-Run** (scrapt + loggt, schreibt NICHT in die DB) — erst klein testen:
   ```powershell
   .\.venv\Scripts\python.exe -m crawler.run --source <quelle> --dry-run --verbose
   ```
   Prüfe an den Logs: plausible Anzahl Datensätze, Titel/Fördergeber gefüllt, Region korrekt geparst,
   `foerderarten` leer, Fristen/Beträge sinnvoll, Fehlerquote niedrig.
3. **Echter Lauf** (schreibt in DB, danach läuft die KI-Pipeline separat):
   ```powershell
   .\.venv\Scripts\python.exe -m crawler.run --source <quelle>
   ```
   Kontrolliere INSERT/UPDATE/SKIP/inaktiv-Zahlen im Log.
4. **Idempotenz prüfen:** Denselben Lauf ein zweites Mal ausführen — er muss `0 neu | N
   unverändert` zeigen (keine Duplikate, stabiler `inhalts_hash`). Weicht das ab, ist meist die
   In-Crawl-Dedup (s. Architektur-Vertrag) oder die `quellen_url`-Wahl instabil.

## Schritt 6 — Dokumentation aktualisieren

- **README.md:** neue Quelle unter den Crawlern / AP-09 vermerken (Projektstatus-Pflicht laut CLAUDE.md).
- **`documentation/quellen_referenz.md`:** Abschnitt zur Quelle anlegen/aktualisieren (Typ,
  Fallstricke der Seite, Bot-Schutz, robots-Vorbehalt, Mapping-Entscheidungen, Grenzfall ja/nein).
  Die bestehenden Abschnitte sind das Muster. Keine Memory-Notiz dafür — die Doku ist die Quelle.

## Abschlussbericht

Fasse zusammen: angelegte/geänderte Dateien, Quellentyp, Anzahl Programme im Dry-Run, offene Punkte
(z. B. Felder die nur die KI-Stufe-2 füllen kann, Bot-Schutz-Risiken, Pagination-Grenzen).
Weise auf konzeptionelle Abweichungen explizit hin (CLAUDE.md-Regel: keine stillschweigenden Änderungen).