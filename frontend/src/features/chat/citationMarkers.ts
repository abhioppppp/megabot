export const CITATION_HREF_PREFIX = '#cite-'

const MARKER_PATTERN = /\[(\d+(?:\s*,\s*\d+)*)\]/g

export type MarkerPiece = { kind: 'text'; value: string } | { kind: 'cite'; n: number }

export function splitCitationMarkers(text: string): MarkerPiece[] {
  const pieces: MarkerPiece[] = []
  let cursor = 0
  for (const match of text.matchAll(MARKER_PATTERN)) {
    const start = match.index
    const before = text.slice(cursor, start).trimEnd()
    if (before !== '') {
      pieces.push({ kind: 'text', value: before })
    }
    for (const number of (match[1] ?? '').split(',')) {
      pieces.push({ kind: 'cite', n: Number(number.trim()) })
    }
    cursor = start + match[0].length
  }
  if (cursor < text.length) {
    pieces.push({ kind: 'text', value: text.slice(cursor) })
  }
  return pieces
}

export function citationNumberFromHref(href: string | undefined): number | null {
  if (href === undefined || !href.startsWith(CITATION_HREF_PREFIX)) {
    return null
  }
  const number = Number(href.slice(CITATION_HREF_PREFIX.length))
  return Number.isInteger(number) && number > 0 ? number : null
}

interface MarkdownNode {
  type: string
  value?: string
  url?: string
  children?: MarkdownNode[]
}

const SKIPPED_PARENTS: ReadonlySet<string> = new Set(['link', 'linkReference', 'code', 'inlineCode', 'definition'])

function markerNodes(value: string): MarkdownNode[] {
  return splitCitationMarkers(value).map((piece) =>
    piece.kind === 'text'
      ? { type: 'text', value: piece.value }
      : { type: 'link', url: `${CITATION_HREF_PREFIX}${piece.n}`, children: [{ type: 'text', value: String(piece.n) }] },
  )
}

function replaceMarkers(node: MarkdownNode): void {
  if (node.children === undefined || SKIPPED_PARENTS.has(node.type)) {
    return
  }
  node.children = node.children.flatMap((child) => {
    if (child.type === 'text' && child.value !== undefined) {
      return markerNodes(child.value)
    }
    replaceMarkers(child)
    return [child]
  })
}

export function remarkCitationMarkers() {
  return (tree: MarkdownNode) => {
    replaceMarkers(tree)
  }
}
