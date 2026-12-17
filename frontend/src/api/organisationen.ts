import type { AutofillResponse, Organisation, OrganisationCreate, OrganisationUpdate } from '../types'
import apiClient from './client'

export async function fetchOrganisationen(suche?: string): Promise<Organisation[]> {
  const response = await apiClient.get<{ items: Organisation[] }>('/organisationen', {
    params: suche ? { suche } : undefined,
  })
  return response.data.items
}

export async function fetchOrganisation(id: string): Promise<Organisation> {
  const response = await apiClient.get<Organisation>(`/organisationen/${id}`)
  return response.data
}

export async function createOrganisation(data: OrganisationCreate): Promise<Organisation> {
  const response = await apiClient.post<Organisation>('/organisationen', data)
  return response.data
}

export async function updateOrganisation(id: string, data: OrganisationUpdate): Promise<Organisation> {
  const response = await apiClient.patch<Organisation>(`/organisationen/${id}`, data)
  return response.data
}

export async function fetchOrganisationHistory(id: string): Promise<unknown> {
  const response = await apiClient.get(`/organisationen/${id}/history`)
  return response.data
}

export async function autofillOrganisation(
  url: string,
  organisationsId?: string,
): Promise<AutofillResponse> {
  const response = await apiClient.post<AutofillResponse>('/organisationen/autofill', {
    url,
    organisations_id: organisationsId ?? null,
  })
  return response.data
}