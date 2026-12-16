// Building blocks shared by the dashboard charts: card with a table-view
// toggle, legend, and a hover/focus tooltip.
import { useRef, useState } from 'react'

/**
 * Card around one chart. `table` is the same data as a plain table: the
 * "Table" button swaps it in, so no value is only reachable by hovering.
 */
export function ChartCard({ title, subtitle, legend, table, footer, children }) {
  const [showTable, setShowTable] = useState(false)
  return (
    <section className="card chart-card">
      <div className="card-header">
        <div>
          <h3 className="card-title">{title}</h3>
          {subtitle && <p className="card-subtitle">{subtitle}</p>}
        </div>
        {table && (
          <button
            type="button"
            className="btn btn-sm btn-ghost"
            aria-pressed={showTable}
            onClick={() => setShowTable((v) => !v)}
          >
            {showTable ? 'Show chart' : 'Show table'}
          </button>
        )}
      </div>
      {!showTable && legend}
      {showTable ? table : children}
      {footer && <div className="card-foot">{footer}</div>}
    </section>
  )
}

/** Series legend: a swatch the same shape as the mark (a bar), and the name in text color. */
export function Legend({ series }) {
  return (
    <ul className="legend">
      {series.map((s) => (
        <li key={s.key}>
          <span className="legend-swatch" style={{ background: s.color }} aria-hidden="true" />
          {s.label}
        </li>
      ))}
    </ul>
  )
}

/**
 * Tracks which data item (bar row / column group) is hovered or focused, and
 * where to draw the tooltip. Spread `targetProps(i)` on each hit target.
 */
export function useChartHover() {
  const containerRef = useRef(null)
  const [hover, setHover] = useState(null) // { index, x, y, flip }

  function show(index, event) {
    const container = containerRef.current
    if (!container) return
    const box = container.getBoundingClientRect()
    let x
    let y
    if (event.type.startsWith('pointer')) {
      x = event.clientX - box.left
      y = event.clientY - box.top
    } else {
      // keyboard focus: anchor to the focused element
      const r = event.currentTarget.getBoundingClientRect()
      x = r.left + r.width / 2 - box.left
      y = r.top + r.height / 2 - box.top
    }
    // Near the right edge, open the tooltip to the left of the pointer
    setHover({ index, x, y, flip: x > box.width * 0.6 })
  }

  const hide = () => setHover(null)

  const targetProps = (index) => ({
    tabIndex: 0,
    onPointerMove: (e) => show(index, e),
    onPointerLeave: hide,
    onFocus: (e) => show(index, e),
    onBlur: hide,
  })

  return { containerRef, hover, targetProps }
}

/** Floating readout: value first (strong), series name after, keyed by a short line in the series color. */
export function ChartTooltip({ hover, title, rows }) {
  if (!hover) return null
  return (
    <div
      className={hover.flip ? 'chart-tooltip flip' : 'chart-tooltip'}
      style={{ left: hover.x, top: hover.y }}
      aria-hidden="true"
    >
      <div className="tt-title">{title}</div>
      {rows.map((r) => (
        <div key={r.label} className="tt-row">
          {r.color && <span className="tt-key" style={{ background: r.color }} />}
          <strong className="tt-value">{r.value}</strong>
          <span className="tt-label">{r.label}</span>
        </div>
      ))}
    </div>
  )
}
