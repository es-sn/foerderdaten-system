Fachliches Konzept — KI-gestütztes Förderdaten-System · Intern

**FACHLICHES KONZEPT**

KI-gestütztes Förderdaten-System

Internes Beratungswerkzeug für Stiftungen

| **Version**         | 3.0                            |
|---------------------|--------------------------------|
| **Stand**           | April 2026                     |
| **Zielgruppe**      | Stiftungsteam, IT, Entscheider |
| **Klassifizierung** | Intern / Vertraulich           |

> **Änderungsvermerk 2026-10-20 (E-13):** Das System ist eine reine Rechercheanwendung. Es findet
> und bewertet Förderprogramme, schreibt aber keine Anträge. Die Abschnitte zu Antragsentwurf,
> Antragsverwaltung und Wissensdatenbank (US zu Anträgen, AP-15, AP-16) beschreiben einen
> zurückgebauten Stand und gelten nicht mehr.

# **Inhaltsverzeichnis**

# **1 Ausgangslage und Zielsetzung**

Die Stiftung begleitet Vereine, Ehrenamtliche und gemeinnützige Initiativen bei der Suche nach passenden Fördermitteln.
Dieser Beratungsprozess ist bislang zeitaufwändig: Mitarbeitende recherchieren manuell in einer fragmentierten
Förderlandschaft, erstellen individuelle Suchprofile und formulieren Antragsunterlagen häufig von Grund auf neu.

Das vorliegende Konzept beschreibt ein internes KI-gestütztes Werkzeug, das den gesamten Beratungsprozess — von der
Erstanfrage bis zur Antragserstellung — systematisch unterstützt. Grundlage ist eine eigene, wöchentlich aktualisierte
Förderdatenbank, die ausschließlich auf öffentlichen Primärquellen basiert.

## **1.1 Systemziele**

- Stiftungsmitarbeitende bei Beratungsanfragen schnell und fundiert unterstützen

- Organisations- und Suchprofile für anfragende Vereine strukturiert erfassen

- Passende Förderprogramme automatisch identifizieren und aufbereiten

- Projektideen gemeinsam mit Antragstellern entwickeln und schärfen

- Überzeugende Förderanträge auf Basis strukturierter Daten erstellen

## **1.2 Abgrenzung**

| **Das System ist …**                                 | **Das System ist nicht …**                     |
|------------------------------------------------------|------------------------------------------------|
| Internes Beratungswerkzeug für das Stiftungsteam     | Öffentliches Portal für externe Nutzer         |
| KI-gestützte Recherche- und Formulierungshilfe       | Rechtsberatung oder Antragsprüfung mit Haftung |
| Datenbasis aus eigener, gepflegter Förderdatenbank   | Ersatz für Domänenwissen der Beratenden        |
| Self-hosted, datenschutzkonform, kein Vendor-Lock-in | SaaS-Produkt oder Drittanbieter-Abhängigkeit   |

# **2 Akteure und Personas**

Das System hat drei klar unterscheidbare Nutzergruppen. Ihre Bedürfnisse, Kompetenzen und Ziele unterscheiden sich
erheblich und prägen die User Stories in Kapitel 3.

| **Persona**         | **Rolle**                                            | **Ziel**                                                 | **Technikkompetenz**                 |
|---------------------|------------------------------------------------------|----------------------------------------------------------|--------------------------------------|
| Beraterin           | Stiftungs-Mitarbeiterin, nutzt das Tool täglich      | Schnell passende Fördermittel finden, Antrag vorbereiten | Mittel — keine Entwicklerkenntnisse  |
| Vereins-Anfragender | Ehrenamtliche/r oder Vereinsvorstand, stellt Anfrage | Förderung für ein konkretes Projekt erhalten             | Gering — Browser-Nutzung ausreichend |
| Admin / IT          | Technische Betreuung des Systems                     | Datenbank aktuell halten, Stabilität sichern             | Hoch — Python, Docker, SQL           |

# **3 User Stories**

Die User Stories sind in sechs thematische Epics gegliedert, die den typischen Beratungsablauf in der Stiftung
widerspiegeln: von der ersten Anfrage über die Profilerstellung und Fördermittelsuche bis zur Antragserstellung. Jede
Story folgt dem Format: Als [Persona] möchte ich [Ziel], damit [Mehrwert].

Priorisierung: M = Muss (MVP) · S = Soll (Ausbaustufe 1) · K = Kann (Ausbaustufe 2)

## **Epic 1 — Beratungsanfrage entgegennehmen**

Eine Vereinsanfrage ist der Ausgangspunkt jedes Beratungsprozesses. Das System muss Erstanfragen strukturiert erfassen,
vorqualifizieren und dem richtigen Bearbeitenden zuordnen.

| **US-1.1  ****Erstanfrage erfassen** Als Beraterin möchte ich eine eingehende Anfrage eines Vereins oder Ehrenamtlers schnell und vollständig erfassen, damit ich sofort mit der Beratung beginnen kann. |
|----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| **Akzeptanz- kriterien**                                                                                                                                                                                 | Eingabemaske mit Pflichtfeldern: Organisationsname, Kontakt, Beschreibung des Anliegens, grobe Projektidee, gewünschter Förderbetrag. Optional: Region, Themenfeld, Antragsfrist-Wunsch. |
| **Akzeptanz- kriterien**                                                                                                                                                                                 | Freies Textfeld für Notizen der Beraterin. |
| **Akzeptanz- kriterien**                                                                                                                                                                                 | Anfrage wird gespeichert und erhält eine eindeutige ID. Status initial: «Neu». |
| **Priorität**                                                                                                                                                                                            | M — Muss (MVP) |
| **Aufwand**                                                                                                                                                                                              | M — Mittel (3–5 Tage) |

| **US-1.2  ****Anfrage vorqualifizieren (KI-Unterstützung)** Als Beraterin möchte ich, dass das System eine eingehende Anfrage automatisch einordnet und mir eine erste Einschätzung gibt, damit ich priorisieren kann. |
|------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| **Akzeptanz- kriterien**                                                                                                                                                                                               | Das System analysiert den Freitext der Anfrage und schlägt Themenfelder, Zielgruppe und passende Förderarten (Zuschuss, Aktionsfonds, Preis) vor. |
| **Akzeptanz- kriterien**                                                                                                                                                                                               | Hinweis, ob die Anfrage in den Stiftungsbereich fällt oder weitergeleitet werden sollte. |
| **Akzeptanz- kriterien**                                                                                                                                                                                               | Beraterin kann KI-Einschätzung korrigieren oder bestätigen. |
| **Priorität**                                                                                                                                                                                                          | S — Soll (Ausbaustufe 1) |
| **Aufwand**                                                                                                                                                                                                            | S — Hoch (5–8 Tage) |

