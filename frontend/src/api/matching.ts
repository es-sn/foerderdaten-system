import type { MatchingFortschritt, MatchingResponse } from '../types'
import apiClient from './client'

/**
 * Führt das Matching aus. `ki_reranking=false` überspringt Stufe 4 (F-05 Teil b):
 * Antwort < 100 ms statt rund 15 s und ohne Claude-Kosten, dafür bis zu 50 Treffer
 * statt 20 und ohne KI-Begründung.
 */
export async function runMatching(
  suchprofil_id: string,
  ki_reranking = true,
): Promise<MatchingResponse> {
  const response = await apiClient.post<MatchingResponse>('/matching', {
    suchprofil_id,
    ki_reranking,
  })
  return response.data
}

/** Stand eines laufenden Matchings; null, wenn gerade keines läuft. */
export async function fetchMatchingFortschritt(
  suchprofil_id: string,
): Promise<MatchingFortschritt | null> {
  const response = await apiClient.get<MatchingFortschritt | null>('/matching/fortschritt', {
    params: { suchprofil_id },
  })
  return response.data
}

/** Lädt das zuletzt gespeicherte Matching-Ergebnis. Gibt null zurück wenn noch keines existiert. */
export async function fetchLastMatching(suchprofil_id: string): Promise<MatchingResponse | null> {
  const response = await apiClient.get<MatchingResponse | null>('/matching/last', {
    params: { suchprofil_id },
  })
  return response.data
}