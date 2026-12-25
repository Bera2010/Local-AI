import { useEffect, useRef, useState } from 'react'
import { apiFetch, getCsrfToken } from '../api/client'

interface ChatMsg {
  id?: number
  role: 'user' | 'assistant' | 'system'
  content: string
  reasoning_enabled?: number
  backend?: string
  created_at?: string
}

export function ChatView() {
  const [status, setStatus] = useState<any>(null)
  const [messages, setMessages] = useState<ChatMsg[]>([])
  const [input, setInput] = useState('')
  const [reasoning, setReasoning] = useState(false)
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  const scrollRef = useRef<HTMLDivElement | null>(null)

  async function refresh() {
    try {
      const [st, hist] = await Promise.all([
        apiFetch('/api/chat/status'),
        apiFetch('/api/chat?limit=60'),
      ])
      setStatus(st)
      setMessages(hist.messages || [])
    } catch (ex: any) {
      setErr(ex.message)
    }
  }

  useEffect(() => {
    refresh()
  }, [])

  useEffect(() => {
    const el = scrollRef.current
    if (el) el.scrollTop = el.scrollHeight
  }, [messages])

  async function send(e?: React.FormEvent) {
    e?.preventDefault()
    const text = input.trim()
    if (!text || busy) return
    setErr('')
    setBusy(true)
    setInput('')

    const backendLabel = status?.backend || 'strata'
    setMessages((prev) => [
      ...prev,
      { role: 'user', content: text },
      { role: 'assistant', content: '', backend: backendLabel },
    ])

    try {
      const res = await fetch('/api/chat/stream', {
        method: 'POST',
        credentials: 'same-origin',
        headers: {
          'Content-Type': 'application/json',
          'X-CSRF-Token': getCsrfToken(),
        },
        body: JSON.stringify({ message: text, reasoning }),
      })

      if (!res.ok || !res.body) {
        let msg = `Request failed (${res.status})`
        try {
          const data = await res.json()
          msg = data?.error?.message || msg
        } catch {
          // ignore
        }
        throw new Error(msg)
      }

      const reader = res.body.getReader()
      const decoder = new TextDecoder()
      let buffer = ''

      while (true) {
        const { done, value } = await reader.read()
        if (done) break
        buffer += decoder.decode(value, { stream: true })
        const parts = buffer.split('\n\n')
        buffer = parts.pop() || ''

        for (const part of parts) {
          const line = part.trim()
          if (!line.startsWith('data:')) continue
          try {
            const evt = JSON.parse(line.slice(5).trim())
            if (evt.delta) {
              setMessages((prev) => {
                if (prev.length === 0) return prev
                const copy = prev.slice()
                const last = copy[copy.length - 1]
                copy[copy.length - 1] = { ...last, content: last.content + evt.delta }
                return copy
              })
            } else if (evt.error) {
              setErr(evt.error)
            }
          } catch {
            // ignore malformed chunk
          }
        }
      }
      await refresh()
    } catch (ex: any) {
      setErr(ex.message || 'Failed to send message')
      await refresh()
    } finally {
      setBusy(false)
    }
  }

  function handleKeyDown(e: React.KeyboardEvent<HTMLTextAreaElement>) {
    if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) {
      e.preventDefault()
      void send()
    }
  }

  async function clear() {
    setErr('')
    try {
      await apiFetch('/api/chat', { method: 'DELETE' })
      await refresh()
    } catch (ex: any) {
      setErr(ex.message)
    }
  }

  return (
    <div className="card">
      <div className="row" style={{ justifyContent: 'space-between', marginBottom: 10 }}>
        <div>
          <h2 style={{ marginBottom: 4 }}>Chat — {status?.model || 'Qwen4-35B-A3B UD-IQ4_XS'}</h2>
          <div className="badges">
            <span className={`badge ${status?.backend === 'strata' ? 'ok' : 'warn'}`}>
              {status?.backend === 'strata' ? 'STRATA' : 'MOCK CHAT'}
            </span>
            <span className="badge accent">GPU: {status?.gpu_mode || 'IMAGE'}</span>
            {status?.ram_free_gib != null && (
              <span className={`badge ${status?.memory_ok ? 'ok' : 'warn'}`}>
                RAM free: {status.ram_free_gib} GiB
              </span>
            )}
          </div>
        </div>
        <button type="button" className="secondary" onClick={clear} disabled={busy || messages.length === 0}>
          Clear History
        </button>
      </div>

      {!status?.memory_ok && status?.memory_reason && (
        <div className="error" style={{ marginBottom: 10 }}>{status.memory_reason}</div>
      )}

      <div
        ref={scrollRef}
        style={{
          background: 'var(--bg)',
          border: '1px solid var(--border)',
          borderRadius: 10,
          padding: 12,
          minHeight: 280,
          maxHeight: 460,
          overflowY: 'auto',
          marginBottom: 12,
        }}
      >
        {messages.length === 0 ? (
          <p className="muted">No messages yet. History is private to this session.</p>
        ) : (
          messages.map((m, i) => (
            <div
              key={m.id ?? i}
              style={{
                marginBottom: 10,
                padding: '8px 10px',
                borderRadius: 8,
                background: m.role === 'user' ? 'var(--panel-2)' : 'rgba(56,189,248,.08)',
                border: '1px solid var(--border)',
                whiteSpace: 'pre-wrap',
                fontSize: 13,
              }}
            >
              <div className="muted" style={{ marginBottom: 4 }}>
                {m.role === 'user' ? 'You' : `Assistant (${m.backend || 'mock'})`}
              </div>
              {m.content || (busy && i === messages.length - 1 ? '...' : '')}
            </div>
          ))
        )}
      </div>

      <form onSubmit={send}>
        <textarea
          value={input}
          onChange={(e) => setInput(e.target.value)}
          onKeyDown={handleKeyDown}
          placeholder="Ask anything... (Enter to send, Shift+Enter for newline)"
          rows={3}
        />
        <div className="row" style={{ justifyContent: 'space-between', marginTop: 10 }}>
          <label style={{ display: 'flex', alignItems: 'center', gap: 6, margin: 0, cursor: 'pointer' }}>
            <input
              type="checkbox"
              checked={reasoning}
              onChange={(e) => setReasoning(e.target.checked)}
              style={{ width: 'auto' }}
            />
            XHigh reasoning mode (slower)
          </label>
          <button type="submit" disabled={busy || !input.trim()}>
            {busy ? 'Streaming...' : 'Send'}
          </button>
        </div>
      </form>
      {err && <div className="error">{err}</div>}
    </div>
  )
}
