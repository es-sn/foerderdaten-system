# Systembeschreibung Förderdaten-System

*Stand 09.12.2026 · Endstand. Das System ist nicht in Betrieb: Der Vorstand hat am 07.12.2026 entschieden, es weder
zu betreiben noch weiterzuentwickeln. Diese Beschreibung hält fest, was gebaut wurde, wie gut es funktioniert hat und
was eine Nachnutzung zuerst angehen sollte.*

## 1 Zweck und Ergebnis

Das Förderdaten-System ist ein internes Recherchewerkzeug für die Förderberatung. Es sammelt Förderprogramme aus
mehreren Quellen, lässt sie von KI strukturieren und findet zu einer Vereinsanfrage passende Programme. Die
Beraterin entscheidet, das System bereitet vor. Ein öffentliches Portal war nie geplant.

| Merkmal | Stand |
|---|---|
| **Entwicklung** | 26.05.2026 bis 09.12.2026, 240 Commits |
| **Bestand am Ende** | 1.355 Programme aus 9 Quellen, davon 1.270 aktiv; 120 von Hand kuratierte Kernprogramme |
| **Testbetrieb** | GEX45-Server (Hetzner, Helsinki) vom 19.11. bis 09.12.2026; Testzugänge, kein Pilot mit Beraterinnen |
| **Praxiseinsatz** | 21 Beratungsanfragen (Juni bis November 2026) und 26 Förderbriefings, recherchiert mit dem System |
| **KI-Kosten** | Claude rund 75 $ in der Entwicklung (Mai bis November 2026), 9,73 $ auf dem Server |
| **Status** | Server abgeschaltet am 09.12.2026; Code und Dokumentation im Abschlusspaket |

Das Benutzerhandbuch mit Bildschirmfotos ist nicht veröffentlicht, weil es einen echten Testfall zeigt.

## 2 Arbeitsablauf

1. **Anfrage erfassen:** Anliegen des Vereins, Wunschbetrag, Antragsteller-Typ. Die KI ordnet die Anfrage vor
   (Themenfelder, Zielgruppe, Förderart).
2. **Organisation verknüpfen:** einmal angelegt, für jede weitere Anfrage wiederverwendet. Die KI schlägt Angaben
   von der Website des Vereins vor.
3. **Suchprofil anlegen:** übersetzt Verein und Projektidee in Suchparameter. Ein Fall kann mehrere Suchprofile haben.
4. **Matching:** sucht passende Programme in vier Stufen und ordnet sie nach Passung.
5. **Eignungsprüfung:** prüft gemerkte Programme einzeln, Ergebnis als Ampel und als PDF.

Jeder KI-Vorschlag ist in der Oberfläche als solcher gekennzeichnet, bis ihn ein Mensch bestätigt oder ändert.

## 3 Architektur

Alle Dienste laufen als Docker-Container auf einem Rechner. Auf dem Server lagen die Sprachmodelle auf der GPU.

| Dienst | Technik | Aufgabe |
|---|---|---|
| Backend | Python 3.14, FastAPI, SQLAlchemy | REST-API, Matching, Claude-Aufrufe |
| Worker | Python, FastAPI | Crawler und KI-Pipeline auf Abruf von n8n |
| Frontend | React 19, Vite | Oberfläche der Beraterinnen |
| Datenbank | PostgreSQL 16 mit pgvector | Bestand, Fälle, Vektoren, Kostenprotokoll |
| bge-service | BGE-M3 (eigener Dienst) | Embeddings, 1.024 Dimensionen |
| Ollama | llama3.2:3b, qwen2.5:7b | Vorfilter, Vorqualifizierung, Extraktion |
| n8n | Workflow-Werkzeug | Wochenlauf, tägliche Statusaktualisierung |
| Metabase | BI-Werkzeug | Auswertungen für den Betrieb |
| Caddy | Reverse Proxy | HTTPS auf dem Server |

**Datenfluss:** Crawler lesen die Quellen und schreiben Rohdatensätze. Die KI-Pipeline arbeitet sie in drei Stufen
ab: Vorfilter (ist das eine Förderung für Vereine?), Extraktion (Betrag, Frist, Zielgruppen, Förderart) und
Embedding. Das Matching liest nur den fertigen Bestand. Der Wochenlauf crawlt alle Quellen neu und extrahiert nur
Neues und Geändertes.

