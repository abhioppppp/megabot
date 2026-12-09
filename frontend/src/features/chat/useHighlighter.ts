import { useEffect, useState, type ComponentProps } from 'react'
import type ReactMarkdown from 'react-markdown'

export type RehypePlugins = NonNullable<ComponentProps<typeof ReactMarkdown>['rehypePlugins']>

const NO_PLUGINS: RehypePlugins = []
const CODE_FENCE_PATTERN = /^\s{0,3}(```|~~~)/m

let loadedPlugins: RehypePlugins | null = null
let pendingPlugins: Promise<RehypePlugins> | null = null

export function hasCodeFence(markdown: string): boolean {
  return CODE_FENCE_PATTERN.test(markdown)
}

export function loadHighlighter(): Promise<RehypePlugins> {
  pendingPlugins ??= Promise.all([import('rehype-highlight'), import('highlight.js/styles/github-dark.css')]).then(([module]) => {
    const plugins: RehypePlugins = [[module.default, { detect: false }]]
    loadedPlugins = plugins
    return plugins
  })
  return pendingPlugins
}

export function useHighlighter(needed: boolean): RehypePlugins {
  const [plugins, setPlugins] = useState<RehypePlugins | null>(loadedPlugins)
  useEffect(() => {
    if (!needed || plugins !== null) {
      return
    }
    let active = true
    void loadHighlighter().then((loaded) => {
      if (active) {
        setPlugins(loaded)
      }
    })
    return () => {
      active = false
    }
  }, [needed, plugins])
  return needed && plugins !== null ? plugins : NO_PLUGINS
}
