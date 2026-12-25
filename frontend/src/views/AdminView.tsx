import { useEffect, useState } from 'react'
import { apiFetch } from '../api/client'

export function AdminView() {
  const [overview, setOverview] = useState<any>(null)
  const [invites, setInvites] = useState<any[]>([])
  const [stepupPwd, setStepupPwd] = useState('')
  const [newInviteLabel, setNewInviteLabel] = useState('')
  const [createdCode, setCreatedCode] = useState('')
  const [msg, setMsg] = useState('')
  const [err, setErr] = useState('')

  async function refresh() {
    try {
      const [ov, inv] = await Promise.all([
        apiFetch('/api/admin/overview'),
        apiFetch('/api/admin/invites'),
      ])
      setOverview(ov)
      setInvites(inv.invites || [])
    } catch (ex: any) {
      setErr(ex.message)
    }
  }

  useEffect(() => {
    refresh()
    const timer = setInterval(refresh, 5000)
    return () => clearInterval(timer)
  }, [])

  async function act(path: string, init: RequestInit = {}, label = 'Done') {
    setErr('')
    setMsg('')
    try {
      const res = await apiFetch(path, init)
      setMsg(label)
      await refresh()
      return res
    } catch (ex: any) {
      setErr(ex.message)
      return null
    }
  }

  async function doStepUp() {
    const res = await act('/api/admin/step-up', {
      method: 'POST',
      body: JSON.stringify({ password: stepupPwd }),
    }, 'Step-up unlocked for 5 minutes.')
    if (res) setStepupPwd('')
  }

  async function doCreateInvite() {
    setCreatedCode('')
    const res = await act('/api/admin/invites', {
      method: 'POST',
      body: JSON.stringify({ label: newInviteLabel || 'guest', max_uses: 1, expires_hours: 72 }),
    }, 'Invite created.')
    if (res?.code) {
      setCreatedCode(res.code)
      setNewInviteLabel('')
    }
  }

  const gpu = overview?.telemetry?.gpu
  const ram = overview?.telemetry?.ram
  const diskData = overview?.telemetry?.disks?.data
  const state = overview?.system_state

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
      <div className="card">
        <h2>System Telemetry</h2>
        <div className="kv-grid">
          <div className="kv">
            <div className="k">Worker</div>
            <div className="v">{state?.worker_online ? 'Online' : 'Offline'}</div>
          </div>
          <div className="kv">
            <div className="k">GPU Mode</div>
            <div className="v">{state?.gpu_mode || 'IMAGE'}</div>
          </div>
          <div className="kv">
            <div className="k">VRAM Free</div>
            <div className="v">{gpu?.available ? `${gpu.vram_free_mib} MiB` : 'N/A'}</div>
          </div>
          <div className="kv">
            <div className="k">RAM Free</div>
            <div className="v">{ram?.free_gib != null ? `${ram.free_gib} GiB` : 'N/A'}</div>
          </div>
          <div className="kv">
            <div className="k">Data Disk Free</div>
            <div className="v">{diskData ? `${diskData.free_gib} GiB` : 'N/A'}</div>
          </div>
          <div className="kv">
            <div className="k">Active Sessions</div>
            <div className="v">{overview?.active_sessions ?? '-'}</div>
          </div>
        </div>

        <div className="row" style={{ marginTop: 14 }}>
          {state?.queue_paused ? (
            <button onClick={() => act('/api/admin/queue/resume', { method: 'POST' }, 'Queue resumed.')}>
              Resume Queue
            </button>
          ) : (
            <button className="secondary" onClick={() => act('/api/admin/queue/pause', { method: 'POST' }, 'Queue paused.')}>
              Pause Queue
            </button>
          )}
          <button
            className={state?.gaming_mode_enabled ? 'danger' : 'secondary'}
            onClick={() => act('/api/admin/gaming-mode', {
              method: 'POST',
              body: JSON.stringify({ enabled: !state?.gaming_mode_enabled }),
            }, `Gaming mode ${!state?.gaming_mode_enabled ? 'enabled' : 'disabled'}.`)}
          >
            Gaming Mode: {state?.gaming_mode_enabled ? 'ON' : 'OFF'}
          </button>
          <button
            className="secondary"
            onClick={() => act('/api/admin/gpu/unload', { method: 'POST' }, 'ComfyUI VRAM unloaded.')}
          >
            Unload ComfyUI VRAM
          </button>
        </div>

        {err && <div className="error">{err}</div>}
        {msg && <div className="success">{msg}</div>}
      </div>

      <div className="card">
        <h3>Admin Step-Up (required for invites, backup, purge, revoke)</h3>
        <div className="row">
          <div className="col">
            <input
              type="password"
              value={stepupPwd}
              onChange={(e) => setStepupPwd(e.target.value)}
              placeholder="Re-enter admin password"
            />
          </div>
          <button onClick={doStepUp} disabled={!stepupPwd}>Unlock 5m</button>
          <button className="secondary" onClick={() => act('/api/admin/db/backup', { method: 'POST' }, 'Backup created.')}>
            Backup DB
          </button>
          <button className="secondary" onClick={() => act('/api/admin/storage/purge-expired', { method: 'POST' }, 'Expired files purged.')}>
            Purge Expired
          </button>
          <button className="danger" onClick={() => act('/api/admin/sessions/revoke', { method: 'POST' }, 'User sessions revoked.')}>
            Revoke User Sessions
          </button>
        </div>
      </div>

      <div className="card">
        <h3>Invites</h3>
        <div className="row" style={{ marginBottom: 10 }}>
          <div className="col">
            <input
              value={newInviteLabel}
              onChange={(e) => setNewInviteLabel(e.target.value)}
              placeholder="Label (e.g. phone-lan)"
            />
          </div>
          <button onClick={doCreateInvite}>Create Invite</button>
        </div>
        {createdCode && (
          <div className="success mono">Invite code (shown once): {createdCode}</div>
        )}
        <table>
          <thead>
            <tr><th>Label</th><th>Prefix</th><th>Uses</th><th>Revoked</th><th>Action</th></tr>
          </thead>
          <tbody>
            {invites.map((inv) => (
              <tr key={inv.id}>
                <td>{inv.label}</td>
                <td className="mono">{inv.code_prefix}</td>
                <td>{inv.uses_count}/{inv.max_uses}</td>
                <td>{inv.revoked ? 'Yes' : 'No'}</td>
                <td>
                  {!inv.revoked && (
                    <button
                      className="danger"
                      onClick={() => act(`/api/admin/invites/${inv.id}`, { method: 'DELETE' }, 'Invite revoked.')}
                    >
                      Revoke
                    </button>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  )
}
