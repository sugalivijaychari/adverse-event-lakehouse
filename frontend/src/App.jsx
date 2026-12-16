import { useCallback, useEffect, useRef, useState } from 'react'
import { HealthPill } from './components/HealthPill.jsx'
import ArchitectureTab from './components/ArchitectureTab.jsx'
import IngestTab from './components/IngestTab.jsx'
import DocumentsTab from './components/DocumentsTab.jsx'
import CasesTab from './components/CasesTab.jsx'
import QuarantineTab from './components/QuarantineTab.jsx'
import DashboardTab from './components/DashboardTab.jsx'
import SqlTab from './components/SqlTab.jsx'
import AssistantWidget from './components/AssistantWidget.jsx'
import DeckView from './deck/DeckView.jsx'
import VideoPage, { VIDEO_ROUTE } from './components/VideoPage.jsx'
import { DECK_ROUTE } from './deck/useDeck.js'

const TABS = [
  { id: 'architecture', label: 'Architecture' },
  { id: 'ingest', label: 'Ingest' },
  { id: 'documents', label: 'Documents' },
  { id: 'cases', label: 'Cases (Gold)' },
  { id: 'quarantine', label: 'Quarantine' },
  { id: 'dashboard', label: 'Dashboard' },
  { id: 'sql', label: 'SQL' },
]

const MAX_RECENT_RESULTS = 10

/** The presentation lives at #/deck and the demo video at #/video (works on any static host, no router needed). */
function useHash() {
  const [hash, setHash] = useState(window.location.hash)
  useEffect(() => {
    const onChange = () => setHash(window.location.hash)
    window.addEventListener('hashchange', onChange)
    return () => window.removeEventListener('hashchange', onChange)
  }, [])
  return hash
}

export default function App() {
  const hash = useHash()
  if (hash.startsWith(DECK_ROUTE)) return <DeckView />
  if (hash.startsWith(VIDEO_ROUTE)) return <VideoPage />
  return <Workspace />
}

function Workspace() {
  const [tab, setTab] = useState('architecture')

  // Selection lives here (not inside the tabs) so other tabs can link to a
  // specific document or case, e.g. "open case AE-2026-0101".
  const [selectedDocId, setSelectedDocId] = useState(null)
  const [selectedCaseId, setSelectedCaseId] = useState(null)

  // Ingest results survive switching tabs; newest first.
  const [ingestResults, setIngestResults] = useState([])

  const openDocument = useCallback((docId) => {
    setSelectedCaseId(null)
    setSelectedDocId(docId)
    setTab('documents')
  }, [])

  const openCase = useCallback((caseId) => {
    setSelectedDocId(null)
    setSelectedCaseId(caseId)
    setTab('cases')
  }, [])

  const resultCounter = useRef(0)
  const addIngestResult = useCallback((result, source) => {
    resultCounter.current += 1
    const entry = { ...result, source, receivedAt: new Date().toISOString(), key: resultCounter.current }
    setIngestResults((prev) => [entry, ...prev].slice(0, MAX_RECENT_RESULTS))
  }, [])

  const nav = { openDocument, openCase, goTo: setTab }

  return (
    <div className="app">
      <header className="topbar">
        <div className="brand">
          <span className="brand-mark" aria-hidden="true">
            <span className="bm-bronze" />
            <span className="bm-silver" />
            <span className="bm-gold" />
          </span>
          <div>
            <div className="brand-title">Adverse Event Intake Lakehouse</div>
            <div className="brand-subtitle">Unstructured → Bronze → Silver → Gold → PostgreSQL</div>
          </div>
        </div>
        <div className="topbar-right">
          <span className="synthetic-note">Synthetic demo data</span>
          <a className="deck-link" href={VIDEO_ROUTE}>
            🎬 Demo video
          </a>
          <a className="deck-link" href={DECK_ROUTE}>
            ▶ Presentation
          </a>
          <a className="deck-link" href="https://github.com/sugalivijaychari/adverse-event-lakehouse/tree/develop" target="_blank" rel="noreferrer">
            GitHub ↗
          </a>
          <a className="deck-link" href="/api/docs" target="_blank" rel="noreferrer" title="Interactive OpenAPI (Swagger) reference">
            API docs ↗
          </a>
          <HealthPill />
        </div>
      </header>

      <nav className="tabs" role="tablist" aria-label="Sections">
        {TABS.map((t) => (
          <button
            key={t.id}
            type="button"
            role="tab"
            aria-selected={tab === t.id}
            className={tab === t.id ? 'tab active' : 'tab'}
            onClick={() => setTab(t.id)}
          >
            {t.label}
          </button>
        ))}
      </nav>

      {/* Only the active tab is mounted, so each tab loads fresh data when opened. */}
      <main className="content" role="tabpanel">
        {tab === 'architecture' && <ArchitectureTab />}
        {tab === 'ingest' && <IngestTab results={ingestResults} onResult={addIngestResult} nav={nav} />}
        {tab === 'documents' && (
          <DocumentsTab selectedId={selectedDocId} onSelect={setSelectedDocId} nav={nav} />
        )}
        {tab === 'cases' && <CasesTab selectedId={selectedCaseId} onSelect={setSelectedCaseId} nav={nav} />}
        {tab === 'quarantine' && <QuarantineTab nav={nav} />}
        {tab === 'dashboard' && <DashboardTab nav={nav} />}
        {tab === 'sql' && <SqlTab />}
      </main>

      <AssistantWidget />
    </div>
  )
}
