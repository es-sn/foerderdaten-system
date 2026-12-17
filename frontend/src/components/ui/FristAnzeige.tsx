/**
 * Frist mit Restlaufzeit (B-14 Teil 1).
 *
 * Ein Datum allein zwingt die Beraterin zum Kopfrechnen — und in einem belegten Fall
 * stand ein Programm mit fünf Tagen Restlaufzeit auf Platz 1, ohne dass das irgendwo auffiel.
 * Am Tag nach der Frist verschwindet ein Programm lautlos aus jedem Suchlauf, weil Stufe 1 auf
 * `frist >= CURRENT_DATE` filtert.
 *
 * Die Schwellen sind Anzeige, kein Filter: Ob ein Antrag in 10 Tagen noch realistisch ist,
 * entscheidet die Beraterin (Teil 2 des Issues, bewusst offen).
 */
const KNAPP_TAGE = 14
const BALD_TAGE = 30

export function restlaufzeitTage(frist: string | null): number | null {
  if (!frist) return null
  const heute = new Date()
  heute.setHours(0, 0, 0, 0)
  const ziel = new Date(frist)
  ziel.setHours(0, 0, 0, 0)
  return Math.round((ziel.getTime() - heute.getTime()) / 86_400_000)
}

export function restlaufzeitText(tage: number): string {
  if (tage < 0) return `abgelaufen seit ${-tage} ${-tage === 1 ? 'Tag' : 'Tagen'}`
  if (tage === 0) return 'läuft heute ab'
  if (tage === 1) return 'noch 1 Tag'
  return `noch ${tage} Tage`
}

/** Tailwind-Klasse für die Dringlichkeit — auch außerhalb dieser Komponente nutzbar. */
export function restlaufzeitStil(tage: number): string {
  if (tage <= KNAPP_TAGE) return 'text-red-700'
  if (tage <= BALD_TAGE) return 'text-amber-700'
  return 'text-gray-500'
}

interface Props {
  frist: string | null
  /** true = nur die Restlaufzeit, ohne das Datum davor (für Spalten, die das Datum schon zeigen) */
  nurRestlaufzeit?: boolean
}

export function FristAnzeige({ frist, nurRestlaufzeit = false }: Props) {
  const tage = restlaufzeitTage(frist)
  if (tage === null) return <span className="text-gray-400">—</span>

  const datum = new Date(frist!).toLocaleDateString('de-DE')
  const rest = (
    <span className={restlaufzeitStil(tage)} title={`Antragsfrist: ${datum}`}>
      {restlaufzeitText(tage)}
    </span>
  )

  if (nurRestlaufzeit) return rest
  return (
    <span className="whitespace-nowrap">
      {datum} <span className="text-gray-300">·</span> {rest}
    </span>
  )
}
