import type { MerklisteEintrag } from '../types'
import apiClient from './client'

export async function fetchMerkliste(anfrage_id: string): Promise<MerklisteEintrag[]> {
  const response = await apiClient.get<MerklisteEintrag[]>('/merkliste', { params: { anfrage_id } })
  return response.data
}

export async function addToMerkliste(data: {
  anfrage_id: string
  foerderprogramm_id: string
  notiz?: string
}): Promise<MerklisteEintrag> {
  const response = await apiClient.post<MerklisteEintrag>('/merkliste', data)
  return response.data
}

export async function removeFromMerkliste(eintrag_id: string): Promise<void> {
  await apiClient.delete(`/merkliste/${eintrag_id}`)
}