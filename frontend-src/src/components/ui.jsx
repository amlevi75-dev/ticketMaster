/**
 * Shared UI primitives.
 *
 * Small on purpose: icons, the logo mark, status/priority labels, toasts, and
 * an in-app confirm dialog. Every page reads status colours and priority
 * treatment from here (and global.css), so a status looks the same in a
 * table, a header, a chart legend and a timeline.
 */

import { createContext, useCallback, useContext, useEffect, useRef, useState } from 'react'
import { useLang } from '../i18n/LangContext'

/* ── Icons ─────────────────────────────────────────────────────────────
   Stroke icons (24px grid, 1.75 stroke), drawn in the Lucide idiom and
   inlined so there is no icon dependency. Decorative by default. */

const PATHS = {
  dashboard: 'M3 3h7v9H3zM14 3h7v5h-7zM14 12h7v9h-7zM3 16h7v5H3z',
  inbox: 'M22 12h-6l-2 3h-4l-2-3H2M5.45 5.11 2 12v6a2 2 0 0 0 2 2h16a2 2 0 0 0 2-2v-6l-3.45-6.89A2 2 0 0 0 16.76 4H7.24a2 2 0 0 0-1.79 1.11z',
  user: 'M19 21v-2a4 4 0 0 0-4-4H9a4 4 0 0 0-4 4v2M12 11a4 4 0 1 0 0-8 4 4 0 0 0 0 8z',
  userCheck: 'M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2M9 11a4 4 0 1 0 0-8 4 4 0 0 0 0 8zM16 11l2 2 4-4',
  plus: 'M12 5v14M5 12h14',
  check: 'M20 6 9 17l-5-5',
  checkSquare: 'M9 11l3 3L22 4M21 12v7a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h11',
  chart: 'M3 3v18h18M7 16v-4M12 16V8M17 16v-7',
  settings: 'M12 15a3 3 0 1 0 0-6 3 3 0 0 0 0 6zM19.4 15a1.65 1.65 0 0 0 .33 1.82l.06.06a2 2 0 1 1-2.83 2.83l-.06-.06a1.65 1.65 0 0 0-1.82-.33 1.65 1.65 0 0 0-1 1.51V21a2 2 0 1 1-4 0v-.09A1.65 1.65 0 0 0 9 19.4a1.65 1.65 0 0 0-1.82.33l-.06.06a2 2 0 1 1-2.83-2.83l.06-.06A1.65 1.65 0 0 0 4.68 15a1.65 1.65 0 0 0-1.51-1H3a2 2 0 1 1 0-4h.09A1.65 1.65 0 0 0 4.6 9a1.65 1.65 0 0 0-.33-1.82l-.06-.06a2 2 0 1 1 2.83-2.83l.06.06A1.65 1.65 0 0 0 9 4.68a1.65 1.65 0 0 0 1-1.51V3a2 2 0 1 1 4 0v.09a1.65 1.65 0 0 0 1 1.51 1.65 1.65 0 0 0 1.82-.33l.06-.06a2 2 0 1 1 2.83 2.83l-.06.06A1.65 1.65 0 0 0 19.4 9a1.65 1.65 0 0 0 1.51 1H21a2 2 0 1 1 0 4h-.09a1.65 1.65 0 0 0-1.51 1z',
  search: 'M11 19a8 8 0 1 0 0-16 8 8 0 0 0 0 16zM21 21l-4.35-4.35',
  filter: 'M22 3H2l8 9.46V19l4 2v-8.54L22 3z',
  x: 'M18 6 6 18M6 6l12 12',
  menu: 'M4 6h16M4 12h16M4 18h16',
  chevronLeft: 'M15 18l-6-6 6-6',
  chevronDown: 'M6 9l6 6 6-6',
  alert: 'M10.29 3.86 1.82 18a2 2 0 0 0 1.71 3h16.94a2 2 0 0 0 1.71-3L13.71 3.86a2 2 0 0 0-3.42 0zM12 9v4M12 17h.01',
  clock: 'M12 22a10 10 0 1 0 0-20 10 10 0 0 0 0 20zM12 6v6l4 2',
  paperclip: 'M21.44 11.05l-9.19 9.19a6 6 0 0 1-8.49-8.49l9.19-9.19a4 4 0 0 1 5.66 5.66l-9.2 9.19a2 2 0 0 1-2.83-2.83l8.49-8.48',
  upload: 'M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4M17 8l-5-5-5 5M12 3v12',
  file: 'M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8zM14 2v6h6',
  lock: 'M19 11H5a2 2 0 0 0-2 2v7a2 2 0 0 0 2 2h14a2 2 0 0 0 2-2v-7a2 2 0 0 0-2-2zM7 11V7a5 5 0 0 1 10 0v4',
  message: 'M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z',
  edit: 'M12 20h9M16.5 3.5a2.12 2.12 0 0 1 3 3L7 19l-4 1 1-4z',
  trash: 'M3 6h18M19 6l-1 14a2 2 0 0 1-2 2H8a2 2 0 0 1-2-2L5 6M10 11v6M14 11v6M9 6V4a1 1 0 0 1 1-1h4a1 1 0 0 1 1 1v2',
  logout: 'M9 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h4M16 17l5-5-5-5M21 12H9',
  globe: 'M12 22a10 10 0 1 0 0-20 10 10 0 0 0 0 20zM2 12h20M12 2a15.3 15.3 0 0 1 4 10 15.3 15.3 0 0 1-4 10 15.3 15.3 0 0 1-4-10 15.3 15.3 0 0 1 4-10z',
  download: 'M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4M7 10l5 5 5-5M12 15V3',
  key: 'M21 2l-2 2m-7.61 7.61a5.5 5.5 0 1 1-7.78 7.78 5.5 5.5 0 0 1 7.78-7.78zm0 0L15.5 7.5m0 0 3 3L22 7l-3-3m-3.5 3.5L19 4',
  activity: 'M22 12h-4l-3 9L9 3l-3 9H2',
  users: 'M17 21v-2a4 4 0 0 0-4-4H5a4 4 0 0 0-4 4v2M9 11a4 4 0 1 0 0-8 4 4 0 0 0 0 8zM23 21v-2a4 4 0 0 0-3-3.87M16 3.13a4 4 0 0 1 0 7.75',
  list: 'M8 6h13M8 12h13M8 18h13M3 6h.01M3 12h.01M3 18h.01',
  arrowRight: 'M5 12h14M12 5l7 7-7 7',
}

