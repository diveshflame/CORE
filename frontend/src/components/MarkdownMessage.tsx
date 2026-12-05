import type { ReactNode } from 'react'

interface MarkdownMessageProps {
  text: string
}

function decodeHtmlEntities(input: string): string {
  return input
    .replace(/&#x([0-9a-f]+);/gi, (_, hex: string) => String.fromCodePoint(parseInt(hex, 16)))
    .replace(/&#(\d+);/g, (_, dec: string) => String.fromCodePoint(parseInt(dec, 10)))
    .replace(/&amp;/g, '&')
    .replace(/&lt;/g, '<')
    .replace(/&gt;/g, '>')
    .replace(/&quot;/g, '"')
    .replace(/&#39;|&apos;/g, "'")
}

function renderInline(line: string): ReactNode[] {
  const tokens: ReactNode[] = []
  const pattern = /(\*\*[^*]+\*\*|`[^`]+`)/g
  let lastIndex = 0
  let match: RegExpExecArray | null = pattern.exec(line)
  let key = 0

  while (match !== null) {
    if (match.index > lastIndex) {
      tokens.push(line.slice(lastIndex, match.index))
    }
    const segment = match[0]
    if (segment.startsWith('**') && segment.endsWith('**')) {
      tokens.push(<strong key={`b-${key++}`}>{segment.slice(2, -2)}</strong>)
    } else if (segment.startsWith('`') && segment.endsWith('`')) {
      tokens.push(
        <code key={`c-${key++}`} className="inline-code">
          {segment.slice(1, -1)}
        </code>,
      )
    }
    lastIndex = match.index + segment.length
    match = pattern.exec(line)
  }

  if (lastIndex < line.length) {
    tokens.push(line.slice(lastIndex))
  }
  return tokens
}

/**
 * Pure-React Markdown renderer (no dangerouslySetInnerHTML, safe against raw HTML injection).
 * Supports headings (### / ##), bullet/numbered lists, **bold**, and `inline code`.
 */
export function MarkdownMessage({ text }: MarkdownMessageProps) {
  const decoded = decodeHtmlEntities(text)
  const lines = decoded.split(/\r?\n/)
  const blocks: ReactNode[] = []
  let listItems: string[] = []
  let key = 0

  function flushList() {
    if (listItems.length > 0) {
      blocks.push(
        <ul key={`ul-${key++}`} className="md-list">
          {listItems.map((item, idx) => (
            <li key={idx}>{renderInline(item)}</li>
          ))}
        </ul>,
      )
      listItems = []
    }
  }

  for (const rawLine of lines) {
    const trimmed = rawLine.trim()
    if (!trimmed) {
      flushList()
      continue
    }

    const headingMatch = trimmed.match(/^#{1,4}\s+(.+)$/)
    if (headingMatch) {
      flushList()
      blocks.push(
        <div key={`h-${key++}`} className="md-heading">
          {renderInline(headingMatch[1])}
        </div>,
      )
      continue
    }

    const bulletMatch = trimmed.match(/^(?:[-*]|\d+\.)\s+(.+)$/)
    if (bulletMatch) {
      listItems.push(bulletMatch[1])
      continue
    }

    flushList()
    blocks.push(
      <p key={`p-${key++}`} className="md-para">
        {renderInline(trimmed)}
      </p>,
    )
  }

  flushList()
  return <div className="bubble-text">{blocks}</div>
}
