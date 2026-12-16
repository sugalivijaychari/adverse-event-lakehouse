// Thin fetch helpers for the FastAPI backend.
// All URLs are relative (/api/...): Vite's dev proxy or nginx forwards them,
// so the same build works locally and in Docker.

export class ApiError extends Error {
  constructor(message, status) {
    super(message)
    this.name = 'ApiError'
    this.status = status
  }
}

// FastAPI errors look like {"detail": "text"}; validation errors (422) use
// {"detail": [{"loc": [...], "msg": "..."}]}. Turn either into one readable line.
function detailToMessage(detail) {
  if (typeof detail === 'string') return detail
  if (Array.isArray(detail)) {
    return detail
      .map((d) => (d && d.msg ? `${(d.loc || []).join('.')}: ${d.msg}` : JSON.stringify(d)))
      .join('; ')
  }
  return JSON.stringify(detail)
}

async function request(path, options = {}) {
  let response
  try {
    response = await fetch(`/api${path}`, options)
  } catch {
    throw new ApiError('Cannot reach the API. Is the backend running on port 8000?', 0)
  }

  const text = await response.text()
  let body = null
  if (text) {
    try {
      body = JSON.parse(text)
    } catch {
      body = text // e.g. an HTML error page from a proxy
    }
  }

  if (!response.ok) {
    let message
    if (body && typeof body === 'object' && 'detail' in body) {
      message = detailToMessage(body.detail)
    } else if ([502, 503, 504].includes(response.status)) {
      // The proxy (Vite or nginx) answered, but the backend behind it did not
      message = `The API is not reachable (${response.status}). Is the backend running?`
    } else {
      message = `${response.status} ${response.statusText || 'Request failed'}`
    }
    throw new ApiError(message, response.status)
  }
  return body
}

function postJson(path, payload, headers = {}) {
  return request(path, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', ...headers },
    body: payload === undefined ? undefined : JSON.stringify(payload),
  })
}

// One id per browser tab: the AI assistant's question limits are counted against it.
function sessionId() {
  let id = sessionStorage.getItem('ae-session')
  if (!id) {
    id = crypto.randomUUID ? crypto.randomUUID() : `s-${Date.now()}-${Math.random().toString(36).slice(2)}`
    sessionStorage.setItem('ae-session', id)
  }
  return id
}
const sessionHeader = () => ({ 'X-Session-Id': sessionId() })

export const api = {
  health: () => request('/health'),

  // Ingest
  listSamples: () => request('/samples'),
  ingestSample: (name) => postJson(`/samples/${encodeURIComponent(name)}/ingest`),
  samplePreview: (name) => request(`/samples/${encodeURIComponent(name)}/preview`),
  sampleFileUrl: (name) => `/api/samples/${encodeURIComponent(name)}/file`,
  uploadDocument: (file, sourceChannel) => {
    const form = new FormData()
    form.append('file', file)
    if (sourceChannel) form.append('source_channel', sourceChannel)
    // No Content-Type header: the browser sets the multipart boundary itself
    return request('/documents', { method: 'POST', body: form })
  },
  replayPipeline: () => postJson('/pipeline/replay'),

  // Bronze / Silver
  listDocuments: () => request('/documents'),
  getDocument: (docId) => request(`/documents/${encodeURIComponent(docId)}`),
  listQuarantine: () => request('/quarantine'),

  // Gold
  listCases: () => request('/cases'),
  getCase: (caseId) => request(`/cases/${encodeURIComponent(caseId)}`),
  getMetrics: () => request('/metrics'),

  // SQL console
  sqlExamples: () => request('/sql/examples'),
  runSql: (query) => postJson('/sql', { query }),

  // AI assistant (Claude): plain-English SQL and the project chat
  assistantUsage: () => request('/assistant/usage', { headers: sessionHeader() }),
  askSql: (question) => postJson('/assistant/sql', { question }, sessionHeader()),
  chat: (messages) => postJson('/assistant/chat', { messages }, sessionHeader()),

  // Databricks (Gold -> Delta, watermark CDC)
  databricksStatus: () => request('/databricks/status'),
  databricksSync: (fullRefresh = false) =>
    postJson(`/databricks/sync${fullRefresh ? '?full_refresh=true' : ''}`),
}