**Datenmodell:** zehn Tabellen, Primärschlüssel durchgehend UUID, Schemaänderungen nur über Alembic-Migrationen.
Kern sind `foerderprogramme`, `quellen`, `anfragen`, `organisations`, `suchprofile` und `merkliste`; dazu
`matching_laeufe` (Ergebnisse mit Cache), `matching_feedback`, `users` und `ki_kosten_log` (jeder Claude-Aufruf mit
Tokens und Kosten). Wo ein Wert von der KI stammt, hält das Feld `ki_herkunft` fest, ob er von der KI kam und ob ein
Mensch ihn geändert hat.

## 4 Datenbestand

| Quelle | Art | aktiv | gesamt |
|---|---|--:|--:|
| Deutsches Stiftungszentrum | Stiftungsverzeichnis | 518 | 518 |
| DSEE Förderdatenbank | Förderdatenbank | 259 | 324 |
| Deutscher Engagementpreis | Preislandschaft | 184 | 184 |
| SIGU Förderfinder | Aggregator | 127 | 132 |
| Kuratiert (Fachbereich) | von Hand gepflegt | 120 | 120 |
| DSEE Förderalternativen | Aggregator | 44 | 46 |
| DiAS Förderfinder (Digitalagentur Sachsen) | Aggregator | 14 | 21 |
| Stiftung Deutsches Hilfswerk | Förderfinder (API) | 4 | 5 |
| Sächsische Aufbaubank | Landesprogramme | 0 | 5 |
| **Summe** | 9 Quellen | **1.270** | **1.355** |

„Aktiv“ heißt: Seite erreichbar und nicht durch eine kuratierte Fassung ersetzt. Die fünf SAB-Einträge sind alle
durch kuratierte Dateien ersetzt.

**Regionaler Zuschnitt (17.11.2026):** Im Bestand bleiben nur Programme für Sachsen, bundesweit, europa- und
weltweit sowie solche ohne Regionsangabe. Davor umfasste der Bestand rund 2.270 Programme, auch für
Sachsen-Anhalt und Thüringen. Am selben Tag wurde die Quelle LUnited abgeschaltet; ihre nur dort gelisteten
Programme sind kuratiert.

**Kuratierter Kern:** 120 Programme, vor allem sächsische Landesprogramme, liegen als je eine Markdown-Datei im
Ordner `kuratiert/`. Jede Angabe trägt einen Beleg aus der Ursprungsquelle (Richtlinie, Bekanntmachung, Seite der
Bewilligungsstelle). Ein kuratierter Datensatz ersetzt die Crawler-Fassung desselben Programms. Die
Programmdateien sind in der veröffentlichten Fassung nicht enthalten, nur das Format (`kuratiert/FORMAT.md`)
und der Import.

**Abdeckung, geprüft an einer Fremdliste:** Am 09.12.2026 wurde der Bestand mit dem Förder-Radar eines anderen
Trägers abgeglichen (95 Einträge, Dezember 2026). Von 81 Einträgen im Engagement-Rahmen standen 58 im Bestand
(72 %). Es fehlten vor allem kleine regionale Fonds in Sachsen, Preise und einzelne befristete Aufrufe. Drei
Einträge im Bestand waren inhaltlich überholt (Region, Mindestbetrag, Antragspause). Das zeigt, wo automatische
Quellen an Grenzen stoßen: lokale Töpfe stehen in keinem Aggregator, und Aggregatoren übernehmen Änderungen spät.

## 5 KI-Einsatz

| Aufgabe | Modell | Läuft wo |
|---|---|---|
| Vorfilter: Förderung für Vereine? | llama3.2:3b | lokal (Ollama) |
| Extraktion der Programmfelder | qwen2.5:7b, unter Konfidenz 0,70 Claude | lokal, Fallback Claude |
| Vorqualifizierung einer Anfrage | llama3.2:3b, Fallback Claude | lokal |
| Suchprofil aus Anfrage ableiten | qwen2.5:7b, Fallback Claude | lokal |
| Embeddings | BGE-M3 | lokal (bge-service) |
| Reranking im Matching | Claude Sonnet 4.6 | Anthropic |
| Eignungsprüfung | Claude Sonnet 4.6 | Anthropic |
| Organisation und Programm vorausfüllen, Projektidee schärfen | Claude Sonnet 4.6 | Anthropic |