export function Icon({ name, size = 16, className = '', label, ...rest }) {
  const d = PATHS[name]
  if (!d) return null
  return (
    <svg
      className={`icon ${className}`}
      width={size}
      height={size}
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.75"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden={label ? undefined : 'true'}
      role={label ? 'img' : undefined}
      aria-label={label}
      focusable="false"
      {...rest}
    >
      <path d={d} />
    </svg>
  )
}

/* ── Logo mark ─────────────────────────────────────────────────────────
   A rounded square with a stylised "P" whose bowl doubles as a ticket
   notch — one shape, readable at 20px, brand red on navy. */

export function LogoMark({ size = 28 }) {
  return (
    <svg width={size} height={size} viewBox="0 0 32 32" aria-hidden="true" focusable="false">
      <rect width="32" height="32" rx="8" fill="#D63A55" />
      <path
        d="M10 24V8h7.2a5.6 5.6 0 0 1 0 11.2H14"
        fill="none"
        stroke="#fff"
        strokeWidth="3.2"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
      <circle cx="10" cy="24" r="1.6" fill="#fff" />
    </svg>
  )
}

/* ── Status & priority ─────────────────────────────────────────────── */

/** `kind` is 'ticket' or 'task' — they have different status vocabularies. */
export function StatusBadge({ status, kind = 'ticket' }) {
  const { t } = useLang()
  if (!status) return null
  return (
    <span className={`badge badge-${status}`}>
      {t(`${kind}.statusValue.${status}`)}
    </span>
  )
}

export function Priority({ value }) {
  const { t } = useLang()
  if (!value) return null
  return <span className={`prio prio-${value}`}>{t(`ticket.priorityValue.${value}`)}</span>
}

/** Status colours as concrete values, for charts (SVG can't read CSS vars in all renderers). */
export const STATUS_COLORS = {
  open: '#3b6fe0',
  pending: '#3b6fe0',
  in_progress: '#d98e04',
  on_hold: '#d0438a',
  resolved: '#2f9e5b',
  completed: '#2f9e5b',
  closed: '#8a93a2',
  cancelled: '#8a93a2',
}

export const PRIORITY_COLORS = { high: '#d92d20', medium: '#dc8a06', low: '#8a93a2' }

/** One calm categorical scale for anything that is not a status. */
export const SERIES_COLORS = ['#1d4ed8', '#0e9384', '#d98e04', '#c2417c', '#5b6472', '#7a5af8', '#2f9e5b', '#e0623a']

/* ── Toasts ────────────────────────────────────────────────────────── */

