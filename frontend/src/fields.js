// Labels and formatting for adverse-event fields, shared by the Silver
// (document) view and the Gold (case) view.
import { EMPTY, displayValue, formatDate, humanize } from './format.js'

const FIELD_LABELS = {
  case_id: 'Case ID',
  report_type: 'Report type',
  received_date: 'Received',
  reporter_type: 'Reporter type',
  reporter_country: 'Reporter country',
  patient_initials: 'Patient initials',
  patient_age: 'Age',
  patient_sex: 'Sex',
  suspect_drug: 'Suspect drug',
  drug_generic: 'Generic name',
  therapeutic_area: 'Therapeutic area',
  dose_text: 'Dose',
  event_verbatim: 'Event (verbatim)',
  event_pt: 'Event (preferred term)',
  onset_date: 'Onset date',
  is_serious: 'Serious',
  seriousness_criteria: 'Seriousness criteria',
  outcome: 'Outcome',
  first_received: 'First received',
}

const DATE_FIELDS = new Set(['received_date', 'onset_date', 'first_received'])
const HUMANIZED_FIELDS = new Set(['report_type', 'reporter_type', 'outcome'])
const SEX_LABELS = { M: 'Male', F: 'Female', U: 'Unknown' }

/** Fields shown for a Silver record, in display order. */
export const SILVER_FIELDS = [
  'case_id',
  'report_type',
  'received_date',
  'suspect_drug',
  'drug_generic',
  'dose_text',
  'event_verbatim',
  'event_pt',
  'onset_date',
  'is_serious',
  'seriousness_criteria',
  'outcome',
  'patient_initials',
  'patient_age',
  'patient_sex',
  'reporter_type',
  'reporter_country',
]

/** Attribute columns of a Gold case version (SCD2 tracks changes to these). */
export const CASE_ATTRIBUTES = [
  'suspect_drug',
  'drug_generic',
  'therapeutic_area',
  'dose_text',
  'event_verbatim',
  'event_pt',
  'onset_date',
  'is_serious',
  'seriousness_criteria',
  'outcome',
  'patient_initials',
  'patient_age',
  'patient_sex',
  'reporter_type',
  'reporter_country',
  'first_received',
]

/** Extracted values we look for (and highlight) in the raw document text. */
export const HIGHLIGHT_FIELDS = ['event_verbatim', 'dose_text', 'suspect_drug', 'patient_initials', 'case_id']

export function fieldLabel(key) {
  return FIELD_LABELS[key] ?? humanize(key)
}

export function formatField(key, value) {
  if (value == null || value === '') return EMPTY
  if (DATE_FIELDS.has(key)) return formatDate(value)
  if (HUMANIZED_FIELDS.has(key)) return humanize(value)
  if (key === 'patient_sex') return SEX_LABELS[value] ?? String(value)
  return displayValue(value)
}
