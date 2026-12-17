import { useParams } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import { fetchFoerderprogramm } from '../../api/foerderprogramme'
import { LoadingSpinner } from '../../components/ui/LoadingSpinner'
import { FoerderprogrammForm } from './FoerderprogrammForm'

export function FoerderprogrammEdit() {
  const { id } = useParams<{ id: string }>()

  const { data: programm, isLoading, isError } = useQuery({
    queryKey: ['foerderprogramm', id],
    queryFn: () => fetchFoerderprogramm(id!),
    enabled: !!id,
  })

  if (isLoading) return <LoadingSpinner />
  if (isError || !programm) return (
    <div className="p-6 text-sm text-red-600">Förderprogramm nicht gefunden.</div>
  )
  if (!programm.manuell_gepflegt) return (
    <div className="p-6 text-sm text-amber-700">
      Dieses Programm wurde vom Crawler erzeugt und ist nicht editierbar.
    </div>
  )

  return <FoerderprogrammForm programm={programm} />
}