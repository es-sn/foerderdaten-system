import type { EignungspruefungResponse } from '../types'
import apiClient from './client'

export async function pruefeEignung(
  anfrage_id: string,
  programm_ids: string[],
): Promise<EignungspruefungResponse> {
  const response = await apiClient.post<EignungspruefungResponse>('/eignungspruefung', {
    anfrage_id,
    programm_ids,
  })
  return response.data
}

export interface EignungspruefungPdfAnfrage {
  anfrage_anliegen?: string | null
  anfrage_projektidee?: string | null
  anfrage_betrag?: string | null  // Decimal kommt als string aus JSON
  anfrage_foerderarten?: string[] | null
  anfrage_datum?: string | null   // ISO-Datetime aus created_at
}

/** A-12 Teil 2: Für wen der Bericht geschrieben ist — steuert Anrede, Hinweise und Fußzeile. */
export type PdfAdressat = 'intern' | 'organisation'

export async function downloadEignungspruefungPdf(
  organisations_name: string,
  ergebnisse: import('../types').ProgrammEignung[],
  dateiname: string,
  anfrage?: EignungspruefungPdfAnfrage | null,
  adressat: PdfAdressat = 'intern',
  anfrage_id?: string | null,
): Promise<void> {
  const body = {
    organisations_name,
    ergebnisse,
    adressat,
    anfrage_id: anfrage_id ?? null,
    anfrage_anliegen: anfrage?.anfrage_anliegen ?? null,
    anfrage_projektidee: anfrage?.anfrage_projektidee ?? null,
    anfrage_betrag: anfrage?.anfrage_betrag ? parseFloat(anfrage.anfrage_betrag) : null,
    anfrage_foerderarten: anfrage?.anfrage_foerderarten ?? null,
    anfrage_datum: anfrage?.anfrage_datum ?? null,
  }
  const response = await apiClient.post('/eignungspruefung/pdf', body, {
    responseType: 'blob',
  })
  const url = window.URL.createObjectURL(new Blob([response.data], { type: 'application/pdf' }))
  const link = document.createElement('a')
  link.href = url
  link.download = dateiname
  link.click()
  window.URL.revokeObjectURL(url)
}