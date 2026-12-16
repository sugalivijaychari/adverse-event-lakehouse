// The narrated walkthrough at #/video: a page of its own, so its address can be shared, with the
// player, its chapters, and the links worth sending (app, video, deck, API docs, code).
// The video file is served from S3 through CloudFront under /media/, not from this container.
import { useRef, useState } from 'react'
import { DECK_ROUTE } from '../deck/useDeck.js'

export const VIDEO_ROUTE = '#/video'
const VIDEO_SRC = '/media/ae-lakehouse-explainer.mp4'
const POSTER_SRC = '/media/ae-lakehouse-explainer-poster.jpg'
const REPO_URL = 'https://github.com/sugalivijaychari/adverse-event-lakehouse/tree/develop'

// [seconds, title]: the video's chapters, from its narration timings.
const CHAPTERS = [
  [0, 'The problem'],
  [47, 'The design'],
  [88, 'Bronze'],
  [122, 'Silver'],
  [210, 'Gold and CDC'],
  [263, 'Reliability'],
  [302, 'Warehouse and SQL'],
  [390, 'Databricks'],
  [427, 'Wrap-up'],
]

const clock = (seconds) => `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, '0')}`

function shareLinks() {
  const origin = window.location.origin
  return [
    ['Live app', `${origin}/`],
    ['Demo video', `${origin}/${VIDEO_ROUTE}`],
    ['Presentation', `${origin}/${DECK_ROUTE}`],
    ['API docs (Swagger)', `${origin}/api/docs`],
    ['Source code (GitHub)', REPO_URL],
  ]
}

export default function VideoPage() {
  const video = useRef(null)
  const [failed, setFailed] = useState(false)
  const [copied, setCopied] = useState(false)
  const links = shareLinks()

  const seek = (seconds) => {
    const player = video.current
    if (!player) return
    player.currentTime = seconds
    player.play().catch(() => {})
  }

  const copyAll = async () => {
    const text = links.map(([label, url]) => `${label}: ${url}`).join('\n')
    try {
      await navigator.clipboard.writeText(text)
      setCopied(true)
      setTimeout(() => setCopied(false), 2000)
    } catch {
      setCopied(false)
    }
  }

  return (
    <div className="video-page">
      <header className="topbar">
        <a className="brand video-brand" href="#/">
          <span className="brand-mark" aria-hidden="true">
            <span className="bm-bronze" />
            <span className="bm-silver" />
            <span className="bm-gold" />
          </span>
          <div>
            <div className="brand-title">Adverse Event Intake Lakehouse</div>
            <div className="brand-subtitle">Demo video · 8 minutes, narrated</div>
          </div>
        </a>
        <div className="topbar-right">
          <a className="deck-link" href="#/">
            ← Open the app
          </a>
          <a className="deck-link" href={DECK_ROUTE}>
            ▶ Presentation
          </a>
          <a className="deck-link" href={REPO_URL} target="_blank" rel="noreferrer">
            GitHub ↗
          </a>
          <a className="deck-link" href="/api/docs" target="_blank" rel="noreferrer">
            API docs ↗
          </a>
        </div>
      </header>

      <main className="video-main">
        <section className="video-stage">
          {failed ? (
            <div className="video-failed">
              The video could not load here. <a href={VIDEO_SRC}>Open the MP4 directly</a>.
            </div>
          ) : (
            <video
              ref={video}
              className="video-player"
              src={VIDEO_SRC}
              poster={POSTER_SRC}
              controls
              preload="metadata"
              playsInline
              onError={() => setFailed(true)}
            />
          )}
          <p className="video-caption">
            Messy safety reports in, audited cases out: the medallion pipeline, change data capture, reliability,
            the SQL warehouse, Databricks and the Claude features, walked through on the live app.
          </p>
        </section>

        <aside className="video-side">
          <div className="card">
            <div className="card-title">Chapters</div>
            <ol className="chapter-list">
              {CHAPTERS.map(([seconds, title]) => (
                <li key={seconds}>
                  <button type="button" className="chapter" onClick={() => seek(seconds)} disabled={failed}>
                    <span className="chapter-time">{clock(seconds)}</span>
                    <span>{title}</span>
                  </button>
                </li>
              ))}
            </ol>
          </div>

          <div className="card">
            <div className="card-header">
              <div className="card-title">Share these links</div>
              <button type="button" className="btn btn-small" onClick={copyAll}>
                {copied ? 'Copied ✓' : 'Copy all'}
              </button>
            </div>
            <ul className="share-list">
              {links.map(([label, url]) => (
                <li key={label}>
                  <span className="share-label">{label}</span>
                  <a href={url} target={url.startsWith('http') && !url.startsWith(window.location.origin) ? '_blank' : undefined} rel="noreferrer">
                    {url.replace(/^https?:\/\//, '')}
                  </a>
                </li>
              ))}
            </ul>
          </div>
        </aside>
      </main>
    </div>
  )
}