Claude ist über acht Aufrufe eingebunden, alle über einen gemeinsamen Helfer mit festem Antwortschema
(Structured Outputs). Jeder Aufruf schreibt Tokens und Kosten in `ki_kosten_log`. Modellname und Preise stehen
zentral in `utils/claude_kosten.py`.

**Leitplanken, die im Code durchgesetzt werden:**

- **Nichts erfinden:** Fehlende Angaben bleiben leer. Die Belegprüfung setzt KI-Werte für Betrag, Frist, Quote und
  Region auf leer, wenn sie im Quelltext keine Fundstelle haben.
- **Konfidenz ohne Selbstbewertung:** Der Konfidenzwert wird aus belegten Feldern berechnet, nicht vom Modell
  geschätzt.
- **Feste Regeln vor dem Modell:** Eine verstrichene Frist oder ein Mindestbetrag über dem Wunschbetrag entscheiden
  in Python, Claude begründet nur.
- **Fremdtext abgrenzen:** Programmtexte, Webseiten und Freitext aus Anfragen gehen nur abgegrenzt in einen Prompt,
  mit dem Hinweis, darin enthaltene Anweisungen nicht zu befolgen.
- **Kennzeichnung:** KI-Werte sind in der Oberfläche markiert. Das PDF der Eignungsprüfung geht nie automatisch an
  den Verein.

Das System wurde im Oktober und November 2026 extern begutachtet (Architektur-Review der KI-Pipeline,
Datenschutzberatung). Die Maßnahmen aus dem Review sind bis auf den Modellwechsel und die Messgrundlage
umgesetzt (Abschnitt 8).

## 6 Matching

Das Matching arbeitet als Trichter in vier Stufen:

1. **Harter Filter (SQL):** Status offen oder unbekannt, Frist nicht abgelaufen, Region, Antragsberechtigung,
   Mindestbetrag. Im Zweifel lässt der Filter durch.
2. **Tag-Abgleich:** Überschneidung von Themenfeldern und Förderarten (Jaccard).
3. **Vektorsuche:** Ähnlichkeit von Projektbeschreibung und Programmtext, gewichtet `0,4 · Tag + 0,6 · Vektor`;
   die besten 50 gehen weiter.
4. **Reranking durch Claude:** bewertet die 50 in fünf gleichzeitigen Paketen und gibt die besten 20 mit Begründung
   aus. Ohne Claude liefert der Schnell-Modus die Stufen 1 bis 3.

**Gemessene Qualität** (Gold-Set mit 26 Fällen und 51 bekannten passenden Programmen, 20.10.2026):

| Modus | gefunden unter den ersten 20 | erstes passendes Programm (MRR) | Laufzeit | Kosten |
|---|--:|--:|--:|--:|
| Schnell-Modus (Stufen 1–3) | 28 von 51 | 0,38 | unter 2 s | 0 $ |
| mit Claude (Stufe 4) | 31 von 51 | 0,69 | rund 15 s | rund 0,12 $ |

Claude bringt vor allem die Reihenfolge: Das erste passende Programm steht im Mittel deutlich weiter vorn.
17 der 51 passenden Programme erreichten das Claude-Fenster gar nicht; hier liegt die größte Reserve.

## 7 Betrieb und Messwerte vom Server

| Messung (GEX45) | Wert |
|---|---|
| Crawl aller Quellen | 4 min |
| Vorfilter je Programm | 0,7 s |
| Extraktion je Programm | 7,0 s (davon etwa 4 s qwen auf der GPU) |
| Embedding je Programm (CPU) | 1,07 s |
| Kompletter Neuaufbau des Bestands | rund 2,5 Stunden |
| Suchprofil-Ableitung | kalt 7,4 s, warm 4,0 s (Laptop: 2–3 min) |
| Matching mit Claude | rund 15 s |

**Kosten auf dem Server** (19.11. bis 09.12.2026): Claude 819 Aufrufe für 9,73 $, davon 8,72 $ für den
Extraktions-Fallback bei der Erstbefüllung. Der Server kostete laut Tarif 254,66 € brutto im Monat, einmalig
248,71 € Einrichtung, monatlich kündbar. Für einen Normalbetrieb waren 200 bis 700 $ Claude im Jahr geschätzt.

