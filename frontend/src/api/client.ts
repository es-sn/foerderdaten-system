import axios from 'axios'

// Alle API-Requests gehen an /api/... → Vite-Proxy leitet weiter an FastAPI :8000
const apiClient = axios.create({
  baseURL: '/api',
  headers: { 'Content-Type': 'application/json' },
})

// Request-Interceptor: JWT-Token aus localStorage an jeden Request anhängen
// Vergleich Java: wie ein Spring Security Filter der den Authorization-Header setzt
apiClient.interceptors.request.use((config) => {
  const token = localStorage.getItem('access_token')
  if (token) {
    config.headers.Authorization = `Bearer ${token}`
  }
  return config
})

// Response-Interceptor: Bei 401 → Token löschen und zur Login-Seite weiterleiten
apiClient.interceptors.response.use(
  (response) => response,
  (error) => {
    if (error.response?.status === 401) {
      localStorage.removeItem('access_token')
      window.location.href = '/login'
    }
    return Promise.reject(error)
  }
)

export default apiClient