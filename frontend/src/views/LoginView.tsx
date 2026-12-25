import { useState } from 'react'
import { apiFetch, setCsrfToken } from '../api/client'

interface Props {
  authConfigured: boolean
  onLogin: (role: 'user' | 'admin') => void
}

export function LoginView({ authConfigured, onLogin }: Props) {
  const [tab, setTab] = useState<'user' | 'admin'>('user')
  const [passcode, setPasscode] = useState('')
  const [inviteCode, setInviteCode] = useState('')
  const [adminPassword, setAdminPassword] = useState('')
  const [err, setErr] = useState('')
  const [busy, setBusy] = useState(false)

  async function submitUser(e: React.FormEvent) {
    e.preventDefault()
    setErr('')
    setBusy(true)
    try {
      const body = inviteCode.trim()
        ? { invite_code: inviteCode.trim() }
        : { passcode }
      const res = await apiFetch('/api/auth/login', {
        method: 'POST',
        body: JSON.stringify(body),
      })
      setCsrfToken(res.csrf_token)
      onLogin('user')
    } catch (ex: any) {
      setErr(ex.message || 'Login failed')
    } finally {
      setBusy(false)
    }
  }

  async function submitAdmin(e: React.FormEvent) {
    e.preventDefault()
    setErr('')
    setBusy(true)
    try {
      const res = await apiFetch('/api/auth/admin/login', {
        method: 'POST',
        body: JSON.stringify({ password: adminPassword }),
      })
      setCsrfToken(res.csrf_token)
      onLogin('admin')
    } catch (ex: any) {
      setErr(ex.message || 'Admin login failed')
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="login-wrap">
      <div className="card">
        <h2>Local AI Studio</h2>
        <p className="muted" style={{ marginTop: 0 }}>
          Sign in to access image generation on this private LAN studio.
        </p>

        {!authConfigured && (
          <div className="error">
            Auth not configured yet. Run:<br />
            <span className="mono">python -m app.cli set-credentials --role admin</span><br />
            <span className="mono">python -m app.cli set-credentials --role user</span>
          </div>
        )}

        <div className="tabs" style={{ marginTop: 14 }}>
          <button
            type="button"
            className={`secondary tab ${tab === 'user' ? 'active' : ''}`}
            onClick={() => { setTab('user'); setErr('') }}
          >
            User
          </button>
          <button
            type="button"
            className={`secondary tab ${tab === 'admin' ? 'active' : ''}`}
            onClick={() => { setTab('admin'); setErr('') }}
          >
            Admin
          </button>
        </div>

        {tab === 'user' ? (
          <form onSubmit={submitUser}>
            <label>Passcode</label>
            <input
              type="password"
              value={passcode}
              onChange={(e) => setPasscode(e.target.value)}
              placeholder="Shared studio passcode"
            />
            <label>Or Invite Code</label>
            <input
              type="text"
              value={inviteCode}
              onChange={(e) => setInviteCode(e.target.value)}
              placeholder="inv-..."
            />
            <button type="submit" disabled={busy || (!passcode && !inviteCode)} style={{ marginTop: 14, width: '100%' }}>
              {busy ? 'Signing in...' : 'Sign In'}
            </button>
          </form>
        ) : (
          <form onSubmit={submitAdmin}>
            <label>Admin Password</label>
            <input
              type="password"
              value={adminPassword}
              onChange={(e) => setAdminPassword(e.target.value)}
              placeholder="Admin password"
            />
            <button type="submit" disabled={busy || !adminPassword} style={{ marginTop: 14, width: '100%' }}>
              {busy ? 'Signing in...' : 'Admin Sign In'}
            </button>
          </form>
        )}

        {err && <div className="error">{err}</div>}
      </div>
    </div>
  )
}
