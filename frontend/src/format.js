// Small display helpers shared by every tab.

const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']

export const EMPTY = '—'

/** ISO timestamp -> local "16 Dec 2026, 14:05" */
export function formatDateTime(iso) {
  if (!iso) return EMPTY
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return String(iso)
  const hh = String(d.getHours()).padStart(2, '0')
  const mm = String(d.getMinutes()).padStart(2, '0')
  return `${d.getDate()} ${MONTHS[d.getMonth()]} ${d.getFullYear()}, ${hh}:${mm}`
}

/** ISO timestamp -> local "14:05:09" */
export function formatTime(iso) {
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return ''
  return [d.getHours(), d.getMinutes(), d.getSeconds()].map((n) => String(n).padStart(2, '0')).join(':')
}

/**
 * "YYYY-MM-DD" -> "16 Dec 2026". Parsed by hand: new Date("2026-12-16")
 * is UTC midnight and could show the previous day in western time zones.
 */
export function formatDate(value) {
  if (!value) return EMPTY
  const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(value)
  if (!m) return String(value)
  return `${Number(m[3])} ${MONTHS[Number(m[2]) - 1]} ${m[1]}`
}

/** "2026-11" -> "Nov 2026" */
export function formatMonth(value) {
  const m = /^(\d{4})-(\d{2})/.exec(value || '')
  if (!m) return value || EMPTY
  return `${MONTHS[Number(m[2]) - 1]} ${m[1]}`
}

export function formatBytes(bytes) {
  if (bytes == null) return EMPTY
  if (bytes < 1024) return `${bytes} B`
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`
}

export function formatNumber(n) {
  if (n == null) return EMPTY
  return Number(n).toLocaleString('en-US')
}

/** "not_recovered" -> "Not recovered", "call_center" -> "Call center" */
export function humanize(value) {
  if (value == null || value === '') return EMPTY
  const s = String(value).replace(/_/g, ' ')
  return s.charAt(0).toUpperCase() + s.slice(1)
}

const CHANNEL_LABELS = { email: 'Email', call_center: 'Call center', pdf: 'PDF', pdf_form: 'PDF form', patient_portal: 'Patient portal', fax: 'Fax', api: 'API', json: 'JSON', other: 'Other' }

/** Source channel code -> label ("pdf" -> "PDF") */
export function formatChannel(channel) {
  return CHANNEL_LABELS[channel] ?? humanize(channel)
}

/** Any field value -> display text ("—" for null / empty) */
export function displayValue(value) {
  if (value == null || value === '') return EMPTY
  if (typeof value === 'boolean') return value ? 'Yes' : 'No'
  if (Array.isArray(value)) return value.length ? value.map(humanize).join(', ') : EMPTY
  if (typeof value === 'object') return JSON.stringify(value)
  return String(value)
}

/** Patient summary like "JD · 54y · F" */
export function formatPatient(initials, age, sex) {
  const parts = [initials, age != null ? `${age}y` : null, sex].filter(Boolean)
  return parts.length ? parts.join(' · ') : EMPTY
}
