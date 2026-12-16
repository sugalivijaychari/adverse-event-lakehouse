// The presentation at #/deck: one slide at a time on a stage scaled to the screen, the
// speaker notes under it when switched on (N), and a thin bar of controls at the bottom.
// It calls no API, so it works even when the backend is down.
import { SLIDES } from './slides/index.js'
import { STAGE, toggleFullScreen, useDeck } from './useDeck.js'
import './deck.css'

export default function DeckView() {
  const { index, go, scale, frame, notesShown, toggleNotes } = useDeck(SLIDES.length)
  const { View, notes } = SLIDES[index]
  const isLast = index === SLIDES.length - 1

  return (
    <div className="dk-root">
      <div ref={frame} className="dk-frame">
        <div style={{ width: STAGE.width * scale, height: STAGE.height * scale }}>
          <div
            className={`dk-stage${isLast ? '' : ' dk-clickable'}`}
            onClick={() => go(index + 1)}
            style={{ ...STAGE, transform: `scale(${scale})` }}
          >
            <View />
          </div>
        </div>
      </div>

      {notesShown && (
        <aside className="dk-notes">
          <div className="dk-notes-inner">
            <div className="dk-notes-head">Speaker notes · slide {index + 1}</div>
            {notes.map((paragraph) => (
              <p key={paragraph}>{paragraph}</p>
            ))}
          </div>
        </aside>
      )}

      <div className="dk-progress">
        <div style={{ width: `${((index + 1) / SLIDES.length) * 100}%` }} />
      </div>
      <footer className="dk-footer">
        <a href="#/" className="dk-control">
          ← Back to the app
        </a>
        <span className="dk-hint">Arrow keys or click to move · N for notes · F for full screen</span>
        <button type="button" className="dk-control" disabled={index === 0} onClick={() => go(index - 1)} aria-label="Previous slide">
          ‹
        </button>
        <span className="dk-count">
          {index + 1} / {SLIDES.length}
        </span>
        <button type="button" className="dk-control" disabled={isLast} onClick={() => go(index + 1)} aria-label="Next slide">
          ›
        </button>
        <button type="button" className={`dk-control${notesShown ? ' dk-on' : ''}`} onClick={toggleNotes} aria-pressed={notesShown}>
          Notes
        </button>
        <button type="button" className="dk-control" onClick={toggleFullScreen}>
          Full screen
        </button>
      </footer>
    </div>
  )
}
