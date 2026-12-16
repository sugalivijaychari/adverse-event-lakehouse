// The frame every light slide shares, on the 1280 x 720 stage that DeckView scales to the
// screen. A slide makes one point: the title states it as a sentence, the diagram under it is
// the evidence, and one optional line below adds the consequence. What the presenter says
// beyond that lives in notes.js.
import { Legend } from './diagram.jsx'

export function Slide({ section, title, legend, caption, children }) {
  return (
    <section className="dk-slide">
      <div className="dk-slide-head">
        <div className="dk-section">{section}</div>
        {legend && <Legend tones={legend} />}
      </div>
      <h2 className="dk-title">{title}</h2>
      <div className="dk-body">{children}</div>
      {caption && <p className="dk-caption">{caption}</p>}
    </section>
  )
}
