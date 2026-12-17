import { Link, useParams } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import { fetchFoerderprogramm } from '../../api/foerderprogramme'
import { LoadingSpinner } from '../../components/ui/LoadingSpinner'
import { Begleitdokumente } from '../../components/ui/Begleitdokumente'
import { FristAnzeige } from '../../components/ui/FristAnzeige'
import { PruefalterBadge } from '../../components/ui/PruefalterBadge'

function KonfidenzBadge({ score }: { score: number | null }) {
  if (score == null) return <span className="text-sm text-gray-400">—</span>
  const pct = Math.round(score * 100)
  const cls =
    score >= 0.7
      ? 'bg-green-100 text-green-700'
      : score >= 0.5
        ? 'bg-yellow-100 text-yellow-700'
        : 'bg-red-50 text-red-600'
  return (
    <span
      className={`inline-flex items-center rounded-full px-2.5 py-1 text-sm font-semibold ${cls}`}
      title="Vollständigkeit der automatischen KI-Datenextraktion — keine Aussage über die Passung zu einer Anfrage."
    >
      {pct} % Extraktion
    </span>
  )
}

function StatusBadge({ status }: { status: string }) {
  const cls =
    status === 'offen'
      ? 'bg-green-100 text-green-700'
      : 'bg-gray-100 text-gray-500'
  return (
    <span className={`inline-flex items-center rounded-full px-2.5 py-1 text-sm font-medium ${cls}`}>
      {status}
    </span>
  )
}

function TagCloud({ tags, color }: { tags: string[]; color: string }) {
  if (tags.length === 0) return <span className="text-sm text-gray-400">—</span>
  return (
    <div className="flex flex-wrap gap-1.5">
      {tags.map((t) => (
        <span key={t} className={`rounded-full px-2.5 py-0.5 text-xs font-medium ${color}`}>
          {t}
        </span>
      ))}
    </div>
  )
}

function formatBetrag(min: string | null, max: string | null): string {
  if (!min && !max) return '—'
  const minStr = min ? Number(min).toLocaleString('de-DE') + ' €' : 'offen'
  const maxStr = max ? Number(max).toLocaleString('de-DE') + ' €' : 'offen'
  if (!min) return `bis ${maxStr}`
  if (!max) return `ab ${minStr}`
  return `${minStr} – ${maxStr}`
}

// A-05: 3-Zustands-Anzeige. null = unbekannt (Normalfall) → dezentes „keine Angabe".
function formatEigenanteil(erforderlich: boolean | null, quote: string | null): string {
  if (erforderlich === null) return 'keine Angabe'
  if (erforderlich === false) return 'nein (Vollfinanzierung)'
  return quote ? `ja, ca. ${Number(quote).toLocaleString('de-DE')} %` : 'ja'
}

