import { Link, useNavigate, useParams } from 'react-router-dom'
import { useForm, Controller } from 'react-hook-form'
import { z } from 'zod'
import { zodResolver } from '@hookform/resolvers/zod'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { fetchAnfrage, updateAnfrage } from '../../api/anfragen'
import { fetchOrganisationen } from '../../api/organisationen'
import { LoadingSpinner } from '../../components/ui/LoadingSpinner'
import { ProjektideeFelder } from '../../components/projektidee/ProjektideeFelder'
import { ANTRAGSTELLER_TYP_OPTIONEN, FOERDERARTEN_OPTIONEN } from '../../constants/taxonomie'
import { hatStrukturierteIdee, lesbareIdee, PROJEKTIDEE_MAX } from '../../utils/projektidee'
import type { AnfrageProjektidee } from '../../types'

function toggleItem(current: string[], value: string): string[] {
  return current.includes(value)
    ? current.filter((v) => v !== value)
    : [...current, value]
}

// F-03: strukturierte, geschärfte Projektidee — dieselben 7 Felder wie anfragen.projektidee (JSONB).
// Längen erzwingt die Editor-Komponente per maxLength; hier nur Typprüfung.
const projektideeSchema = z.object({
  projekttitel:      z.string().optional(),
  kurzbeschreibung:  z.string().optional(),
  zielgruppe:        z.string().optional(),
  massnahmen:        z.array(z.string()).optional(),
  wirkung:           z.string().optional(),
  laufzeit_monate:   z.number().optional(),
  budget_schaetzung: z.number().optional(),
})

const schema = z.object({
  organisations_id:     z.string().uuid().optional().or(z.literal('').transform(() => undefined)),
  antragsteller_typ:    z.enum(['organisation', 'ehrenamtlich', 'initiative']),
  anliegen_freitext:    z.string().min(10, 'Bitte mindestens 10 Zeichen eingeben').max(2000, 'Maximal 2.000 Zeichen'),
  projektidee_freitext: z.string().max(PROJEKTIDEE_MAX, 'Maximal 5.000 Zeichen').optional(),
  projektidee:          projektideeSchema.optional(),
  foerderart_wunsch:    z.array(z.string()),
  gewuenschter_betrag:  z.number().positive().optional(),
  notizen:              z.string().optional(),
})
type FormData = z.infer<typeof schema>

export function AnfrageEdit() {
  const { id } = useParams<{ id: string }>()

  const { data: anfrage, isLoading, isError } = useQuery({
    queryKey: ['anfrage', id],
    queryFn: () => fetchAnfrage(id!),
    enabled: !!id,
  })

  const { data: organisationen = [] } = useQuery({
    queryKey: ['organisationen'],
    queryFn: () => fetchOrganisationen(),
  })

  if (isLoading) return <LoadingSpinner />
  if (isError || !anfrage) return (
    <div className="p-6 text-sm text-red-600">Anfrage nicht gefunden.</div>
  )

  return <AnfrageEditForm anfrage={anfrage} id={id!} organisationen={organisationen} />
}