| **US-1.3  ****Anfragenübersicht und Status verwalten** Als Beraterin möchte ich alle offenen Anfragen in einer Übersicht sehen und nach Status, Dringlichkeit und Thema filtern, damit nichts verloren geht. |
|--------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| **Akzeptanz- kriterien**                                                                                                                                                                                     | Listenansicht aller Anfragen mit Status-Badge (Neu · In Bearbeitung · Abgeschlossen · Wartend). |
| **Akzeptanz- kriterien**                                                                                                                                                                                     | Filterung nach Themenfeld, Region, Bearbeitungsstatus, Datum. |
| **Akzeptanz- kriterien**                                                                                                                                                                                     | Direktlink auf Organisationsprofil und Suchprofil aus der Übersicht heraus. |
| **Priorität**                                                                                                                                                                                                | M — Muss (MVP) |
| **Aufwand**                                                                                                                                                                                                  | M — Mittel (3–5 Tage) |

| **US-1.4  ****Eignungsprüfung vor Beratungsstart** Als Beraterin möchte ich für eine Anfrage schnell prüfen können, ob die anfragende Organisation grundsätzlich für relevante Fördertypen antragsberechtigt ist, damit ich keine Zeit mit aussichtslosen Wegen verschwende. |
|------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| **Akzeptanz- kriterien**                                                                                                                                                                                                                                                     | KI prüft Rechtsform, Region und Themenfeld gegen Ausschlusskriterien der Top-Treffer aus dem Matching. |
| **Akzeptanz- kriterien**                                                                                                                                                                                                                                                     | Ausgabe: Ampel je Förderprogramm — berechtigt / wahrscheinlich berechtigt / nicht berechtigt — mit ein-Satz-Begründung. |
| **Akzeptanz- kriterien**                                                                                                                                                                                                                                                     | Eignungsprüfung ist expliziter Schritt vor dem Antragsentwurf, nicht erst in der Qualitätsprüfung am Ende. |
| **Akzeptanz- kriterien**                                                                                                                                                                                                                                                     | Ergebnis kann als PDF-Kurzauswertung für den Verein exportiert werden. |
| **Priorität**                                                                                                                                                                                                                                                                | S — Soll (Ausbaustufe 1) |
| **Aufwand**                                                                                                                                                                                                                                                                  | S — Mittel |

## **Epic 2 — Organisationsprofil erstellen**

Ein strukturiertes Organisationsprofil ist die Grundlage für präzises Matching. Es wird einmalig angelegt und bei jeder
Anfrage desselben Vereins wiederverwendet und fortgeschrieben.

| **US-2.1  ****Neues Organisationsprofil anlegen** Als Beraterin möchte ich für einen anfragenden Verein ein vollständiges Organisationsprofil anlegen, damit ich es für aktuelle und zukünftige Beratungen wiederverwenden kann. |
|----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| **Akzeptanz- kriterien**                                                                                                                                                                                                         | Formular mit Feldern: Organisationsname, Rechtsform (e.V., gGmbH, gUG, informelle Gruppe, Stiftung, …), Gründungsjahr, Region/Bundesland, Mitgliederzahl, Hauptthemenfelder (Mehrfachauswahl), Zielgruppen, Website, Vereinsregisternummer (optional). |
| **Akzeptanz- kriterien**                                                                                                                                                                                                         | Freifeld «Kurzbeschreibung» (max. 500 Zeichen) — wird für KI-Matching verwendet. |
| **Akzeptanz- kriterien**                                                                                                                                                                                                         | Profil ist mit allen Anfragen dieser Organisation verknüpft. |
| **Priorität**                                                                                                                                                                                                                    | M — Muss (MVP) |
| **Aufwand**                                                                                                                                                                                                                      | M — Mittel |

| **US-2.2  ****Organisationsprofil per KI vorausfüllen** Als Beraterin möchte ich eine Website-URL eingeben und das Profil automatisch vorausfüllen lassen, damit ich weniger manuell eintippen muss. |
|------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| **Akzeptanz- kriterien**                                                                                                                                                                             | Eingabe einer URL → System crawlt die Seite → KI extrahiert: Name, Themenfelder, Zielgruppe, Region, Kurzbeschreibung. |
| **Akzeptanz- kriterien**                                                                                                                                                                             | Vorausgefüllte Felder sind klar als «KI-Vorschlag» gekennzeichnet und editierbar. |
| **Akzeptanz- kriterien**                                                                                                                                                                             | Fehlende oder unsichere Felder werden leer gelassen, nicht halluziniert. |
| **Priorität**                                                                                                                                                                                        | S — Soll (Ausbaustufe 1) |
| **Aufwand**                                                                                                                                                                                          | S — Hoch |

| **US-2.3  ****Förderhistorie eines Vereins einsehen** Als Beraterin möchte ich sehen, welche Förderanfragen ein Verein bei uns bereits gestellt hat und welche Anträge erfolgreich waren, damit ich keine Doppelarbeit leiste. |
|--------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| **Akzeptanz- kriterien**                                                                                                                                                                                                       | Zeitlinie aller vergangenen Anfragen und Anträge im Profil. |
| **Akzeptanz- kriterien**                                                                                                                                                                                                       | Status jedes Antrags: Eingereicht · Bewilligt · Abgelehnt · Offen. |
| **Akzeptanz- kriterien**                                                                                                                                                                                                       | Hinweis, wenn ein Verein denselben Fördergeber bereits erfolglos angefragt hat. |
| **Priorität**                                                                                                                                                                                                                  | S — Soll (Ausbaustufe 1) |
| **Aufwand**                                                                                                                                                                                                                    | S — Mittel |

## **Epic 3 — Suchprofil erstellen**

Das Suchprofil übersetzt das Organisationsprofil und die konkrete Projektidee in Filterparameter für das
Matching-System. Es kann anfragebezogen variieren — ein Verein kann mehrere Suchprofile für unterschiedliche Projekte
haben.

| **US-3.1  ****Suchprofil konfigurieren** Als Beraterin möchte ich für eine konkrete Anfrage ein Suchprofil definieren, das die Suchparameter für das Matching festlegt, damit ich nur wirklich passende Förderprogramme erhalte. |
|----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| **Akzeptanz- kriterien**                                                                                                                                                                                                         | Pflichtfelder: Themenfeld(er), Region, Rechtsform der Organisation, gewünschte Förderart. |
| **Akzeptanz- kriterien**                                                                                                                                                                                                         | Optionale Felder: Förderhöhe (Min/Max), Projektphase, Bewerbungsfrist-Fenster, Sprache. |
| **Akzeptanz- kriterien**                                                                                                                                                                                                         | Freitext-Beschreibungsfeld für semantische Suche («Was soll das Projekt bewirken?»). |
| **Akzeptanz- kriterien**                                                                                                                                                                                                         | Suchprofil kann als Vorlage gespeichert und für ähnliche Anfragen kopiert werden. |
| **Priorität**                                                                                                                                                                                                                    | M — Muss (MVP) |
| **Aufwand**                                                                                                                                                                                                                      | M — Mittel |

