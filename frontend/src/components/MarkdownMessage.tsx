import { useEffect, useMemo, useRef } from 'react'
import DOMPurify from 'dompurify'
import { marked } from 'marked'

marked.setOptions({
  breaks: true,
  gfm: true,
})

interface Props {
  content: string
}

export function MarkdownMessage({ content }: Props) {
  const containerRef = useRef<HTMLDivElement | null>(null)

  const html = useMemo(() => {
    const raw = marked.parse(content || '') as string
    return DOMPurify.sanitize(raw)
  }, [content])

  useEffect(() => {
    const root = containerRef.current
    if (!root) return
    const pres = root.querySelectorAll('pre')
    pres.forEach((pre) => {
      if (pre.querySelector('.code-copy-btn')) return
      const btn = document.createElement('button')
      btn.type = 'button'
      btn.className = 'code-copy-btn'
      btn.textContent = 'Copy'
      btn.onclick = async () => {
        const code = pre.querySelector('code')?.textContent || pre.textContent || ''
        try {
          await navigator.clipboard.writeText(code)
          btn.textContent = 'Copied!'
          setTimeout(() => { btn.textContent = 'Copy' }, 1500)
        } catch {
          btn.textContent = 'Failed'
        }
      }
      pre.style.position = 'relative'
      pre.appendChild(btn)
    })
  }, [html])

  return (
    <div
      ref={containerRef}
      className="md-body"
      dangerouslySetInnerHTML={{ __html: html }}
    />
  )
}
