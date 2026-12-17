# Quellen-Referenz — Eigenheiten je Crawler-Quelle

**Stand:** 2026-11-18

Diese Datei hält fest, **warum** ein Crawler so gebaut ist, wie er ist: technische Fallstricke der
Quellseite und bewusste Mapping-Entscheidungen. Bestandszahlen je Quelle stehen in `uebergabe/systembeschreibung.md`,
die allgemeinen Crawler-Regeln (RawRecord, Taxonomie, Vorfilter-Skip) in `CLAUDE.md` und
`architektur_referenz.md`, die Crawl-Mechanik im Betrieb in `betriebshandbuch.md` Abschnitt 3.
Neue Quelle → `/crawler`-Skill, danach hier einen Abschnitt ergänzen.

**Gemeinsame Muster**

- **Grenzfall** heißt: Die Quelle mischt Vereinsförderung mit Preisen, Porträts oder
  Unternehmensförderung. Solche Quellen stehen **nicht** in `vorfilter_skip_quellen`; der
  KI-Vorfilter entscheidet je Eintrag. Nur `dsee` überspringt ihn.
- **Bewusst leer statt geraten:** Wo die Quelle ein Feld nicht strukturiert führt, bleibt es
  leer und der Rohtext landet in `extra` — ein falscher Wert schadet im Matching mehr als ein
  fehlender (Jaccard in Stufe 2, Hartfilter in Stufe 1).
- **Eigenständige Module:** HTTP- und Parse-Helfer sind je Crawler kopiert, nicht importiert (bewusst, kein verfrühtes
  DRY). Konfiguration je Quelle als Block in `crawler/config.py`.
- **Dedup innerhalb eines Laufs ist Pflicht**, wo die Quelle denselben Eintrag mehrfach zeigt:
  `db_writer` dedupliziert innerhalb eines Laufs nicht (INSERT ohne flush → Unique-Fehler).
- **Regionaler Zuschnitt (seit 2026-11-17):** Das System führt nur Programme für **Sachsen,
  bundesweit, europaweit und weltweit**.
    - **Filter:** `crawler.run.filtere_regionen` wirkt nach jedem Crawl auf alle Quellen. Die Liste
      steht in `CrawlerSettings.regionen_zugelassen`.
    - **Leere Region** bedeutet „unbekannt“ und bleibt im Bestand, vor allem beim DSZ. Die
      Region liefert dort erst die KI. Programme mit KI-Region anderer Länder fängt Stufe 1 im
      Matching ab.
    - **Bestand:** Ausgefilterte Programme gelten dem `db_writer` als „nicht mehr auf der Quellseite“
      und werden `url_aktiv = false`. Auf einem neuen Server entstehen sie gar nicht erst.
    - **Quellseitig filtern** DSEE (`dsee_region_ids = [43]`) und Engagementpreis (`dep_region_ids`), das spart
      Crawl-Zeit.

---

## Produktive Quellen

### `dsee` — DSEE-Förderdatenbank

`foerderdatenbank.d-s-e-e.de`, static, Übersicht + Detailseiten (ThreadPool).

- **Einzige Quelle mit Vorfilter-Skip** (`vorfilter_skip_quellen = {"dsee"}`, ~99,6 %
  Passrate): `vorfilter_relevant = true` wird schon beim Crawl gesetzt.
- **Themenfelder kommen direkt von hier:** Die 14 DSEE-Engagementbereiche *sind* die
  Themenfeld-Taxonomie des Systems (`utils/taxonomie.py`). qwen überschreibt sie nicht, sondern
  füllt nur Lücken. ⚠️ Zwei Bereiche tragen ein Komma im Namen; der Crawler zerlegt sie beim
  CSV-Split, `normalisiere_themenfelder()` faltet die Fragmente über `_SYNONYME` verlustfrei
  zurück (Korrektur 2026-06-15, vorher fälschlich 16 Werte).
- **Region:** Seit 2026-11-17 gilt nur Sachsen (`dsee_region_ids = [43]`, Zuschnitt oben); die
  Sachsen-Liste enthält die bundesweiten Programme. Früher **mehrere Regionen:** `dsee_region_ids`
  (Sachsen, Sachsen-Anhalt, seit 2026-09-11 Thüringen)
  werden vereinigt; Region-Parsing bindestrich-bewusst (Sachsen ≠ Sachsen-Anhalt). Ein
  Programm wird erst inaktiv, wenn es in **keiner** der Regionen mehr auftaucht (gewollt).
