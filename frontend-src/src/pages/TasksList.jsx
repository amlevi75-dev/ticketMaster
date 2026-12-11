import { useEffect, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { api } from '../api/client'
import { EmptyState, Priority, SkeletonRows, StatusBadge } from '../components/ui'
import { useLang } from '../i18n/LangContext'
import { fmtShortDate } from '../utils/datetime'
import './Tickets.css'
import './Tasks.css'

const VIEWS = ['assigned', 'created', 'all']
const STATUS_VALUES = ['pending', 'in_progress', 'completed', 'cancelled']
const PRIORITY_VALUES = ['high', 'medium', 'low']
const PERIODS = [
  { value: '', key: 'allTime' },
  { value: '7', key: 'last7' },
  { value: '30', key: 'last30' },
  { value: '90', key: 'last90' },
]

function daysOverdue(due) {
  const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(due || '')
  if (!m) return 0
  const d = new Date(+m[1], +m[2] - 1, +m[3])
  const today = new Date()
  today.setHours(0, 0, 0, 0)
  return Math.max(0, Math.round((today - d) / 86400000))
}

export default function TasksList() {
  const { t, lang } = useLang()
  const [params, setParams] = useSearchParams()
  const [data, setData] = useState(null)
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(true)

  const filters = {
    view: params.get('view') ?? 'assigned',
    status: params.get('status') ?? '',
    priority: params.get('priority') ?? '',
    days: params.get('days') ?? '',
  }

  const setFilter = (key, value) => {
    const next = new URLSearchParams(params)
    if (value) next.set(key, value)
    else next.delete(key)
    setParams(next)
  }

  useEffect(() => {
    setLoading(true)
    setError('')
    api
      .tasks(filters)
      .then(setData)
      .catch((err) => setError(err.message))
      .finally(() => setLoading(false))
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [params.toString()])

  const hasFilters = filters.status || filters.priority || filters.days

  // Overdue first, then by due date — the list answers "what's late?" first.
  const tasks = [...(data?.tasks ?? [])].sort((a, b) => {
    if (!!a.is_overdue !== !!b.is_overdue) return a.is_overdue ? -1 : 1
    return 0
  })

  return (
    <div className="stack">
      <div className="page-head">
        <div>
          <h1 className="page-title">{t('task.title')}</h1>
          <p className="page-sub" aria-live="polite">
            {loading ? t('common.loading') : t('task.count', { n: tasks.length })}
          </p>
        </div>
        <div className="segmented" role="group" aria-label={t('task.viewLabel')}>
          {VIEWS.map((v) => (
            <button key={v} aria-pressed={filters.view === v} onClick={() => setFilter('view', v)}>
              {t(`task.views.${v}`)}
            </button>
          ))}
        </div>
      </div>

      <section className="card">
        <div className="filterbar filterbar-tasks">
          <select className="select" value={filters.status} onChange={(e) => setFilter('status', e.target.value)} aria-label={t('task.status')}>
            <option value="">{t('task.filters.allStatuses')}</option>
            {STATUS_VALUES.map((v) => (
              <option key={v} value={v}>{t(`task.statusValue.${v}`)}</option>
            ))}
          </select>

          <select className="select" value={filters.priority} onChange={(e) => setFilter('priority', e.target.value)} aria-label={t('task.priority')}>
            <option value="">{t('task.filters.anyPriority')}</option>
            {PRIORITY_VALUES.map((v) => (
              <option key={v} value={v}>{t(`ticket.priorityValue.${v}`)}</option>
            ))}
          </select>

          <select className="select" value={filters.days} onChange={(e) => setFilter('days', e.target.value)} aria-label={t('task.filters.createdIn')}>
            {PERIODS.map((p) => (
              <option key={p.value} value={p.value}>
                {p.value ? t(`task.filters.${p.key}`) : t('task.filters.createdAnytime')}
              </option>
            ))}
          </select>

          {hasFilters && (
            <button className="btn btn-quiet" onClick={() => setParams(new URLSearchParams({ view: filters.view }))}>
              {t('common.clear_filters')}
            </button>
          )}
        </div>
      </section>

      {error && <div className="alert alert-danger" role="alert">{error}</div>}

      <section className={`card ${loading && data ? 'is-refreshing' : ''}`}>
        <div className="table-wrap">
          <table className="table tasks-table">
            <thead>
              <tr>
                <th>{t('task.name')}</th>
                <th>{t('task.status')}</th>
                <th>{t('task.priority')}</th>
                <th>{t('task.assignedTo')}</th>
                <th>{t('task.createdBy')}</th>
                <th>{t('task.due')}</th>
                <th>{t('task.linkedTo')}</th>
              </tr>
            </thead>
            <tbody>
              {loading && !data ? (
                <SkeletonRows rows={5} cols={7} />
              ) : !tasks.length ? (
                <tr>
                  <td colSpan={7}>
                    <EmptyState icon="checkSquare" title={hasFilters ? t('task.noneFiltered') : t('task.none')} />
                  </td>
                </tr>
              ) : (
                tasks.map((tk) => (
                  <tr key={tk.id} className={`row-link ${tk.is_overdue ? 'is-overdue' : ''}`}>
                    <td>
                      <Link to={`/task/${tk.id}`} className="row-anchor">{tk.title}</Link>
                      <span className="cell-sub id">{tk.task_number}</span>
                    </td>
                    <td><StatusBadge status={tk.status} kind="task" /></td>
                    <td><Priority value={tk.priority} /></td>
                    <td className="nowrap">
                      {tk.assigned_name || <span className="text-muted">{t('common.unassigned')}</span>}
                    </td>
                    <td className="nowrap">{tk.creator_name}</td>
                    <td className="nowrap">
                      {tk.due_date ? (
                        tk.is_overdue ? (
                          <span className="badge badge-overdue" title={tk.due_date.slice(0, 10)}>
                            {t('task.overdueBy', { n: daysOverdue(tk.due_date) })}
                          </span>
                        ) : (
                          fmtShortDate(tk.due_date.slice(0, 10), lang)
                        )
                      ) : (
                        <span className="text-muted">—</span>
                      )}
                    </td>
                    <td>
                      {tk.ticket_number ? (
                        <Link className="chip row-secondary" to={`/ticket/${tk.related_ticket_id}`}>
                          {tk.ticket_number}
                        </Link>
                      ) : (
                        <span className="text-muted">—</span>
                      )}
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </section>
    </div>
  )
}
