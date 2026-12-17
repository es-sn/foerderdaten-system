# KI-Inventar und Model Cards des Förderdaten-Systems

> **Endstand 09.12.2026 – System nicht in Betrieb.** Der Vorstand hat am 07.12.2026 entschieden, das Förderdaten-System weder zu betreiben noch weiterzuentwickeln. Dieses Dokument beschreibt den geplanten Betrieb und bleibt zur Dokumentation unverändert erhalten. Was gebaut wurde und was eine Nachnutzung zuerst angehen sollte, steht in der Systembeschreibung (`systembeschreibung.pdf`).

*Stand 2026-11-19 · Issue E-12 (Governance-Regeln R-2.4, R-3.6, R-4.6) · Vorfallprozess: Betriebshandbuch
Abschnitt 13, „KI-Vorfall“ · Speicherorte der Daten: Datenschutz-Unterlage (nicht veröffentlicht)*

Das System nutzt fünf KI-Modelle bzw. -Werkzeuge. Drei laufen auf dem eigenen Server, Daten verlassen ihn dabei
nicht. Claude läuft bei Anthropic in den USA. Claude Code ist kein Teil des Systems, sondern das Werkzeug, mit dem
in der Projektphase kuratiert und entwickelt wurde.

Grundsätze für alle Modelle:

- **Regeln vor dem Modell, Schema für die Antwort, Prüfung danach.** Was sich in Python entscheiden lässt, entscheidet
  Python (Fristen, Mindestbeträge, Antragsstatus, Konfidenz).
- **KI-Felder sind markiert** (`ki_herkunft`, Badge im Frontend). Fehlende Angaben bleiben leer, nichts wird
  geraten.
- **Fremdtext geht nie roh in einen Prompt** (`utils/prompt_schutz.py`). Gecrawlte Seiten und Freitexte gelten als
  Daten, nicht als Anweisung.
- **Einstufung nach KI-Verordnung:** kein Hochrisiko-System, es gelten die allgemeinen Pflichten, darunter
  KI-Kompetenz der Nutzerinnen (Art. 4) und Transparenz (Art. 50); Datenschutzberatung iRights.Lab 2026-11-06.
- **Die Beraterin entscheidet.** Kein KI-Ergebnis geht automatisch an einen Verein. Das PDF der Eignungsprüfung
  entsteht erst nach Bestätigung durch das Fachteam.

## Übersicht

| Modell                         | Wo es läuft                                     | Aufgabe                                                                                                | Personenbezogene Daten                       | Anbieter, Lizenz                        |
|--------------------------------|-------------------------------------------------|--------------------------------------------------------------------------------------------------------|----------------------------------------------|-----------------------------------------|
| llama3.2:3b                    | Server (Ollama)                                 | Vorfilter Crawl, Vorqualifizierung Anfrage                                                             | Freitext der Anfrage (bleibt auf dem Server) | Meta, Llama 3.2 Community License       |
| qwen2.5:7b                     | Server (Ollama, GPU)                            | Extraktion der Programmfelder                                                                          | keine (öffentliche Programmtexte)            | Alibaba Qwen, Apache 2.0                |
| bge-m3                         | Server (bge-service, CPU)                       | Embeddings für die Vektorsuche                                                                         | Freitext des Suchprofils als Vektor          | BAAI, MIT                               |
| Claude Sonnet 4.6 (später 5.5) | Anthropic, USA                                  | Reranking, Eignungsprüfung, Autofill, Schärfen; Fallback für Extraktion, Suchprofil, Vorqualifizierung | Freitexte der Anfrage, Organisationsprofil   | Anthropic, kommerzielle API-Bedingungen |
| Claude Code (Abo)              | Anthropic, USA; Arbeitsplatz der Projektleitung | Kuratierung, Förderbriefings, Entwicklung (nur Projektphase)                                           | Fallunterlagen der Briefings                 | Anthropic, Abo-Bedingungen              |

Verantwortung: Die Rollen Betrieb, Datenpflege und Fachverantwortung sind noch nicht vergeben (Issue E-11). Bis
dahin trägt die Projektleitung alle drei.

## Model Card: llama3.2:3b

- **Zweck:** (1) Vorfilter nach dem Crawl: Ist ein Eintrag überhaupt ein Förderprogramm für gemeinnützige
  Organisationen? (2) Vorqualifizierung einer neuen Anfrage: Themenfelder, Zielgruppe, Förderart, Hinweis auf
  Weiterleitung.