- **Abgelaufene Einträge fallen aus der Liste** und werden damit `url_aktiv = false` — auch bei
  wiederkehrenden Fristen, deren Folgetermin schon feststeht (D-07).
- **`betrag_max` aus „Max. Fördersumme“** ist Freitext (`_parse_betrag_max`, seit 2026-11-17, C-23):
    - Zahlen mit €, Euro oder EUR haben Vorrang. Ohne Währung zählen Jahreszahlen (19xx, 20xx)
      nicht. Ein Beispiel war „Grundförderung 630 € pro Projektmonat (Fördersatz 2024)“, daraus
      war 2024 € geworden.
    - Monats- und Tagessätze ergeben **kein** `betrag_max`.
    - Der Rohtext steht in `begleitdokumente["max_foerdersumme"]`.
    - Gegenprobe an 25 Live-Seiten: Außer dem ESK-Eintrag blieb jeder Wert gleich.

### `engagementpreis` — Deutscher Engagementpreis, Preislandschaft

`deutscher-engagementpreis.de/preiselandschaft`, static. **Grenzfall** (Preise/Wettbewerbe).

- Paginierung offset-basiert mit TYPO3-`cHash` — nicht berechenbar, darum wird der vom Server
  gelieferte „nächste Seite"-Link verfolgt.
- Detailseiten: Label-Muster `<li><strong>Label</strong><span>Wert</span></li>` in
  `awards-detail__info-list` und `awards-detail__application-list`.
- Beträge und Fristen dieser Quelle sind nachweislich unzuverlässig (Referenzfall:
  „MeinVerein des Jahres" mit `betrag_max = 55`, D-09).

### `foerderalternativen` — DSEE-Sammelseite „Förderalternativen"

Eine einzige WordPress-Seite (Enfold), static, keine Paginierung, keine Detailseiten. **Grenzfall** (Pointer auf externe
Förderer).

- Struktur: `p.toggler` (Name) + folgendes `div.toggle_wrap > div.toggle_content`.
- **Zwei überlappende Auflistungen** auf derselben Seite → `_dedupe()` über `quellen_url`.
- **Natural Key = externer Förderer-Link** (alle Toggles teilen die Seiten-URL); Fallback
  `…/foerderalternativen/#<toggle-id>`.
- Bundesland-Sammeltoggles werden in einen Record je (Beschreibung + Link) gesplittet,
  `region = [Bundesland]`; Titel und Geber dieser Teile sind Heuristik (`extra["foerdergeber_unsicher"]`).
- Encoding defensiv auf UTF-8.
- ⚠️ **robots.txt sperrt KI-Trainings-Bots namentlich** (GPTBot, ClaudeBot, anthropic-ai …),
  aber nicht `User-agent: *`. Genutzt als internes Werkzeug mit Browser-User-Agent — der
  Vorbehalt des Betreibers ist hiermit dokumentiert.

### `lunited` — LUnited Förderübersicht (abgeschaltet 2026-11-17)

**Abgeschaltet** nach Entscheidung der Projektleitung. Crawler, Registry-Eintrag und
Konfiguration sind entfernt, das Modul liegt nur noch in der internen git-Historie. Die 62 Datensätze im
Entwicklungsbestand stehen auf `url_aktiv = false`.

- **Bewertung vom 2026-11-17:**
    - 27 Programme nur für andere Länder, vor allem Rheinland-Pfalz.
    - 3 Programme als „bundesweit“ eingeordnet, tatsächlich regional (Rhein-Neckar, Ludwigshafen).
    - 24 Dubletten aus DSEE, Engagementpreis, Hilfswerk, DSZ und Förderalternativen.
    - 8 nur hier.
- **Nachgezogen:** Von den vier für Sachsen wertvollen Programmen aus der letzten Gruppe stehen drei
  als kuratierte Dateien unter `kuratiert/stiftungen/` (nicht veröffentlicht): Stiftung RTL, „Ein Herz für Kinder“ und Otto
  „Platz schaffen mit Herz“.
- **Nicht kuratiert:** Allianz „Regionaler als du denkst“. Die Plattform war am 2026-11-17 nicht
  erreichbar (TLS-Abbruch, HTTP 503), und eine andere Ursprungsquelle gibt es nicht. Es war ein
  Pilotprojekt, das vermutlich beendet ist. Der Fachbereich kann es bei Bedarf später erneut prüfen.
- **Aufgegangen:** C-10 (Domain als Fördergeber) ist damit erledigt.

Beschreibung der Quelle, falls sie je wieder aufgenommen wird:

`lunited.de/foerderungen/`, ProcessWire, static. **Grenzfall** (Wettbewerbe + Pointer).

- Übersicht (Karten `div.col.mb-4`) + Detailseite je Eintrag, gemergt: **Frist nur auf der
  Karte**, Beschreibung und externer Link nur auf der Detailseite.
- `quellen_url` = LUnited-Detailseite. **Nur LUnited-Inhalt** — externe Förderseiten werden
  nicht abgerufen (Absprache 2026-06-10).
- **Fördergeber heuristisch aus der Domain** des „Mehr erfahren"-Links (`extra["foerdergeber_unsicher"]`, voller Link in
  `extra["weiterfuehrender_link"]`). Deshalb
  steht dort oft `aktion-mensch.de` statt eines Namens (C-10).
