# Kuratierte Programme — Dateiformat v1

*Angelegt 2026-09-13 (Issue D-21, Plan Stufe 1). Muster: `sachsen/frl-weltoffenes-sachsen/`
(Ausnahmefall Master + Teile; der Normalfall ist eine Datei).*

## Grundsätze

1. **Die Markdown-Datei ist die Quelle, die Datenbank wird daraus abgeleitet.** Ein Import-Crawler (`kuratiert`, noch zu
   bauen → D-21) liest die Dateien als `RawRecord` und schreibt sie über
   `crawler/db_writer.py` mit `manuell_gepflegt = true`. Nie in beide Richtungen pflegen.
2. **Normalfall: genau eine Datei je Förderprogramm.** Dateiname = stabiler Schlüssel (`frl-orte-des-gemeinwesens.md`),
   Ordner = Bundesland bzw. `bund`, `eu`, `stiftungen`. **Ausnahme Master + Teile** nur, wenn Teile eines Programms in
   Frist oder Höchstbetrag
   abweichen: ein Ordner mit `_master.md` (kein Datensatz) und je Teil eine Datei (je ein
   Datensatz). Die Teile erben alle Abschnitte des Masters; `familie` verknüpft sie.
3. **Inhalt ausschließlich aus der Ursprungsquelle.** Das sind die Richtlinie (REVOSax), die
   Bekanntmachungen des Fördergebers sowie Seite und PDFs der Bewilligungsstelle (Bewertungskriterien,
   Eingruppierungsmatrix, FAQ, Leitfäden). Aggregatoren (SIGU, DiAS, DSEE,
   LUnited) liefern keinen Inhalt.
4. **Dubletten nur nennen.** Crawler-Datensätze anderer Quellen zum selben Programm stehen mit
   Quelle und URL unter `dubletten`. Sie werden nicht ausgewertet, nicht zusammengeführt und nicht
   verglichen.
5. **Nichts ohne Beleg.** Jede Zahl, Frist und Bedingung trägt ein Belegkürzel `[R]`, `[S]`,
   `[B26]`, … aus der Liste `belege`; PDFs mit Stand-Datum sind eigene Belege. Steht etwas in
   keiner Ursprungsquelle, bleibt das Feld leer — nie schätzen. Nicht gelesene Dokumente werden
   unter `nicht_gelesen` genannt.
6. **Zwei Textsorten.** Der Abschnitt *Angebotstext* (≤ 120 Wörter, Vereinsperspektive) ist der
   einzige Text, der ins Embedding geht (`beschreibung`). Alles andere sind strukturierte
   Abschnitte und landen in `begleitdokumente` bzw. — sobald D-07 die Felder bringt — in `ebene`,
   `antragsmodus`, `ausschluesse`. Verwaltungstext im Vektor verschlechtert die Sortierung (D-20.1).