Betrieb, Wochenlauf, Sicherung und Fehlersuche beschreibt das Betriebshandbuch; die Einrichtung des Servers die
Server-Anleitung (`gex45_einrichtung.md`).

## 8 Grenzen

- **Kein Pilot:** Das System wurde nie von Beraterinnen im Alltag genutzt. Die Messwerte stammen aus konstruierten
  und wenigen echten Fällen.
- **Kleines Gold-Set:** 26 Fälle reichen, um grobe Verschlechterungen zu erkennen, nicht für die Feinsteuerung.
  Unterschiede von ein oder zwei Programmen sind kein Beleg. Für Extraktion und Eignungsprüfung gibt es keine
  Testsets.
- **Modellwechsel nicht gemessen:** Das System läuft auf Claude Sonnet 4.6. Dieses Modell wird nicht vor dem
  17.02.2027 abgeschaltet; danach fallen alle Claude-Aufrufe aus. Der Code für Claude Sonnet 5.5 ist fertig und
  über eine Zeile in `.env` umschaltbar, die Vergleichsmessung fehlt.
- **Region nur nach Bundesland:** Kreis- und ortsgebundene Förderer (Sparkassen- und Bürgerstiftungen, LEADER,
  Kreissportbünde) erscheinen für ganz Sachsen.
- **Dubletten:** Dasselbe Programm kann aus mehreren Quellen kommen, teils mit verschiedenen Fristen. Das Matching
  fasst Dubletten zusammen, im Bestand bleiben sie getrennt.
- **Fristen und wiederkehrende Aufrufe:** Feste Stichtage und „noch nicht geöffnet“ kennt das Datenmodell nicht;
  jährlich wiederkehrende Aufrufe brauchen Handpflege.
- **Aktualität der Aggregatoren:** Was die Quelle falsch oder veraltet führt, übernimmt das System. Nur der
  kuratierte Kern ist an der Ursprungsquelle geprüft, und auch dort fehlt die fachliche Abnahme (`geprueft_von` ist
  überall leer).
- **Datenschutz:** Die Datenschutzunterlagen (Verzeichnis, Löschkonzept, Speicherorte) liegen als Entwurf vor; ihre
  Umsetzung für einen Regelbetrieb ist mit der Vorstandsentscheidung entfallen.

## 9 Empfehlungen für eine Nachnutzung

Die Reihenfolge folgt dem Nutzen. Die Kennungen verweisen auf das interne Issue-Archiv (nicht veröffentlicht);
Messung und Stand zu E-14 stehen in `documentation/architektur_review_umsetzung.md`.

**Vor jedem Einsatz:**

1. **Modell wechseln und messen** (E-14, A8a): Sonnet 5.5 mit drei Läufen gegen die Baseline, Live-Test aller acht
   Aufrufe, Angriffs-Testset mit etwa zehn präparierten Programmtexten. Aufwand rund 11 $. Umschalten, wenn
   Recall und MRR mindestens gleich sind.
2. **Bestand neu aufbauen:** Der Stand vom 09.12.2026 veraltet schnell. Ein Wochenlauf aktualisiert die
   Crawler-Quellen. Kuratierte Programmdateien sind nicht veröffentlicht; wer den kuratierten Kern will, legt
   ihn nach `kuratiert/FORMAT.md` neu an, mit fachlicher Abnahme.
3. **Messgrundlage im Pilot schaffen:** Beraterinnen bewerten die Treffer jedes Matchings (Daumen sind eingebaut),
   daraus entsteht ein Gold-Set aus echten Fällen, dazu Testsets für Extraktion und Eignungsprüfung.

**Qualität des Bestands:**

4. **Datenmodell für Fristen und Modus:** neue Felder `ebene`, `antragsmodus`, `ausschluesse`, `wiedervorlage`;
   Stichtage springen auf den nächsten Termin, ein Status „noch nicht geöffnet“. Eine gemeinsame Migration.
5. **Kreisgenaue Region:** zuerst ein nicht filterndes Feld `region_detail`, später ein Kreisschlüssel im Filter.
   Daran hängen LEADER-Regionen, Ehrenamtsbudgets der Landkreise und die Töpfe der Sportbünde.
