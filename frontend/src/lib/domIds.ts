export const COMPOSER_INPUT_ID = 'chat-composer-input'

export function focusComposerSoon() {
  requestAnimationFrame(() => document.getElementById(COMPOSER_INPUT_ID)?.focus())
}