| **US-3.2  ****Suchprofil aus Anfrage automatisch ableiten** Als Beraterin möchte ich, dass das System aus der Erstanfrage und dem Organisationsprofil automatisch ein Suchprofil-Entwurf erzeugt, damit ich nicht alle Parameter manuell setzen muss. |
|-------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| **Akzeptanz- kriterien**                                                                                                                                                                                                                              | KI liest Anfrage-Freitext + Organisationsprofil und erzeugt vorausgefülltes Suchprofil. |
| **Akzeptanz- kriterien**                                                                                                                                                                                                                              | Jedes vorgeschlagene Feld zeigt einen Konfidenz-Indikator (hoch / mittel / niedrig). |
| **Akzeptanz- kriterien**                                                                                                                                                                                                                              | Beraterin kann alle Felder vor der Suche anpassen. |
| **Priorität**                                                                                                                                                                                                                                         | S — Soll (Ausbaustufe 1) |
| **Aufwand**                                                                                                                                                                                                                                           | S — Hoch |

| **US-3.3  ****Mehrere Suchprofile verwalten** Als Beraterin möchte ich für denselben Verein mehrere Suchprofile anlegen können (z. B. ein kurzfristiges Aktionsfonds-Profil und ein langfristiges Projektförderprofil), damit ich unterschiedliche Strategien parallel verfolgen kann. |
|----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| **Akzeptanz- kriterien**                                                                                                                                                                                                                                                               | Unbegrenzte Anzahl Suchprofile pro Organisation möglich. |
| **Akzeptanz- kriterien**                                                                                                                                                                                                                                                               | Suchprofile sind mit dem zugehörigen Projekt-/Anfrage-Datensatz verknüpft. |
| **Akzeptanz- kriterien**                                                                                                                                                                                                                                                               | Vergleichsansicht: Ergebnisse zweier Profile nebeneinander. |
| **Priorität**                                                                                                                                                                                                                                                                          | K — Kann (Ausbaustufe 2) |
| **Aufwand**                                                                                                                                                                                                                                                                            | K — Mittel |

## **Epic 4 — Projektideen entwickeln**

Nicht jede Anfrage kommt mit einer fertigen Projektidee. Das System unterstützt dabei, aus einem vagen Anliegen eine
förderfähige Projektbeschreibung zu entwickeln — inhaltlich und strategisch.

| **US-4.1  ****Vage Idee zu Projektbeschreibung schärfen** Als Beraterin möchte ich einen Freitext-Impuls («Wir wollen Jugendliche für Demokratie begeistern») in eine strukturierte, förderfähige Projektbeschreibung umwandeln lassen, damit der Verein einen klaren Ausgangspunkt für den Antrag hat. |
|---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| **Akzeptanz- kriterien**                                                                                                                                                                                                                                                                                | Eingabe: Freitext-Impuls der Beraterin oder des Vereins. |
| **Akzeptanz- kriterien**                                                                                                                                                                                                                                                                                | Ausgabe: Entwurf mit Feldern — Projekttitel, Kurzbeschreibung (150 Wörter), Zielgruppe, Maßnahmen, erwartete Wirkung, Laufzeit, geschätztes Budget. |
| **Akzeptanz- kriterien**                                                                                                                                                                                                                                                                                | Alle Felder editierbar und versionierbar. |
| **Akzeptanz- kriterien**                                                                                                                                                                                                                                                                                | Hinweis, welche Förderarten zu diesem Projekttyp typischerweise passen. |
| **Priorität**                                                                                                                                                                                                                                                                                           | S — Soll (Ausbaustufe 1) |
| **Aufwand**                                                                                                                                                                                                                                                                                             | S — Hoch |

| **US-4.2  ****Förderstrategische Einschätzung erhalten** *(gebaut mit AP-14, seit F-02 nicht mehr im Ablauf, am 2026-11-18 ausgebaut: Ergebnis wurde nicht gespeichert, Hürden und Hinweise waren unbelegtes Modellwissen, die geeigneten Programme liefert das Matching)* Als Beraterin möchte ich zu einer Projektidee eine strategische Einschätzung bekommen, welche Förderlinien prinzipiell geeignet wären und was typische Erfolgsfaktoren oder Ausschlussgründe sind. |
|-------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| **Akzeptanz- kriterien**                                                                                                                                                                                                                                                                                                                                                                                                                                                      | System zeigt auf Basis der Projektbeschreibung: typisch geeignete Förderarten, häufige Ausschlusskriterien, Hinweise zur Antragsstärke. |
| **Akzeptanz- kriterien**                                                                                                                                                                                                                                                                                                                                                                                                                                                      | Anreicherung mit konkreten Beispielen aus der eigenen Förderdatenbank («Ähnliche Projekte wurden gefördert durch: …»). |
| **Akzeptanz- kriterien**                                                                                                                                                                                                                                                                                                                                                                                                                                                      | Keine wertenden Aussagen zur Erfolgswahrscheinlichkeit — nur Faktenlage. |
| **Priorität**                                                                                                                                                                                                                                                                                                                                                                                                                                                                 | S — Soll (Ausbaustufe 1) |
| **Aufwand**                                                                                                                                                                                                                                                                                                                                                                                                                                                                   | S — Mittel |

| **US-4.3  ****Alternative Projektideen vorschlagen lassen** Als Beraterin möchte ich auf Knopfdruck 2–3 Varianten einer Projektidee erhalten (z. B. kleineres Pilotprojekt vs. größeres Regelprogramm), damit der Verein die strategisch klügste Variante wählen kann. |
|------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| **Akzeptanz- kriterien**                                                                                                                                                                                                                                               | Ausgabe: 2–3 Projektvarianten mit unterschiedlichen Ambitionsniveaus und Budgetrahmen. |
| **Akzeptanz- kriterien**                                                                                                                                                                                                                                               | Jede Variante ist direkt als Basis für ein Suchprofil und einen Antrag nutzbar. |
| **Priorität**                                                                                                                                                                                                                                                          | K — Kann (Ausbaustufe 2) |
| **Aufwand**                                                                                                                                                                                                                                                            | K — Hoch |

## **Epic 5 — Passende Fördermittel finden**

Das Kernstück des Systems: das 4-stufige Matching-System sucht auf Basis des Suchprofils in der eigenen Förderdatenbank
und liefert eine priorisierte, erklärte Trefferliste.

