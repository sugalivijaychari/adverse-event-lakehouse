import { useEffect, useRef, useState } from 'react'
import { api } from '../api.js'
import { RichText } from './RichText.jsx'

const SUGGESTIONS = [
  'Explain the medallion architecture in this project',
  'How does CDC work here, and how does it reach Databricks?',
  'How many serious cases are there right now?',
  'Why do reports go to quarantine?',
  'Where is the Claude extractor in the code?',
]

/** Bottom-right chat: Claude answers questions about this project, with live data via read-only SQL. */
export default function AssistantWidget() {
  const [open, setOpen] = useState(false)
  const [messages, setMessages] = useState([]) // {role, content, queries?, error?, failed?}
  const [input, setInput] = useState('')
  const [busy, setBusy] = useState(false)
  const [usage, setUsage] = useState(null)
  const listRef = useRef(null)
  const inputRef = useRef(null)

  useEffect(() => {
    if (open && !usage) {
      api.assistantUsage().then(setUsage).catch(() => setUsage({ enabled: true, limit: 20, remaining: {} }))
    }
    if (open) inputRef.current?.focus()
  }, [open, usage])

  useEffect(() => {
    listRef.current?.scrollTo({ top: listRef.current.scrollHeight, behavior: 'smooth' })
  }, [messages, busy])

  useEffect(() => {
    if (!open) return undefined
    const onKey = (e) => e.key === 'Escape' && setOpen(false)
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [open])

  if (usage && !usage.enabled) return null
  const limit = usage?.limit ?? 20
  const remaining = usage?.remaining?.chat

  async function send(text) {
    const q = text.trim()
    if (!q || busy || remaining === 0) return
    const next = [...messages, { role: 'user', content: q }]
    setMessages(next)
    setInput('')
    setBusy(true)
    try {
      // Only answered turns go back as history (last 10 messages), so roles always alternate.
      const history = next.filter((m) => !m.error && !m.failed).slice(-10)
      const res = await api.chat(history.map(({ role, content }) => ({ role, content })))
      setMessages([...next, { role: 'assistant', content: res.answer, queries: res.queries }])
      setUsage((u) => ({ ...u, limit: res.limit, remaining: { ...u?.remaining, chat: res.remaining } }))
    } catch (err) {
      const failedTurn = { ...next[next.length - 1], failed: true }
      setMessages([...next.slice(0, -1), failedTurn, { role: 'assistant', content: err.message, error: true }])
      if (err.status === 429) setUsage((u) => ({ ...u, remaining: { ...u?.remaining, chat: 0 } }))
    } finally {
      setBusy(false)
    }
  }

  return (
    <>
      {open && (
        <section className="assistant-panel" role="dialog" aria-label="Project assistant">
          <header className="assistant-head">
            <div>
              <strong>Ask about this project</strong>
              <span>Claude · project docs + live data (read-only)</span>
            </div>
            <button type="button" className="btn btn-icon btn-ghost" onClick={() => setOpen(false)} aria-label="Close">
              ✕
            </button>
          </header>

          <div className="assistant-body" ref={listRef}>
            {messages.length === 0 && (
              <div className="assistant-welcome">
                <p>
                  Hi! Ask me how this lakehouse works: the architecture, the code, CDC, Databricks, or the data in
                  it right now.
                </p>
                <div className="ask-chips">
                  {SUGGESTIONS.map((s) => (
                    <button key={s} type="button" className="chip" onClick={() => send(s)} disabled={remaining === 0}>
                      {s}
                    </button>
                  ))}
                </div>
              </div>
            )}
            {messages.map((m, i) => (
              <div key={i} className={`bubble bubble-${m.role}${m.error ? ' bubble-error' : ''}`}>
                {m.role === 'assistant' && !m.error ? <RichText text={m.content} /> : m.content}
                {m.queries?.length > 0 && (
                  <details className="bubble-sql">
                    <summary>
                      Ran {m.queries.length} SQL {m.queries.length === 1 ? 'query' : 'queries'}
                    </summary>
                    {m.queries.map((q, j) => (
                      <pre key={j}>{q.query}</pre>
                    ))}
                  </details>
                )}
              </div>
            ))}
            {busy && <div className="bubble bubble-assistant bubble-typing">Thinking…</div>}
          </div>

          <form
            className="assistant-input"
            onSubmit={(e) => {
              e.preventDefault()
              send(input)
            }}
          >
            <textarea
              ref={inputRef}
              value={input}
              onChange={(e) => setInput(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === 'Enter' && !e.shiftKey) {
                  e.preventDefault()
                  send(input)
                }
              }}
              rows={2}
              maxLength={1000}
              placeholder={remaining === 0 ? 'Question limit reached for this session' : 'Ask a question…'}
              disabled={remaining === 0}
              aria-label="Your question"
            />
            <button type="submit" className="btn btn-primary" disabled={busy || !input.trim() || remaining === 0}>
              Send
            </button>
          </form>
          <footer className="assistant-foot">
            {remaining != null ? `${remaining} of ${limit} questions left this session` : ' '}
          </footer>
        </section>
      )}

      <button
        type="button"
        className={open ? 'assistant-fab open' : 'assistant-fab'}
        onClick={() => setOpen((o) => !o)}
        aria-expanded={open}
        aria-label={open ? 'Close the project assistant' : 'Open the project assistant'}
      >
        {open ? '✕' : '✨ Ask AI'}
      </button>
    </>
  )
}
