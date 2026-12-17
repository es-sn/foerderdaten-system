// Kontrollierte Themenfeld-Taxonomie = DSEE-Engagementbereiche (14, verbatim).
// MUSS mit utils/taxonomie.py (Backend, THEMENFELDER) übereinstimmen — bei Änderung beide anpassen.
// Zwei Bereiche enthalten ein Komma im Namen ("Kultur, Medien und Musik" /
// "Umwelt-/Naturschutz, Klimaschutz und Tierschutz") — je EIN Wert, nicht splitten.
export const THEMENFELDER_OPTIONEN = [
  'Kinder und Jugendliche',
  'Soziales',
  'Bildung',
  'Sport und Bewegung',
  'Kultur, Medien und Musik',
  'Umwelt-/Naturschutz, Klimaschutz und Tierschutz',
  'Engagement für gesellschaftlichen Zusammenhalt/ Demokratie',
  'Wissenschaft und Forschung',
  'Entwicklungszusammenarbeit',
  'Bildung für nachhaltige Entwicklung',
  'Bauten und Denkmalschutz',
  'Migration',
  'Bevölkerungs- und Katastrophenschutz',
  'Digitalisierung',
] as const

// Die 16 Bundesländer — verwendet als exakter Region-Filter in der Förderprogramme-Liste.
// "bundesweit" ist bewusst NICHT enthalten (kein Bundesland); bei exakter Filterung
// würden bundesweite Programme also nicht erscheinen.
export const BUNDESLAENDER_OPTIONEN = [
  'Baden-Württemberg',
  'Bayern',
  'Berlin',
  'Brandenburg',
  'Bremen',
  'Hamburg',
  'Hessen',
  'Mecklenburg-Vorpommern',
  'Niedersachsen',
  'Nordrhein-Westfalen',
  'Rheinland-Pfalz',
  'Saarland',
  'Sachsen',
  'Sachsen-Anhalt',
  'Schleswig-Holstein',
  'Thüringen',
] as const

// Kontrollierte Förderart-Taxonomie (7, Vereinigung Korpus- + Such-Seite).
// MUSS mit utils/taxonomie.py (Backend, FOERDERARTEN) übereinstimmen — bei Änderung beide anpassen.
// "Preis" ist KEIN gültiger Wert mehr → kanonisch "Preisgelder" (Re-Normierung 2026-06-15).
export const FOERDERARTEN_OPTIONEN = [
  'Zuschuss',
  'Aktionsfonds',
  'Darlehen',
  'Sachleistung',
  'Beratung',
  'Stipendium',
  'Preisgelder',
] as const

// Region-Auswahl für Org-Profil + Suchprofil (Feld "region"): bundesweit + 16 Länder.
// MUSS mit utils/taxonomie.py (Backend, REGIONEN) übereinstimmen. Bewusst als string[]
// typisiert (nicht `as const`), damit .includes(beliebigerString) ohne Cast funktioniert.
export const REGION_OPTIONEN: string[] = ['bundesweit', ...BUNDESLAENDER_OPTIONEN]

// E-03/AP-27: Zielgruppen-Auswahl für die manuelle Programm-Direkteingabe.
// Zwei Achsen (Fix C): ANTRAGSBERECHTIGTE (wer darf beantragen — die filternde Achse in
// Matching-Stufe 1) + Demografie (wem nützt es, nicht filternd).
// MUSS mit utils/taxonomie.py (ANTRAGSBERECHTIGTE / ZIELGRUPPEN_DEMOGRAFIE) übereinstimmen.
export const ANTRAGSBERECHTIGTE_OPTIONEN = [
  'Vereine', 'Gemeinnützige Organisationen', 'Stiftungen', 'Unternehmen',
  'Kommunen', 'Schulen', 'Verbände', 'Bildungseinrichtungen',
  'Forschungseinrichtungen', 'Religionsgemeinschaften', 'Initiativen', 'Privatpersonen',
] as const

export const ZIELGRUPPEN_DEMOGRAFIE_OPTIONEN = [
  'Kinder', 'Jugendliche', 'Kinder und Jugendliche', 'Junge Erwachsene',
  'Erwachsene', 'Senioren', 'Familien', 'Menschen mit Behinderung',
  'Geflüchtete', 'Menschen mit Migrationshintergrund', 'Benachteiligte',
  'Menschen in Not', 'Sportler', 'Ehrenamtliche', 'Alle Altersgruppen',
] as const

// Region-Auswahl für Förderprogramme (region ist ein Array): Bundesweit + 16 Länder.
export const PROGRAMM_REGION_OPTIONEN: string[] = ['Bundesweit', ...BUNDESLAENDER_OPTIONEN]

// B-09: fachliche Antragsteller-Achse (Anfrage + Suchprofil). Steuert den Matching-Hartfilter.
// MUSS mit utils/taxonomie.py (Backend, ANTRAGSTELLER_TYPEN) übereinstimmen.
export const ANTRAGSTELLER_TYP_OPTIONEN = [
  { wert: 'organisation', label: 'Organisation / Verein', hinweis: 'Rechtsform der verknüpften Organisation verfeinert die Auswahl.' },
  { wert: 'ehrenamtlich', label: 'Ehrenamtliche/r (Privatperson)', hinweis: 'Natürliche Person ohne eigene Rechtsform — keine Organisation nötig.' },
  { wert: 'initiative', label: 'Lose Initiative / Gruppe', hinweis: 'Nicht eingetragener Zusammenschluss — keine Organisation nötig.' },
] as const