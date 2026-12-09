type MarkdownRendererModule = typeof import('@/features/chat/MarkdownRenderer')
type AnswerExtrasModule = typeof import('@/features/chat/AnswerExtras')

let markdownRenderer: Promise<MarkdownRendererModule> | null = null
let answerExtras: Promise<AnswerExtrasModule> | null = null

export function loadMarkdownRenderer(): Promise<MarkdownRendererModule> {
  markdownRenderer ??= import('@/features/chat/MarkdownRenderer')
  return markdownRenderer
}

export function loadAnswerExtras(): Promise<AnswerExtrasModule> {
  answerExtras ??= import('@/features/chat/AnswerExtras')
  return answerExtras
}

export function preloadAnswerChunks(): void {
  void loadMarkdownRenderer()
  void loadAnswerExtras()
}
