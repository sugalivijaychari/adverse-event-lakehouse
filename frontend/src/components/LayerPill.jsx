import { humanize } from '../format.js'

// Medallion layer names. Colors live in styles.css (--bronze, --silver, ...).
const LAYER_LABELS = {
  bronze: 'Bronze',
  silver: 'Silver',
  gold: 'Gold',
  quarantined: 'Quarantined',
}

/** Normalizes "quarantine" / "quarantined" to one key. */
export function layerKey(layer) {
  return layer === 'quarantine' ? 'quarantined' : layer
}

/** Colored dot for a layer (bronze / silver / gold / quarantined). */
export function LayerDot({ layer }) {
  return <span className={`layer-dot layer-${layerKey(layer)}`} aria-hidden="true" />
}

/** Pill showing which layer a document reached: dot + name, never color alone. */
export function LayerPill({ layer }) {
  const key = layerKey(layer)
  return (
    <span className={`layer-pill layer-${key}`}>
      <LayerDot layer={key} />
      {LAYER_LABELS[key] ?? humanize(layer)}
    </span>
  )
}
