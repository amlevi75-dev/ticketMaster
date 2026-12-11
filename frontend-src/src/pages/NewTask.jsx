import { useEffect, useState } from 'react'
import { Link, useNavigate, useSearchParams } from 'react-router-dom'
import { api } from '../api/client'
import { Icon, useUnsavedWarning } from '../components/ui'
import { useT } from '../i18n/LangContext'
import './Tickets.css'
import './Tasks.css'

export default function NewTask() {
  const t = useT()
  const navigate = useNavigate()
  const [params] = useSearchParams()

  // A task can be opened from a ticket (or a legacy request), which arrives
  // as a query param. The form shows what it's attached to rather than
  // silently carrying a hidden id.
  const ticketId = params.get('ticket_id')
  const requestId = params.get('request_id')

  const [options, setOptions] = useState(null)
  const [error, setError] = useState('')
  const [errors, setErrors] = useState({})
  const [busy, setBusy] = useState(false)

  const [form, setForm] = useState({
    title: '',
    description: '',
    assigned_to: '',
    priority: 'medium',
    due_date: '',
  })

  useUnsavedWarning(!!(form.title || form.description) && !busy)

  const set = (k) => (e) => {
    setForm((f) => ({ ...f, [k]: e.target.value }))
    if (errors[k]) setErrors((x) => ({ ...x, [k]: undefined }))
  }

  useEffect(() => {
    api
      .taskOptions({ ticket_id: ticketId, request_id: requestId })
      .then(setOptions)
      .catch((err) => setError(err.message))
  }, [ticketId, requestId])

  const submit = async (e) => {
    e.preventDefault()
    const errs = {}
    if (!form.title.trim()) errs.title = t('ticket.new.required')
    if (!form.assigned_to) errs.assigned_to = t('ticket.new.required')
    setErrors(errs)
    const first = Object.keys(errs)[0]
    if (first) {
      document.getElementById(first)?.focus()
      return
    }

    setBusy(true)
    try {
      const { id } = await api.createTask({
        ...form,
        assigned_to: Number(form.assigned_to),
        due_date: form.due_date || null,
        description: form.description || null,
        related_ticket_id: ticketId ? Number(ticketId) : null,
        related_request_id: requestId ? Number(requestId) : null,
      })
      navigate(`/task/${id}`)
    } catch (err) {
      setError(err.message)
      setBusy(false)
    }
  }

  if (!options) {
    return error ? (
      <div className="alert alert-danger" role="alert">{error}</div>
    ) : (
      <div className="form-page" aria-busy="true">
        <div className="skeleton" style={{ height: 30, width: 200, marginBottom: 20 }} />
        <div className="skeleton" style={{ height: 360 }} />
      </div>
    )
  }

  const err = (k) =>
    errors[k] && (
      <p id={`${k}-err`} className="field-error">
        <Icon name="alert" size={14} />
        {errors[k]}
      </p>
    )

  return (
    <div className="form-page">
      <div className="page-head form-head">
        <h1 className="page-title">{t('task.new.title')}</h1>
      </div>

      {options.ticket && (
        <div className="alert alert-info">
          <span>
            {t('task.attachedTo')}{' '}
            <Link to={`/ticket/${options.ticket.id}`}>{options.ticket.ticket_number}</Link>
            {' — '}
            {options.ticket.subject}
          </span>
        </div>
      )}

      {error && <div className="alert alert-danger" role="alert">{error}</div>}

      <form onSubmit={submit} className="card" noValidate>
        <div className="card-header">{t('task.new.details')}</div>
        <div className="card-body">
          <div className="field">
            <label className="label" htmlFor="title">
              {t('task.name')} <span className="req" aria-hidden="true">*</span>
            </label>
            <input
              id="title"
              className="input"
              value={form.title}
              onChange={set('title')}
              placeholder={t('task.new.titlePlaceholder')}
              aria-invalid={!!errors.title || undefined}
              aria-describedby={errors.title ? 'title-err' : undefined}
              autoComplete="off"
            />
            {err('title')}
          </div>

          <div className="field">
            <label className="label" htmlFor="description">{t('ticket.description')}</label>
            <textarea
              id="description"
              className="input"
              rows={4}
              value={form.description}
              onChange={set('description')}
              placeholder={t('task.new.descriptionPlaceholder')}
            />
          </div>

          <div className="form-row">
            <div className="field">
              <label className="label" htmlFor="assigned_to">
                {t('task.new.assignTo')} <span className="req" aria-hidden="true">*</span>
              </label>
              <select
                id="assigned_to"
                className="select"
                value={form.assigned_to}
                onChange={set('assigned_to')}
                aria-invalid={!!errors.assigned_to || undefined}
                aria-describedby={errors.assigned_to ? 'assigned_to-err' : undefined}
              >
                <option value="">{t('task.new.chooseSomeone')}</option>
                {options.assignable.map((u) => (
                  <option key={u.id} value={u.id}>{u.display_name}</option>
                ))}
              </select>
              {err('assigned_to')}
            </div>

            <div className="field">
              <label className="label" htmlFor="priority">{t('task.priority')}</label>
              <select id="priority" className="select" value={form.priority} onChange={set('priority')}>
                <option value="low">{t('ticket.priorityValue.low')}</option>
                <option value="medium">{t('ticket.priorityValue.medium')}</option>
                <option value="high">{t('ticket.priorityValue.high')}</option>
              </select>
            </div>

            <div className="field">
              <label className="label" htmlFor="due_date">{t('task.new.dueDate')}</label>
              <input id="due_date" className="input" type="date" value={form.due_date} onChange={set('due_date')} />
            </div>
          </div>

          <div className="form-actions">
            <button className="btn btn-primary" disabled={busy}>
              {busy && <span className="spinner" aria-hidden="true" />}
              {busy ? t('task.new.submitting') : t('task.new.submit')}
            </button>
            <button
              type="button"
              className="btn btn-secondary"
              onClick={() => navigate(ticketId ? `/ticket/${ticketId}` : '/tasks')}
            >
              {t('common.cancel')}
            </button>
          </div>
        </div>
      </form>
    </div>
  )
}