| **US-5.1  ****Förderprogramme auf Basis des Suchprofils finden** Als Beraterin möchte ich mit einem Klick eine priorisierte Liste passender Förderprogramme erhalten, damit ich dem Verein schnell konkrete Optionen nennen kann. |
|-----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| **Akzeptanz- kriterien**                                                                                                                                                                                                          | Matching läuft in 4 Stufen: Harter Filter (Region, Rechtsform, Status) → Tag-Matching → Vektorsuche → KI-Ranking. |
| **Akzeptanz- kriterien**                                                                                                                                                                                                          | Ergebnisliste zeigt: Programmname, Fördergeber, Förderhöhe, Frist, Passungsgrad, ein-Satz-Begründung. |
| **Akzeptanz- kriterien**                                                                                                                                                                                                          | Ergebnisse nach Passungsgrad sortiert; manuelles Umsortieren nach Frist oder Förderhöhe möglich. |
| **Akzeptanz- kriterien**                                                                                                                                                                                                          | Jedes Ergebnis zeigt Aktualitätsdatum und Konfidenz der Datenbasis. |
| **Priorität**                                                                                                                                                                                                                     | M — Muss (MVP) |
| **Aufwand**                                                                                                                                                                                                                       | M — Hoch |

| **US-5.2  ****Semantische Freitextsuche nutzen** Als Beraterin möchte ich in eigenen Worten suchen können («Förderung für mobile Bibliothek in strukturschwacher Region»), ohne alle Filter manuell setzen zu müssen. |
|-----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| **Akzeptanz- kriterien**                                                                                                                                                                                              | Suchfeld nimmt beliebigen Freitext entgegen. |
| **Akzeptanz- kriterien**                                                                                                                                                                                              | Vektor-Ähnlichkeitssuche über Beschreibungstexte aller Förderprogramme. |
| **Akzeptanz- kriterien**                                                                                                                                                                                              | Kombination mit aktiven Profilfiltern möglich. |
| **Priorität**                                                                                                                                                                                                         | S — Soll (Ausbaustufe 1) |
| **Aufwand**                                                                                                                                                                                                           | S — Mittel |

| **US-5.3  ****Trefferliste erklären und vergleichen** Als Beraterin möchte ich 2–3 Treffer markieren und einen Vergleich erhalten, damit ich dem Verein die Vor- und Nachteile der Optionen verständlich erklären kann. |
|-------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| **Akzeptanz- kriterien**                                                                                                                                                                                                | Checkbox-Auswahl in der Ergebnisliste, max. 5 Programme vergleichbar. |
| **Akzeptanz- kriterien**                                                                                                                                                                                                | Vergleichsansicht: Tabelle mit allen relevanten Feldern nebeneinander. |
| **Akzeptanz- kriterien**                                                                                                                                                                                                | KI-generierte Kurzbewertung: Warum passt dieses Programm gut / weniger gut für diesen Verein? |
| **Priorität**                                                                                                                                                                                                           | S — Soll (Ausbaustufe 1) |
| **Aufwand**                                                                                                                                                                                                             | S — Mittel |

| **US-5.4  ****Förderprogramm zur Merkliste hinzufügen** Als Beraterin möchte ich interessante Förderprogramme einer Anfrage zuordnen und mit einer Notiz versehen, damit ich den Stand der Beratung jederzeit nachvollziehen kann. |
|------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| **Akzeptanz- kriterien**                                                                                                                                                                                                           | «Merken»-Funktion pro Förderprogramm je Anfrage/Suchprofil. |
| **Akzeptanz- kriterien**                                                                                                                                                                                                           | Status pro gemerktem Programm: Kandidat · In Prüfung · Zur Beantragung freigegeben · Eingereicht. |
| **Akzeptanz- kriterien**                                                                                                                                                                                                           | Freifeld für interne Notizen (sichtbar nur für Stiftungsteam). |
| **Priorität**                                                                                                                                                                                                                      | M — Muss (MVP) |
| **Aufwand**                                                                                                                                                                                                                        | M — Gering |

| **US-5.5  ****Automatische Alerts bei neuen passenden Programmen** Als Beraterin möchte ich automatisch benachrichtigt werden, wenn ein neues Förderprogramm erscheint, das zu einem offenen Suchprofil passt, damit ich keine Fristen verpasse. |
|--------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| **Akzeptanz- kriterien**                                                                                                                                                                                                                         | Wöchentlicher Alert-Lauf prüft alle aktiven Suchprofile gegen neue und geänderte Datenbankeinträge. |
| **Akzeptanz- kriterien**                                                                                                                                                                                                                         | E-Mail-Benachrichtigung: Programm, Passungsgrad, Frist, Direktlink. |
| **Akzeptanz- kriterien**                                                                                                                                                                                                                         | Beraterin kann Alerts pro Suchprofil deaktivieren. |
| **Priorität**                                                                                                                                                                                                                                    | S — Soll (Ausbaustufe 1) |
| **Aufwand**                                                                                                                                                                                                                                      | S — Mittel |

## **Epic 6 — Förderantrag erstellen**

Der Antragsprozess ist der zeitaufwändigste Teil der Beratung. Das System nutzt Organisationsprofil, Projektbeschreibung
und Förderprogramm-Details, um einen strukturierten Antragsentwurf zu generieren, der von der Beraterin finalisiert
wird.

| **US-6.1  ****Antragsentwurf automatisch generieren (Wizard + Auto-Fill)** Als Beraterin möchte ich auf Basis von Organisationsprofil, Projektbeschreibung und gewähltem Förderprogramm einen vollständigen Antragsentwurf erstellen lassen — geführt durch einen Schritt-für-Schritt-Wizard mit automatisch vorausgefüllten Feldern. |
|---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| **Akzeptanz- kriterien**                                                                                                                                                                                                                                                                                                              | System liest: Förderprogramm-Anforderungen aus der DB (inkl. Begleitdokumente des Fördergebers) + Organisationsprofil + Projektbeschreibung. |
| **Akzeptanz- kriterien**                                                                                                                                                                                                                                                                                                              | Auto-Fill: Felder, die aus dem Organisationsprofil oder früheren Anträgen befüllbar sind, werden automatisch vorausgefüllt und als «Auto-Fill» gekennzeichnet. |
| **Akzeptanz- kriterien**                                                                                                                                                                                                                                                                                                              | Wizard-Modus: Pflichtfelder des Förderprogramms werden als geführter Schritt-für-Schritt-Prozess dargestellt (ein Abschnitt pro Seite mit Fortschrittsanzeige). |
| **Akzeptanz- kriterien**                                                                                                                                                                                                                                                                                                              | Fehlende Pflichtangaben werden explizit als «Bitte ergänzen» markiert — nicht halluziniert. |
| **Akzeptanz- kriterien**                                                                                                                                                                                                                                                                                                              | Ton und Länge orientieren sich an den Vorgaben des Förderprogramms (aus Begleitdokumenten extrahiert, soweit vorhanden). |
| **Priorität**                                                                                                                                                                                                                                                                                                                         | S — Soll (Ausbaustufe 1) |
| **Aufwand**                                                                                                                                                                                                                                                                                                                           | S — Sehr hoch |

