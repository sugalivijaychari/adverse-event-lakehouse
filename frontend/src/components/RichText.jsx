/**
 * Renders the assistant's short answers: paragraphs, "- " bullet lists, **bold** and
 * `code`. Everything becomes React elements, so no HTML from the model is ever injected.
 */
function inline(text) {
  return text.split(/(`[^`]+`|\*\*[^*]+\*\*)/g).map((part, i) => {
    if (part.length > 2 && part.startsWith('`') && part.endsWith('`')) return <code key={i}>{part.slice(1, -1)}</code>
    if (part.length > 4 && part.startsWith('**') && part.endsWith('**')) return <strong key={i}>{part.slice(2, -2)}</strong>
    return part
  })
}

export function RichText({ text }) {
  const blocks = []
  let list = null
  for (const raw of (text ?? '').split('\n')) {
    const line = raw.trim()
    const item = line.match(/^(?:[-*•]|\d+[.)])\s+(.*)$/)
    if (item) {
      if (!list) {
        list = []
        blocks.push({ type: 'ul', items: list })
      }
      list.push(item[1])
      continue
    }
    list = null
    if (line) blocks.push({ type: 'p', text: line.replace(/^#+\s*/, '') })
  }
  return (
    <div className="rich-text">
      {blocks.map((b, i) =>
        b.type === 'ul' ? (
          <ul key={i}>
            {b.items.map((it, j) => (
              <li key={j}>{inline(it)}</li>
            ))}
          </ul>
        ) : (
          <p key={i}>{inline(b.text)}</p>
        ),
      )}
    </div>
  )
}
