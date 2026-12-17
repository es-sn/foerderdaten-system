import type {
  DublettenCheckResponse,
  Foerderprogramm,
  FoerderprogrammAutofillResponse,
  FoerderprogrammCreate,
  FoerderprogrammListResponse,
  FoerderprogrammStatistik,
  FoerderprogrammUpdate,
} from '../types'
import apiClient from './client'

export interface FoerderprogrammFilter {
  q?: string
  antragsstatus?: string
  vorfilter_relevant?: boolean
  quellen_id?: string
  themenfeld?: string
  bundesland?: string
  skip?: number
  limit?: number
}

export async function fetchFoerderprogramme(
  filter: FoerderprogrammFilter = {},
): Promise<FoerderprogrammListResponse> {
  const params: Record<string, string | number | boolean> = {}
  if (filter.q)                           params.q = filter.q
  if (filter.antragsstatus)               params.antragsstatus = filter.antragsstatus
  if (filter.vorfilter_relevant != null)  params.vorfilter_relevant = filter.vorfilter_relevant
  if (filter.quellen_id)                  params.quellen_id = filter.quellen_id
  if (filter.themenfeld)                  params.themenfeld = filter.themenfeld
  if (filter.bundesland)                  params.bundesland = filter.bundesland
  if (filter.skip != null)                params.skip = filter.skip
  if (filter.limit != null)               params.limit = filter.limit

  const response = await apiClient.get<FoerderprogrammListResponse>('/foerderprogramme', { params })
  return response.data
}

export async function fetchFoerderprogramm(id: string): Promise<Foerderprogramm> {
  const response = await apiClient.get<Foerderprogramm>(`/foerderprogramme/${id}`)
  return response.data
}

export async function fetchFoerderprogrammStatistik(): Promise<FoerderprogrammStatistik> {
  const response = await apiClient.get<FoerderprogrammStatistik>('/foerderprogramme/statistik')
  return response.data
}

// E-03/AP-27: Kuratierte Programm-Direkteingabe
export async function autofillFoerderprogramm(url: string): Promise<FoerderprogrammAutofillResponse> {
  const response = await apiClient.post<FoerderprogrammAutofillResponse>('/foerderprogramme/autofill', { url })
  return response.data
}

export async function dublettenCheck(
  name: string,
  beschreibung?: string | null,
): Promise<DublettenCheckResponse> {
  const response = await apiClient.post<DublettenCheckResponse>('/foerderprogramme/dubletten-check', {
    name,
    beschreibung: beschreibung ?? null,
  })
  return response.data
}

export async function createFoerderprogramm(data: FoerderprogrammCreate): Promise<Foerderprogramm> {
  const response = await apiClient.post<Foerderprogramm>('/foerderprogramme', data)
  return response.data
}

export async function updateFoerderprogramm(
  id: string,
  data: FoerderprogrammUpdate,
): Promise<Foerderprogramm> {
  const response = await apiClient.patch<Foerderprogramm>(`/foerderprogramme/${id}`, data)
  return response.data
}