const ToastContext = createContext(null)

export function ToastProvider({ children }) {
  const [toasts, setToasts] = useState([])
  const idRef = useRef(0)

  const dismiss = useCallback((id) => {
    setToasts((list) => list.filter((x) => x.id !== id))
  }, [])

  const push = useCallback(
    (message, { tone = 'ok', timeout = 4000 } = {}) => {
      const id = ++idRef.current
      setToasts((list) => [...list.slice(-3), { id, message, tone }])
      if (timeout) setTimeout(() => dismiss(id), timeout)
      return id
    },
    [dismiss]
  )

  return (
    <ToastContext.Provider value={push}>
      {children}
      {/* A polite live region: screen readers announce each notice once. */}
      <div className="toasts" role="status" aria-live="polite">
        {toasts.map((x) => (
          <div key={x.id} className={`toast ${x.tone === 'error' ? 'is-error' : ''}`}>
            <span className="toast-dot" aria-hidden="true" />
            <span>{x.message}</span>
            <button className="toast-close" onClick={() => dismiss(x.id)} aria-label="Dismiss">
              <Icon name="x" size={14} />
            </button>
          </div>
        ))}
      </div>
    </ToastContext.Provider>
  )
}

export function useToast() {
  const push = useContext(ToastContext)
  if (!push) throw new Error('useToast must be used inside <ToastProvider>')
  return push
}

/* ── Confirm dialog ────────────────────────────────────────────────────
   useConfirm() returns an async confirm(opts) → true/false, rendered as a
   native <dialog> (focus trap, Esc, and backdrop come from the browser). */

export function useConfirm() {
  const [state, setState] = useState(null)
  const resolver = useRef(null)

  const confirm = useCallback((opts) => {
    setState(opts)
    return new Promise((resolve) => {
      resolver.current = resolve
    })
  }, [])

  const close = (value) => {
    resolver.current?.(value)
    resolver.current = null
    setState(null)
  }

  const dialog = state ? <ConfirmDialog {...state} onClose={close} /> : null
  return [confirm, dialog]
}

function ConfirmDialog({ title, message, confirmLabel, cancelLabel, danger, onClose }) {
  const ref = useRef(null)
  const { t } = useLang()

  useEffect(() => {
    const el = ref.current
    if (el && !el.open) el.showModal?.()
  }, [])

  return (
    <dialog
      ref={ref}
      className="dialog"
      onCancel={(e) => {
        e.preventDefault()
        onClose(false)
      }}
      onClick={(e) => {
        if (e.target === ref.current) onClose(false)
      }}
      aria-labelledby="confirm-title"
    >
      <div className="dialog-body">
        <h2 id="confirm-title" className="dialog-title">{title}</h2>
        {message && <p className="dialog-text">{message}</p>}
      </div>
      <div className="dialog-actions">
        <button className="btn btn-secondary" onClick={() => onClose(false)}>
          {cancelLabel || t('common.cancel')}
        </button>
        <button
          className={`btn ${danger ? 'btn-danger' : 'btn-primary'}`}
          onClick={() => onClose(true)}
          autoFocus
        >
          {confirmLabel || t('common.confirm')}
        </button>
      </div>
    </dialog>
  )
}

/* ── Misc ──────────────────────────────────────────────────────────── */

export function EmptyState({ icon = 'inbox', title, children }) {
  return (
    <div className="empty-state">
      <Icon name={icon} />
      {title && <strong>{title}</strong>}
      {children && <div>{children}</div>}
    </div>
  )
}

export function SkeletonRows({ rows = 5, cols = 5 }) {
  return Array.from({ length: rows }, (_, r) => (
    <tr key={r} aria-hidden="true">
      {Array.from({ length: cols }, (_, c) => (
        <td key={c}>
          <div className="skeleton" style={{ height: 12, width: c === 1 ? '80%' : '60%' }} />
        </td>
      ))}
    </tr>
  ))
}

/** Warn before leaving a page with unsaved work (tab close / reload). */
export function useUnsavedWarning(dirty) {
  useEffect(() => {
    if (!dirty) return
    const handler = (e) => {
      e.preventDefault()
      e.returnValue = ''
    }
    window.addEventListener('beforeunload', handler)
    return () => window.removeEventListener('beforeunload', handler)
  }, [dirty])
}

/** Team display name in the current language; falls back to the id. */
export function teamLabel(teams, id, lang) {
  const tm = teams?.find((x) => x.id === id)
  if (!tm) return id
  return lang === 'he' ? tm.name_he || tm.name : tm.name
}
