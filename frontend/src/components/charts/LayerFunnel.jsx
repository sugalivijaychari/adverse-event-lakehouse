import { formatNumber } from '../../format.js'
import { ChartTooltip, useChartHover } from './ChartParts.jsx'

/**
 * Row counts per medallion layer, in pipeline order.
 *   steps: [{ key, label, description, value, color }]
 * Bars use the app's layer colors, but every row is also named in text,
 * so identity never depends on color alone (silver is a gray by design).
 */
export function LayerFunnel({ steps }) {
  const { containerRef, hover, targetProps } = useChartHover()
  const max = Math.max(1, ...steps.map((s) => s.value ?? 0))
  const bronze = steps[0]?.value ?? 0
  const hovered = hover ? steps[hover.index] : null

  return (
    <div className="hbar-chart funnel" ref={containerRef}>
      {steps.map((step, i) => {
        const value = step.value ?? 0
        return (
          <div
            key={step.key}
            className={hover?.index === i ? 'hbar-row active' : 'hbar-row'}
            aria-label={`${step.label}, ${step.description}: ${value}`}
            {...targetProps(i)}
          >
            <div className="hbar-label">
              <span className="hbar-name">{step.label}</span>
              <span className="hbar-sub">{step.description}</span>
            </div>
            <div className="hbar-bars">
              <div className="hbar-line">
                <div
                  className="hbar hbar-thick"
                  style={{
                    width: value > 0 ? `max(2px, calc((100% - 3rem) * ${value / max}))` : 0,
                    background: step.color,
                  }}
                />
                <span className="bar-value">{formatNumber(value)}</span>
              </div>
            </div>
          </div>
        )
      })}

      <ChartTooltip
        hover={hover}
        title={hovered && `${hovered.label} · ${hovered.description}`}
        rows={
          hovered
            ? [
                { label: 'rows', color: hovered.color, value: formatNumber(hovered.value ?? 0) },
                ...(bronze > 0 && hovered !== steps[0]
                  ? [{ label: 'of Bronze documents', value: `${Math.round(((hovered.value ?? 0) / bronze) * 100)}%` }]
                  : []),
              ]
            : []
        }
      />
    </div>
  )
}
