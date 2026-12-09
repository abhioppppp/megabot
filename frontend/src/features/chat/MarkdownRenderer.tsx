import { useClipboard } from '@mantine/hooks'
import { Check, Copy, ImageOff } from 'lucide-react'
import { Children, isValidElement, memo, useRef, type ComponentProps, type ReactNode } from 'react'
import ReactMarkdown, { type Components } from 'react-markdown'
import remarkGfm from 'remark-gfm'

import { Button } from '@/components/kit/Button'
import { CitationChip } from '@/features/chat/CitationChip'
import { citationNumberFromHref, remarkCitationMarkers } from '@/features/chat/citationMarkers'
import type { MarkdownMessageProps } from '@/features/chat/MarkdownMessage'
import { codeLanguage, isExternalHref } from '@/features/chat/markdownLinks'
import { hasCodeFence, useHighlighter } from '@/features/chat/useHighlighter'
import { cn } from '@/lib/utils'

const COPIED_RESET_MS = 1500

type WithNode<Props> = Props & { node?: unknown }

function languageOf(children: ReactNode): string | null {
  const code = Children.toArray(children).find(isValidElement)
  if (code === undefined) {
    return null
  }
  const props = code.props as { className?: unknown }
  return codeLanguage(typeof props.className === 'string' ? props.className : undefined)
}

function CodeBlock({ children, node: _node, ...props }: WithNode<ComponentProps<'pre'>>) {
  const preRef = useRef<HTMLPreElement>(null)
  const clipboard = useClipboard({ timeout: COPIED_RESET_MS })
  const language = languageOf(children)
  return (
    <div className="code-block">
      <div className="code-block-header">
        <span className="font-mono">{language ?? 'text'}</span>
        <Button
          variant="ghost"
          size="xs"
          className="h-6 px-1.5"
          aria-label={clipboard.copied ? 'Code copied' : 'Copy code'}
          onClick={() => clipboard.copy(preRef.current?.textContent ?? '')}
        >
          {clipboard.copied ? <Check aria-hidden="true" /> : <Copy aria-hidden="true" />}
          {clipboard.copied ? 'Copied' : 'Copy'}
        </Button>
      </div>
      <pre ref={preRef} {...props}>
        {children}
      </pre>
    </div>
  )
}

function MarkdownLink({ node: _node, href, children, ...props }: WithNode<ComponentProps<'a'>>) {
  const citationNumber = citationNumberFromHref(href)
  if (citationNumber !== null) {
    return <CitationChip n={citationNumber} />
  }
  if (!isExternalHref(href)) {
    return (
      <a href={href} {...props}>
        {children}
      </a>
    )
  }
  return (
    <a href={href} {...props} target="_blank" rel="noreferrer noopener">
      {children}
      <span className="sr-only"> (opens in a new tab)</span>
    </a>
  )
}

function MarkdownImage({ node: _node, src, alt }: WithNode<ComponentProps<'img'>>) {
  const label = alt?.trim() || 'image'
  if (typeof src !== 'string' || !isExternalHref(src)) {
    return <span className="text-muted-foreground">[{label}]</span>
  }
  return (
    <a href={src} target="_blank" rel="noreferrer noopener" className="inline-flex items-center gap-1">
      <ImageOff className="size-3.5" aria-hidden="true" />
      {label}
      <span className="sr-only"> (image link, opens in a new tab)</span>
    </a>
  )
}

function MarkdownTable({ node: _node, ...props }: WithNode<ComponentProps<'table'>>) {
  return (
    <div className="markdown-table" tabIndex={0} role="region" aria-label="Table">
      <table {...props} />
    </div>
  )
}

const MARKDOWN_COMPONENTS: Components = {
  pre: CodeBlock,
  a: MarkdownLink,
  img: MarkdownImage,
  table: MarkdownTable,
}

const REMARK_PLUGINS = [remarkGfm, remarkCitationMarkers]

export default memo(function MarkdownRenderer({ content, streaming = false }: MarkdownMessageProps) {
  const rehypePlugins = useHighlighter(hasCodeFence(content))
  return (
    <div className={cn('markdown', streaming && 'markdown-streaming')}>
      <ReactMarkdown
        remarkPlugins={REMARK_PLUGINS}
        rehypePlugins={rehypePlugins}
        components={MARKDOWN_COMPONENTS}
        skipHtml
      >
        {content}
      </ReactMarkdown>
    </div>
  )
})
