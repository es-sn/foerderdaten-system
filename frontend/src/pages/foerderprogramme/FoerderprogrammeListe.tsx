import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import { fetchFoerderprogramme, fetchFoerderprogrammStatistik } from '../../api/foerderprogramme'
import { fetchQuellen } from '../../api/quellen'
import { LoadingSpinner } from '../../components/ui/LoadingSpinner'
import { FristAnzeige } from '../../components/ui/FristAnzeige'
import { PruefalterBadge } from '../../components/ui/PruefalterBadge'
import { BUNDESLAENDER_OPTIONEN, THEMENFELDER_OPTIONEN } from '../../constants/taxonomie'
import type { FoerderprogrammListItem } from '../../types'

const LIMIT = 50

function konfidenzBadge(score: number | null) {
  if (score == null) return null
  const pct = Math.round(score * 100)
  const cls =
    score >= 0.7
      ? 'bg-green-100 text-green-700'
      : score >= 0.5
        ? 'bg-yellow-100 text-yellow-700'
        : 'bg-gray-100 text-gray-500'
  return (
    <span
      className={`inline-flex items-center rounded-full px-2 py-0.5 text-xs font-medium ${cls}`}
      title="Extraktions-Güte der KI — keine Aussage über die Passung zu einer Anfrage."
    >
      {pct} %
    </span>
  )
}

function statusBadge(status: string) {
  const cls =
    status === 'offen'
      ? 'bg-green-100 text-green-700'
      : 'bg-gray-100 text-gray-500'
  return (
    <span className={`inline-flex items-center rounded-full px-2 py-0.5 text-xs font-medium ${cls}`}>
      {status}
    </span>
  )
}

function TagList({ tags, color }: { tags: string[]; color: string }) {
  if (tags.length === 0) return <span className="text-gray-400">—</span>
  const sichtbar = tags.slice(0, 3)
  const rest = tags.length - sichtbar.length
  return (
    <div className="flex flex-wrap gap-1">
      {sichtbar.map((t) => (
        <span
          key={t}
          className={`rounded-full px-1.5 py-0.5 text-xs ${color}`}
        >
          {t}
        </span>
      ))}
      {rest > 0 && (
        <span className="rounded-full bg-gray-50 px-1.5 py-0.5 text-xs text-gray-400">
          +{rest}
        </span>
      )}
    </div>
  )
}

