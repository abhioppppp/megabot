const LANGUAGE_PREFIX = 'language-'

export function isExternalHref(href: string | undefined): boolean {
  if (href === undefined) {
    return false
  }
  try {
    const url = new URL(href)
    return url.protocol === 'http:' || url.protocol === 'https:'
  } catch {
    return false
  }
}

export function codeLanguage(className: string | undefined): string | null {
  const token = className?.split(/\s+/).find((name) => name.startsWith(LANGUAGE_PREFIX))
  const language = token?.slice(LANGUAGE_PREFIX.length)
  return language === undefined || language === '' ? null : language
}
