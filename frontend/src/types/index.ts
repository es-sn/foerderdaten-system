// TypeScript-Typen — spiegeln die FastAPI Pydantic-Schemas 1:1 wider

// KI-Herkunftsverfolgung — pro Feld in organisations + suchprofile
export interface KiHerkunftFeld {
  ki_ursprung: boolean
  manuell_bearbeitet: boolean
  ki_zeitpunkt?: string
  konfidenz?: number
  ki_quelle?: string
}
export type KiHerkunft = Record<string, KiHerkunftFeld>

export type AnfrageStatus = 'neu' | 'in_bearbeitung' | 'wartend' | 'abgeschlossen'

// B-09: fachliche Antragsteller-Achse (steuert den Matching-Hartfilter).
// MUSS mit utils/taxonomie.py (ANTRAGSTELLER_TYPEN) synchron bleiben.
export type AntragstellerTyp = 'organisation' | 'ehrenamtlich' | 'initiative'

// F-03: strukturierte, geschärfte Projektidee — persistiert an der Anfrage, von der Suchprofil-Ableitung gelesen
export interface AnfrageProjektidee {
  projekttitel?: string | null
  kurzbeschreibung?: string | null
  zielgruppe?: string | null
  massnahmen?: string[]
  wirkung?: string | null
  laufzeit_monate?: number | null
  budget_schaetzung?: number | null
}

export interface Anfrage {
  id: string
  organisations_id: string | null
  antragsteller_typ: AntragstellerTyp
  beraterin_id: string | null
  status: AnfrageStatus
  anliegen_freitext: string
  projektidee_freitext: string | null
  projektidee: AnfrageProjektidee | null
  gewuenschter_betrag: string | null  // Decimal kommt als string aus JSON
  foerderart_wunsch: string[] | null
  ki_einschaetzung: Record<string, unknown> | null
  notizen: string | null
  created_at: string
  updated_at: string
}

export interface AnfrageListResponse {
  items: Anfrage[]
  total: number
  skip: number
  limit: number
}

export interface AnfrageCreate {
  organisations_id?: string
  antragsteller_typ?: AntragstellerTyp
  anliegen_freitext: string
  projektidee_freitext?: string
  projektidee?: AnfrageProjektidee
  gewuenschter_betrag?: number
  foerderart_wunsch?: string[]
  notizen?: string
}

export interface AnfrageUpdate {
  organisations_id?: string | null
  antragsteller_typ?: AntragstellerTyp
  anliegen_freitext?: string
  projektidee_freitext?: string
  projektidee?: AnfrageProjektidee
  gewuenschter_betrag?: number
  foerderart_wunsch?: string[]
  status?: AnfrageStatus
  notizen?: string
}

export interface SuchprofilUpdate {
  antragsteller_typ?: AntragstellerTyp
  titel?: string
  themenfelder?: string[]
  foerderarten?: string[]
  region?: string
  betrag_min?: number
  betrag_max?: number
  projektphase?: string
  freitext_beschreibung?: string
  alert_aktiv?: boolean
  ki_herkunft?: KiHerkunft
}

export type Rechtsform = 'e_v' | 'ggmbh' | 'gug' | 'stiftung' | 'informell' | 'sonstige'

export interface Organisation {
  id: string
  name: string
  rechtsform: Rechtsform
  region: string
  themenfelder: string[]
  zielgruppen: string[] | null
  kurzbeschreibung: string | null
  website: string | null
  gruendungsjahr: number | null
  vereinsregister_nr: string | null
  ki_herkunft: KiHerkunft | null
  created_at: string
  updated_at: string
}

export interface OrganisationListResponse {
  items: Organisation[]
}

export interface AutofillFeld {
  wert: string | string[] | number | null
  konfidenz: number | null  // seit A-16 immer null (keine Selbsteinschätzung des Modells)
}

export interface AutofillResponse {
  name?: AutofillFeld
  rechtsform?: AutofillFeld
  region?: AutofillFeld
  themenfelder?: AutofillFeld
  zielgruppen?: AutofillFeld
  kurzbeschreibung?: AutofillFeld
  website?: AutofillFeld
  gruendungsjahr?: AutofillFeld
  ki_quelle?: string
  fehler?: string
}

export interface OrganisationCreate {
  name: string
  rechtsform: Rechtsform
  region: string
  themenfelder: string[]
  zielgruppen?: string[]
  kurzbeschreibung?: string
  website?: string
  gruendungsjahr?: number
  vereinsregister_nr?: string
  ki_herkunft?: KiHerkunft
}

export interface OrganisationUpdate {
  name: string
  rechtsform: Rechtsform
  region: string
  themenfelder: string[]
  zielgruppen?: string[]
  kurzbeschreibung?: string
  website?: string
  gruendungsjahr?: number
  vereinsregister_nr?: string
  ki_herkunft?: KiHerkunft
}