7. **Widersprüche innerhalb der Ursprungsquellen** (Richtlinie gegen Bekanntmachung oder
   SAB-Seite) werden am Ort der Aussage notiert („steht nur in der Richtlinie"), nicht gemittelt;
   die Richtlinie gewinnt.

## Frontmatter (YAML)

| Feld                                             | Pflicht | Ziel in der DB                                                | Werte                                                                     |
|--------------------------------------------------|:-------:|---------------------------------------------------------------|---------------------------------------------------------------------------|
| `schema`                                         |   ✔    | —                                                             | `kuratiert/v1`                                                            |
| `rolle`                                          |  Ausn.  | —                                                             | `master` · `teil` (fehlt im Normalfall)                                   |
| `familie` / `teil` / `teile`                     |  Ausn.  | Verknüpfung (D-21: Matching zeigt je Familie den besten Teil) | Ordnername · Kennbuchstabe · Liste der Teil-Dateien                       |
| `titel`                                          |   ✔    | `name`                                                        | Programmname wie in der Richtlinie; bei Teilen „Programm, Säule X – Name" |
| `foerdergeber`                                   |   ✔    | `foerdergeber`                                                | Geber, nie die Bewilligungsstelle                                         |
| `bewilligungsstelle`                             |         | `begleitdokumente.bewilligungsstelle`                         | z. B. SAB                                                                 |
| `ebene`                                          |   ✔    | `ebene` (D-07), bis dahin `begleitdokumente`                  | `bund · land · kreis · kommune · eu · stiftung`                           |
| `kategorie`                                      |         | — (nur Arbeitsliste `_INDEX.md`)                              | vorläufige Einordnung für die Kuratierungsreihenfolge: `Engagement · Soziales/Gesundheit · Kommune/Re-Granting · Umwelt/Energie · Bildung/Schule · Arbeitsmarkt/Beruf · Wissenschaft/Wirtschaft · Krise · Sonstiges`; automatisch gesetzt (`--kategorien`), beim Kuratieren korrigieren |
| `quellen_url`                                    |   ✔    | `quellen_url` (Natural Key, je Datensatz eindeutig)           | kanonische URL der Richtlinie, bei Teilen mit Anker; tragen mehrere Förderlinien dieselbe Richtlinie, bekommt jede einen eigenen Anker (`…#teil-b-ii-jubas`). Der Anker ist der Schlüssel, nicht notwendig eine Sprungmarke in REVOSax — ohne ihn kollidieren die Datensätze, weil `quellen_url` unique ist. Nie die Adresse der Bewilligungsstelle: die steht in `antragsseite` und gehört dem Sensor-Datensatz |
| `antragsseite`                                   |         | `begleitdokumente.antragsseite`                               | wo der Antrag gestellt wird                                               |
| `region`                                         |   ✔    | `region`                                                      | Werte aus `REGIONEN` (`utils/taxonomie.py`)                               |
| `themenfelder`                                   |   ✔    | `themenfelder`                                                | nur Werte aus `THEMENFELDER`                                              |
| `foerderarten`                                   |   ✔    | `foerderarten`                                                | nur Werte aus `FOERDERARTEN`                                              |
| `zielgruppen.antragsberechtigte`                 |   ✔    | `zielgruppen` (Org-Typ-Achse, **filtert**)                    | nur Werte aus `ANTRAGSBERECHTIGTE`                                        |
| `zielgruppen.demografie`                         |         | `zielgruppen` (Demografie, filtert nie)                       | Werte aus `ZIELGRUPPEN_DEMOGRAFIE`                                        |
| `betrag_min` / `betrag_max`                      |         | `betrag_min` / `betrag_max`                                   | Euro, nur belegt                                                          |
| `antragsmodus`                                   |   ✔    | `antragsmodus` (D-07), bis dahin `begleitdokumente`           | `laufend · stichtag · call · nominierung`                                 |
| `frist`                                          |         | `frist`                                                       | nur ein konkretes Datum (JJJJ-MM-TT); wiederkehrende Stichtage im Text    |
| `antragsstatus`                                  |   ✔    | `antragsstatus`                                               | `offen · geschlossen · unbekannt`                                         |
| `eigenanteil_erforderlich`                       |         | `eigenanteil_erforderlich`                                    | `true · false · null`                                                     |
| `eigenanteil_quote_prozent`                      |         | `eigenanteil_quote_prozent`                                   | Zahl                                                                      |
| `rechtsgrundlage`                                |         | `begleitdokumente.rechtsgrundlagen`                           | Kurztitel + Datum                                                         |
| `dubletten`                                      |         | Verknüpfung (D-09/D-21), nur Nennung                          | Liste `{quelle, url}` der Crawler-Datensätze                              |
| `belege`                                         |   ✔    | `begleitdokumente.belege`                                     | Liste `{kuerzel, quelle, url, abgerufen}`                                 |
| `nicht_gelesen`                                  |         | `begleitdokumente.nicht_gelesen`                              | Dokumente der Ursprungsquelle, die noch offen sind                        |
| `kuratiert_von` / `geprueft_von` / `geprueft_am` |   ✔    | `manuell_gepflegt = true`, `zuletzt_geprueft`                 | Entwurf: `geprueft_von: null`                                             |

Im Ausnahmefall stehen die gemeinsamen Felder (Fördergeber, Ebene, Region, Antragsberechtigte,
Eigenanteil, Dubletten, Belege) im Master; ein Teil führt nur, was abweicht (Titel, Themenfelder,
Beträge, Antragsmodus, Frist, Status).

## Abschnitte im Text (Reihenfolge fest)

1. `## Angebotstext` — ≤ 120 Wörter, Vereinsperspektive, keine Verwaltungsformeln. **Geht ins Embedding.** (nur in
   Datensatz-Dateien, nicht im Master)
2. `## Zuwendungszweck` / `## Was wird gefördert`
3. `## Antragsberechtigte`
4. `## Voraussetzungen`
5. `## Ausschlüsse` — was ausdrücklich nicht gefördert wird (D-08), inkl. Bekanntmachungen mit Haushaltsjahr.
6. `## Konditionen` — Quoten, Höchst- und Mindestbeträge, Eigenanteil, Pauschalen, Personal- und Honorarsätze.
7. `## Bewertungskriterien` — Gewichtung aus Bewertungsmatrix oder Bekanntmachung; sonst „keine veröffentlicht".
8. `## Fristen und Antragsweg`
9. `## Aktualität` — Richtlinienstand, Bekanntmachungen je Haushaltsjahr, Haushaltsansätze.
10. `## Dubletten (nur Nennung)`
11. `## Belege` — bei Master + Teilen nur im Master.
12. `## Prüfprotokoll` — feste Prüffragen; ein externes Agentensystem trägt hier Befunde ein, **schreibt aber nicht in
    die Abschnitte 1–11**. Bei Master + Teilen nur im Master, mit Spalte „Datei".

## Prüffragen (Abschnitt 12, für die Gegenprüfung)

| Nr. | Frage                                                                                           |
|-----|-------------------------------------------------------------------------------------------------|
| P1  | Stimmt jede Zahl (Beträge, Quoten, Fristen) wörtlich mit der Ursprungsquelle überein?           |
| P2  | Ist die Antragsberechtigung vollständig und ohne Erweiterung wiedergegeben?                     |
| P3  | Fehlt ein Ausschluss, der in Richtlinie oder Bekanntmachung steht?                              |
| P4  | Gibt es eine neuere Bekanntmachung, Richtlinienänderung oder ein neueres PDF als die genannten? |
| P5  | Enthält der Angebotstext eine Aussage, die in keiner Ursprungsquelle steht?                     |
| P6  | Sind Themenfelder und Zielgruppen ausschließlich Taxonomiewerte und belegt?                     |

Befund je Frage: `ok` · `abweichung: <Text + Beleg-URL>` · `nicht prüfbar`.