function AnfrageEditForm({
  anfrage,
  id,
  organisationen,
}: {
  anfrage: ReturnType<typeof fetchAnfrage> extends Promise<infer T> ? T : never
  id: string
  organisationen: { id: string; name: string; rechtsform: string; region: string }[]
}) {
  const navigate = useNavigate()
  const queryClient = useQueryClient()

  // Wenn die Anfrage bereits eine strukturierte Idee hat, ist das Freitext-Feld redundant (nur ein
  // gekürzter Spiegel) → im Formular ausblenden, damit nichts doppelt und divergent gepflegt wird.
  const hatStruktur = hatStrukturierteIdee(anfrage.projektidee)

  const { register, control, handleSubmit, formState: { errors } } = useForm<FormData>({
    resolver: zodResolver(schema),
    defaultValues: {
      organisations_id:     anfrage.organisations_id ?? '',
      antragsteller_typ:    anfrage.antragsteller_typ,
      anliegen_freitext:    anfrage.anliegen_freitext,
      projektidee_freitext: anfrage.projektidee_freitext ?? '',
      projektidee: {
        projekttitel:      anfrage.projektidee?.projekttitel ?? '',
        kurzbeschreibung:  anfrage.projektidee?.kurzbeschreibung ?? '',
        zielgruppe:        anfrage.projektidee?.zielgruppe ?? '',
        massnahmen:        anfrage.projektidee?.massnahmen ?? [],
        wirkung:           anfrage.projektidee?.wirkung ?? '',
        laufzeit_monate:   anfrage.projektidee?.laufzeit_monate ?? undefined,
        budget_schaetzung: anfrage.projektidee?.budget_schaetzung ?? undefined,
      },
      foerderart_wunsch:    anfrage.foerderart_wunsch ?? [],
      gewuenschter_betrag:  anfrage.gewuenschter_betrag ? Number(anfrage.gewuenschter_betrag) : undefined,
      notizen:              anfrage.notizen ?? '',
    },
  })

  const mutation = useMutation({
    mutationFn: (data: FormData) => {
      // Strukturierte Projektidee nur senden, wenn mind. ein Feld befüllt ist — sonst unangetastet
      // lassen (PATCH mit exclude_none). Leere Maßnahmen werden verworfen.
      const pi = data.projektidee
      const massnahmen = (pi?.massnahmen ?? []).map((m) => m.trim()).filter(Boolean)
      const hatIdee = !!(pi && (pi.projekttitel || pi.kurzbeschreibung || pi.zielgruppe ||
        massnahmen.length || pi.wirkung || pi.laufzeit_monate || pi.budget_schaetzung))
      const projektideePayload: AnfrageProjektidee | undefined = hatIdee
        ? {
            projekttitel:      pi!.projekttitel || undefined,
            kurzbeschreibung:  pi!.kurzbeschreibung || undefined,
            zielgruppe:        pi!.zielgruppe || undefined,
            massnahmen,
            wirkung:           pi!.wirkung || undefined,
            laufzeit_monate:   pi!.laufzeit_monate,
            budget_schaetzung: pi!.budget_schaetzung,
          }
        : undefined
      return updateAnfrage(id, {
        organisations_id:     data.organisations_id ?? null,
        antragsteller_typ:    data.antragsteller_typ,
        anliegen_freitext:    data.anliegen_freitext,
        // Bei Struktur spiegelt der Freitext automatisch die Struktur (Fallback bleibt konsistent,
        // Feld ist ausgeblendet); ohne Struktur bleibt der manuell gepflegte Freitext erhalten.
        projektidee_freitext: projektideePayload ? lesbareIdee(projektideePayload) : (data.projektidee_freitext || undefined),
        projektidee:          projektideePayload,
        foerderart_wunsch:    data.foerderart_wunsch,
        gewuenschter_betrag:  data.gewuenschter_betrag,
        notizen:              data.notizen || undefined,
      })
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['anfrage', id] })
      queryClient.invalidateQueries({ queryKey: ['anfragen'] })
      navigate(`/anfragen/${id}`)
    },
  })

  return (
    <div className="p-6 max-w-2xl">
      {/* Breadcrumb */}
      <div className="mb-4 text-sm text-gray-500">
        <Link to="/anfragen" className="hover:underline">Anfragen</Link>
        <span className="mx-2">›</span>
        <Link to={`/anfragen/${id}`} className="hover:underline">Detail</Link>
        <span className="mx-2">›</span>
        <span>Bearbeiten</span>
      </div>

      <h2 className="mb-6 text-xl font-semibold text-gray-900">Anfrage bearbeiten</h2>

      <form onSubmit={handleSubmit((d) => mutation.mutate(d))} className="space-y-5 rounded-lg border border-gray-200 bg-white p-6">

        {/* Organisation */}
        <div>
          <div className="mb-1 flex items-center justify-between">
            <label className="text-sm font-medium text-gray-700">Organisation</label>
            <Link to="/organisationen/neu" className="text-xs text-blue-600 hover:underline">
              + Neue Organisation anlegen
            </Link>
          </div>
          <select
            {...register('organisations_id')}
            className="w-full rounded-md border border-gray-300 px-3 py-2 text-sm focus:border-blue-500 focus:outline-none focus:ring-1 focus:ring-blue-500"
          >
            <option value="">— Noch nicht bekannt / später verknüpfen —</option>
            {organisationen.map((org) => (
              <option key={org.id} value={org.id}>
                {org.name} ({org.rechtsform.replace('_', '.')}) · {org.region}
              </option>
            ))}
          </select>
        </div>

        {/* Antragsteller-Typ (B-09) */}
        <div>
          <label className="mb-2 block text-sm font-medium text-gray-700">Antragsteller-Typ</label>
          <Controller
            name="antragsteller_typ"
            control={control}
            render={({ field }) => (
              <div className="space-y-2">
                {ANTRAGSTELLER_TYP_OPTIONEN.map((opt) => (
                  <label
                    key={opt.wert}
                    className={`flex cursor-pointer items-start gap-2 rounded-md border px-3 py-2 text-sm ${
                      field.value === opt.wert
                        ? 'border-blue-500 bg-blue-50'
                        : 'border-gray-300 hover:bg-gray-50'
                    }`}
                  >
                    <input
                      type="radio"
                      className="mt-0.5"
                      checked={field.value === opt.wert}
                      onChange={() => field.onChange(opt.wert)}
                    />
                    <span>
                      <span className="font-medium text-gray-800">{opt.label}</span>
                      <span className="block text-xs text-gray-500">{opt.hinweis}</span>
                    </span>
                  </label>
                ))}
              </div>
            )}
          />
        </div>

        {/* Anliegen */}
        <div>
          <label className="mb-1 block text-sm font-medium text-gray-700">
            Anliegen <span className="text-red-500">*</span>
            <span className="ml-1 text-xs font-normal text-gray-400">(max. 2.000 Zeichen)</span>
          </label>
          <textarea
            rows={4}
            {...register('anliegen_freitext')}
            placeholder="Situation und Bedarf des Vereins — warum wendet er sich an uns? z. B. 'Kleiner Sportverein, Heizung im Vereinsheim defekt, sucht Finanzierung.'"
            className="w-full rounded-md border border-gray-300 px-3 py-2 text-sm focus:border-blue-500 focus:outline-none focus:ring-1 focus:ring-blue-500"
          />
          <p className="mt-1 text-xs text-gray-400">Der Bedarf, noch nicht die fertige Projektidee — die kommt ins Feld darunter.</p>
          {errors.anliegen_freitext && (
            <p className="mt-1 text-xs text-red-600">{errors.anliegen_freitext.message}</p>
          )}
        </div>

        {/* Projektidee (Freitext) — nur ohne strukturierte Idee; sonst redundant (gekürzter Spiegel) */}
        {!hatStruktur && (
          <div>
            <label className="mb-1 block text-sm font-medium text-gray-700">
              Projektidee
              <span className="ml-1 text-xs font-normal text-gray-400">(grobe Skizze — max. 5.000 Zeichen)</span>
            </label>
            <textarea
              rows={3}
              {...register('projektidee_freitext')}
              placeholder="Das konkrete Vorhaben, das gefördert werden soll — grober Impuls genügt, z. B. 'Jugendliche für Demokratie begeistern.'"
              className="w-full rounded-md border border-gray-300 px-3 py-2 text-sm focus:border-blue-500 focus:outline-none focus:ring-1 focus:ring-blue-500"
            />
            {errors.projektidee_freitext && (
              <p className="mt-1 text-xs text-red-600">{errors.projektidee_freitext.message}</p>
            )}
          </div>
        )}

        {/* Geschärfte Projektidee — strukturierte Felder (F-03) */}
        <div className="rounded-lg border border-purple-200 bg-purple-50/40 p-4">
          <div className="mb-1 flex items-center gap-2">
            <h3 className="text-sm font-semibold text-gray-800">Projektidee — strukturiert</h3>
            <span className="rounded-full bg-purple-100 px-2 py-0.5 text-xs font-medium text-purple-700">✨ geschärft</span>
          </div>
          <p className="mb-3 text-xs text-gray-500">
            {hatStruktur
              ? 'Maßgebliche Fassung der Projektidee — sie ersetzt das Freitextfeld und speist die Suchprofil-Ableitung.'
              : 'Diese Felder speisen die Suchprofil-Ableitung. Leer lassen, wenn nicht genutzt.'}
          </p>

          <Controller
            name="projektidee"
            control={control}
            render={({ field }) => (
              <ProjektideeFelder wert={field.value ?? {}} onChange={field.onChange} />
            )}
          />
        </div>

        {/* Förderarten */}
        <div>
          <label className="mb-2 block text-sm font-medium text-gray-700">
            Gewünschte Förderart
            <span className="ml-1 text-xs font-normal text-gray-400">(optional, Mehrfachauswahl)</span>
          </label>
          <Controller
            name="foerderart_wunsch"
            control={control}
            render={({ field }) => (
              <div className="flex flex-wrap gap-2">
                {FOERDERARTEN_OPTIONEN.map((art) => (
                  <button
                    key={art}
                    type="button"
                    onClick={() => field.onChange(toggleItem(field.value ?? [], art))}
                    className={`rounded-full px-3 py-1 text-xs font-medium transition-colors ${
                      (field.value ?? []).includes(art)
                        ? 'bg-green-600 text-white'
                        : 'bg-gray-100 text-gray-700 hover:bg-gray-200'
                    }`}
                  >
                    {art}
                  </button>
                ))}
              </div>
            )}
          />
        </div>

        {/* Betrag */}
        <div>
          <label className="mb-1 block text-sm font-medium text-gray-700">Gewünschter Förderbetrag (€)</label>
          <input
            type="number"
            {...register('gewuenschter_betrag', { setValueAs: (v) => v === '' ? undefined : Number(v) })}
            placeholder="z. B. 5000"
            className="w-full rounded-md border border-gray-300 px-3 py-2 text-sm focus:border-blue-500 focus:outline-none focus:ring-1 focus:ring-blue-500"
          />
          {errors.gewuenschter_betrag && (
            <p className="mt-1 text-xs text-red-600">{errors.gewuenschter_betrag.message}</p>
          )}
        </div>

        {/* Notizen */}
        <div>
          <label className="mb-1 block text-sm font-medium text-gray-700">Interne Notizen</label>
          <textarea
            rows={2}
            {...register('notizen')}
            placeholder="Interne Notizen (optional)…"
            className="w-full rounded-md border border-gray-300 px-3 py-2 text-sm focus:border-blue-500 focus:outline-none focus:ring-1 focus:ring-blue-500"
          />
        </div>

        {mutation.isError && (
          <p className="rounded-md bg-red-50 px-3 py-2 text-sm text-red-700">
            Fehler beim Speichern. Bitte erneut versuchen.
          </p>
        )}

        <div className="flex gap-3">
          <button
            type="submit"
            disabled={mutation.isPending}
            className="rounded-md bg-blue-600 px-4 py-2 text-sm font-medium text-white hover:bg-blue-700 disabled:opacity-50"
          >
            {mutation.isPending ? 'Wird gespeichert…' : 'Änderungen speichern'}
          </button>
          <button
            type="button"
            onClick={() => navigate(`/anfragen/${id}`)}
            className="rounded-md border border-gray-300 px-4 py-2 text-sm text-gray-700 hover:bg-gray-50"
          >
            Abbrechen
          </button>
        </div>
      </form>
    </div>
  )
}