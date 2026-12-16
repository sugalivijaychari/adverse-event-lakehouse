import { Fragment } from 'react'

function escapeRegExp(s) {
  return s.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')
}

const isWordChar = (ch) => !!ch && /[\p{L}\p{N}]/u.test(ch)

/**
 * Finds where each extracted value literally appears in the text
 * (case-insensitive, whole words only so initials like "AB" don't match "about").
 * Returns non-overlapping ranges sorted by position.
 */
export function findHighlights(text, terms) {
  const matches = []
  for (const { field, value } of terms) {
    const needle = value == null ? '' : String(value).trim()
    if (needle.length < 2) continue
    const re = new RegExp(escapeRegExp(needle), 'gi')
    for (const m of text.matchAll(re)) {
      const start = m.index
      const end = start + m[0].length
      if (isWordChar(text[start - 1]) || isWordChar(text[end])) continue
      matches.push({ start, end, field })
    }
  }
  // Earliest first; at the same start the longer match wins. Drop overlaps.
  matches.sort((a, b) => a.start - b.start || b.end - a.end)
  const result = []
  let lastEnd = -1
  for (const m of matches) {
    if (m.start >= lastEnd) {
      result.push(m)
      lastEnd = m.end
    }
  }
  return result
}

/** Raw text with <mark> around each found value. `terms` = [{ field, value }] */
export function HighlightedText({ text, terms }) {
  if (!text) return <span className="muted">(no text extracted)</span>
  const ranges = findHighlights(text, terms)
  const parts = []
  let cursor = 0
  ranges.forEach((r, i) => {
    if (r.start > cursor) parts.push(<Fragment key={`t${i}`}>{text.slice(cursor, r.start)}</Fragment>)
    parts.push(
      <mark key={`m${i}`} className={`hl hl-${r.field}`} title={r.field}>
        {text.slice(r.start, r.end)}
      </mark>,
    )
    cursor = r.end
  })
  if (cursor < text.length) parts.push(<Fragment key="end">{text.slice(cursor)}</Fragment>)
  return <>{parts}</>
}
