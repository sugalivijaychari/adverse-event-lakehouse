import { formatNumber } from '../../format.js'
import { ChartTooltip, useChartHover } from './ChartParts.jsx'

const PLOT_HEIGHT = 170 // px available to the tallest column
const LABEL_SPACE = 22 // px kept above the tallest column for its value label

/**
 * Grouped vertical columns: one group per x value (e.g. month), one column per series.
 *   groups: [{ id, label, values: { [seriesKey]: number } }]
 *   series: [{ key, label, color }]
 * The whole group (full plot height) is the hover/focus target.
 */
export function ColumnChart({ groups, series }) {
  const { containerRef, hover, targetProps } = useChartHover()
  const max = Math.max(1, ...groups.flatMap((g) => series.map((s) => g.values[s.key] ?? 0)))
  const hovered = hover ? groups[hover.index] : null

  return (
    <div className="col-chart" ref={containerRef}>
      <div className="col-groups">
        {groups.map((g, i) => (
          <div
            key={g.id}
            className={hover?.index === i ? 'col-group active' : 'col-group'}
            aria-label={`${g.label}: ${series.map((s) => `${s.label} ${g.values[s.key] ?? 0}`).join(', ')}`}
            {...targetProps(i)}
          >
            <div className="col-plot" style={{ height: PLOT_HEIGHT + LABEL_SPACE }}>
              {series.map((s) => {
                const value = g.values[s.key] ?? 0
                const height = value > 0 ? Math.max(2, (value / max) * PLOT_HEIGHT) : 0
                return (
                  <div className="col-item" key={s.key}>
                    <span className="bar-value">{formatNumber(value)}</span>
                    <div className="col" style={{ height, background: s.color }} />
                  </div>
                )
              })}
            </div>
            <div className="col-label">{g.label}</div>
          </div>
        ))}
      </div>

      <ChartTooltip
        hover={hover}
        title={hovered?.label}
        rows={
          hovered
            ? series.map((s) => ({ label: s.label, color: s.color, value: formatNumber(hovered.values[s.key] ?? 0) }))
            : []
        }
      />
    </div>
  )
}