| **US-6.2  ****Antragsentwurf gemeinsam bearbeiten und Fortschritt speichern** Als Beraterin möchte ich den Antragsentwurf im System bearbeiten, kommentieren und jederzeit unterbrechen und weiterarbeiten können, damit mehrsitzige Bearbeitung und Teamarbeit möglich sind. |
|-------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| **Akzeptanz- kriterien**                                                                                                                                                                                                                                                      | Inline-Bearbeitung aller generierten Textfelder. |
| **Akzeptanz- kriterien**                                                                                                                                                                                                                                                      | Fortschritt wird automatisch gespeichert — Bearbeitung kann jederzeit unterbrochen und an einem anderen Tag fortgesetzt werden. |
| **Akzeptanz- kriterien**                                                                                                                                                                                                                                                      | Kommentarfunktion pro Abschnitt (intern / für Verein sichtbar). |
| **Akzeptanz- kriterien**                                                                                                                                                                                                                                                      | Versionshistorie: alle Änderungen mit Zeitstempel und Autoreninfo. |
| **Akzeptanz- kriterien**                                                                                                                                                                                                                                                      | Status-Workflow: Entwurf → In Prüfung → Freigegeben → Eingereicht. |
| **Priorität**                                                                                                                                                                                                                                                                 | S — Soll (Ausbaustufe 1) |
| **Aufwand**                                                                                                                                                                                                                                                                   | S — Hoch |

| **US-6.3  ****Antrag als Dokument exportieren** Als Beraterin möchte ich den fertigen Antrag als Word- oder PDF-Dokument exportieren, damit ich ihn direkt beim Fördergeber einreichen oder dem Verein zur Weiterverwendung übergeben kann. |
|---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| **Akzeptanz- kriterien**                                                                                                                                                                                                                    | Export als .docx (Standardformat) und .pdf. |
| **Akzeptanz- kriterien**                                                                                                                                                                                                                    | Dokument enthält Deckblatt mit Organisationsname, Projektname, Förderprogramm, Datum. |
| **Akzeptanz- kriterien**                                                                                                                                                                                                                    | Keine System-Branding-Elemente im exportierten Dokument — neutrales Format. |
| **Priorität**                                                                                                                                                                                                                               | S — Soll (Ausbaustufe 1) |
| **Aufwand**                                                                                                                                                                                                                                 | S — Mittel |

| **US-6.4  ****Antrag auf Vollständigkeit und Überzeugungskraft prüfen** Als Beraterin möchte ich vor dem Einreichen eine KI-Qualitätsprüfung des Antrags erhalten, damit ich typische Schwächen noch beheben kann. |
|--------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| **Akzeptanz- kriterien**                                                                                                                                                                                           | System prüft: Sind alle Pflichtfelder des Förderprogramms befüllt? Ist die Wirkungslogik nachvollziehbar? Gibt es sprachliche Schwächen (zu vage, zu technisch)? |
| **Akzeptanz- kriterien**                                                                                                                                                                                           | Ausgabe: Ampel-Bewertung je Abschnitt (grün / gelb / rot) + konkreter Verbesserungshinweis. |
| **Akzeptanz- kriterien**                                                                                                                                                                                           | Verbesserungsvorschläge sind direkt als Ersatz-Textbausteine übernehmbar. |
| **Priorität**                                                                                                                                                                                                      | K — Kann (Ausbaustufe 2) |
| **Aufwand**                                                                                                                                                                                                        | K — Hoch |

## **Epic 7 — Antragswissensdatenbank**

Alle erstellten Anträge werden — unabhängig davon, ob sie bewilligt oder abgelehnt wurden — in einer internen
Wissensdatenbank archiviert. Diese Datenbank wird bei Folgeanträgen, ähnlichen Projekten und stilistischer Orientierung
automatisch einbezogen. Sie ist das stärkste Differenzierungsmerkmal gegenüber allen bekannten SaaS-Lösungen.

| **US-7.1  ****Antrag in Wissensdatenbank archivieren** Als Beraterin möchte ich, dass jeder abgeschlossene Antrag automatisch in der Wissensdatenbank gespeichert wird — unabhängig vom Ausgang — damit das erarbeitete Wissen nicht verloren geht. |
|-----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| **Akzeptanz- kriterien**                                                                                                                                                                                                                            | Nach Statuswechsel auf «Eingereicht» wird Antrag automatisch archiviert mit: Fördergeber, Förderprogramm, Organisation, Projekttyp, Antragsdatum, Antragssumme, vollständiger Antragstext. |
| **Akzeptanz- kriterien**                                                                                                                                                                                                                            | Status-Feld: bewilligt / abgelehnt / zurückgezogen / ausstehend — initial «ausstehend», manuell aktualisierbar. |
| **Akzeptanz- kriterien**                                                                                                                                                                                                                            | Antrag bleibt auch nach Abschluss der Anfrage in der Datenbank erhalten. |
| **Priorität**                                                                                                                                                                                                                                       | S — Soll (Ausbaustufe 1) |
| **Aufwand**                                                                                                                                                                                                                                         | S — Mittel |

| **US-7.2  ****Entscheidung und Ablehnungsgrund nacherfassen** Als Beraterin möchte ich nach Eingang der Förderentscheidung das Ergebnis und — bei Ablehnung — den Grund nachpflegen, damit das System aus Erfahrungen lernen kann. |
|------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| **Akzeptanz- kriterien**                                                                                                                                                                                                           | Einfache Eingabemaske: Entscheidung (bewilligt / abgelehnt / zurückgezogen), Entscheidungsdatum, bewilligter Betrag (bei Erfolg), Ablehnungsgrund (Freitext + vorgegebene Kategorien: formaler Fehler / inhaltliche Passung / Budget erschöpft / Frist versäumt / Sonstiges). |
| **Akzeptanz- kriterien**                                                                                                                                                                                                           | Ablehnungsgründe fließen in Musteranalyse (US-7.5) ein. |
| **Akzeptanz- kriterien**                                                                                                                                                                                                           | Bewilligte Beträge werden in Organisations-Erfolgshistorie sichtbar. |
| **Priorität**                                                                                                                                                                                                                      | S — Soll (Ausbaustufe 1) |
| **Aufwand**                                                                                                                                                                                                                        | S — Gering |

