import type { AnfrageStatus } from '../../types'

const STYLE: Record<AnfrageStatus, string> = {
  neu:            'bg-blue-100 text-blue-800',
  in_bearbeitung: 'bg-yellow-100 text-yellow-800',
  wartend:        'bg-orange-100 text-orange-800',
  abgeschlossen:  'bg-green-100 text-green-800',
}

const LABEL: Record<AnfrageStatus, string> = {
  neu:            'Neu',
  in_bearbeitung: 'In Bearbeitung',
  wartend:        'Wartend',
  abgeschlossen:  'Abgeschlossen',
}

export function StatusBadge({ status }: { status: AnfrageStatus }) {
  return (
    <span className={`inline-flex items-center px-2.5 py-0.5 rounded-full text-xs font-medium ${STYLE[status]}`}>
      {LABEL[status]}
    </span>
  )
}