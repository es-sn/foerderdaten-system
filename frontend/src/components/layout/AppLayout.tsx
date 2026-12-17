import { Navigate, Outlet, useLocation } from 'react-router-dom'
import { useAuth } from '../../contexts/AuthContext'
import { Sidebar } from './Sidebar'
import { ErrorBoundary } from './ErrorBoundary'

// Geschütztes Layout — wie @PreAuthorize in Spring Security:
// Nicht eingeloggt → Weiterleitung zur Login-Seite
export function AppLayout() {
  const { isAuthenticated } = useAuth()
  const location = useLocation()

  if (!isAuthenticated) {
    return <Navigate to="/login" replace />
  }

  return (
    <div className="flex h-screen bg-gray-50">
      <Sidebar />
      <main className="flex-1 overflow-y-auto">
        {/* key am Pfad: sonst bliebe der Fehlerzustand beim Wegnavigieren stehen */}
        <ErrorBoundary key={location.pathname}>
          <Outlet />
        </ErrorBoundary>
      </main>
    </div>
  )
}
