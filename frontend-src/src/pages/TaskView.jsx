import { useCallback, useEffect, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { api } from '../api/client'
import { Icon, Priority, StatusBadge, useToast } from '../components/ui'
import { useLang } from '../i18n/LangContext'
import { fmtDateTime, fmtRelative, fmtShortDate } from '../utils/datetime'
import './Tickets.css'
import './Tasks.css'

const STATUSES = ['pending', 'in_progress', 'completed', 'cancelled']
const CLOSED = ['completed', 'cancelled']

export default function TaskView() {
  const { t, lang } = useLang()
  const { id } = useParams()
  const toast = useToast()

  const [data, setData] = useState(null)
  const [error, setError] = useState('')

  const load = useCallback(() => {
    return api.task(id).then(setData).catch((err) => setError(err.message))
  }, [id])

  useEffect(() => { load() }, [load])

  if (error) return <div className="alert alert-danger" role="alert">{error}</div>
  if (!data) {
    return (
      <div aria-busy="true">
        <div className="skeleton" style={{ height: 30, width: '45%', marginBottom: 20 }} />
        <div className="skeleton" style={{ height: 320 }} />
      </div>
    )
  }

  const { task, comments, can_manage, is_assignee } = data
  const isClosed = CLOSED.includes(task.status)
  const canChangeStatus = (is_assignee || can_manage) && !isClosed

  return (
    <div className="task-view">
      {/* Ticket → task → ticket, without hunting for the way back. */}
      <nav className="crumbs" aria-label={t('common.breadcrumb')}>
        <Link to="/tasks">{t('nav.tasks')}</Link>
        <Icon name="chevronLeft" size={14} className="crumb-sep" />
        {task.ticket_number && (
          <>
            <Link to={`/ticket/${task.related_ticket_id}`}>{task.ticket_number}</Link>
            <Icon name="chevronLeft" size={14} className="crumb-sep" />
          </>
        )}
        <span className="id">{task.task_number}</span>
      </nav>

      <header className="ticket-head">
        <h1 className="page-title">{task.title}</h1>
        <div className="ticket-meta">
          <StatusBadge status={task.status} kind="task" />
          <Priority value={task.priority} />
          <span className="meta-item">
            <Icon name="user" />
            {task.assigned_name}
          </span>
          {task.due_date && (
            <span className={`meta-item ${task.is_overdue ? 'is-overdue-text' : ''}`}>
              <Icon name="clock" />
              {t('task.dueOn', { date: fmtShortDate(task.due_date.slice(0, 10), lang) })}
              {task.is_overdue && ` · ${t('task.overdue')}`}
            </span>
          )}
        </div>
      </header>

      <div className="ticket-grid">
        <div className="ticket-main">
          <section className="card conversation">
            <article className="msg msg-first">
              <span className="msg-avatar task-avatar" aria-hidden="true"><Icon name="checkSquare" /></span>
              <div className="msg-main">
                <header className="msg-head">
                  <strong>{task.creator_name}</strong>
                  <time className="text-muted small" title={fmtDateTime(task.created_at)}>
                    {fmtRelative(task.created_at, lang)}
                  </time>
                </header>
                <p className="preserve msg-body">
                  {task.description || <span className="text-muted">{t('task.noDescription')}</span>}
                </p>
              </div>
            </article>

            <ol className="timeline">
              {comments.map((c) => (
                <li key={c.id} className="msg">
                  <span className="msg-avatar" aria-hidden="true">{(c.user_name || '?').slice(0, 1)}</span>
                  <div className="msg-main">
                    <header className="msg-head">
                      <strong>{c.user_name}</strong>
                      <time className="text-muted small" title={fmtDateTime(c.created_at)}>
                        {fmtRelative(c.created_at, lang)}
                      </time>
                    </header>
                    <p className="preserve msg-body">{c.body}</p>
                  </div>
                </li>
              ))}
            </ol>

            {isClosed ? (
              <div className="composer">
                <p className="hint" style={{ margin: 0 }}>
                  <Icon name="lock" size={14} />{' '}
                  {t('task.isClosed', { status: t(`task.statusValue.${task.status}`) })}
                </p>
              </div>
            ) : (
              <TaskComposer
                task={task}
                canChangeStatus={canChangeStatus}
                hasComments={comments.length > 0}
                t={t}
                toast={toast}
                onDone={load}
                onComment={(next) => setData((d) => ({ ...d, comments: next }))}
              />
            )}
          </section>
        </div>

        <aside className="ticket-rail">
          <section className="card">
            <div className="card-header">{t('task.information')}</div>
            <div className="card-body">
              <dl className="detail-list">
                <dt>{t('task.number')}</dt>
                <dd className="mono">{task.task_number}</dd>
                <dt>{t('task.assignedTo')}</dt>
                <dd>{task.assigned_name}</dd>
                <dt>{t('task.createdBy')}</dt>
                <dd>{task.creator_name}</dd>
                <dt>{t('task.due')}</dt>
                <dd>{task.due_date ? fmtShortDate(task.due_date.slice(0, 10), lang) : t('common.none')}</dd>
                <dt>{t('task.created')}</dt>
                <dd>{fmtDateTime(task.created_at)}</dd>
                {task.completed_at && (
                  <>
                    <dt>{t('task.completed')}</dt>
                    <dd>{fmtDateTime(task.completed_at)}</dd>
                  </>
                )}
                {task.ticket_number && (
                  <>
                    <dt>{t('task.attachedTo')}</dt>
                    <dd><Link to={`/ticket/${task.related_ticket_id}`}>{task.ticket_number}</Link></dd>
                  </>
                )}
              </dl>
            </div>
          </section>
        </aside>
      </div>
    </div>
  )
}

/**
 * One box for both comments and status changes. Completing or cancelling
 * needs an outcome note; choosing that status turns the box into the note,
 * so it's one step instead of comment → scroll → status → save.
 */
function TaskComposer({ task, canChangeStatus, hasComments, t, toast, onDone, onComment }) {
  const [body, setBody] = useState('')
  const [status, setStatus] = useState(task.status)
  const [busy, setBusy] = useState(false)

  const closing = CLOSED.includes(status)
  const statusChanged = status !== task.status
  const needsNote = closing && !hasComments && !body.trim()

  const submit = async (e) => {
    e.preventDefault()
    if (needsNote) return
    setBusy(true)
    try {
      if (body.trim()) {
        const res = await api.addTaskComment(task.id, { body })
        onComment(res.comments)
        setBody('')
      }
      if (statusChanged) {
        await api.updateTaskStatus(task.id, status)
        toast(t('task.statusSaved', { status: t(`task.statusValue.${status}`) }))
        await onDone()
      } else {
        toast(t('ticket.comments.replySent'))
      }
    } catch (e2) {
      toast(e2.message, { tone: 'error', timeout: 7000 })
    } finally {
      setBusy(false)
    }
  }

  return (
    <form className={`composer ${closing && statusChanged ? 'is-closing' : ''}`} onSubmit={submit}>
      <textarea
        className="input"
        rows={3}
        value={body}
        onChange={(e) => setBody(e.target.value)}
        placeholder={closing && statusChanged ? t('task.outcomePlaceholder') : t('ticket.comments.placeholder')}
        aria-label={closing && statusChanged ? t('task.outcomeNote') : t('ticket.comments.reply')}
        aria-describedby={needsNote && statusChanged ? 'task-needs-note' : undefined}
      />

      <div className="composer-foot">
        {canChangeStatus ? (
          <label className="status-pick">
            <span className="prop-label">{t('task.setStatus')}</span>
            <select className="select" value={status} onChange={(e) => setStatus(e.target.value)}>
              {STATUSES.map((s) => (
                <option key={s} value={s}>{t(`task.statusValue.${s}`)}</option>
              ))}
            </select>
          </label>
        ) : (
          <span />
        )}

        <button className="btn btn-primary" disabled={busy || needsNote || (!statusChanged && !body.trim())}>
          {busy && <span className="spinner" aria-hidden="true" />}
          {busy
            ? t('common.saving')
            : statusChanged
            ? t('task.saveAs', { status: t(`task.statusValue.${status}`) })
            : t('ticket.comments.add')}
        </button>
      </div>

      {/* The reason an action is unavailable sits next to the action. */}
      {needsNote && statusChanged && (
        <p id="task-needs-note" className="hint blocked-hint">
          {t('task.needsComment', { status: t(`task.statusValue.${status}`) })}
        </p>
      )}
    </form>
  )
}
