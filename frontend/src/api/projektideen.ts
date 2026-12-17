import type { ProjektideeSchaerfenResponse } from '../types'
import apiClient from './client'

export async function schaerfeProjektidee(freitext: string): Promise<ProjektideeSchaerfenResponse> {
  const response = await apiClient.post<ProjektideeSchaerfenResponse>('/projektideen/schaerfen', { freitext })
  return response.data
}