- `region` und `zielgruppen` leer (keine Quellfelder); `themenfelder` aus LUnited-Kategorien,
  `betrag_max` aus Titel + Beschreibung („1.000 Euro" steht oft im Titel).
- Encoding defensiv auf UTF-8 (kein sauberer charset-Header).

### `dsz` — Deutsches Stiftungszentrum

`deutsches-stiftungszentrum.de/foerderung`, Drupal 10, static. Eine A-Z-Übersicht (`ul.list > li.item > a`, ~518
Einträge) → je eine Detailseite `/stiftungen/<slug>`. **Grenzfall**: Einträge sind treuhänderisch verwaltete
**Stiftungen**, keine Programme; viele
nehmen keine Anträge an (D-18, E-05).

- `titel` = `foerdergeber` = Stiftungsname (das DSZ verwaltet nur).
- `betrag_max` bleibt leer: das angegebene Fördervolumen ist das **Jahresvolumen der
  Stiftung**, nicht die Einzelförderung → `extra["foerdervolumen"]`.
- `region`, `themenfelder`, `zielgruppen` leer (kein strukturiertes Feld).
- Detail-Sektionen: `div.grid-container` mit `h3.headline` + `div.row.wide-text`;
  „Antragstellung" → `extra` bzw. `bewerbungsfrist_text`.
- **Einleitung:** Das ist der erste `grid-container` **mit Text** vor der ersten Sektion (`_intro_text`). Seit dem
  Seitenumbau (bemerkt im Crawl 2026-11-03, D-27) steht ganz oben
  ein **leerer** Container.
    - Wer blind den ersten Container nimmt, verliert die Einleitung, also Stiftungsname, Zweck
      und Gründung. Das betraf 509 Programme mit −28 % Text.
    - Manche Stiftungen haben einen zweiten Einleitungs-Container, meist Bildunterschrift plus
      Text. Er wird nicht übernommen, wie vor dem Umbau.
    - Der letzte Container ohne Überschrift ist der Footer (Datenschutz/Impressum).

### `foerderfinder_dias` — Digitalagentur Sachsen

`digitalagentur.sachsen.de/foerderfinder.html`, static (sachsen.de-Styleguide), **keine
Daten-API**. Hub mit 9 Kategorieseiten `foerderfinder-<bedarf>.html` (per Regex entdeckt). **Grenzfall**
(digitalisierungs- und wirtschaftslastig).

- Akkordeon-Panels in `div.panel-group`; Selektor auf `main#main-content` beschränken — der
  Footer ist ebenfalls eine `panel-group`.
- **Ein Programm steht in bis zu 9 Kategorien** (99 Panels → 21 Programme) → Dedup Pflicht.
- ⚠️ `;jsessionid=…` aus Links entfernen, sonst bricht die Idempotenz.
- `themenfelder` leer („Förderbedarf" ist kein Themenvokabular), `betrag_max` leer (meist
  Prozente/Modulbudgets); `region` aus „Ebene" (Land → Sachsen, Bund → bundesweit, EU →
  europaweit); `zielgruppen` per Keyword-Scan aus „Zuwendungsempfänger".
- `quellen_url` = externer „Link zum Programm" — daher Kollisionen mit SAB und kuratierten
  Datensätzen (D-24).