| **US-7.3  ****Wissensdatenbank bei Folgeantrag nutzen** Als Beraterin möchte ich bei einer neuen Anfrage automatisch sehen, ob es frühere Anträge desselben Vereins oder für denselben Fördergeber gibt, damit ich Bausteine übernehmen und Fehler vermeiden kann. |
|--------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| **Akzeptanz- kriterien**                                                                                                                                                                                                                                           | System prüft bei neuer Anfrage: Gibt es Anträge dieser Organisation in der Wissensdatenbank? Gibt es Anträge anderer Organisationen für denselben Fördergeber? |
| **Akzeptanz- kriterien**                                                                                                                                                                                                                                           | Treffer werden im Antragswizard als «Aus früheren Anträgen verfügbar» angeboten — Übernahme einzelner Abschnitte per Klick. |
| **Akzeptanz- kriterien**                                                                                                                                                                                                                                           | Bewilligte und abgelehnte Anträge werden unterschiedlich markiert; übernommene Abschnitte aus abgelehnten Anträgen erhalten einen Warnhinweis. |
| **Priorität**                                                                                                                                                                                                                                                      | S — Soll (Ausbaustufe 1) |
| **Aufwand**                                                                                                                                                                                                                                                        | S — Hoch |

| **US-7.4  ****Bewilligte Anträge als Schreibstil-Referenz nutzen** Als Beraterin möchte ich, dass das System neue Antragsentwürfe stilistisch an bewilligten Anträgen ähnlicher Förderlinien orientiert, damit die Erfolgswahrscheinlichkeit steigt. |
|------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| **Akzeptanz- kriterien**                                                                                                                                                                                                                             | KI analysiert beim Antragsgenerieren: Gibt es bewilligte Anträge für denselben Fördergeber oder ähnliche Förderlinien in der Wissensdatenbank? |
| **Akzeptanz- kriterien**                                                                                                                                                                                                                             | Wenn ja: Ton, Struktur und Schwerpunkte des neuen Entwurfs werden an diesen Mustern ausgerichtet. Referenzen werden transparent ausgewiesen. |
| **Akzeptanz- kriterien**                                                                                                                                                                                                                             | Opt-out-Möglichkeit: Beraterin kann diese Funktion für den aktuellen Antrag deaktivieren. |
| **Priorität**                                                                                                                                                                                                                                        | K — Kann (Ausbaustufe 2) |
| **Aufwand**                                                                                                                                                                                                                                          | K — Hoch |

| **US-7.5  ****Ablehnungsmuster erkennen und anzeigen** Als Beraterin möchte ich sehen, welche Formulierungen, Strukturen oder Fördergeber-Kombinationen in der Vergangenheit häufig zu Ablehnungen geführt haben, damit ich systematische Schwächen beheben kann. |
|-------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| **Akzeptanz- kriterien**                                                                                                                                                                                                                                          | Auswertungsansicht: häufigste Ablehnungsgründe je Fördergeber und je Themenfeld. |
| **Akzeptanz- kriterien**                                                                                                                                                                                                                                          | Hinweis im Antragswizard, wenn ein ähnlicher Antrag für denselben Fördergeber zuvor abgelehnt wurde — inkl. dokumentiertem Ablehnungsgrund. |
| **Akzeptanz- kriterien**                                                                                                                                                                                                                                          | Aggregierte Auswertung über alle Anträge (Bewilligungsquote je Fördergeber, je Themenfeld, je Rechtsform). |
| **Priorität**                                                                                                                                                                                                                                                     | K — Kann (Ausbaustufe 2) |
| **Aufwand**                                                                                                                                                                                                                                                       | K — Hoch |

## **3.8 User Story Map — Übersicht**

Die folgende Tabelle zeigt alle User Stories im Überblick, geordnet nach Epic, Priorität und geschätztem Aufwand.

| **ID** | **Epic**    | **Titel**                               | **Persona** | **Prio** | **Aufwand** |
|--------|-------------|-----------------------------------------|-------------|----------|-------------|
| 1.1    | Anfrage     | Erstanfrage erfassen                    | Beraterin   | M        | Mittel      |
| 1.2    | Anfrage     | Anfrage KI-vorqualifizieren             | Beraterin   | S        | Hoch        |
| 1.3    | Anfrage     | Anfragenübersicht verwalten             | Beraterin   | M        | Mittel      |
| 1.4    | Anfrage     | Eignungsprüfung vor Beratungsstart      | Beraterin   | S        | Mittel      |
| 2.1    | Org-Profil  | Organisationsprofil anlegen             | Beraterin   | M        | Mittel      |
| 2.2    | Org-Profil  | Profil per KI vorausfüllen              | Beraterin   | S        | Hoch        |
| 2.3    | Org-Profil  | Förderhistorie einsehen                 | Beraterin   | S        | Mittel      |
| 3.1    | Suchprofil  | Suchprofil konfigurieren                | Beraterin   | M        | Mittel      |
| 3.2    | Suchprofil  | Suchprofil automatisch ableiten         | Beraterin   | S        | Hoch        |
| 3.3    | Suchprofil  | Mehrere Suchprofile verwalten           | Beraterin   | K        | Mittel      |
| 4.1    | Projektidee | Vage Idee schärfen                      | Beraterin   | S        | Hoch        |
| 4.2    | Projektidee | Förderstrategische Einschätzung         | Beraterin   | S        | Mittel      |
| 4.3    | Projektidee | Alternative Projektvarianten            | Beraterin   | K        | Hoch        |
| 5.1    | Matching    | Förderprogramme finden                  | Beraterin   | M        | Hoch        |
| 5.2    | Matching    | Semantische Freitextsuche               | Beraterin   | S        | Mittel      |
| 5.3    | Matching    | Treffer vergleichen                     | Beraterin   | S        | Mittel      |
| 5.4    | Matching    | Merkliste und Status                    | Beraterin   | M        | Gering      |
| 5.5    | Matching    | Automatische Alerts                     | Beraterin   | S        | Mittel      |
| 6.1    | Antrag      | Antragsentwurf (Wizard + Auto-Fill)     | Beraterin   | S        | Sehr hoch   |
| 6.2    | Antrag      | Bearbeiten, kommentieren, speichern     | Beraterin   | S        | Hoch        |
| 6.3    | Antrag      | Antrag exportieren                      | Beraterin   | S        | Mittel      |
| 6.4    | Antrag      | Qualitätsprüfung Antrag                 | Beraterin   | K        | Hoch        |
| 7.1    | Wissens-DB  | Antrag archivieren                      | Beraterin   | S        | Mittel      |
| 7.2    | Wissens-DB  | Entscheidung nacherfassen               | Beraterin   | S        | Gering      |
| 7.3    | Wissens-DB  | Wissensdatenbank bei Folgeantrag        | Beraterin   | S        | Hoch        |
| 7.4    | Wissens-DB  | Schreibstil-Referenz bewilligte Anträge | Beraterin   | K        | Hoch        |
| 7.5    | Wissens-DB  | Ablehnungsmuster erkennen               | Beraterin   | K        | Hoch        |

