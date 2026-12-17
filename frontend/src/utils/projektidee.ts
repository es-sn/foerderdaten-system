import type { AnfrageProjektidee } from '../types'

// Lesbare Zusammenfassung der strukturierten Projektidee — dient als Fallback-Spiegel für
// projektidee_freitext (angezeigt, wenn keine Struktur existiert) und als Anzeige-Text im Formular.
// Reranking und Eignungsprüfung lesen genau diesen Text. Bis 2026-10-21 kappte die Funktion bei
// 1.000 Zeichen — Titel und Kurzbeschreibung füllten das allein, Zielgruppe, Maßnahmen und Wirkung
// fielen weg (F-08). Titel, Kurzbeschreibung, Zielgruppe und Wirkung sind in ProjektideeFelder
// zusammen auf 3.700 Zeichen begrenzt; nur die Maßnahmen haben keine Grenze, dafür die Kappung.
export const PROJEKTIDEE_MAX = 5000

export function lesbareIdee(idee: AnfrageProjektidee): string | undefined {
  const teile: string[] = []
  if (idee.projekttitel) teile.push(idee.projekttitel)
  if (idee.kurzbeschreibung) teile.push(idee.kurzbeschreibung)
  if (idee.zielgruppe) teile.push(`Zielgruppe: ${idee.zielgruppe}`)
  if (idee.massnahmen?.length) teile.push(`Maßnahmen: ${idee.massnahmen.join(', ')}`)
  if (idee.wirkung) teile.push(`Erwartete Wirkung: ${idee.wirkung}`)
  if (idee.laufzeit_monate) teile.push(`Laufzeit: ${idee.laufzeit_monate} Monate`)
  return teile.join('\n').slice(0, PROJEKTIDEE_MAX) || undefined
}

// Ob eine strukturierte Projektidee inhaltlich befüllt ist (mind. ein Feld).
export function hatStrukturierteIdee(idee: AnfrageProjektidee | null | undefined): boolean {
  return !!(idee && (idee.projekttitel || idee.kurzbeschreibung || idee.zielgruppe ||
    idee.massnahmen?.length || idee.wirkung || idee.laufzeit_monate || idee.budget_schaetzung))
}