// Markiert ein KI-befülltes Feld — bewusst ohne Prozentzahl (A-16). Die Projektregel lautet
// „keine KI-Selbstbewertung“: Eine vom Modell selbst geschätzte Konfidenz ist nicht kalibriert, und
// „KI · 90 %“ in Grün liest sich wie „kann ich übernehmen“ (Review Befund 24). Ältere Datensätze
// tragen noch Zahlen in ki_herkunft.konfidenz; sie werden absichtlich nicht mehr angezeigt.
export function KiBadge() {
  return (
    <span className="ml-1.5 inline-block rounded bg-purple-100 px-1.5 py-0.5 text-xs font-medium text-purple-700">
      KI-Vorschlag
    </span>
  )
}
