import { useEffect, useRef } from 'react'

/** Right-hand slide-over panel used for document and case details. Esc or the backdrop closes it. */
export function Drawer({ title, subtitle, onClose, children }) {
  const closeButtonRef = useRef(null)
  // Keep the latest onClose in a ref so the effect below runs only once
  // (re-running it on every render would keep stealing focus).
  const onCloseRef = useRef(onClose)
  useEffect(() => {
    onCloseRef.current = onClose
  })

  useEffect(() => {
    closeButtonRef.current?.focus()
    const onKey = (e) => {
      if (e.key === 'Escape') onCloseRef.current()
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [])

  return (
    <div
      className="drawer-backdrop"
      onMouseDown={(e) => {
        if (e.target === e.currentTarget) onClose()
      }}
    >
      <aside className="drawer" role="dialog" aria-modal="true" aria-label={title}>
        <header className="drawer-header">
          <div>
            <h2>{title}</h2>
            {subtitle && <div className="drawer-subtitle">{subtitle}</div>}
          </div>
          <button ref={closeButtonRef} type="button" className="btn btn-icon" onClick={onClose} aria-label="Close panel">
            ✕
          </button>
        </header>
        <div className="drawer-body">{children}</div>
      </aside>
    </div>
  )
}