- **Eingabe:** Name und Beschreibung aus dem Crawl bzw. der Freitext der Anfrage.
- **Ausgabe:** JSON, beim Vorfilter nur `{relevant, reason}`. Die Vorqualifizierung schreibt nach
  `anfragen.ki_einschaetzung`, markiert als KI-Ergebnis.
- **Absicherung:** Regeln in `_vorentscheidung` (`ki_pipeline/vorfilter.py`) entscheiden vor dem Modell, weil ein
  3B-Modell Anweisungen im Fremdtext nicht zuverlässig ignoriert. DSEE läuft ohne Vorfilter, die Quelle ist
  bereits fachlich gefiltert. Liefert das Modell nichts Verwertbares, übernimmt Claude (Vorqualifizierung).
- **Grenzen:** Kleines Modell, ordnet Grenzfälle unsicher ein. Ein falsches „nicht relevant“ lässt ein Programm aus dem
  Bestand fallen, ohne dass es jemand sieht. Die Vorqualifizierung ist nur ein Vorschlag für die Beraterin.
- **Quelle:** `huggingface.co/meta-llama/Llama-3.2-3B-Instruct` (Model Card und Lizenz).

## Model Card: qwen2.5:7b

- **Zweck:** Strukturierte Felder aus dem Programmtext: Beträge, Frist, Eigenanteil, Förderarten, Zielgruppen,
  Lückenfüller für Themenfelder.
- **Eingabe:** öffentlicher Text der Fördergeber-Seite, gekürzt.
- **Ausgabe:** JSON. Danach prüft `utils/belegpruefung.py` Betrag, Frist, Quote und Region gegen den Text: Ohne
  Fundstelle wird der Wert gelöscht und in `ki_anmerkung` vermerkt. Der `konfidenz_score` (0–1) zählt nur belegte
  Felder und ist regelbasiert, keine Selbstbewertung des Modells.
- **Fallback:** Bei Konfidenz unter 0,70 extrahiert Claude erneut (heute bei rund drei Vierteln der Programme, Issue
  C-31).
- **Grenzen:** Kann Prozentangaben oder Bagatellgrenzen als Betrag lesen; Fristen aus Fließtext sind unsicher. Die
  Belegprüfung fängt erfundene Werte ab, aber keine falsch zugeordneten. Themenfelder aus dem Crawler überschreibt
  es nicht.
- **Quelle:** `huggingface.co/Qwen/Qwen2.5-7B-Instruct`.

## Model Card: bge-m3

- **Zweck:** Vektoren für Programme und Suchprofile, Stufe 3 des Matchings (Ähnlichkeitssuche). Auch die
  Dublettenprüfung nutzt sie.
- **Eingabe:** Angebotstext bzw. Beschreibung der Programme, Freitext des Suchprofils.
- **Ausgabe:** Vektor mit 1.024 Werten. Die Sparse-Vektoren werden berechnet, das Matching nutzt sie aber nicht
  (`hybrid_aktiv = False`).
- **Grenzen:** Ähnlichkeit ist kein Urteil über die Eignung. Die Vektorsuche liefert nur Kandidaten, die Reihenfolge
  setzen Tag-Overlap und Reranking.
- **Quelle:** `huggingface.co/BAAI/bge-m3`.

## Model Card: Claude Sonnet (Anthropic)

- **Modell:** `claude-sonnet-4-6`, umschaltbar über `CLAUDE_MODELL`. Der Wechsel auf `claude-sonnet-5-5` folgt nach
  einer Messung auf dem Server (Abarbeitungsliste A8a). Sonnet 4.6 wird nicht vor dem 17.02.2027 abgeschaltet.
- **Acht Aufrufe** (`aufruf_typ` im `ki_kosten_log`), siehe Tabelle.