export interface Suchprofil {
  id: string
  anfrage_id: string | null
  organisations_id: string | null
  antragsteller_typ: AntragstellerTyp
  titel: string | null
  themenfelder: string[]
  foerderarten: string[] | null
  region: string | null
  betrag_min: string | null
  betrag_max: string | null
  projektphase: string | null
  freitext_beschreibung: string | null
  alert_aktiv: boolean
  ki_konfidenz: Record<string, unknown> | null
  ki_herkunft: KiHerkunft | null
  created_at: string
  updated_at: string
}

export interface SuchprofilCreate {
  anfrage_id?: string
  organisations_id?: string
  antragsteller_typ?: AntragstellerTyp
  titel?: string
  themenfelder: string[]
  foerderarten?: string[]
  region?: string
  betrag_min?: number
  betrag_max?: number
  projektphase?: string
  freitext_beschreibung?: string
  alert_aktiv?: boolean
  ki_herkunft?: KiHerkunft
}

export interface AuthUser {
  id: string
  email: string
  rolle: string
}

export interface MerklisteEintrag {
  id: string
  anfrage_id: string
  foerderprogramm_id: string
  foerderprogramm_name: string | null
  /** B-14: per JOIN aus dem Programm — ein gemerktes Programm kann ablaufen. */
  frist: string | null
  antragsstatus: string | null
  notiz: string | null
  created_at: string
}

export interface MatchingTreffer {
  foerderprogramm_id: string
  name: string
  foerdergeber: string
  region: string[]
  themenfelder: string[]
  foerderarten: string[]
  betrag_min: string | null
  betrag_max: string | null
  frist: string | null
  antragsstatus: string
  quellen_url: string | null
  /** Antragsseite der Bewilligungsstelle; nur bei kuratierten Programmen gesetzt (D-21). */
  antragsseite: string | null
  /** D-14: zuletzt abgerufen (Crawler) bzw. geprüft (Fachbereich, wenn manuell_gepflegt). */
  zuletzt_geprueft: string | null
  manuell_gepflegt: boolean
  tag_score: number
  vektor_score: number
  ki_score: number | null
  gesamt_score: number
  begruendung: string | null
  /** D-09: dasselbe Angebot aus anderen Quellen, unter diesem Treffer zusammengefasst. */
  auch_gelistet?: AuchGelistet[]
}

export interface AuchGelistet {
  foerderprogramm_id: string
  name: string
  quellen_url: string | null
}

export interface FoerderprogrammListItem {
  id: string
  name: string
  foerdergeber: string
  foerderarten: string[]
  themenfelder: string[]
  region: string[]
  betrag_min: string | null
  betrag_max: string | null
  frist: string | null
  antragsstatus: string
  quellen_id: string | null
  quelle_name: string | null
  quellen_url: string | null
  vorfilter_relevant: boolean | null
  konfidenz_score: number | null
  manuell_gepflegt: boolean
  /** D-14: zuletzt abgerufen (Crawler) bzw. geprüft (Fachbereich, wenn manuell_gepflegt). */
  zuletzt_geprueft: string | null
  updated_at: string
}

export interface Quelle {
  id: string
  name: string
  typ: string
}

export interface Foerderprogramm {
  id: string
  name: string
  foerdergeber: string
  beschreibung: string | null
  foerderarten: string[]
  themenfelder: string[]
  zielgruppen: string[]
  region: string[]
  betrag_min: string | null
  betrag_max: string | null
  eigenanteil_erforderlich: boolean | null
  eigenanteil_text: string | null
  eigenanteil_quote_prozent: string | null
  frist: string | null
  antragsstatus: string
  begleitdokumente: Record<string, unknown> | null
  quellen_url: string | null
  url_aktiv: boolean
  vorfilter_relevant: boolean | null
  konfidenz_score: number | null
  manuell_gepflegt: boolean
  /** Gesetzt = ein kuratierter Datensatz vertritt diesen hier (Sensor oder Dublette, D-21). */
  ersetzt_durch: string | null
  zuletzt_geprueft: string | null
  ki_herkunft: KiHerkunft | null
  letzter_crawl: string | null
  created_at: string
  updated_at: string
}

// E-03/AP-27: Kuratierte Programm-Direkteingabe
export interface FoerderprogrammAutofillFeld {
  wert: string | string[] | number | null
  konfidenz: number | null  // seit A-16 immer null (keine Selbsteinschätzung des Modells)
}

export interface FoerderprogrammAutofillResponse {
  name?: FoerderprogrammAutofillFeld
  foerdergeber?: FoerderprogrammAutofillFeld
  beschreibung?: FoerderprogrammAutofillFeld
  foerderarten?: FoerderprogrammAutofillFeld
  themenfelder?: FoerderprogrammAutofillFeld
  zielgruppen?: FoerderprogrammAutofillFeld
  region?: FoerderprogrammAutofillFeld
  betrag_max?: FoerderprogrammAutofillFeld
  frist?: FoerderprogrammAutofillFeld
  ki_quelle?: string
  fehler?: string
}

