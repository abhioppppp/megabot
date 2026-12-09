import { Component, type ErrorInfo, type ReactNode } from 'react'

import { RecoveryScreen } from '@/components/RecoveryScreen'

interface ErrorBoundaryProps {
  children: ReactNode
  variant?: 'page' | 'region'
  resetKey?: string
}

interface ErrorBoundaryState {
  error: Error | null
  failedKey: string | undefined
}

function asError(value: unknown): Error {
  return value instanceof Error ? value : new Error(String(value))
}

export class ErrorBoundary extends Component<ErrorBoundaryProps, ErrorBoundaryState> {
  state: ErrorBoundaryState = { error: null, failedKey: undefined }

  static getDerivedStateFromError(error: unknown): Partial<ErrorBoundaryState> {
    return { error: asError(error) }
  }

  static getDerivedStateFromProps(props: ErrorBoundaryProps, state: ErrorBoundaryState): Partial<ErrorBoundaryState> | null {
    if (state.error !== null && state.failedKey !== undefined && props.resetKey !== state.failedKey) {
      return { error: null, failedKey: undefined }
    }
    return null
  }

  componentDidCatch(error: unknown, info: ErrorInfo) {
    this.setState({ failedKey: this.props.resetKey })
    console.error('Unhandled UI error', asError(error), info.componentStack)
  }

  reset = () => {
    this.setState({ error: null, failedKey: undefined })
  }

  render() {
    if (this.state.error === null) {
      return this.props.children
    }
    return <RecoveryScreen error={this.state.error} variant={this.props.variant ?? 'page'} onRetry={this.reset} />
  }
}