- ⚠️ **Programmnamen und Beschreibungen können veraltet oder dünn sein.** Der Crawler übernimmt
  sie, wie die DiAS sie listet (C-24). Beispiel: BAFA-Beratungsförderung unter dem
  Vorgängernamen „Rahmenrichtlinie zur Förderung unternehmerischen Know-hows“, Beschreibung nur
  „Unternehmensberatung“. Den vollen Inhalt liefert der Seitentext der verlinkten Originalseite (Stufe 2c).

### `sigu` — SIGU-Förderfinder

`sigu-plattform.de/foerderfinder/`, WordPress/Bricks, static. **Grenzfall** (Vereine und
Sozialunternehmen gemischt).

- **Enumeration über die Sitemap** `sitemap-post-type-foerderfinder.xml` — die Übersicht ist
  AJAX-facettiert und zeigt nur zwei Seiten.
- Steckbrief-Felder: `h2|h3.steckbrief-kategorie__headline` + folgendes `<div>`.
- `foerdergeber` = „Ansprechpunkt", **auf 120 Zeichen begrenzt** (manche Seiten füllen das Feld
  mit ganzen Absätzen); Fallback Host der „Quelle:"-URL, sonst „Unbekannt". Der Ansprechpunkt
  ist teils die verwaltende Stelle, nicht der Geber.
