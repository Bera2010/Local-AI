import { useEffect, useState } from 'react'
import { apiFetch } from '../api/client'

interface MemoryItem {
  id: string
  title: string
  category: string
  facts: string
  concepts: string
  pinned: number
  updated_at: string
}

interface Props {
  activeConvId: string | null
  onClose: () => void
}

export function MemoryDrawer({ activeConvId, onClose }: Props) {
  const [items, setItems] = useState<MemoryItem[]>([])
  const [query, setQuery] = useState('')
  const [title, setTitle] = useState('')
  const [facts, setFacts] = useState('')
  const [category, setCategory] = useState('preference')
  const [busy, setBusy] = useState(false)
  const [msg, setMsg] = useState('')
  const [err, setErr] = useState('')

  async function load(q = query) {
    try {
      const url = q.trim() ? `/api/memory?q=${encodeURIComponent(q.trim())}` : '/api/memory'
      const res = await apiFetch<{ memories: MemoryItem[] }>(url)
      setItems(res.memories || [])
    } catch (ex: any) {
      setErr(ex.message)
    }
  }

  useEffect(() => {
    load('')
  }, [])

  async function addMemory(e: React.FormEvent) {
    e.preventDefault()
    if (!title.trim() || !facts.trim()) return
    setErr('')
    setMsg('')
    setBusy(true)
    try {
      await apiFetch('/api/memory', {
        method: 'POST',
        body: JSON.stringify({ title: title.trim(), facts: facts.trim(), category, pinned: true }),
      })
      setTitle('')
      setFacts('')
      setMsg('Memory saved.')
      await load()
    } catch (ex: any) {
      setErr(ex.message)
    } finally {
      setBusy(false)
    }
  }

  async function togglePin(item: MemoryItem) {
    await apiFetch(`/api/memory/${item.id}`, {
      method: 'PATCH',
      body: JSON.stringify({ pinned: !item.pinned }),
    })
    await load()
  }

  async function remove(id: string) {
    await apiFetch(`/api/memory/${id}`, { method: 'DELETE' })
    await load()
  }

  async function distill() {
    if (!activeConvId) return
    setErr('')
    setMsg('')
    setBusy(true)
    try {
      const res = await apiFetch<{ count: number }>('/api/memory/distill', {
        method: 'POST',
        body: JSON.stringify({ conversation_id: activeConvId }),
      })
      setMsg(`Extracted ${res.count} observation(s) from this chat.`)
      await load()
    } catch (ex: any) {
      setErr(ex.message)
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="memory-panel">
      <div className="row" style={{ justifyContent: 'space-between', marginBottom: 8 }}>
        <strong>🧠 Persistent Memory (claude-mem FTS5)</strong>
        <div className="row" style={{ gap: 6 }}>
          {activeConvId && (
            <button type="button" className="secondary" disabled={busy} onClick={distill}>
              ✨ Distill This Chat
            </button>
          )}
          <button type="button" className="icon-btn" onClick={onClose}>×</button>
        </div>
      </div>

      <div className="row" style={{ marginBottom: 8 }}>
        <div className="col">
          <input
            value={query}
            onChange={(e) => { setQuery(e.target.value); void load(e.target.value) }}
            placeholder="Search memories (FTS5 BM25)..."
          />
        </div>
      </div>

      <form onSubmit={addMemory} className="row" style={{ marginBottom: 10 }}>
        <input
          style={{ flex: 1, minWidth: 120 }}
          value={title}
          onChange={(e) => setTitle(e.target.value)}
          placeholder="Title (e.g. Host PC)"
        />
        <select style={{ width: 120 }} value={category} onChange={(e) => setCategory(e.target.value)}>
          <option value="preference">preference</option>
          <option value="fact">fact</option>
          <option value="decision">decision</option>
          <option value="project">project</option>
          <option value="note">note</option>
        </select>
        <input
          style={{ flex: 2, minWidth: 180 }}
          value={facts}
          onChange={(e) => setFacts(e.target.value)}
          placeholder="Fact to remember across chats... (wrap secrets in <private>...</private>)"
        />
        <button type="submit" disabled={busy || !title.trim() || !facts.trim()}>Save</button>
      </form>

      {msg && <div className="success" style={{ marginBottom: 8 }}>{msg}</div>}
      {err && <div className="error" style={{ marginBottom: 8 }}>{err}</div>}

      <div className="memory-list">
        {items.length === 0 ? (
          <div className="muted">No memories stored yet. Use /remember &lt;fact&gt; in chat or add above.</div>
        ) : (
          items.map((m) => (
            <div key={m.id} className="memory-item">
              <div className="row" style={{ justifyContent: 'space-between' }}>
                <div>
                  <span className="badge accent" style={{ marginRight: 6 }}>{m.category}</span>
                  <b>{m.title}</b>
                </div>
                <div className="row" style={{ gap: 4 }}>
                  <button type="button" className="icon-btn" onClick={() => togglePin(m)}>
                    {m.pinned ? '📌 Pinned' : 'Pin'}
                  </button>
                  <button type="button" className="icon-btn" onClick={() => remove(m.id)}>×</button>
                </div>
              </div>
              <div className="muted" style={{ marginTop: 4 }}>{m.facts}</div>
            </div>
          ))
        )}
      </div>
    </div>
  )
}
