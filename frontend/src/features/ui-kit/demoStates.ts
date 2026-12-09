export type DemoState = 'default' | 'hover' | 'focus' | 'disabled' | 'loading' | 'error'

export const ALL_STATES: readonly DemoState[] = ['default', 'hover', 'focus', 'disabled', 'loading', 'error']

export interface StateProps {
  'data-force-state'?: string
  disabled?: boolean
  loading?: boolean
  'aria-invalid'?: boolean
}

export function propsFor(state: DemoState): StateProps {
  switch (state) {
    case 'hover':
      return { 'data-force-state': 'hover' }
    case 'focus':
      return { 'data-force-state': 'focus' }
    case 'disabled':
      return { disabled: true }
    case 'loading':
      return { loading: true }
    case 'error':
      return { 'aria-invalid': true }
    case 'default':
      return {}
  }
}
