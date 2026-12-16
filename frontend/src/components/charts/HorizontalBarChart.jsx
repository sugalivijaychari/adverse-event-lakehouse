import { formatNumber } from '../../format.js'
import { ChartTooltip, useChartHover } from './ChartParts.jsx'

/**
 * Grouped horizontal bars: one row per category, one thin bar per series.
 *   rows:   [{ id, label, sublabel?, values: { [seriesKey]: number } }]
 *   series: [{ key, label, color }]
 * Bar length = value / max. Each bar's value is printed at its tip.
 * The whole row is the hover/focus target, and its tooltip lists every series.
 */
export function HorizontalBarChart({ rows, series }) {
  const { containerRef, hover, targetProps } = useChartHover()
  const max = Math.max(1, ...rows.flatMap((r) => series.map((s) => r.values[s.key] ?? 0)))
  const hovered = hover ? rows[hover.index] : null

  return (
    <div className="hbar-chart" ref={containerRef}>
      {rows.map((row, i) => (
        <div
          key={row.id}
          className={hover?.index === i ? 'hbar-row active' : 'hbar-row'}
          aria-label={`${row.label}: ${series.map((s) => `${s.label} ${row.values[s.key] ?? 0}`).join(', ')}`}
          {...targetProps(i)}
        >
          <div className="hbar-label">
            <span className="hbar-name">{row.label}</span>
            {row.sublabel && <span className="hbar-sub">{row.sublabel}</span>}
          </div>
          <div className="hbar-bars">
            {series.map((s) => {
              const value = row.values[s.key] ?? 0
              return (
                <div className="hbar-line" key={s.key}>
                  <div
                    className="hbar"
                    // leave 3rem after the longest bar for its value label
                    style={{
                      width: value > 0 ? `max(2px, calc((100% - 3rem) * ${value / max}))` : 0,
                      background: s.color,
                    }}
                  />
                  <span className="bar-value">{formatNumber(value)}</span>
                </div>
              )
            })}
          </div>
        </div>
      ))}

      <ChartTooltip
        hover={hover}
        title={hovered && (hovered.sublabel ? `${hovered.label} · ${hovered.sublabel}` : hovered.label)}
        rows={
          hovered
            ? series.map((s) => ({ label: s.label, color: s.color, value: formatNumber(hovered.values[s.key] ?? 0) }))
            : []
        }
      />
    </div>
  )
}