export interface FoerderprogrammCreate {
  name: string
  foerdergeber: string
  quellen_url: string
  beschreibung?: string | null
  foerderarten: string[]
  themenfelder: string[]
  zielgruppen: string[]
  region: string[]
  betrag_min?: number | null
  betrag_max?: number | null
  frist?: string | null
  zuletzt_geprueft?: string | null
  ki_herkunft?: KiHerkunft
}

export type FoerderprogrammUpdate = FoerderprogrammCreate

export interface DublettenKandidat {
  id: string
  name: string
  foerdergeber: string
  quellen_url: string | null
  aehnlichkeit: number
}

export interface DublettenCheckResponse {
  kandidaten: DublettenKandidat[]
}

export interface FoerderprogrammListResponse {
  items: FoerderprogrammListItem[]
  total: number
  skip: number
  limit: number
}

export interface QuellenZaehlung {
  quellen_id: string | null
  quelle_name: string | null
  anzahl: number
}

export interface FoerderprogrammStatistik {
  gesamt: number
  nach_quelle: QuellenZaehlung[]
}

// nicht_geprueft: Die KI hat das Programm ausgelassen (E-14 Schritt 2) — kein Urteil, kein Standardwert
export type Ampel = 'berechtigt' | 'wahrscheinlich_berechtigt' | 'nicht_berechtigt' | 'nicht_geprueft'

// A-08: zweite, eigenständige Achse. `ampel` sagt „darf beantragen", `passung` sagt
// „taugt fürs Vorhaben" — nie miteinander verrechnen.
export type Passung = 'passt' | 'teilweise' | 'passt_nicht'

export interface ProgrammEignung {
  programm_id: string
  programm_name: string
  ampel: Ampel
  begruendung: string
  ausschluss_kriterien: string[]
  passung?: Passung | null
  passung_begruendung?: string | null
  // A-13: Die Programmangaben tragen kein Urteil — an der Quelle nachprüfen.
  datenluecke?: boolean
  datenluecke_hinweis?: string | null
}

export interface EignungspruefungResponse {
  anfrage_id: string
  organisations_name: string | null
  ergebnisse: ProgrammEignung[]
}

// AP-14: Suchprofil-Ableitung
// konfidenz seit B-28 immer null (keine Selbsteinschätzung des Modells mehr)
export interface KonfidenzFeldStr {
  wert: string | null
  konfidenz: number | null
}
export interface KonfidenzFeldListe {
  wert: string[]
  konfidenz: number | null
}
export interface KonfidenzFeldFloat {
  wert: number | null
  konfidenz: number | null
}
export interface SuchprofilAbleitenResponse {
  antragsteller_typ: AntragstellerTyp
  themenfelder: KonfidenzFeldListe
  foerderarten: KonfidenzFeldListe
  region: KonfidenzFeldStr
  betrag_min: KonfidenzFeldFloat
  betrag_max: KonfidenzFeldFloat
  projektphase: KonfidenzFeldStr
  freitext_beschreibung: KonfidenzFeldStr
  gesamt_konfidenz: number
  ki_quelle?: string
  fehler?: string
}

// AP-14: Projektideen
export interface ProjektideeSchaerfenResponse {
  projekttitel: string | null
  kurzbeschreibung: string | null
  zielgruppe: string | null
  massnahmen: string[]
  wirkung: string | null
  laufzeit_monate: number | null
  budget_schaetzung: number | null
  hinweis_foerderarten: string[]
  fehler?: string
}

/** Stand eines laufenden Matchings (GET /matching/fortschritt, E-14 Maßnahme 9). */
export interface MatchingFortschritt {
  phase: 'suche' | 'bewertung'
  bewertet: number
  gesamt: number
}

export interface MatchingResponse {
  suchprofil_id: string
  treffer: MatchingTreffer[]
  anzahl_treffer: number
  stufe1_count: number
  stufe2_count: number
  stufe3_count: number
  laufzeit_ms: number
  ki_reranking_aktiv: boolean       // war Stufe 4 angefordert?
  // C-15: ist sie auch gelaufen? Bei Ausfall liefert das Matching weiter Treffer,
  // nur schlechter sortiert und ohne Begruendungen — das muss sichtbar sein.
  ki_reranking_gelaufen: boolean
  ki_hinweis: string | null
  // B-04: Persistierung + Fingerprint-Cache
  aus_cache: boolean
  letzter_lauf_at: string | null  // ISO-Datetime des gespeicherten Laufs
}

export type FeedbackBewertung = 'relevant' | 'nicht_relevant'

export interface MatchingFeedback {
  id: string
  suchprofil_id: string
  foerderprogramm_id: string
  bewertung: FeedbackBewertung
  kommentar: string | null
  created_at: string
}