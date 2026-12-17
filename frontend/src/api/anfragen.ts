import type { Anfrage, AnfrageCreate, AnfrageListResponse, AnfrageUpdate } from '../types'
import apiClient from './client'

export async function fetchAnfragen(params?: {
  status?: string
  beraterin_id?: string
  skip?: number
  limit?: number
}): Promise<AnfrageListResponse> {
  const response = await apiClient.get<AnfrageListResponse>('/anfragen', { params })
  return response.data
}

export async function fetchAnfrage(id: string): Promise<Anfrage> {
  const response = await apiClient.get<Anfrage>(`/anfragen/${id}`)
  return response.data
}

export async function createAnfrage(data: AnfrageCreate): Promise<Anfrage> {
  const response = await apiClient.post<Anfrage>('/anfragen', data)
  return response.data
}

export async function updateAnfrage(id: string, data: AnfrageUpdate): Promise<Anfrage> {
  const response = await apiClient.patch<Anfrage>(`/anfragen/${id}`, data)
  return response.data
}

export async function kiVorqualifizierung(id: string): Promise<Anfrage> {
  const response = await apiClient.post<Anfrage>(`/anfragen/${id}/ki-vorqualifizierung`)
  return response.data
}