# **4 Fachliche Anforderungen**

## **4.1 Funktionale Anforderungen (abgeleitet aus User Stories)**

| **ID** | **Story** | **Anforderung**                                                                  | **Priorität** |
|--------|-----------|----------------------------------------------------------------------------------|---------------|
| F1     | 1.1–1.4   | Anfragen-Verwaltung: Erfassung, Eignungsprüfung, Status-Workflow, Übersicht      | Muss/Soll     |
| F2     | 2.1–2.3   | Organisationsprofil: Anlage, KI-Vorausfüllung, Förderhistorie                    | Muss/Soll     |
| F3     | 3.1–3.3   | Suchprofil: Konfiguration, automatische Ableitung, Mehrfachprofile               | Muss/Soll     |
| F4     | 4.1–4.3   | Projektentwicklung: Ideenschärfung, Strategie-Feedback, Varianten                | Soll/Kann     |
| F5     | 5.1–5.5   | 4-stufiges Matching: Filter → Tag → Vektor → KI-Ranking                          | Muss/Soll     |
| F6     | 5.4–5.5   | Merkliste, Status-Tracking, Alert-Engine (wöchentlich)                           | Muss/Soll     |
| F7     | 6.1–6.4   | Antrag: Wizard + Auto-Fill, Bearbeitung (mehrsitzig), Export, Qualitätsprüfung   | Soll/Kann     |
| F8     | 7.1–7.5   | Antragswissensdatenbank: Archivierung, Entscheidung, Folgenutzung, Musteranalyse | Soll/Kann     |

## **4.2 Nicht-funktionale Anforderungen**

- Betriebskosten: Unter 60 €/Monat Vollausbau; unter 20 €/Monat MVP

- Datenschutz: Nur öffentliche Primärquellen; Organisationsdaten ausschließlich intern

- Antwortzeit: Matching-Ergebnisse in unter 5 Sekunden

- Verfügbarkeit: Internes Tool, 99 % in Geschäftszeiten ausreichend

- Erweiterbarkeit: Neue Förderdaten-Quellen ohne Systemumbau hinzufügbar

- Exportfähigkeit: .docx und .pdf für alle erstellten Anträge

# **5 Systemarchitektur**

## **5.1 Überblick**

Das System besteht aus vier technischen Schichten, die klar getrennt sind und unabhängig betrieben werden können. Alle
Komponenten sind self-hosted auf einem Hetzner VPS via Docker Compose.

| **Nr.**              | **Schicht**     | **Aufgabe**                          | **Technologie**                                                                                  | **Hosting**       |
|----------------------|-----------------|--------------------------------------|--------------------------------------------------------------------------------------------------|-------------------|
| 1                    | Datensammlung   | Wöchentliches Crawling               | Python (httpx, Playwright, pdfplumber)                                                           | Self-hosted       |
| 2                    | KI-Verarbeitung | Extraktion, Tagging, Embeddings      | Ollama (lokal) + Claude API (Fallback)                                                           | Self-hosted / API |
| 3                    | Datenhaltung    | Förderdaten, Profile, Anträge        | PostgreSQL 16 + pgvector                                                                         | Self-hosted       |
| 4                    | Anwendung       | Beratungs-Frontend, Matching, Export | Next.js / Metabase + n8n                                                                         | Self-hosted       |
| *(Abweichung AP-11)* | Anwendung       | Beratungs-Frontend                   | **React 19 + Vite** (kein Next.js/SSR) — Metabase für Analysen, n8n für Automatisierung erhalten | Self-hosted       |

## **5.2 Datenbankmodell (konzeptionell)**

Folgende Kernobjekte werden im System gespeichert und miteinander verknüpft:

| **Entität**            | **Wichtigste Felder**                                                             | **Verknüpfungen**                           |
|------------------------|-----------------------------------------------------------------------------------|---------------------------------------------|
| Anfrage                | ID, Status, Freitext, Datum, Bearbeiterin                                         | → Organisation, → Suchprofil, → Antrag      |
| Organisation           | Name, Rechtsform, Region, Tags, Kurzbeschreibung                                  | → Anfragen (1:n), → Suchprofile (1:n)       |
| Suchprofil             | Themen, Förderart, Region, Freitext, Fristen                                      | → Organisation, → Ergebnisse, → Alerts      |
| Förderprogramm         | Name, Fördergeber, Betrag, Frist, Tags, Embedding, Begleitdokumente (URLs/PDF)    | → Quellen, → Änderungsprotokoll             |
| Matching-Ergebnis      | Score, Begründung, Status (Kandidat/Eingereicht)                                  | → Suchprofil, → Förderprogramm              |
| Antrag                 | Felder je Förderprogramm, Version, Status, Export, Antragstext (vollständig)      | → Organisation, → Förderprogramm, → Anfrage |
| Antragsentscheidung    | Status (bewilligt/abgelehnt/offen), Datum, Betrag, Ablehnungsgrund, Kategorie     | → Antrag (1:1)                              |
| Wissensdatenbank-Index | Embedding des Antragstextes, Schlagworte, Fördergeber, Thema, Entscheidungsstatus | → Antrag, → Antragsentscheidung             |

# **6 Kostenübersicht**

| **Komponente**                                                     | **MVP/Monat** | **Vollausbau** | **Anmerkung**              |
|--------------------------------------------------------------------|---------------|----------------|----------------------------|
| Hetzner VPS (CX31 8 GB / CX41 16 GB)                               | 6 €           | 20 €           | CX41 für lokale KI-Modelle |
| n8n, PostgreSQL, pgvector, Metabase (self-hosted)                  | 0 €           | 0 €            | Open Source auf VPS        |
| Ollama + lokale Modelle (llama3.2, qwen2.5) + bge-service (bge-m3) | 0 €           | 0 €            | Läuft auf VPS-RAM          |
| Claude API (nur komplexe Extraktionen als Fallback)                | 0–5 €         | 5–15 €         | Hybridstrategie            |
| Resend E-Mail (Alerts)                                             | 0 €           | 0 €            | 3.000 Mails/Monat frei     |
| Domain + SSL                                                       | ~1 €          | ~1 €           | Caddy HTTPS automatisch    |
| Gesamtkosten (ca.)                                                 | ~7–12 €       | ~26–36 €       | je nach API-Nutzung        |

# **7 MVP-Umsetzungsplan (6 Wochen)**

