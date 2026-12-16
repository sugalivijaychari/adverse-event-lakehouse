import { useEffect, useState } from 'react'
import { api } from '../api.js'

const POLL_MS = 30_000

const EXTRACTOR_LABELS = {
  rules: 'Rules',
  claude: 'Claude + rules',
  bedrock: 'Claude on Bedrock + rules',
  auto: 'Auto (LLM + rules)',
}

/** Top-bar pill showing API/DB health and which extractor the backend uses. Polls every 30 s. */
export function HealthPill() {
  const [health, setHealth] = useState(null)
  const [offline, setOffline] = useState(false)

  useEffect(() => {
    let cancelled = false
    async function check() {
      try {
        const h = await api.health()
        if (!cancelled) {
          setHealth(h)
          setOffline(false)
        }
      } catch {
        if (!cancelled) setOffline(true)
      }
    }
    check()
    const timer = setInterval(check, POLL_MS)
    return () => {
      cancelled = true
      clearInterval(timer)
    }
  }, [])

  if (offline) {
    return (
      <span className="health-pill health-bad" title="GET /api/health failed">
        <span className="health-dot" /> API offline
      </span>
    )
  }
  if (!health) {
    return (
      <span className="health-pill">
        <span className="health-dot" /> Checking API…
      </span>
    )
  }

  const dbOk = health.db !== false
  const extractor = EXTRACTOR_LABELS[health.extractor] ?? health.extractor ?? 'unknown'
  return (
    <span
      className={dbOk ? 'health-pill health-ok' : 'health-pill health-warn'}
      title={`API ${health.status ?? 'ok'} · database ${dbOk ? 'connected' : 'unreachable'}` +
        (health.llm_model ? ` · LLM ${health.llm_model}, circuit ${health.llm_circuit}` : '')}
    >
      <span className="health-dot" />
      {dbOk ? 'API ok' : 'DB down'}
      <span className="health-sep" />
      Extractor: <strong>{extractor}</strong>
    </span>
  )
}
