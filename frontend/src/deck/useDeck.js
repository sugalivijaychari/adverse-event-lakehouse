// Which slide is showing (moved by the keyboard and remembered in the address, e.g. #/deck/4),
// whether the speaker notes are open, and how much the fixed-size stage must scale to fit.
import { useCallback, useEffect, useRef, useState } from 'react'

export const DECK_ROUTE = '#/deck'
export const STAGE = { width: 1280, height: 720 }
const NEXT_KEYS = ['ArrowRight', 'ArrowDown', 'PageDown', ' ', 'Enter']
const PREVIOUS_KEYS = ['ArrowLeft', 'ArrowUp', 'PageUp', 'Backspace']

function slideInAddress(count) {
  const number = Number(window.location.hash.slice(DECK_ROUTE.length + 1))
  return Number.isInteger(number) && number >= 1 && number <= count ? number - 1 : 0
}

export function toggleFullScreen() {
  if (document.fullscreenElement) document.exitFullscreen()
  else document.documentElement.requestFullscreen?.()
}

export function useDeck(count) {
  const [index, setIndex] = useState(() => slideInAddress(count))
  const [scale, setScale] = useState(1)
  const [notesShown, setNotesShown] = useState(false)
  const frame = useRef(null)
  const toggleNotes = useCallback(() => setNotesShown((shown) => !shown), [])
  const go = useCallback((target) => setIndex(Math.min(count - 1, Math.max(0, target))), [count])

  // Keep the address in step without a history entry per slide, so Back leaves the deck.
  useEffect(() => {
    window.history.replaceState(null, '', `${DECK_ROUTE}/${index + 1}`)
  }, [index])

  useEffect(() => {
    const follow = () => {
      if (window.location.hash.startsWith(DECK_ROUTE)) setIndex(slideInAddress(count))
    }
    window.addEventListener('hashchange', follow)
    return () => window.removeEventListener('hashchange', follow)
  }, [count])

  useEffect(() => {
    const onKey = (event) => {
      if (event.ctrlKey || event.metaKey || event.altKey) return
      if (NEXT_KEYS.includes(event.key)) setIndex((i) => Math.min(count - 1, i + 1))
      else if (PREVIOUS_KEYS.includes(event.key)) setIndex((i) => Math.max(0, i - 1))
      else if (event.key === 'Home') setIndex(0)
      else if (event.key === 'End') setIndex(count - 1)
      else if (event.key.toLowerCase() === 'f') toggleFullScreen()
      else if (event.key.toLowerCase() === 'n') setNotesShown((shown) => !shown)
      else return
      event.preventDefault()
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [count])

  useEffect(() => {
    const element = frame.current
    if (!element) return undefined
    const fit = () => setScale(Math.min(element.clientWidth / STAGE.width, element.clientHeight / STAGE.height))
    fit()
    const observer = new ResizeObserver(fit)
    observer.observe(element)
    return () => observer.disconnect()
  }, [notesShown])

  return { index, go, scale, frame, notesShown, toggleNotes }
}
