import { useEffect, useState } from 'react'
import { apiFetch, setCsrfToken } from './api/client'
import { AdminView } from './views/AdminView'
import { ChatView } from './views/ChatView'
import { GenerateView } from './views/GenerateView'
import { LoginView } from './views/LoginView'

export default function App() {
  const [loading, setLoading] = useState(true)
  const [authenticated, setAuthenticated] = useState(false)
  const [role, setRole] = useState<'user' | 'admin' | null>(null)
  const [authConfigured, setAuthConfigured] = useState(true)
  const [health, setHealth] = useState<any>(null)
  const [view, setView] = useState<'generate' | 'chat' | 'admin'>('generate')

  async function bootstrap() {
    try {
      const [h, c] = await Promise.all([
        apiFetch('/api/health'),
        apiFetch('/api/auth/csrf'),
      ])
      setHealth(h)
      setCsrfToken(c.csrf_token)
      setAuthenticated(Boolean(c.authenticated))
      setRole(c.role || null)
      setAuthConfigured(Boolean(c.auth_configured))
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    bootstrap()
  }, [])

  async function logout() {
    try {
      const res = await apiFetch('/api/auth/logout', { method: 'POST' })
      if (res?.csrf_token) setCsrfToken(res.csrf_token)
    } finally {
      setAuthenticated(false)
      setRole(null)
      setView('generate')
    }
  }

  if (loading) {
    return <div className="container muted">Loading Local AI Studio...</div>
  }

  if (!authenticated) {
    return (
      <LoginView
        authConfigured={authConfigured}
        onLogin={(r) => {
          setAuthenticated(true)
          setRole(r)
          setView('generate')
        }}
      />
    )
  }

  return (
    <>
      <header className="topbar">
        <div className="brand">
          Local AI Studio
          <div className="badges">
            <span className={`badge ${health?.mock_mode ? 'warn' : 'ok'}`}>
              {health?.mock_mode ? 'MOCK MODE' : 'COMFYUI'}
            </span>
            <span className="badge accent">GPU: {health?.gpu_mode || 'IMAGE'}</span>
            {health?.gaming_mode && <span className="badge warn">GAMING MODE</span>}
            {health?.queue_paused && <span className="badge warn">PAUSED</span>}
          </div>
        </div>
        <div className="nav">
          <button
            className={`secondary ${view === 'generate' ? 'tab active' : ''}`}
            onClick={() => setView('generate')}
          >
            Generate
          </button>
          <button
            className={`secondary ${view === 'chat' ? 'tab active' : ''}`}
            onClick={() => setView('chat')}
          >
            Chat
          </button>
          {role === 'admin' && (
            <button
              className={`secondary ${view === 'admin' ? 'tab active' : ''}`}
              onClick={() => setView('admin')}
            >
              Admin
            </button>
          )}
          <button className="secondary" onClick={logout}>Logout</button>
        </div>
      </header>
      <main className="container">
        {view === 'admin' && role === 'admin' ? <AdminView /> : view === 'chat' ? <ChatView /> : <GenerateView />}
      </main>
    </>
  )
}