Das MVP fokussiert auf die Must-Stories (M) und liefert einen lauffähigen Beratungsworkflow: Anfrage →
Organisationsprofil → Suchprofil → Matching → Merkliste.

| **Woche**           | **Fokus**      | **Aufgaben**                                                                     | **Ergebnis**                 |
|---------------------|----------------|----------------------------------------------------------------------------------|------------------------------|
| 1                   | Infrastruktur  | VPS, Docker Compose, PostgreSQL + pgvector, Ollama, Caddy                        | Laufende Infrastruktur       |
| 2                   | Förderdaten    | Python-Crawler Stufe 1 (3 Quellen), Datenbankschema, erste 2.000 Einträge        | Erste Datenbasis             |
| 3                   | Kernmodell     | Matching-Logik (Filter+Tag), Suchprofil-Konfiguration, Ergebnisliste             | Funktionierendes Matching    |
| 4                   | Profile        | Anfrage-Erfassung, Organisationsprofil, Verknüpfungen, Status-Workflow           | Kompletter Beratungsworkflow |
| 5                   | Interface      | Metabase-Dashboard oder Next.js Grundgerüst, Merkliste, Filter-UI                | Nutzbare Oberfläche          |
| *(Umsetzung AP-11)* | Interface      | React 19 + Vite SPA (kein Next.js) — alle CRUD-Seiten, Matching-Seite, Merkliste | ✓ Abgeschlossen 2026-05-27  |
| 6                   | Alerts + Tests | Alert-Engine (n8n → Resend), weitere Crawler, Pilottest mit Team                 | MVP-Betrieb                  |

# **8 Risiken und Handlungsempfehlungen**

| **#** | **Risiko**                                      | **Prio**     | **Empfehlung**                                                                                                                                |
|-------|-------------------------------------------------|--------------|-----------------------------------------------------------------------------------------------------------------------------------------------|
| R1    | KI-Halluzination in Antragstexten               | Kritisch     | Alle KI-generierten Felder als «Entwurf» kennzeichnen; manuelle Freigabe vor Export zwingend                                                  |
| R2    | ~~Embedding-Modell-Wahl (Blocker)~~ ✅ erledigt | ~~Kritisch~~ | **Entschieden (2026-06-07):** bge-m3 (1024-dim, mehrsprachig) via eigenem bge-service; ersetzt nomic-embed-text. OpenAI-Fallback nicht nötig. |
| R3    | Qualität lokaler KI-Modelle für Extraktion      | Hoch         | qwen2.5:7b für einfache Quellen testen; Claude Sonnet als Fallback für komplexe Fälle                                                         |
| R4    | Änderungsrate der Förderdaten unvalidiert       | Hoch         | In Woche 2 messen; API-Kostenrahmen erst danach festlegen                                                                                     |
| R5    | Fehlende Antrags-Anforderungen in DB            | Mittel       | Antragspflichtfelder je Förderprogramm separat extrahieren und pflegen                                                                        |
| R6    | DSGVO: Vereinsdaten auf VPS                     | Mittel       | Auftragsverarbeitungsvertrag mit Hetzner; keine personenbezogenen Daten ohne Einwilligung                                                     |
| R7    | Akzeptanz im Team                               | Mittel       | Pilottest in Woche 6 mit realem Beratungsfall; Feedback einarbeiten vor Rollout                                                               |
| R8    | Wissensdatenbank: Zugriffskontrolle             | Hoch         | Antragsarchiv enthält vertrauliche Projektdaten; Zugriff auf Stiftungsteam beschränken, keine externe Einsicht                                |
| R9    | Ablehnungsmuster: statistische Verzerrung       | Niedrig      | Kleine Datenmenge in Anfangsphase macht Musteranalyse unzuverlässig; Auswertung erst ab ~50 archivierten Anträgen aktivieren                  |

# **9 Glossar**

| **Begriff**         | **Erklärung**                                                                                                                                                                         |
|---------------------|---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| Epic                | Gruppe thematisch zusammenhängender User Stories. 6 Epics strukturieren den Beratungsworkflow.                                                                                        |
| User Story          | Anforderung aus Nutzerperspektive: «Als X möchte ich Y, damit Z.» Enthält Akzeptanzkriterien.                                                                                         |
| Matching            | 4-stufiger Such- und Rankingprozess: Harter Filter → Tag-Überlappung → Vektorähnlichkeit → KI-Ranking.                                                                                |
| Suchprofil          | Konfigurationsobjekt, das Filterparameter für eine konkrete Beratungsanfrage enthält.                                                                                                 |
| Organisationsprofil | Strukturierter Datensatz eines anfragenden Vereins oder Ehrenamtsprojekts.                                                                                                            |
| Embedding           | Numerische Darstellung eines Textes. Ähnliche Texte = ähnliche Vektoren = Basis der semantischen Suche.                                                                               |
| pgvector            | PostgreSQL-Erweiterung für Vektordaten. Ermöglicht semantische Suche direkt in der Datenbank.                                                                                         |
| Ollama              | Open-Source-Framework zum lokalen Betrieb von KI-Sprachmodellen ohne externe API-Abhängigkeit.                                                                                        |
| Konfidenz-Score     | KI-Selbstbewertung (0–1). Zeigt an, wie sicher die Extraktion oder Empfehlung ist.                                                                                                    |
| Aktionsfonds        | Kleinstfördertöpfe (100–5.000 €) mit niedrigschwelligem Zugang. Oft ohne Eigenanteil.                                                                                                 |
| Self-hosted         | Auf eigenem Server betrieben — keine Abhängigkeit von externem SaaS-Anbieter.                                                                                                         |
| Wissensdatenbank    | Archiv aller erstellten Anträge inkl. Entscheidungsdaten (bewilligt/abgelehnt). Grundlage für Folgeanträge, Schreibstil-Referenz und Musteranalyse.                                   |
| Auto-Fill           | Automatisches Vorausfüllen von Antragsfeldern aus dem Organisationsprofil oder früheren Anträgen. Spart Schreibaufwand und erhöht Konsistenz.                                         |
| Eignungsprüfung     | Expliziter Prüfschritt vor Antragsbeginn: Ist die Organisation für dieses Förderprogramm grundsätzlich antragsberechtigt?                                                             |
| Begleitdokument     | Offizielle Dokumente des Fördergebers zu einem Programm (Antragsformulare, Richtlinien, Leitfäden). Werden in der Förderdatenbank gespeichert und bei der Antragsgenerierung genutzt. |
| Wizard              | Schrittweise geführter Antragsprozess mit Fortschrittsanzeige — ein Pflichtfeld-Abschnitt pro Seite. Erleichtert strukturiertes Ausfüllen.                                            |
