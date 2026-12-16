import { humanize } from '../format.js'
import { LayerDot } from './LayerPill.jsx'

const STAGES = [
  { key: 'bronze', label: 'Bronze' },
  { key: 'silver', label: 'Silver' },
  { key: 'gold', label: 'Gold' },
]

// Stage status -> look. Every status has an icon and a word, so the tracker
// still reads correctly without color.
const STATUS = {
  ok: { tone: 'ok', icon: '✓', label: 'OK' },
  duplicate: { tone: 'warn', icon: '⊘', label: 'Duplicate blocked' },
  quarantined: { tone: 'bad', icon: '!', label: 'Quarantined' },
  no_change: { tone: 'info', icon: '=', label: 'No change' },
  skipped: { tone: 'skip', icon: '–', label: 'Skipped' },
  error: { tone: 'bad', icon: '✕', label: 'Error' },
}

function statusInfo(status) {
  return STATUS[status] ?? { tone: 'skip', icon: '?', label: humanize(status) }
}

/** Always returns the three stages in order; a stage the backend did not report counts as skipped. */
function normalizeStages(stages) {
  const byKey = Object.fromEntries((stages ?? []).map((s) => [s.stage, s]))
  return STAGES.map(({ key, label }) => ({
    key,
    label,
    ...(byKey[key] ?? { status: 'skipped', message: 'Not reached' }),
  }))
}

/** Bronze -> Silver -> Gold tracker for one PipelineResult. */
export function StageTracker({ stages }) {
  return (
    <ol className="tracker">
      {normalizeStages(stages).map((step) => {
        const info = statusInfo(step.status)
        return (
          <li key={step.key} className={`tracker-step tone-${info.tone}`}>
            <div className="tracker-head">
              <span className="tracker-layer">
                <LayerDot layer={step.key} /> {step.label}
              </span>
              {step.duration_ms != null && step.status !== 'skipped' && (
                <span className="tracker-ms">{step.duration_ms} ms</span>
              )}
            </div>
            <div className="tracker-status">
              <span className="tracker-icon" aria-hidden="true">
                {info.icon}
              </span>
              {info.label}
            </div>
            {step.message && <p className="tracker-message">{step.message}</p>}
          </li>
        )
      })}
    </ol>
  )
}

/** One-line version for the "recent results" list. */
export function MiniTracker({ stages }) {
  return (
    <span className="mini-tracker">
      {normalizeStages(stages).map((step) => {
        const info = statusInfo(step.status)
        return (
          <span key={step.key} className={`mini-step tone-${info.tone}`} title={`${step.label}: ${info.label}`}>
            <span aria-hidden="true">{info.icon}</span> {step.label}
          </span>
        )
      })}
    </span>
  )
}