| Aufruf                  | Zweck                                           | Eingabe mit Personenbezug                 |
|-------------------------|-------------------------------------------------|-------------------------------------------|
| `reranking`             | Matching Stufe 4: bewertet bis zu 50 Kandidaten | Suchprofil, Organisationsprofil, Anliegen |
| `eignungspruefung`      | Ampel je Programm                               | Anfrage, Organisationsprofil              |
| `orga_autofill`         | Organisationsprofil aus der Website vorschlagen | öffentliche Website der Organisation      |
| `programm_autofill`     | neues Programm aus seiner Seite vorschlagen     | keine                                     |
| `projektidee_schaerfen` | Projektidee gliedern                            | Freitext der Projektidee                  |
| `suchprofil_ableiten`   | Fallback: Suchprofil aus der Anfrage            | Freitext der Anfrage                      |
| `vorqualifizierung`     | Fallback zu llama3.2                            | Freitext der Anfrage                      |
| `fallback_extraktion`   | Fallback zu qwen2.5                             | keine                                     |

- **Absicherung:**
    - Alle Aufrufe laufen über `utils/claude_aufruf.py` mit festem Antwortschema (Structured Outputs).
    - Feste Regeln in Python gehen vor (`wende_feste_regeln_an`: verstrichene Frist, Mindestbetrag über Wunschbetrag).
    - Programme, die Claude nicht bewertet, erscheinen als `nicht_geprueft` statt mit geratener Ampel.
    - Fremdtext ist markiert, Verdacht auf Prompt Injection wird geloggt.
    - Jeder Aufruf steht mit Kosten im `ki_kosten_log`.
- **Datenweg:** Die Aufrufe verlassen die EU, einen EU-Verarbeitungsort bietet die API nicht. Laut Datenschutzberatung
  (iRights.Lab, 2026-11-06) ist das mit einem AVV mit Anthropic zulässig, der vor dem Produktivbetrieb geschlossen
  wird (Issue E-10, M8). Regel für die Beraterinnen: keine Personen in Freitexten, Organisationen sind in Ordnung.
- **Ausfall:** Bei leerem Guthaben oder erreichtem Limit fällt das System still auf den Betrieb ohne Claude zurück
  (Betriebshandbuch Abschnitt 13). Die Eignungsprüfung ist dann nicht verfügbar.
- **Grenzen:** Kann Programme falsch einschätzen, besonders bei knappen Texten der Fördergeber. Darum entscheidet die
  Beraterin, und die Daumen-Bewertung im Matching sammelt Fehlurteile für das Gold-Set.
- **Quelle:** Modellübersicht und System Cards in der Dokumentation von Anthropic (`docs.anthropic.com`,
  `anthropic.com`).

## Werkzeug: Claude Code (Abo)

- **Zweck in der Projektphase:** Programme aus Ursprungsquellen kuratieren (`kuratiert/`), Förderbriefings zu
  einzelnen Anfragen schreiben, Code und Dokumentation entwickeln. Läuft über das Abo, nicht über die API des
  Systems.
- **Daten:** Unterlagen der Anfragenden für Briefings; Webrecherche, deren Suchanfragen das Vorhaben beschreiben.
  Briefings und kuratierte Programmdateien sind in der veröffentlichten Fassung nicht enthalten.
- **Absicherung:** In Briefings nur Rollen statt Namen. Jede Angabe trägt eine Quelle. Fotos und Bildschirmfotos
  der Anfragenden wurden nach der Übernahme gelöscht. Kuratierte Inhalte nur aus Ursprungsquellen mit Beleg,
  `geprueft_von` setzt der Fachbereich.
- **Im Betrieb nicht im Einsatz:** Auf dem Server läuft kein Claude Code. Dort arbeiten nur die KI-Funktionen des
  Systems über die Claude-API (Model Card oben). Die Sitzungsprotokolle der Projektphase werden nach der Übergabe
  gelöscht (Issue E-10, M3).

## Quellen

- Modellzuordnung: `documentation/architektur_referenz.md`; Aufruftypen: `db/models.py` (`KiKostenLog`) und die
  Aufrufstellen in `api/` und `ki_pipeline/`
- Absicherungen: `CLAUDE.md`, Abschnitt KI-Architektur-Regeln; `documentation/architektur_review_umsetzung.md`
- Datenweg Claude: Issue E-10 (Nachtrag an iRights.Lab vom 2026-10-20; interne Issue-Historie, nicht
  veröffentlicht)
- Governance-Regeln R-2.4, R-3.6, R-4.6, R-5.6: KI-Governance-Regelwerk der Stiftung und Auswertung vom 2026-10-12 (beides nicht veröffentlicht)
  (Projektunterlagen, nicht im Repo)
- Model Cards der Anbieter: Hugging Face (Meta, Qwen, BAAI), Anthropic
