import { useEffect, useState } from 'react'
import { apiFetch } from '../api/client'

interface ModelItem {
  id: string
  display_name: string
  task_type: string
  backend: string
  enabled: boolean
  artifacts_ready: boolean
  default_steps: number
  default_cfg: number
  default_width: number
  default_height: number
}

interface JobItem {
  id: string
  model_id: string
  status: string
  prompt: string
  width: number
  height: number
  steps: number
  seed: number
  progress_pct: number
  queue_position: number | null
  error_message: string | null
  output_url: string | null
  thumb_url: string | null
  created_at: string
}

const PRESETS = [
  { label: '1024 × 1024 (Square)', w: 1024, h: 1024 },
  { label: '768 × 1024 (Portrait)', w: 768, h: 1024 },
  { label: '1024 × 768 (Landscape)', w: 1024, h: 768 },
  { label: '512 × 512 (Fast Test)', w: 512, h: 512 },
]

export function GenerateView() {
  const [models, setModels] = useState<ModelItem[]>([])
  const [modelId, setModelId] = useState('')
  const [prompt, setPrompt] = useState('')
  const [negativePrompt, setNegativePrompt] = useState('')
  const [presetIdx, setPresetIdx] = useState(0)
  const [steps, setSteps] = useState(8)
  const [seed, setSeed] = useState(-1)
  const [jobs, setJobs] = useState<JobItem[]>([])
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  const [info, setInfo] = useState('')

  async function loadModels() {
    try {
      const res = await apiFetch<{ models: ModelItem[] }>('/api/models')
      const t2i = res.models.filter((m) => m.task_type === 'txt2img' && m.enabled)
      setModels(t2i)
      if (!modelId && t2i.length > 0) {
        const preferred = t2i.find((m) => m.backend === 'mock') || t2i[0]
        setModelId(preferred.id)
        setSteps(preferred.default_steps)
      }
    } catch {
      // handled in UI
    }
  }

  async function loadJobs() {
    try {
      const res = await apiFetch<{ jobs: JobItem[] }>('/api/jobs?limit=25')
      setJobs(res.jobs)
    } catch {
      // ignore transient poll error
    }
  }

  useEffect(() => {
    loadModels()
    loadJobs()
    const timer = setInterval(loadJobs, 2000)
    return () => clearInterval(timer)
  }, [])

  async function submitJob(e: React.FormEvent) {
    e.preventDefault()
    setErr('')
    setInfo('')
    setBusy(true)
    const p = PRESETS[presetIdx]
    try {
      const created = await apiFetch<JobItem>('/api/jobs', {
        method: 'POST',
        body: JSON.stringify({
          prompt,
          negative_prompt: negativePrompt,
          model_id: modelId || undefined,
          width: p.w,
          height: p.h,
          steps,
          seed,
        }),
      })
      setInfo(`Queued job ${created.id}`)
      await loadJobs()
    } catch (ex: any) {
      setErr(ex.message || 'Failed to submit job')
    } finally {
      setBusy(false)
    }
  }

  async function cancelJob(id: string) {
    setErr('')
    try {
      await apiFetch(`/api/jobs/${id}/cancel`, { method: 'POST' })
      await loadJobs()
    } catch (ex: any) {
      setErr(ex.message)
    }
  }

  async function deleteJob(id: string) {
    setErr('')
    try {
      await apiFetch(`/api/jobs/${id}`, { method: 'DELETE' })
      await loadJobs()
    } catch (ex: any) {
      setErr(ex.message)
    }
  }

  return (
    <div className="grid-2">
      <div className="card">
        <h2>Generate Image</h2>
        <form onSubmit={submitJob}>
          <label>Model</label>
          <select
            value={modelId}
            onChange={(e) => {
              const id = e.target.value
              setModelId(id)
              const m = models.find((x) => x.id === id)
              if (m) setSteps(m.default_steps)
            }}
          >
            {models.map((m) => (
              <option key={m.id} value={m.id}>
                {m.display_name} {!m.artifacts_ready ? '(weights missing)' : ''}
              </option>
            ))}
          </select>

          <label>Prompt</label>
          <textarea
            value={prompt}
            onChange={(e) => setPrompt(e.target.value)}
            placeholder="Describe the image you want to create..."
            required
          />

          <label>Negative Prompt (optional)</label>
          <input
            type="text"
            value={negativePrompt}
            onChange={(e) => setNegativePrompt(e.target.value)}
            placeholder="blurry, low quality..."
          />

          <div className="row">
            <div className="col">
              <label>Size</label>
              <select value={presetIdx} onChange={(e) => setPresetIdx(Number(e.target.value))}>
                {PRESETS.map((p, i) => (
                  <option key={p.label} value={i}>{p.label}</option>
                ))}
              </select>
            </div>
            <div className="col">
              <label>Steps</label>
              <input
                type="number"
                min={1}
                max={50}
                value={steps}
                onChange={(e) => setSteps(Number(e.target.value))}
              />
            </div>
            <div className="col">
              <label>Seed (-1 random)</label>
              <input
                type="number"
                min={-1}
                value={seed}
                onChange={(e) => setSeed(Number(e.target.value))}
              />
            </div>
          </div>

          <button type="submit" disabled={busy || !prompt.trim()} style={{ marginTop: 14, width: '100%' }}>
            {busy ? 'Submitting...' : 'Generate'}
          </button>
        </form>
        {err && <div className="error">{err}</div>}
        {info && <div className="success">{info}</div>}
      </div>

      <div className="card">
        <h3>My Jobs & Queue ({jobs.length})</h3>
        {jobs.length === 0 ? (
          <p className="muted">No jobs in this session yet.</p>
        ) : (
          jobs.map((j) => (
            <div className="job-item" key={j.id}>
              <div className="row" style={{ justifyContent: 'space-between' }}>
                <span className="mono">{j.id}</span>
                <span className={`badge ${j.status === 'SUCCEEDED' ? 'ok' : j.status === 'FAILED' ? 'warn' : 'accent'}`}>
                  {j.status} {j.status === 'RUNNING' ? `${j.progress_pct}%` : ''}
                </span>
              </div>
              <div className="muted" style={{ marginTop: 4 }}>{j.prompt}</div>
              {(j.status === 'QUEUED' || j.status === 'RUNNING' || j.status === 'CANCELLING') && (
                <div className="progress-bar">
                  <div className="progress-fill" style={{ width: `${Math.max(4, j.progress_pct)}%` }} />
                </div>
              )}
              {j.error_message && <div className="error">{j.error_message}</div>}
              {j.thumb_url && <img src={j.thumb_url} alt={j.prompt} loading="lazy" />}
              <div className="row" style={{ marginTop: 8 }}>
                {j.output_url && (
                  <a href={`${j.output_url}?download=1`} style={{ textDecoration: 'none' }}>
                    <button type="button" className="secondary">Download PNG</button>
                  </a>
                )}
                {(j.status === 'QUEUED' || j.status === 'RUNNING') && (
                  <button type="button" className="secondary" onClick={() => cancelJob(j.id)}>Cancel</button>
                )}
                {['SUCCEEDED', 'FAILED', 'CANCELLED'].includes(j.status) && (
                  <button type="button" className="danger" onClick={() => deleteJob(j.id)}>Delete</button>
                )}
              </div>
            </div>
          ))
        )}
      </div>
    </div>
  )
}
