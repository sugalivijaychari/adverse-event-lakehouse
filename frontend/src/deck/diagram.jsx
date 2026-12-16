// Everything a slide needs to draw a diagram. Every diagram is drawn on a canvas of fixed
// size (the slide's 1280 pixels less its margins), so a point is pixels from its top-left
// corner; DeckView scales the whole slide to the screen.

export const CANVAS_WIDTH = 1152

// What a box is, shown by its colour. Every box also carries words, so colour is never the only cue.
export const TONES = {
  code: { stroke: '#0d9488', fill: '#e6f4f1', dashed: false, name: 'Our code' },
  bronze: { stroke: '#b0742f', fill: '#f8efe4', dashed: false, name: 'Bronze' },
  silver: { stroke: '#6b7785', fill: '#eef1f4', dashed: false, name: 'Silver' },
  gold: { stroke: '#b38b12', fill: '#fbf3d9', dashed: false, name: 'Gold' },
  alert: { stroke: '#c2410c', fill: '#fdeee6', dashed: false, name: 'Quarantine / deadline' },
  lake: { stroke: '#7c3aed', fill: '#f1ebfe', dashed: false, name: 'Databricks' },
  store: { stroke: '#64748b', fill: '#ffffff', dashed: false, name: 'Stored data' },
  outside: { stroke: '#64748b', fill: 'transparent', dashed: true, name: 'Outside the system' },
  plain: { stroke: '#cbd5e1', fill: '#ffffff', dashed: false, name: '' },
}
const WIRE_COLOUR = '#64748b'

// ------------------------------------------------------------- geometry ----
const CORNER_RADIUS = 10
const HEAD_LENGTH = 11
const HEAD_HALF_WIDTH = 5.5

function pulledBack(start, end, distance) {
  const length = Math.hypot(end[0] - start[0], end[1] - start[1]) || 1
  const share = distance / length
  return [end[0] - (end[0] - start[0]) * share, end[1] - (end[1] - start[1]) * share]
}

/** An SVG path through the points in order, with every corner rounded. */
function roundedPath(points) {
  let path = `M${points[0][0]},${points[0][1]}`
  for (let i = 1; i < points.length - 1; i++) {
    const [before, corner, after] = [points[i - 1], points[i], points[i + 1]]
    const reach = Math.min(
      CORNER_RADIUS,
      Math.hypot(corner[0] - before[0], corner[1] - before[1]) / 2,
      Math.hypot(after[0] - corner[0], after[1] - corner[1]) / 2,
    )
    const entry = pulledBack(before, corner, reach)
    const exit = pulledBack(after, corner, reach)
    path += ` L${entry[0]},${entry[1]} Q${corner[0]},${corner[1]} ${exit[0]},${exit[1]}`
  }
  const last = points[points.length - 1]
  return `${path} L${last[0]},${last[1]}`
}

function arrowHead(start, tip) {
  const base = pulledBack(start, tip, HEAD_LENGTH)
  const length = Math.hypot(tip[0] - start[0], tip[1] - start[1]) || 1
  const ax = (-(tip[1] - start[1]) / length) * HEAD_HALF_WIDTH
  const ay = ((tip[0] - start[0]) / length) * HEAD_HALF_WIDTH
  return `${tip[0]},${tip[1]} ${base[0] + ax},${base[1] + ay} ${base[0] - ax},${base[1] - ay}`
}

// ----------------------------------------------------------- components ----
export function Canvas({ height, width = CANVAS_WIDTH, children }) {
  return (
    <div className="dk-canvas" style={{ width, height }}>
      {children}
    </div>
  )
}

/** The layer that holds the arrows. It comes before the boxes, so boxes paint over lines. */
export function Wires({ children }) {
  return <svg className="dk-wires">{children}</svg>
}

/** One arrow through the given points, corners rounded, arrowhead at the last point. */
export function Wire({ points, dashed = false, head = true, colour = WIRE_COLOUR }) {
  const tip = points[points.length - 1]
  const beforeTip = points[points.length - 2]
  const line = head ? [...points.slice(0, -1), pulledBack(beforeTip, tip, HEAD_LENGTH - 2)] : points
  return (
    <g>
      <path
        d={roundedPath(line)}
        fill="none"
        stroke={colour}
        strokeWidth={2}
        strokeLinecap="round"
        strokeDasharray={dashed ? '5 6' : undefined}
      />
      {head && <polygon points={arrowHead(beforeTip, tip)} fill={colour} />}
    </g>
  )
}

/** A box: a small heading (kicker), a title and a line of detail. Its colour says what it is. */
export function Node({ at, size, tone = 'plain', kicker, title, sub, align = 'center', top = false, children }) {
  const look = TONES[tone]
  return (
    <div
      className={`dk-node${align === 'left' ? ' dk-left' : ''}${top ? ' dk-top' : ''}`}
      style={{
        left: at[0],
        top: at[1],
        width: size[0],
        height: size[1],
        background: look.fill,
        border: `2px ${look.dashed ? 'dashed' : 'solid'} ${look.stroke}`,
      }}
    >
      {kicker && <div className="dk-kicker">{kicker}</div>}
      {title && <div className="dk-node-title">{title}</div>}
      {sub && <div className="dk-node-sub">{sub}</div>}
      {children}
    </div>
  )
}

/** A dashed boundary around boxes that belong together, with its name top-left. */
export function Zone({ at, size, label, tone }) {
  const look = tone ? TONES[tone] : null
  return (
    <div
      className="dk-zone"
      style={{
        left: at[0],
        top: at[1],
        width: size[0],
        height: size[1],
        border: `1.5px dashed ${look ? look.stroke : '#94a3b8'}`,
        background: look ? `${look.fill}66` : 'rgba(255, 255, 255, 0.5)',
      }}
    >
      <div className="dk-zone-label">{label}</div>
    </div>
  )
}

/** A short label centred on a point: the words on an arrow. */
export function Tag({ at, children, plain = false }) {
  return (
    <div className={`dk-tag${plain ? ' dk-plain' : ''}`} style={{ left: at[0], top: at[1] }}>
      {children}
    </div>
  )
}

/** The key to a diagram's colours, shown at the top right of a slide. */
export function Legend({ tones }) {
  return (
    <div className="dk-legend">
      {tones.map((tone) => (
        <span key={tone} className="dk-legend-item">
          <span
            className="dk-swatch"
            style={{
              background: TONES[tone].fill,
              border: `2px ${TONES[tone].dashed ? 'dashed' : 'solid'} ${TONES[tone].stroke}`,
            }}
          />
          {TONES[tone].name}
        </span>
      ))}
    </div>
  )
}

/** The three-bar medallion mark used in the app's header. */
export function Mark({ size = 30 }) {
  return (
    <span className="dk-mark" style={{ height: size }} aria-hidden="true">
      <span style={{ height: '28%', background: '#b0742f' }} />
      <span style={{ height: '52%', background: '#8a96a3' }} />
      <span style={{ height: '80%', background: '#c9a227' }} />
    </span>
  )
}
