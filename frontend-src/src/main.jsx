// global.css MUST be imported first: it holds the base tokens and component
// rules, and every page/component stylesheet imported after it (through App)
// is meant to override it. Importing it last made it silently win — which is
// how the Sign out button lost its light text and the admin search lost its
// width.
import './styles/global.css'
import React from 'react'
import ReactDOM from 'react-dom/client'
import App from './App'
import { APP_NAME } from './branding'
import { ErrorBoundary } from './components/ErrorBoundary'
import { ToastProvider } from './components/ui'
import { LangProvider } from './i18n/LangContext'

document.title = APP_NAME

ReactDOM.createRoot(document.getElementById('root')).render(
  <React.StrictMode>
    <ErrorBoundary>
      <LangProvider>
        <ToastProvider>
          <App />
        </ToastProvider>
      </LangProvider>
    </ErrorBoundary>
  </React.StrictMode>
)