6. **Lokale Fonds erschließen:** Partnerschaften für Demokratie (Übersicht beim Netzwerk Tolerantes Sachsen),
   Jugendfonds der Landkreise, regionale Stiftungen. Diese Lücke zeigte der Abgleich mit der Fremdliste.
7. **Dubletten über Quellen hinweg** zusammenführen, die Frist der Ursprungsquelle gewinnt.

**KI-Pipeline:**

8. **Halluzinationsabsicherung ausbauen:** wörtliches Zitat für jeden Ausschlussgrund der Eignungsprüfung, im Code
   gegen den Text geprüft; unbestätigte KI-Werte schließen nie still aus; Freigabeschritt vor dem PDF für die
   Organisation.
9. **Kosten senken:** Claude-Fallback nur auslösen, wenn der Text überhaupt Betrag oder Frist enthält (bei dünnen
   Stiftungstexten übernimmt er meist nichts); Extraktion über die Message Batches API zum halben Preis;
   Prompt-Caching beim Reranking.
10. **Matching-Variante wählen**, sobald das Pilot-Gold-Set da ist: Die reine Vektorsuche holt das erste passende
    Programm weiter nach vorn, bringt aber weniger Programme ins Claude-Fenster. Ein Cross-Encoder auf der GPU kann
    das Fenster ergänzen.

**Betrieb und Oberfläche:**

11. **Kennzahlen je Lauf** speichern (Fallback-Quote, Konfidenz), Alarm bei Kostensprung oder Claude-Ausfall,
    Crawl-Turnus je Quelle.
12. **Löschen in der Oberfläche** für Anfragen und Organisationen (heute per SQL), Taxonomie als API-Endpunkt
    statt Handspiegelung im Frontend, Schärfen der Projektidee auch beim Bearbeiten.

**Betreiber:** Für einen Weiterbetrieb braucht es eine Rolle für Server und Konten, eine für die Datenpflege und
Konten, die auf die Organisation laufen. Die Optionen und Kosten stehen im Nachnutzungskonzept vom 17.11.2026 (nicht veröffentlicht).

## 10 Wo was steht

| Thema | Dokument |
|---|---|
| Betrieb, Wochenlauf, Fehlersuche | `documentation/betriebshandbuch.md` |
| Server einrichten | `documentation/uebergabe/gex45_einrichtung.md` |
| Fachliches und technisches Konzept | `documentation/foerderdaten_system_fachliches_konzept_v3.md`, `…_technisches_konzept_v1.md` |
| Kurzreferenz Architektur, Taxonomien | `documentation/architektur_referenz.md` |
| Eigenheiten der Quellen | `documentation/quellen_referenz.md` |
| Architektur-Review und Umsetzung | `documentation/architektur_review_umsetzung.md` |
| KI-Inventar | `documentation/uebergabe/ki_inventar.md` (Datenschutz-Unterlagen nicht veröffentlicht) |
| Kuratierte Programme | Format in `kuratiert/FORMAT.md` (Programmdateien nicht veröffentlicht) |

Code und Tests: 219 Unit-Tests ohne Netz und Datenbank (`.venv\Scripts\python.exe -m pytest`), Schema als
Alembic-Migrationen ab einer Basis-Migration vom 18.11.2026.

## Quellen

- Endzahlen: Datenbank des GEX45, abgefragt am 09.12.2026 (Bestand je Quelle, `ki_kosten_log`, Fälle).
- Laufzeiten: Messungen auf dem GEX45 vom 19. und 20.11.2026, festgehalten im Betriebshandbuch.
- Matching-Qualität: `scripts/matching_eval.py` gegen Gold-Set v3 (nicht veröffentlicht), 20.10.2026 (`architektur_review_umsetzung.md`).
- Abdeckung: Abgleich des Förder-Radars eines anderen Trägers (Dezember 2026) mit der Serverkopie vom 09.12.2026.
- Kosten Entwicklung und Tarif: Nachnutzungskonzept vom 17.11.2026, Hetzner-Pressemitteilung vom 01.09.2026.
- Praxiseinsatz: Anfragen in der Entwicklungsdatenbank und Förderbriefings September bis November 2026 (beides
  nicht veröffentlicht).
