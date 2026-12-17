import type { FeedbackBewertung, MatchingFeedback, MatchingTreffer } from '../types'
import apiClient from './client'

/** Lädt das Relevanz-Feedback der aktuellen Beraterin für ein Suchprofil. */
export async function fetchFeedback(suchprofil_id: string): Promise<MatchingFeedback[]> {
  const response = await apiClient.get<MatchingFeedback[]>('/matching/feedback', {
    params: { suchprofil_id },
  })
  return response.data
}

/** Setzt/aktualisiert die Bewertung — Score-Snapshot des Treffers wird mitgeschickt. */
export async function setFeedback(
  suchprofil_id: string,
  treffer: MatchingTreffer,
  bewertung: FeedbackBewertung,
): Promise<MatchingFeedback> {
  const response = await apiClient.post<MatchingFeedback>('/matching/feedback', {
    suchprofil_id,
    foerderprogramm_id: treffer.foerderprogramm_id,
    bewertung,
    tag_score: treffer.tag_score,
    vektor_score: treffer.vektor_score,
    ki_score: treffer.ki_score,
    gesamt_score: treffer.gesamt_score,
  })
  return response.data
}

/** Zieht das Feedback zurück (Toggle aus). */
export async function removeFeedback(
  suchprofil_id: string,
  foerderprogramm_id: string,
): Promise<void> {
  await apiClient.delete('/matching/feedback', {
    params: { suchprofil_id, foerderprogramm_id },
  })
}