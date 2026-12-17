import type { Quelle } from '../types'
import apiClient from './client'

export async function fetchQuellen(): Promise<Quelle[]> {
  const response = await apiClient.get<Quelle[]>('/quellen')
  return response.data
}