export function FoerderprogrammeListe() {
  const [search, setSearch] = useState('')
  const [debouncedSearch, setDebouncedSearch] = useState('')
  const [antragsstatus, setAntragsstatus] = useState('')
  const [vorfilter, setVorfilter] = useState<string>('')  // '', 'true', 'false'
  const [quelle, setQuelle] = useState('')
  const [themenfeld, setThemenfeld] = useState('')
  const [bundesland, setBundesland] = useState('')
  const [limit, setLimit] = useState(LIMIT)

  // Debounce: Suche erst nach 400 ms abschicken
  useEffect(() => {
    const t = setTimeout(() => setDebouncedSearch(search), 400)
    return () => clearTimeout(t)
  }, [search])

  // Filter-Änderung → zurück auf erste Seite
  useEffect(() => { setLimit(LIMIT) }, [debouncedSearch, antragsstatus, vorfilter, quelle, themenfeld, bundesland])

  const { data: quellen = [] } = useQuery({
    queryKey: ['quellen'],
    queryFn: fetchQuellen,
    staleTime: 5 * 60 * 1000,  // Quellen ändern sich selten
  })

  const { data: statistik } = useQuery({
    queryKey: ['foerderprogramme-statistik'],
    queryFn: fetchFoerderprogrammStatistik,
    staleTime: 5 * 60 * 1000,
  })

  // Chip-Klick: Quelle umschalten (erneuter Klick auf aktive Quelle hebt Filter auf)
  const toggleQuelle = (id: string) =>
    setQuelle((aktuell) => (aktuell === id ? '' : id))

  const { data, isLoading, isError } = useQuery({
    queryKey: ['foerderprogramme', debouncedSearch, antragsstatus, vorfilter, quelle, themenfeld, bundesland, limit],
    queryFn: () =>
      fetchFoerderprogramme({
        q: debouncedSearch || undefined,
        antragsstatus: antragsstatus || undefined,
        vorfilter_relevant:
          vorfilter === 'true' ? true : vorfilter === 'false' ? false : undefined,
        quellen_id: quelle || undefined,
        themenfeld: themenfeld || undefined,
        bundesland: bundesland || undefined,
        limit,
      }),
  })

  const items: FoerderprogrammListItem[] = data?.items ?? []
  const total = data?.total ?? 0

  return (
    <div className="p-6">
      {/* Header */}
      <div className="mb-5 flex items-center justify-between">
        <div>
          <h2 className="text-xl font-semibold text-gray-900">Förderprogramme</h2>
          <p className="text-sm text-gray-500">
            {isLoading ? '…' : `${items.length} von ${total} Programmen`}
          </p>
        </div>
        <Link
          to="/foerderprogramme/neu"
          className="rounded-md bg-blue-600 px-4 py-2 text-sm font-medium text-white hover:bg-blue-700"
        >
          + Programm anlegen
        </Link>
      </div>

      {/* Übersicht nach Quelle — klickbare Chips setzen den Quelle-Filter */}
      {statistik && statistik.nach_quelle.length > 0 && (
        <div className="mb-4 flex flex-wrap gap-2">
          <button
            onClick={() => setQuelle('')}
            className={`rounded-full px-3 py-1 text-xs font-medium transition ${
              quelle === ''
                ? 'bg-blue-600 text-white'
                : 'bg-gray-100 text-gray-600 hover:bg-gray-200'
            }`}
          >
            Alle <span className="opacity-70">({statistik.gesamt})</span>
          </button>
          {statistik.nach_quelle.map((z) => {
            const id = z.quellen_id ?? ''
            const aktiv = quelle === id && id !== ''
            return (
              <button
                key={id || 'ohne-quelle'}
                onClick={() => id && toggleQuelle(id)}
                disabled={!id}
                className={`rounded-full px-3 py-1 text-xs font-medium transition disabled:cursor-default ${
                  aktiv
                    ? 'bg-blue-600 text-white'
                    : 'bg-gray-100 text-gray-600 hover:bg-gray-200 disabled:hover:bg-gray-100'
                }`}
              >
                {z.quelle_name ?? 'Ohne Quelle'} <span className="opacity-70">({z.anzahl})</span>
              </button>
            )
          })}
        </div>
      )}

      {/* Filter-Leiste */}
      <div className="mb-4 flex flex-wrap gap-3">
        <input
          type="search"
          value={search}
          onChange={(e) => setSearch(e.target.value)}
          placeholder="Suche nach Name oder Fördergeber…"
          className="w-72 rounded-md border border-gray-300 px-3 py-1.5 text-sm shadow-sm focus:border-blue-500 focus:outline-none focus:ring-1 focus:ring-blue-500"
        />
        <select
          value={antragsstatus}
          onChange={(e) => setAntragsstatus(e.target.value)}
          className="rounded-md border border-gray-300 px-3 py-1.5 text-sm shadow-sm focus:border-blue-500 focus:outline-none focus:ring-1 focus:ring-blue-500"
        >
          <option value="">Alle Status</option>
          <option value="offen">Offen</option>
          <option value="geschlossen">Geschlossen</option>
        </select>
        <select
          value={vorfilter}
          onChange={(e) => setVorfilter(e.target.value)}
          className="rounded-md border border-gray-300 px-3 py-1.5 text-sm shadow-sm focus:border-blue-500 focus:outline-none focus:ring-1 focus:ring-blue-500"
        >
          <option value="">KI-Filter: Alle</option>
          <option value="true">Relevant (KI)</option>
          <option value="false">Nicht relevant (KI)</option>
        </select>
        <select
          value={quelle}
          onChange={(e) => setQuelle(e.target.value)}
          className="rounded-md border border-gray-300 px-3 py-1.5 text-sm shadow-sm focus:border-blue-500 focus:outline-none focus:ring-1 focus:ring-blue-500"
        >
          <option value="">Alle Quellen</option>
          {quellen.map((qu) => (
            <option key={qu.id} value={qu.id}>{qu.name}</option>
          ))}
        </select>
        <select
          value={themenfeld}
          onChange={(e) => setThemenfeld(e.target.value)}
          className="rounded-md border border-gray-300 px-3 py-1.5 text-sm shadow-sm focus:border-blue-500 focus:outline-none focus:ring-1 focus:ring-blue-500"
        >
          <option value="">Alle Themenfelder</option>
          {THEMENFELDER_OPTIONEN.map((tf) => (
            <option key={tf} value={tf}>{tf}</option>
          ))}
        </select>
        <select
          value={bundesland}
          onChange={(e) => setBundesland(e.target.value)}
          title="Exakter Filter — bundesweite Programme werden nicht mit angezeigt."
          className="rounded-md border border-gray-300 px-3 py-1.5 text-sm shadow-sm focus:border-blue-500 focus:outline-none focus:ring-1 focus:ring-blue-500"
        >
          <option value="">Alle Bundesländer</option>
          {BUNDESLAENDER_OPTIONEN.map((bl) => (
            <option key={bl} value={bl}>{bl}</option>
          ))}
        </select>
      </div>

      {isLoading && <LoadingSpinner />}

      {isError && (
        <div className="rounded-md bg-red-50 p-4 text-sm text-red-700">
          Fehler beim Laden der Förderprogramme.
        </div>
      )}

      {!isLoading && items.length === 0 && (
        <div className="rounded-md border border-dashed border-gray-300 p-8 text-center text-sm text-gray-500">
          Keine Förderprogramme gefunden. Versuche die Filter anzupassen.
        </div>
      )}

      {items.length > 0 && (
        <>
          <div className="overflow-hidden rounded-lg border border-gray-200 bg-white">
            <table className="min-w-full divide-y divide-gray-200">
              <thead className="bg-gray-50">
                <tr>
                  <th className="px-4 py-3 text-left text-xs font-medium uppercase tracking-wide text-gray-500">
                    Name / Fördergeber
                  </th>
                  <th className="px-4 py-3 text-left text-xs font-medium uppercase tracking-wide text-gray-500">
                    Themenfelder
                  </th>
                  <th className="px-4 py-3 text-left text-xs font-medium uppercase tracking-wide text-gray-500">
                    Region
                  </th>
                  <th className="px-4 py-3 text-left text-xs font-medium uppercase tracking-wide text-gray-500">
                    Quelle
                  </th>
                  <th className="px-4 py-3 text-left text-xs font-medium uppercase tracking-wide text-gray-500">
                    Frist
                  </th>
                  <th className="px-4 py-3 text-left text-xs font-medium uppercase tracking-wide text-gray-500">
                    Status
                  </th>
                  <th
                    className="px-4 py-3 text-left text-xs font-medium uppercase tracking-wide text-gray-500"
                    title="Wann der Datensatz zuletzt an der Quelle abgerufen bzw. vom Fachbereich geprüft wurde (D-14)."
                  >
                    Aktualität
                  </th>
                  <th
                    className="px-4 py-3 text-left text-xs font-medium uppercase tracking-wide text-gray-500"
                    title="Vollständigkeit der automatischen KI-Datenextraktion — sagt nichts über die Passung zu einer Anfrage."
                  >
                    Extraktions-Güte
                  </th>
                </tr>
              </thead>
              <tbody className="divide-y divide-gray-200">
                {items.map((p) => (
                  <tr key={p.id} className="hover:bg-gray-50">
                    <td className="px-4 py-3">
                      <Link
                        to={`/foerderprogramme/${p.id}`}
                        className="text-sm font-medium text-blue-600 hover:underline"
                      >
                        {p.name}
                      </Link>
                      {p.manuell_gepflegt && (
                        <span
                          className="ml-2 inline-flex items-center rounded-full bg-indigo-100 px-1.5 py-0.5 text-xs font-medium text-indigo-700"
                          title="Manuell durch eine Beraterin eingepflegt."
                        >
                          ✎ manuell
                        </span>
                      )}
                      <p className="mt-0.5 text-xs text-gray-400">{p.foerdergeber}</p>
                    </td>
                    <td className="px-4 py-3">
                      <TagList tags={p.themenfelder} color="bg-blue-50 text-blue-700" />
                    </td>
                    <td className="px-4 py-3">
                      <TagList tags={p.region} color="bg-gray-100 text-gray-600" />
                    </td>
                    <td className="px-4 py-3 text-sm text-gray-600">
                      {p.quelle_name ?? <span className="text-gray-400">—</span>}
                    </td>
                    <td className="px-4 py-3 text-sm text-gray-600">
                      <FristAnzeige frist={p.frist} />
                    </td>
                    <td className="px-4 py-3">
                      {statusBadge(p.antragsstatus)}
                    </td>
                    <td className="px-4 py-3 text-xs">
                      <PruefalterBadge
                        zuletztGeprueft={p.zuletzt_geprueft}
                        manuellGepflegt={p.manuell_gepflegt}
                        schlicht
                      />
                    </td>
                    <td className="px-4 py-3">
                      {konfidenzBadge(p.konfidenz_score)}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          {/* Mehr laden */}
          {items.length < total && (
            <div className="mt-4 text-center">
              <button
                onClick={() => setLimit((l) => l + LIMIT)}
                className="rounded-md border border-gray-300 px-4 py-2 text-sm text-gray-600 hover:bg-gray-50"
              >
                Weitere {Math.min(LIMIT, total - items.length)} laden ({items.length} von {total})
              </button>
            </div>
          )}
        </>
      )}
    </div>
  )
}