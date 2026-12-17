/**
 * Wie alt ist die Angabe? (D-14 Schritt 2)
 *
 * `zuletzt_geprueft` beantwortet „wann zuletzt angesehen", `letzter_crawl` dagegen „wann zuletzt
 * geändert" — nur das erste sagt der Beraterin, ob sie einer Angabe trauen kann. Drei Zustände,
 * weil „kein Datum" etwas anderes ist als „alt": Datensätze ohne Datum sind beim letzten Crawl
 * nicht mehr auf der Quellseite aufgetaucht.
 *
 * Bei kuratierten Programmen (`manuellGepflegt`) steht dort das Prüfdatum des Fachbereichs, sonst
 * der Abruf durch den Crawler. Der Unterschied gehört in den Text, nicht in die Farbe.
 */
const SCHWELLE_TAGE = 60

export function pruefalterTage(zuletztGeprueft: string | null): number | null {
  if (!zuletztGeprueft) return null
  const tage = (Date.now() - new Date(zuletztGeprueft).getTime()) / 86_400_000
  return Math.max(0, Math.floor(tage))
}

interface Props {
  zuletztGeprueft: string | null
  manuellGepflegt?: boolean
  /** true = nur Text ohne Rahmen, für Tabellenzellen */
  schlicht?: boolean
}

export function PruefalterBadge({ zuletztGeprueft, manuellGepflegt = false, schlicht = false }: Props) {
  const tage = pruefalterTage(zuletztGeprueft)
  const verb = manuellGepflegt ? 'geprüft' : 'abgerufen'

  let text: string
  let stil: string
  let titel: string

  if (tage === null) {
    text = 'ohne Prüfdatum'
    stil = 'bg-red-50 text-red-700'
    titel =
      'Kein Prüfdatum: Der Datensatz ist beim letzten Crawl nicht mehr auf der Quellseite ' +
      'aufgetaucht (fast immer bereits als inaktiv markiert und damit aus dem Matching heraus). ' +
      'Vor der Beratung an der Quelle nachsehen.'
  } else if (tage > SCHWELLE_TAGE) {
    text = `vor ${tage} Tagen ${verb}`
    stil = 'bg-amber-100 text-amber-800'
    titel = `Zuletzt ${verb} am ${new Date(zuletztGeprueft!).toLocaleDateString('de-DE')} — älter als ${SCHWELLE_TAGE} Tage.`
  } else {
    text = tage === 0 ? `heute ${verb}` : `vor ${tage} Tagen ${verb}`
    stil = 'bg-gray-100 text-gray-600'
    titel = `Zuletzt ${verb} am ${new Date(zuletztGeprueft!).toLocaleDateString('de-DE')}.`
  }

  if (schlicht) {
    return (
      <span className={tage === null || tage > SCHWELLE_TAGE ? 'text-amber-700' : 'text-gray-500'} title={titel}>
        {text}
      </span>
    )
  }

  return (
    <span className={`inline-flex items-center rounded-full px-2 py-0.5 text-xs font-medium ${stil}`} title={titel}>
      {text}
    </span>
  )
}
