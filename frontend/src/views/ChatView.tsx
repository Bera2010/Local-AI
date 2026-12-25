import { useEffect, useRef, useState } from 'react'
import { apiFetch, getCsrfToken } from '../api/client'
import { MarkdownMessage } from '../components/MarkdownMessage'
import { MemoryDrawer } from '../components/MemoryDrawer'

interface Conversation {
  id: string
  title: string
  system_prompt: string
  created_at: string
  updated_at: string
}

interface ChatMsg {
  id?: number
  conversation_id?: string
  role: 'user' | 'assistant' | 'system'
  content: string
  reasoning_content?: string
  image_job_id?: string | null
  reasoning_enabled?: number
  backend?: string
  created_at?: string
  pending_status?: string
  sources?: { index: string; title: string; url: string }[]
  memory_saved?: string | null
  suggest_browser_use?: boolean
  browser_hint?: string
  origin_prompt?: string
}

interface TextAttachment {
  kind: 'text'
  filename: string
  chars: number
  text: string
}

interface ImageAttachment {
  kind: 'image'
  filename: string
  file: File
  previewUrl: string
}

type Attachment = TextAttachment | ImageAttachment

export function ChatView() {
  const [status, setStatus] = useState<any>(null)
  const [conversations, setConversations] = useState<Conversation[]>([])
  const [activeConvId, setActiveConvId] = useState<string | null>(null)
  const [messages, setMessages] = useState<ChatMsg[]>([])
  const [input, setInput] = useState('')
  const [reasoning, setReasoning] = useState(false)
  const [useBrowser, setUseBrowser] = useState(false)
  const [showMemory, setShowMemory] = useState(false)
  const [imageMode, setImageMode] = useState(false)
  const [browserSuggestion, setBrowserSuggestion] = useState<{ hint: string; prompt: string } | null>(null)
  const [showInstructions, setShowInstructions] = useState(false)
  const [systemPrompt, setSystemPrompt] = useState('')
  const [sidebarOpen, setSidebarOpen] = useState(true)
  const [attachment, setAttachment] = useState<Attachment | null>(null)
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  const [copiedIdx, setCopiedIdx] = useState<number | null>(null)

  const scrollRef = useRef<HTMLDivElement | null>(null)
  const abortRef = useRef<AbortController | null>(null)
  const fileInputRef = useRef<HTMLInputElement | null>(null)

  async function loadConversations(selectId?: string | null) {
    const [st, convRes] = await Promise.all([
      apiFetch('/api/chat/status'),
      apiFetch<{ conversations: Conversation[] }>('/api/chat/conversations'),
    ])
    setStatus(st)
    const list = convRes.conversations || []
    setConversations(list)
    const targetId = selectId !== undefined ? selectId : activeConvId || (list[0]?.id ?? null)
    setActiveConvId(targetId)
    if (targetId) {
      const found = list.find((c) => c.id === targetId)
      if (found) setSystemPrompt(found.system_prompt || '')
      const hist = await apiFetch<{ messages: ChatMsg[] }>(`/api/chat?conversation_id=${encodeURIComponent(targetId)}&limit=100`)
      setMessages(hist.messages || [])
    } else {
      setMessages([])
    }
  }

  useEffect(() => {
    loadConversations().catch((e) => setErr(e.message))
    if (window.innerWidth < 820) setSidebarOpen(false)
  }, [])

  useEffect(() => {
    const el = scrollRef.current
    if (el) el.scrollTop = el.scrollHeight
  }, [messages])

  async function selectConversation(id: string) {
    if (busy) return
    setErr('')
    setActiveConvId(id)
    const found = conversations.find((c) => c.id === id)
    setSystemPrompt(found?.system_prompt || '')
    try {
      const hist = await apiFetch<{ messages: ChatMsg[] }>(`/api/chat?conversation_id=${encodeURIComponent(id)}&limit=100`)
      setMessages(hist.messages || [])
      if (window.innerWidth < 820) setSidebarOpen(false)
    } catch (ex: any) {
      setErr(ex.message)
    }
  }

  async function newChat() {
    if (busy) return
    setErr('')
    setAttachment(null)
    setActiveConvId(null)
    setMessages([])
    if (window.innerWidth < 820) setSidebarOpen(false)
  }

  async function renameConversation(conv: Conversation) {
    const next = window.prompt('Rename conversation:', conv.title)
    if (!next || !next.trim()) return
    try {
      await apiFetch(`/api/chat/conversations/${conv.id}`, {
        method: 'PATCH',
        body: JSON.stringify({ title: next.trim() }),
      })
      await loadConversations(activeConvId)
    } catch (ex: any) {
      setErr(ex.message)
    }
  }

  async function deleteConversation(id: string) {
    if (busy) return
    try {
      await apiFetch(`/api/chat/conversations/${id}`, { method: 'DELETE' })
      const remaining = conversations.filter((c) => c.id !== id)
      const nextId = activeConvId === id ? (remaining[0]?.id ?? null) : activeConvId
      await loadConversations(nextId)
    } catch (ex: any) {
      setErr(ex.message)
    }
  }

  async function saveSystemPrompt() {
    if (!activeConvId) return
    try {
      await apiFetch(`/api/chat/conversations/${activeConvId}`, {
        method: 'PATCH',
        body: JSON.stringify({ system_prompt: systemPrompt }),
      })
      await loadConversations(activeConvId)
    } catch (ex: any) {
      setErr(ex.message)
    }
  }

  async function handleFileSelect(e: React.ChangeEvent<HTMLInputElement>) {
    const f = e.target.files?.[0]
    e.target.value = ''
    if (!f) return
    setErr('')

    if (f.type.startsWith('image/')) {
      const previewUrl = URL.createObjectURL(f)
      setAttachment({ kind: 'image', filename: f.name, file: f, previewUrl })
      return
    }

    const fd = new FormData()
    fd.append('file', f)
    try {
      const res = await apiFetch('/api/chat/extract-file', { method: 'POST', body: fd })
      setAttachment({
        kind: 'text',
        filename: res.filename,
        chars: res.chars,
        text: res.text,
      })
    } catch (ex: any) {
      setErr(ex.message || 'Failed to read attachment')
    }
  }

  function stopStreaming() {
    abortRef.current?.abort()
    abortRef.current = null
    setBusy(false)
  }

  async function runImageInChat(promptText: string, editFile?: File) {
    setErr('')
    setBusy(true)
    const label = editFile ? `Edited image (${editFile.name})` : 'Generated image'
    setMessages((prev) => [
      ...prev,
      { role: 'user', content: editFile ? `[Edit ${editFile.name}] ${promptText}` : `/img ${promptText}` },
      { role: 'assistant', content: 'Switching GPU to IMAGE & queuing ComfyUI...', backend: 'comfyui', pending_status: 'QUEUED' },
    ])

    try {
      let job: any
      if (editFile) {
        const fd = new FormData()
        fd.append('prompt', promptText)
        fd.append('file', editFile)
        job = await apiFetch('/api/jobs/edit', { method: 'POST', body: fd })
      } else {
        job = await apiFetch('/api/jobs', {
          method: 'POST',
          body: JSON.stringify({ prompt: promptText, width: 1024, height: 1024, steps: 8 }),
        })
      }

      // Poll until terminal state
      let finalJob = job
      for (let i = 0; i < 180; i++) {
        await new Promise((r) => setTimeout(r, 1200))
        finalJob = await apiFetch(`/api/jobs/${job.id}`)
        setMessages((prev) => {
          const copy = prev.slice()
          const last = copy[copy.length - 1]
          copy[copy.length - 1] = {
            ...last,
            content:
              finalJob.status === 'SUCCEEDED'
                ? label
                : finalJob.status === 'FAILED'
                  ? `Image failed: ${finalJob.error_message || 'unknown error'}`
                  : `${finalJob.status} (${finalJob.progress_pct || 0}%)...`,
            image_job_id: finalJob.status === 'SUCCEEDED' ? finalJob.id : null,
            pending_status: finalJob.status,
          }
          return copy
        })
        if (['SUCCEEDED', 'FAILED', 'CANCELLED'].includes(finalJob.status)) break
      }

      if (finalJob.status === 'SUCCEEDED') {
        const saved = await apiFetch<{ conversation_id: string }>('/api/chat/attach-job', {
          method: 'POST',
          body: JSON.stringify({
            conversation_id: activeConvId,
            prompt: promptText,
            job_id: finalJob.id,
            label,
          }),
        })
        await loadConversations(saved.conversation_id)
      }
    } catch (ex: any) {
      setErr(ex.message || 'Image generation failed')
      await loadConversations(activeConvId)
    } finally {
      setBusy(false)
      setAttachment(null)
    }
  }

  async function streamTurn(payload: Record<string, any>, optimisticUserText?: string) {
    setErr('')
    setBrowserSuggestion(null)
    setBusy(true)
    const backendLabel = status?.backend || 'strata'

    if (optimisticUserText !== undefined) {
      setMessages((prev) => [
        ...prev,
        { role: 'user', content: optimisticUserText },
        { role: 'assistant', content: '', reasoning_content: '', backend: backendLabel },
      ])
    } else {
      // Regenerate replaces last assistant bubble
      setMessages((prev) => {
        const copy = prev.slice()
        if (copy.length > 0 && copy[copy.length - 1].role === 'assistant') copy.pop()
        copy.push({ role: 'assistant', content: '', reasoning_content: '', backend: backendLabel })
        return copy
      })
    }

    const controller = new AbortController()
    abortRef.current = controller
    let convIdFromStream = activeConvId

    try {
      const res = await fetch('/api/chat/stream', {
        method: 'POST',
        credentials: 'same-origin',
        signal: controller.signal,
        headers: {
          'Content-Type': 'application/json',
          'X-CSRF-Token': getCsrfToken(),
        },
        body: JSON.stringify(payload),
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
            if (evt.conversation_id) convIdFromStream = evt.conversation_id
            if (evt.sources || evt.memory_saved || evt.suggest_browser_use) {
              if (evt.suggest_browser_use) {
                setBrowserSuggestion({
                  hint:
                    evt.browser_hint ||
                    'Tra cứu Web nhanh không lấy đủ nội dung. Bật Browser-Use để AI tự mở Chrome đọc trực tiếp.',
                  prompt: (payload.message as string) || '',
                })
              }
              setMessages((prev) => {
                if (prev.length === 0) return prev
                const copy = prev.slice()
                const last = copy[copy.length - 1]
                copy[copy.length - 1] = {
                  ...last,
                  sources: evt.sources || last.sources,
                  memory_saved: evt.memory_saved || last.memory_saved,
                  suggest_browser_use: evt.suggest_browser_use ?? last.suggest_browser_use,
                  browser_hint: evt.browser_hint || last.browser_hint,
                  origin_prompt: (payload.message as string) || last.origin_prompt,
                }
                return copy
              })
            }
            if (evt.reasoning) {
              setMessages((prev) => {
                if (prev.length === 0) return prev
                const copy = prev.slice()
                const last = copy[copy.length - 1]
                copy[copy.length - 1] = {
                  ...last,
                  reasoning_content: (last.reasoning_content || '') + evt.reasoning,
                }
                return copy
              })
            }
            if (evt.delta) {
              setMessages((prev) => {
                if (prev.length === 0) return prev
                const copy = prev.slice()
                const last = copy[copy.length - 1]
                copy[copy.length - 1] = { ...last, content: last.content + evt.delta }
                return copy
              })
            }
            if (evt.error) setErr(evt.error)
          } catch {
            // ignore
          }
        }
      }
      await loadConversations(convIdFromStream)
    } catch (ex: any) {
      if (ex?.name !== 'AbortError') {
        setErr(ex.message || 'Failed to send message')
      }
      await loadConversations(convIdFromStream)
    } finally {
      abortRef.current = null
      setBusy(false)
    }
  }

  async function send(e?: React.FormEvent) {
    e?.preventDefault()
    const text = input.trim()
    if (!text || busy) return

    // 1. Image attachment -> Phase 2 image edit in chat
    if (attachment?.kind === 'image') {
      const f = attachment.file
      setInput('')
      await runImageInChat(text, f)
      return
    }

    // 2. /img command or Image mode toggle -> ComfyUI image generation in chat
    if (imageMode || text.toLowerCase().startsWith('/img ')) {
      const imgPrompt = text.toLowerCase().startsWith('/img ') ? text.slice(5).trim() : text
      if (!imgPrompt) return
      setInput('')
      setImageMode(false)
      await runImageInChat(imgPrompt)
      return
    }

    // 3. Normal / file-attached streaming chat
    const textAtt = attachment?.kind === 'text' ? attachment : null
    setInput('')
    setAttachment(null)
    const displayText = textAtt ? `[Attached: ${textAtt.filename}]\n${text}` : text
    await streamTurn(
      {
        message: text,
        reasoning,
        use_web: true,
        use_browser: useBrowser,
        use_memory: true,
        conversation_id: activeConvId,
        system_prompt: systemPrompt || undefined,
        attachment_name: textAtt?.filename,
        attachment_text: textAtt?.text,
      },
      displayText,
    )
  }

  async function retryWithBrowserUse(promptText: string) {
    if (busy || !promptText) return
    setUseBrowser(true)
    await streamTurn(
      {
        message: promptText,
        reasoning,
        use_web: true,
        use_browser: true,
        use_memory: true,
        conversation_id: activeConvId,
        system_prompt: systemPrompt || undefined,
      },
      `[Browser-Use] ${promptText}`,
    )
  }

  async function regenerate() {
    if (busy || !activeConvId) return
    await streamTurn({
      regenerate: true,
      reasoning,
      conversation_id: activeConvId,
      system_prompt: systemPrompt || undefined,
    })
  }

  function handleKeyDown(e: React.KeyboardEvent<HTMLTextAreaElement>) {
    if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) {
      e.preventDefault()
      void send()
    }
  }

  async function copyMessage(text: string, idx: number) {
    try {
      await navigator.clipboard.writeText(text)
      setCopiedIdx(idx)
      setTimeout(() => setCopiedIdx(null), 1500)
    } catch {
      // ignore
    }
  }

  return (
    <div className="chat-shell">
      {sidebarOpen && (
        <aside className="chat-sidebar">
          <button type="button" onClick={newChat} disabled={busy} style={{ width: '100%', marginBottom: 10 }}>
            + New Chat
          </button>
          <div className="conv-list">
            {conversations.length === 0 ? (
              <div className="muted" style={{ padding: 8 }}>No conversations yet.</div>
            ) : (
              conversations.map((c) => (
                <div
                  key={c.id}
                  className={`conv-item ${c.id === activeConvId ? 'active' : ''}`}
                  onClick={() => selectConversation(c.id)}
                >
                  <span className="conv-title" title={c.title}>{c.title}</span>
                  <span className="conv-actions" onClick={(e) => e.stopPropagation()}>
                    <button type="button" className="icon-btn" title="Rename" onClick={() => renameConversation(c)}>✎</button>
                    <button type="button" className="icon-btn" title="Delete" onClick={() => deleteConversation(c.id)}>×</button>
                  </span>
                </div>
              ))
            )}
          </div>
        </aside>
      )}

      <section className="chat-main card">
        <div className="row" style={{ justifyContent: 'space-between', marginBottom: 10 }}>
          <div className="row" style={{ gap: 8 }}>
            <button
              type="button"
              className="secondary"
              onClick={() => setSidebarOpen((v) => !v)}
              title="Toggle conversations"
            >
              ☰
            </button>
            <div>
              <h2 style={{ marginBottom: 4 }}>
                {conversations.find((c) => c.id === activeConvId)?.title || 'New Chat'}
              </h2>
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
          </div>

          <div className="row" style={{ gap: 6 }}>
            <button
              type="button"
              className={`secondary ${showMemory ? 'tab active' : ''}`}
              onClick={() => setShowMemory((v) => !v)}
            >
              🧠 Memory
            </button>
            <button
              type="button"
              className={`secondary ${showInstructions ? 'tab active' : ''}`}
              onClick={() => setShowInstructions((v) => !v)}
            >
              ⚙ System Prompt
            </button>
          </div>
        </div>

        {showMemory && (
          <MemoryDrawer activeConvId={activeConvId} onClose={() => setShowMemory(false)} />
        )}

        {showInstructions && (
          <div className="sys-prompt-box">
            <label style={{ marginTop: 0 }}>Custom Instructions (applies to this conversation)</label>
            <div className="row">
              <div className="col">
                <input
                  value={systemPrompt}
                  onChange={(e) => setSystemPrompt(e.target.value)}
                  placeholder="e.g. Always reply concisely in Vietnamese with clean code examples."
                />
              </div>
              {activeConvId && (
                <button type="button" className="secondary" onClick={saveSystemPrompt}>Save</button>
              )}
            </div>
          </div>
        )}

        {!status?.memory_ok && status?.memory_reason && (
          <div className="error" style={{ marginBottom: 10 }}>{status.memory_reason}</div>
        )}

        <div ref={scrollRef} className="chat-messages">
          {messages.length === 0 ? (
            <div className="muted" style={{ textAlign: 'center', marginTop: 60 }}>
              Start chatting with <b>Qwen4-35B-A3B</b>, attach a PDF/code file, or type <span className="mono">/img ...</span> to generate an image inline.
            </div>
          ) : (
            messages.map((m, i) => (
              <div key={m.id ?? i} className={`msg-bubble ${m.role === 'user' ? 'msg-user' : 'msg-assistant'}`}>
                <div className="msg-head">
                  <span className="muted">
                    {m.role === 'user' ? 'You' : `Assistant (${m.backend || 'strata'})`}
                  </span>
                  <div className="row" style={{ gap: 4 }}>
                    {m.content && (
                      <button
                        type="button"
                        className="icon-btn"
                        onClick={() => copyMessage(m.content, i)}
                      >
                        {copiedIdx === i ? 'Copied' : 'Copy'}
                      </button>
                    )}
                    {m.role === 'assistant' && !m.image_job_id && i === messages.length - 1 && !busy && (
                      <button type="button" className="icon-btn" onClick={regenerate}>
                        ↻ Regenerate
                      </button>
                    )}
                  </div>
                </div>

                {m.memory_saved && (
                  <div className="muted" style={{ marginBottom: 6 }}>
                    🧠 Saved memory: <b>{m.memory_saved}</b>
                  </div>
                )}

                {m.sources && m.sources.length > 0 && (
                  <div className="sources-row">
                    {m.sources.map((s) => (
                      <a
                        key={s.index}
                        href={s.url}
                        target="_blank"
                        rel="noreferrer"
                        className="source-chip"
                        title={s.url}
                      >
                        [{s.index}] {s.title.slice(0, 38)}
                      </a>
                    ))}
                  </div>
                )}

                {m.suggest_browser_use && (
                  <div className="browser-hint-box">
                    <span>💡 {m.browser_hint || 'Web nhanh không lấy đủ dữ liệu. Bật Browser-Use để AI tự mở Chrome đọc trang.'}</span>
                    {!busy && (
                      <button
                        type="button"
                        className="secondary"
                        onClick={() => {
                          if (m.origin_prompt) {
                            void retryWithBrowserUse(m.origin_prompt)
                          } else {
                            setUseBrowser(true)
                          }
                        }}
                      >
                        🧭 Bật Browser-Use & thử lại
                      </button>
                    )}
                  </div>
                )}

                {m.reasoning_content && (
                  <details className="thinking-box">
                    <summary>Thinking / Reasoning</summary>
                    <div className="thinking-body">{m.reasoning_content}</div>
                  </details>
                )}

                {m.image_job_id ? (
                  <div>
                    <div className="muted" style={{ marginBottom: 6 }}>{m.content}</div>
                    <img
                      src={`/api/jobs/${m.image_job_id}/output`}
                      alt={m.content}
                      className="chat-inline-img"
                    />
                    <div style={{ marginTop: 6 }}>
                      <a href={`/api/jobs/${m.image_job_id}/output?download=1`} style={{ textDecoration: 'none' }}>
                        <button type="button" className="secondary">Download PNG</button>
                      </a>
                    </div>
                  </div>
                ) : m.role === 'assistant' ? (
                  m.content ? (
                    <MarkdownMessage content={m.content} />
                  ) : (
                    <span className="muted">{busy && i === messages.length - 1 ? 'Thinking...' : ''}</span>
                  )
                ) : (
                  <div style={{ whiteSpace: 'pre-wrap' }}>{m.content}</div>
                )}
              </div>
            ))
          )}
        </div>

        {browserSuggestion && !busy && (
          <div className="browser-hint-box">
            <span>💡 {browserSuggestion.hint}</span>
            <div className="row" style={{ gap: 6 }}>
              <button
                type="button"
                className="secondary"
                onClick={() => {
                  const p = browserSuggestion.prompt
                  setBrowserSuggestion(null)
                  if (p) {
                    void retryWithBrowserUse(p)
                  } else {
                    setUseBrowser(true)
                  }
                }}
              >
                🧭 Bật Browser-Use & thử lại
              </button>
              <button type="button" className="icon-btn" onClick={() => setBrowserSuggestion(null)}>×</button>
            </div>
          </div>
        )}

        {attachment && (
          <div className="att-pill">
            <span>
              {attachment.kind === 'image' ? '🖼️' : '📎'} {attachment.filename}
              {attachment.kind === 'text' ? ` (${attachment.chars} chars)` : ' (Image edit mode)'}
            </span>
            <button type="button" className="icon-btn" onClick={() => setAttachment(null)}>×</button>
          </div>
        )}

        <form onSubmit={send}>
          <input
            ref={fileInputRef}
            type="file"
            style={{ display: 'none' }}
            accept=".txt,.md,.py,.js,.ts,.tsx,.jsx,.json,.csv,.yaml,.yml,.log,.html,.css,.sql,.pdf,image/png,image/jpeg,image/webp"
            onChange={handleFileSelect}
          />
          <textarea
            value={input}
            onChange={(e) => setInput(e.target.value)}
            onKeyDown={handleKeyDown}
            placeholder={
              imageMode
                ? 'Describe the image to generate... (Enter to generate)'
                : attachment?.kind === 'image'
                  ? 'Describe how to edit the attached image... (Enter to run)'
                  : 'Message Qwen4... (Enter to send, Shift+Enter for newline, or /img <prompt>)'
            }
            rows={3}
          />
          <div className="row" style={{ justifyContent: 'space-between', marginTop: 8 }}>
            <div className="row" style={{ gap: 8 }}>
              <button
                type="button"
                className="secondary"
                disabled={busy}
                onClick={() => fileInputRef.current?.click()}
                title="Attach text/code/PDF or an image to edit"
              >
                📎 Attach
              </button>
              <button
                type="button"
                className={`secondary ${useBrowser ? 'tab active' : ''}`}
                disabled={busy}
                onClick={() => setUseBrowser((v) => !v)}
                title="Autonomous Chrome agent via browser-use (or type /browse <task>)"
              >
                🧭 {useBrowser ? 'Browser-Use: ON' : 'Browser-Use'}
              </button>
              <button
                type="button"
                className={`secondary ${imageMode ? 'tab active' : ''}`}
                disabled={busy}
                onClick={() => setImageMode((v) => !v)}
                title="Generate an image directly in chat"
              >
                🎨 {imageMode ? 'Image: ON' : 'Image'}
              </button>
              <label style={{ display: 'flex', alignItems: 'center', gap: 5, margin: 0, cursor: 'pointer' }}>
                <input
                  type="checkbox"
                  checked={reasoning}
                  onChange={(e) => setReasoning(e.target.checked)}
                  style={{ width: 'auto' }}
                />
                XHigh
              </label>
            </div>

            {busy ? (
              <button type="button" className="danger" onClick={stopStreaming}>
                ■ Stop
              </button>
            ) : (
              <button type="submit" disabled={!input.trim()}>
                Send
              </button>
            )}
          </div>
        </form>
        {err && <div className="error">{err}</div>}
      </section>
    </div>
  )
}
