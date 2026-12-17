import { Component } from 'react'
import type { ErrorInfo, ReactNode } from 'react'

// React hängt bei einem Renderfehler den kompletten Baum ab — ohne Auffangnetz
// zeigt der Browser dann nur eine weiße Seite ohne jeden Hinweis. Diese Grenze
// fängt den Fehler auf Höhe des Inhaltsbereichs ab, damit Sidebar und Navigation
// bedienbar bleiben. Vergleich Java: wie ein @ControllerAdvice-ExceptionHandler,
// nur dass eine Klassenkomponente nötig ist — Hooks können das nicht.
type Props = { children: ReactNode }
type State = { fehler: Error | null }

export class ErrorBoundary extends Component<Props, State> {
  state: State = { fehler: null }

  static getDerivedStateFromError(fehler: Error): State {
    return { fehler }
  }

  componentDidCatch(fehler: Error, info: ErrorInfo): void {
    console.error('Renderfehler abgefangen:', fehler, info.componentStack)
  }

  render() {
    const { fehler } = this.state
    if (!fehler) return this.props.children

    return (
      <div className="p-6">
        <div className="rounded-lg border border-red-200 bg-red-50 p-5">
          <h1 className="mb-2 text-base font-semibold text-red-800">
            Diese Ansicht konnte nicht dargestellt werden
          </h1>
          <p className="mb-3 text-sm text-red-700">
            Ein unerwarteter Fehler ist beim Aufbau der Seite aufgetreten. Die übrigen
            Bereiche sind weiterhin nutzbar.
          </p>
          <pre className="mb-4 overflow-x-auto rounded-md bg-white px-3 py-2 text-xs text-red-900">
            {fehler.message}
          </pre>
          <button
            onClick={() => this.setState({ fehler: null })}
            className="rounded-md bg-red-600 px-3 py-1.5 text-sm font-medium text-white hover:bg-red-700"
          >
            Erneut versuchen
          </button>
        </div>
      </div>
    )
  }
}