- `zielgruppen` über die lokale Map `_ZIELGRUPPE_SIGU` auf die kanonischen Antragsberechtigten
  gefaltet — ohne sie wäre der Org-Typ-Hartfilter für SIGU wirkungslos. Die Map bleibt lokal (SIGU-Vokabular wie „Social
  Startup").
- `themenfelder` leer (SIGU-Eigentaxonomie ≠ DSEE), Rohwerte in `extra`.
- `betrag_max` über `_BETRAG_RE`. ⚠️ Ein abschließendes `\b` scheitert nach `€` (kein
  Wortzeichen) — `\b` nur an `eur`/`euro` binden.
- Kein strukturiertes Fristfeld; Rolling-Keywords → `bewerbungsfrist_text`.

### `deutsches_hilfswerk` — Stiftung Deutsches Hilfswerk

`foerderportal.deutsches-hilfswerk.de/foerderfinderangebote/`. **Erster `api`-Crawler:**
Vue-SPA mit öffentlichem JSON-Endpoint `GET /api/ff/v3/foerderangebote/`, alle Angebote in
einer unpaginierten Antwort. Detail- und Katalog-Endpunkte verlangen Login. **Grenzfall.**

- ⚠️ `response.encoding = "utf-8"` vor `.json()`.
- robots.txt sperrt alles, **erlaubt aber ausdrücklich** `/foerderfinderangebote/`.
- `quellen_url` = Frontend-Route `…/foerderfinderangebote/{pk}/`.
- `themenfelder` nur aus der trennscharfen Förderbereich-Achse (Soziale Projekte → Soziales,
  Digitalisierung → Digitalisierung); die §52-AO-Achse ist bei fast allen Angeboten identisch
  und wurde verworfen. `zielgruppen` leer (Achsen nicht trennscharf), `region = Bundesweit`,
  Frist laufend.

### `sab` — Sächsische Aufbaubank

`sab.sachsen.de`, Liferay, static, kein Bot-Schutz. Pflichtcheck Nr. 1 auf Landesebene (E-04). Umfang mit dem
Fachbereich abgestimmt (2026-08-28): Zweig
„Vereine und Organisationen" (10 Kategorieseiten) + 5 Re-Granting-Programme. **Grenzfall**
(auch im Vereinszweig steht Wirtschaftsförderung).

- **Seit D-21 sind alle SAB-Datensätze Sensoren:** Der kuratierte Kern vertritt sie (`ersetzt_durch`), sie melden
  nur noch Änderungen an der Quellseite.
- ⚠️ Klassennamen der Quelle sind falsch geschrieben: `div.sab-forderprogramm-tile` (ohne
  „oe"), `div.sab-foerderprogram-accordion.card` („program" mit einem m).
- Slugs mit Umlauten und typografischen Anführungszeichen: beim Abruf `quote()`, als Natural
  Key die **dekodierte** Form.
- **Die SAB ist Bewilligungsstelle, nicht Geber.** Der Geber kommt aus dem Richtlinientitel („Rechtsgrundlagen"), Kürzel
  mit Wortgrenzen, historische Ressortzuschnitte; es gewinnt der
  früheste Treffer im Titel. Fallback „Freistaat Sachsen".
- `betrag_max` immer leer: Konditionen nennen Prozente, und genannte Beträge sind oft
  Bagatell- oder Mindestgrenzen. `frist` nur, wenn ein Datum direkt hinter einem Fristsignal
  steht — ohne diese Regel lieferte der Verfahrenstext nur falsche Daten.
- Re-Granting (Kommune beantragt für den Verein, Entscheidung Fachbereich 2026-08-28):
  `zielgruppen` um „Vereine" ergänzt, `_REGRANTING_HINWEIS` als erster Satz der Beschreibung,
  `extra["antragsweg"] = "ueber_kommune"`. Gehört nach D-07 ins Feld `antragsmodus`.
- Zwei tote Kachel-Links (404) auf den Kategorieseiten werden geloggt und übersprungen.

### `kuratiert` — Kuratierter Kern (Fachbereich)

Kein Web-Crawler: liest `kuratiert/**/*.md` (Typ `datei`), eigener Schreibweg
`crawler/kuratiert_writer.py`. Format in `kuratiert/FORMAT.md`, Betrieb in
`betriebshandbuch.md` Abschnitt 12. Die Programmdateien sind nicht veröffentlicht.

---

## Laufzeit: Die Server drosseln, nicht wir

Messung 2026-06-18: Die Detail-Crawls sind **latenzgebunden**. Die Quellserver drosseln unter
Dauerlast über die Antwortzeit — frisch < 0,5 s je Record, im Dauerlauf ~1 s (dsz 515 s für
518, dsee 298 s für 303). Leerlauf-Benchmarks sind deshalb zu optimistisch.

- **Wirkungslos, verworfen:** Intervall unter 0,5 s; `lxml` statt `html.parser` (Parsen sind
  2–4 % der Zeit); mehr Worker je Quelle (gegen einen drosselnden Server riskant).
- **Umgesetzt:** Quellen laufen parallel (`crawler/run.py`, ThreadPool mit Fehler-Isolation,
  `crawl_parallel_max = 4`) — die Crawl-Zeit ist die der langsamsten Quelle, nicht die Summe.
  Je Quelle `rate_limit_sec = 0.5` und `workers = 1`; Ausnahme SIGU mit 4 Workern (WordPress
  ohne erkennbare Drosselung).
- Diagnose: `scripts/benchmark_request_timing.py`, `scripts/benchmark_parser.py` (nur für
  Quellen, deren `quellen_url` die abgerufene Seite ist — nicht für die Aggregatoren
  Förderalternativen und DiAS).

---

## Geprüft, aber nicht gebaut

| Quelle                     | Entscheidung                              | Grund                                                                                                                                                                                                                                                                                                                                             |
|----------------------------|-------------------------------------------|---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| foerderdatenbank.de (Bund) | ⏸️ zurückgestellt 2026-06-09               | Radware-Bot-Schutz: nur **headed** Chrome kommt durch, und nur wenn ein Mensch die Challenge löst; nach wenigen automatisierten Abrufen wird die IP gesperrt. Kein unbeaufsichtigter Crawl möglich. Sachsen-Treffer überwiegend Unternehmensförderung. Analyse-Skripte `scripts/poc_foerderdatenbank.py`, `analyze_fdb_html.py`, `inspect_dl.py`. |
| Sächsische Jugendstiftung  | ⏸️ relevant, Bau zurückgestellt 2026-06-13 | Genau die Zielgruppe, aber von 8 „Angeboten" nur 2–3 echte Fonds (Novum ist schon über DSEE im Bestand, Spurensuche fehlt). Netto etwa ein neues Programm.                                                                                                                                                                                        |
| europa-fördert-sachsen.de  | ❌ verworfen 2026-06-13                   | Antragsberechtigt sind Kommunen, KMU, Hochschulen, Bildungsträger — Vereine nur als Partner.                                                                                                                                                                                                                                                      |
| Bürgerstiftung Dresden     | ❌ verworfen 2026-06-19                   | ~70 Treuhandfonds als reine Porträts ohne Fristen, Beträge oder Antragskriterien.                                                                                                                                                                                                                                                                 |
| mein-now.de (BA)           | ❌ verworfen 2026-09-13                   | Weiterbildungsförderung für Privatpersonen und Arbeitgeber; die drei Sachsen-Einträge sind schon über die SAB im Bestand.                                                                                                                                                                                                                         |

Fielen sie je doch an, wären alle Grenzfälle (KI-Vorfilter aktiv).
