import { describe, expect, it } from 'vitest'

import { codeLanguage, isExternalHref } from '@/features/chat/markdownLinks'

describe('isExternalHref', () => {
  it('accepts http and https links', () => {
    expect(isExternalHref('https://example.com/page')).toBe(true)
    expect(isExternalHref('http://localhost:8000')).toBe(true)
  })

  it('rejects other schemes, relative links and missing values', () => {
    expect(isExternalHref('javascript:alert(1)')).toBe(false)
    expect(isExternalHref('mailto:someone@example.com')).toBe(false)
    expect(isExternalHref('/documents')).toBe(false)
    expect(isExternalHref(undefined)).toBe(false)
  })
})

describe('codeLanguage', () => {
  it('reads the language from highlight class names', () => {
    expect(codeLanguage('hljs language-python')).toBe('python')
    expect(codeLanguage('language-sql')).toBe('sql')
  })

  it('returns null without a language class', () => {
    expect(codeLanguage('hljs')).toBeNull()
    expect(codeLanguage(undefined)).toBeNull()
    expect(codeLanguage('language-')).toBeNull()
  })
})
