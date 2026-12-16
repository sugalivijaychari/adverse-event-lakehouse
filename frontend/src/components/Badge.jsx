import { humanize } from '../format.js'

/** Small rounded label. tone: neutral | info | success | warning | danger */
export function Badge({ tone = 'neutral', title, children }) {
  return (
    <span className={`badge badge-${tone}`} title={title}>
      {children}
    </span>
  )
}

// Overall PipelineResult.status -> badge tone + text
const RESULT_STATUS = {
  loaded: { tone: 'success', label: 'Loaded' },
  duplicate: { tone: 'warning', label: 'Duplicate' },
  quarantined: { tone: 'danger', label: 'Quarantined' },
  no_change: { tone: 'info', label: 'No change' },
  error: { tone: 'danger', label: 'Error' },
}

export function ResultStatusBadge({ status }) {
  const s = RESULT_STATUS[status] ?? { tone: 'neutral', label: humanize(status) }
  return <Badge tone={s.tone}>{s.label}</Badge>
}

// Per-stage status (pipeline events, StageTracker) -> badge tone + text
const STAGE_STATUS = {
  ok: { tone: 'success', label: 'OK' },
  duplicate: { tone: 'warning', label: 'Duplicate' },
  quarantined: { tone: 'danger', label: 'Quarantined' },
  no_change: { tone: 'info', label: 'No change' },
  skipped: { tone: 'neutral', label: 'Skipped' },
  error: { tone: 'danger', label: 'Error' },
}

export function StageStatusBadge({ status }) {
  const s = STAGE_STATUS[status] ?? { tone: 'neutral', label: humanize(status) }
  return <Badge tone={s.tone}>{s.label}</Badge>
}

/** Serious / Non-serious badge; the criteria are shown next to it. */
export function SeriousBadge({ isSerious, criteria }) {
  if (isSerious == null) return <Badge tone="neutral">Unknown</Badge>
  if (!isSerious) return <Badge tone="neutral">Non-serious</Badge>
  const list = (criteria ?? []).map(humanize)
  return (
    <span className="serious">
      <Badge tone="danger">Serious</Badge>
      {list.length > 0 && <span className="serious-criteria">{list.join(', ')}</span>}
    </span>
  )
}

/** "LLM" vs "Rules" extraction method */
export function MethodBadge({ method }) {
  if (!method) return null
  return <Badge tone={method === 'llm' ? 'info' : 'neutral'}>{method === 'llm' ? 'LLM' : humanize(method)}</Badge>
}
