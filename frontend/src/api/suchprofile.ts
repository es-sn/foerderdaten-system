import type { Suchprofil, SuchprofilAbleitenResponse, SuchprofilCreate, SuchprofilUpdate } from '../types'
import apiClient from './client'

export async function fetchSuchprofile(params?: {
  anfrage_id?: string
  organisations_id?: string
}): Promise<Suchprofil[]> {
  const response = await apiClient.get<{ items: Suchprofil[] }>('/suchprofile', { params })
  return response.data.items
}

export async function fetchSuchprofil(id: string): Promise<Suchprofil> {
  const response = await apiClient.get<Suchprofil>(`/suchprofile/${id}`)
  return response.data
}

export async function createSuchprofil(data: SuchprofilCreate): Promise<Suchprofil> {
  const response = await apiClient.post<Suchprofil>('/suchprofile', data)
  return response.data
}

export async function updateSuchprofil(id: string, data: SuchprofilUpdate): Promise<Suchprofil> {
  const response = await apiClient.patch<Suchprofil>(`/suchprofile/${id}`, data)
  return response.data
}

export async function deleteSuchprofil(id: string): Promise<void> {
  await apiClient.delete(`/suchprofile/${id}`)
}

export async function ableiteSuchprofil(anfrage_id: string): Promise<SuchprofilAbleitenResponse> {
  const response = await apiClient.post<SuchprofilAbleitenResponse>('/suchprofile/ableiten', { anfrage_id })
  return response.data
}