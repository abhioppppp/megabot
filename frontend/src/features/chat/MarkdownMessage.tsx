import { Check, Copy } from 'lucide-react'
import { memo, useRef, useState, type ComponentProps } from 'react'
import ReactMarkdown, { type Components } from 'react-markdown'
import rehypeHighlight from 'rehype-highlight'
import remarkGfm from 'remark-gfm'

import { Button } from '@/components/ui/button'
import { citationNumberFromHref, remarkCitationMarkers } from '@/features/chat/citationMarkers'
import { CitationChip } from '@/features/chat/Citations'

const COPIED_RESET_MS = 1500

function CopyButton({ readText }: { readText: () => string }) {
  const [copied, setCopied] = useState(false)

  async function handleCopy() {
    await navigator.clipboard.writeText(readText())
    setCopied(true)
    setTimeout(() => setCopied(false), COPIED_RESET_MS)
  }

  return (
    <Button
      type="button"
      variant="ghost"
      size="icon-xs"
      className="absolute top-1.5 right-1.5 opacity-60 hover:opacity-100"
      onClick={() => void handleCopy()}
      aria-label={copied ? 'Copied' : 'Copy code'}
      title={copied ? 'Copied' : 'Copy code'}
    >
      {copied ? <Check /> : <Copy />}
    </Button>
  )
}

function CodeBlock({ children, node: _node, ...props }: ComponentProps<'pre'> & { node?: unknown }) {
  const preRef = useRef<HTMLPreElement>(null)
  return (
    <div className="group relative">
      <pre ref={preRef} {...props}>
        {children}
      </pre>
      <CopyButton readText={() => preRef.current?.textContent ?? ''} />
    </div>
  )
}

function ExternalLink({ node: _node, ...props }: ComponentProps<'a'> & { node?: unknown }) {
  const citationNumber = citationNumberFromHref(props.href)
  if (citationNumber !== null) {
    return <CitationChip n={citationNumber} />
  }
  return <a {...props} target="_blank" rel="noreferrer noopener" />
}

const MARKDOWN_COMPONENTS: Components = {
  pre: CodeBlock,
  a: ExternalLink,
}

const REMARK_PLUGINS = [remarkGfm, remarkCitationMarkers]
const REHYPE_PLUGINS = [rehypeHighlight]

export const MarkdownMessage = memo(function MarkdownMessage({ content }: { content: string }) {
  return (
    <div className="markdown">
      <ReactMarkdown
        remarkPlugins={REMARK_PLUGINS}
        rehypePlugins={REHYPE_PLUGINS}
        components={MARKDOWN_COMPONENTS}
      >
        {content}
      </ReactMarkdown>
    </div>
  )
})