export function FoerderprogrammDetail() {
  const { id } = useParams<{ id: string }>()

  const { data: p, isLoading, isError } = useQuery({
    queryKey: ['foerderprogramm', id],
    queryFn: () => fetchFoerderprogramm(id!),
    enabled: !!id,
  })

  if (isLoading) return <LoadingSpinner />
  if (isError || !p) return (
    <div className="p-6 text-sm text-red-600">Förderprogramm nicht gefunden.</div>
  )

  // Nur kuratierte Programme führen die Antragsseite; Crawler-Datensätze haben den Schlüssel nicht.
  const antragsseite =
    typeof p.begleitdokumente?.antragsseite === 'string' ? p.begleitdokumente.antragsseite : null

  return (
    <div className="p-6 max-w-3xl">
      {/* Breadcrumb */}
      <div className="mb-4 text-sm text-gray-500">
        <Link to="/foerderprogramme" className="hover:underline">Förderprogramme</Link>
        <span className="mx-2">›</span>
        <span className="text-gray-700">{p.name}</span>
      </div>

      <div className="space-y-4">

        {/* ── Kopf ── */}
        <div className="rounded-lg border border-gray-200 bg-white p-5">
          <div className="flex items-start justify-between gap-4">
            <div className="min-w-0">
              <h2 className="text-lg font-semibold text-gray-900 leading-snug">{p.name}</h2>
              <p className="mt-0.5 text-sm text-gray-500">{p.foerdergeber}</p>
            </div>
            <div className="flex shrink-0 flex-wrap items-center gap-2">
              {p.manuell_gepflegt && (
                <span
                  className="inline-flex items-center rounded-full bg-indigo-100 px-2.5 py-1 text-xs font-medium text-indigo-700"
                  title="Von einer Beraterin manuell eingepflegt — wird nicht vom Crawler überschrieben."
                >
                  ✎ Manuell gepflegt
                </span>
              )}
              <StatusBadge status={p.antragsstatus} />
              <KonfidenzBadge score={p.konfidenz_score} />
              {p.manuell_gepflegt && (
                <Link
                  to={`/foerderprogramme/${p.id}/bearbeiten`}
                  className="rounded-md border border-blue-300 px-3 py-1 text-sm text-blue-600 hover:bg-blue-50"
                >
                  Bearbeiten
                </Link>
              )}
            </div>
          </div>
          {/* Bei gecrawlten Programmen setzt der Crawler das Datum (D-14): Abruf, keine Prüfung.
              Ohne Datum ist die Anzeige erst recht nötig — dann fehlt der Datensatz an der Quelle. */}
          <p className="mt-2 flex items-center gap-2 text-xs text-gray-400">
            {p.zuletzt_geprueft && (
              <span>
                {p.manuell_gepflegt ? 'Zuletzt geprüft' : 'Zuletzt von der Quelle abgerufen'}:{' '}
                {new Date(p.zuletzt_geprueft).toLocaleDateString('de-DE')}
              </span>
            )}
            <PruefalterBadge zuletztGeprueft={p.zuletzt_geprueft} manuellGepflegt={p.manuell_gepflegt} />
          </p>

          {/* Bei kuratierten Programmen ist quellen_url der Richtlinientext — für die Beratung
              zählt die Antragsseite der Bewilligungsstelle, darum steht sie vorn (D-21). */}
          {(antragsseite || p.quellen_url) && (
            <div className="mt-4 flex flex-wrap items-center gap-2">
              {antragsseite && (
                <a
                  href={antragsseite}
                  target="_blank"
                  rel="noreferrer"
                  className="inline-flex items-center gap-1 rounded-md border border-blue-300 px-3 py-1.5 text-sm text-blue-600 hover:bg-blue-50"
                >
                  Zum Antrag →
                </a>
              )}
              {p.quellen_url && (
                <a
                  href={p.quellen_url}
                  target="_blank"
                  rel="noreferrer"
                  className={
                    antragsseite
                      ? 'inline-flex items-center gap-1 rounded-md border border-gray-300 px-3 py-1.5 text-sm text-gray-600 hover:bg-gray-50'
                      : 'inline-flex items-center gap-1 rounded-md border border-blue-300 px-3 py-1.5 text-sm text-blue-600 hover:bg-blue-50'
                  }
                >
                  {antragsseite ? 'Richtlinientext →' : 'Zum Förderprogramm →'}
                </a>
              )}
              {!p.url_aktiv && (
                <span className="text-xs text-red-500">⚠ URL zuletzt inaktiv</span>
              )}
            </div>
          )}
        </div>

        {/* ── Kerninfos ── */}
        <div className="rounded-lg border border-gray-200 bg-white p-5">
          <h3 className="mb-3 text-base font-semibold text-gray-900">Kenndaten</h3>
          <dl className="grid grid-cols-2 gap-x-6 gap-y-3 text-sm sm:grid-cols-3">
            <div>
              <dt className="text-xs text-gray-400 uppercase tracking-wide">Förderbetrag</dt>
              <dd className="mt-0.5 font-medium text-gray-800">
                {formatBetrag(p.betrag_min, p.betrag_max)}
              </dd>
            </div>
            <div>
              <dt className="text-xs text-gray-400 uppercase tracking-wide">Antragsfrist</dt>
              <dd className="mt-0.5 font-medium text-gray-800">
                <FristAnzeige frist={p.frist} />
              </dd>
            </div>
            <div>
              <dt className="text-xs text-gray-400 uppercase tracking-wide">Antragsstatus</dt>
              <dd className="mt-0.5">
                <StatusBadge status={p.antragsstatus} />
              </dd>
            </div>
            <div>
              <dt className="text-xs text-gray-400 uppercase tracking-wide">Eigenanteil</dt>
              <dd
                className={
                  'mt-0.5 font-medium ' +
                  (p.eigenanteil_erforderlich === null ? 'text-gray-400' : 'text-gray-800')
                }
              >
                {formatEigenanteil(p.eigenanteil_erforderlich, p.eigenanteil_quote_prozent)}
              </dd>
            </div>
          </dl>
          {p.eigenanteil_text && (
            <p className="mt-3 border-t border-gray-100 pt-3 text-xs italic text-gray-500">
              „{p.eigenanteil_text}"
            </p>
          )}
        </div>

        {/* ── Tags ── */}
        <div className="rounded-lg border border-gray-200 bg-white p-5">
          <h3 className="mb-4 text-base font-semibold text-gray-900">
            Kategorien
            <span className="ml-2 text-xs font-normal text-gray-400">(KI-extrahiert)</span>
          </h3>
          <dl className="space-y-3 text-sm">
            <div>
              <dt className="mb-1.5 text-xs text-gray-400 uppercase tracking-wide">Themenfelder</dt>
              <dd><TagCloud tags={p.themenfelder} color="bg-blue-50 text-blue-700" /></dd>
            </div>
            <div>
              <dt className="mb-1.5 text-xs text-gray-400 uppercase tracking-wide">Förderarten</dt>
              <dd><TagCloud tags={p.foerderarten} color="bg-green-50 text-green-700" /></dd>
            </div>
            <div>
              <dt className="mb-1.5 text-xs text-gray-400 uppercase tracking-wide">Zielgruppen</dt>
              <dd><TagCloud tags={p.zielgruppen} color="bg-purple-50 text-purple-700" /></dd>
            </div>
            <div>
              <dt className="mb-1.5 text-xs text-gray-400 uppercase tracking-wide">Region</dt>
              <dd><TagCloud tags={p.region} color="bg-gray-100 text-gray-600" /></dd>
            </div>
          </dl>
        </div>

        {/* ── Beschreibung ── */}
        {p.beschreibung && (
          <div className="rounded-lg border border-gray-200 bg-white p-5">
            <h3 className="mb-3 text-base font-semibold text-gray-900">Beschreibung</h3>
            <p className="whitespace-pre-wrap text-sm text-gray-700 leading-relaxed">
              {p.beschreibung}
            </p>
          </div>
        )}

        {/* ── Begleitdokumente: kuratierte Abschnitte, Belege, Restfelder ── */}
        <Begleitdokumente daten={p.begleitdokumente} />

        {/* ── KI-Metadaten ── */}
        <div className="rounded-lg border border-gray-100 bg-gray-50 p-5">
          <h3 className="mb-3 text-base font-semibold text-gray-700">KI & Crawler-Metadaten</h3>
          <dl className="grid grid-cols-2 gap-x-6 gap-y-2 text-xs text-gray-600 sm:grid-cols-3">
            <div>
              <dt className="text-gray-400" title="Vollständigkeit der KI-Extraktion — nicht die Matching-Passung.">Extraktions-Güte</dt>
              <dd className="mt-0.5 font-medium">
                {p.konfidenz_score != null
                  ? `${Math.round(p.konfidenz_score * 100)} %`
                  : '—'}
              </dd>
            </div>
            <div>
              <dt className="text-gray-400">KI-Vorfilter</dt>
              <dd className="mt-0.5 font-medium">
                {p.vorfilter_relevant == null
                  ? '—'
                  : p.vorfilter_relevant
                    ? '✓ Relevant'
                    : '✗ Nicht relevant'}
              </dd>
            </div>
            <div>
              <dt className="text-gray-400">Letzter Crawl</dt>
              <dd className="mt-0.5 font-medium">
                {p.letzter_crawl
                  ? new Date(p.letzter_crawl).toLocaleDateString('de-DE')
                  : '—'}
              </dd>
            </div>
            <div>
              <dt className="text-gray-400">Zuletzt aktualisiert</dt>
              <dd className="mt-0.5 font-medium">
                {new Date(p.updated_at).toLocaleDateString('de-DE')}
              </dd>
            </div>
            <div>
              <dt className="text-gray-400">Angelegt</dt>
              <dd className="mt-0.5 font-medium">
                {new Date(p.created_at).toLocaleDateString('de-DE')}
              </dd>
            </div>
          </dl>
        </div>

      </div>
    </div>
  )
}