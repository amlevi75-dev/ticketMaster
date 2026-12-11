/**
 * Error boundary.
 *
 * A render crash in React unmounts the whole tree, which the user experiences
 * as a blank page — the error goes to the console and nowhere else. This
 * catches it and puts the message on screen instead, so "blank page" becomes
 * "here is the exact error", for users and for debugging alike.
 */

import { Component } from 'react'

export class ErrorBoundary extends Component {
  constructor(props) {
    super(props)
    this.state = { error: null }
  }

  static getDerivedStateFromError(error) {
    return { error }
  }

  componentDidCatch(error, info) {
    console.error('Render crash:', error, info)
  }

  render() {
    if (this.state.error) {
      return (
        <div style={{ maxWidth: 720, margin: '48px auto', padding: '0 16px', fontFamily: 'system-ui, sans-serif' }}>
          <h2 style={{ margin: '0 0 8px', color: '#141a26', fontWeight: 600 }}>Something went wrong on this page</h2>
          <p style={{ margin: '0 0 16px', color: '#5b6472' }}>
            Reload to try again. If it keeps happening, send the details below to IT.
          </p>
          <button
            onClick={() => window.location.reload()}
            style={{ height: 36, padding: '0 14px', border: 'none', borderRadius: 6, background: '#1d4ed8', color: '#fff', fontWeight: 600, cursor: 'pointer' }}
          >
            Reload
          </button>
          <details style={{ marginTop: 20 }}>
            <summary style={{ cursor: 'pointer', color: '#5b6472' }}>Technical details</summary>
            <pre style={{
              marginTop: 8,
              background: '#f0f2f5',
              padding: 16,
              borderRadius: 8,
              whiteSpace: 'pre-wrap',
              overflowWrap: 'break-word',
              fontSize: 12,
            }}>
              {String(this.state.error?.stack || this.state.error)}
            </pre>
          </details>
        </div>
      )
    }
    return this.props.children
  }
}
