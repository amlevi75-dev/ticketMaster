import { Fragment, useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { api } from '../api/client'
import { useAuth } from '../api/auth'
import { Icon, Priority, StatusBadge, teamLabel, useConfirm, useToast } from '../components/ui'
import { useLang } from '../i18n/LangContext'
import { fmtDate, fmtDateTime, fmtRelative } from '../utils/datetime'
import './Tickets.css'

const STATUSES = ['open', 'in_progress', 'on_hold', 'pending', 'resolved', 'closed']
const PRIORITIES = ['low', 'medium', 'high']

/**
 * Render a comment body with its @mentions marked.
 *
 * `mentions` is the list of display names the server resolved for this
 * comment, so marking is exact: we don't guess where a multi-word or Hebrew
 * name ends, and an email address like bob@company.com is never marked (the
 * @ must start a word, mirroring the server's rule).
 */
function markMentions(body, mentions) {
  if (!body) return null
  const names = (mentions || []).filter(Boolean)
  if (names.length === 0) return body

  const escaped = names
    .slice()
    .sort((a, b) => b.length - a.length)
    .map((n) => n.replace(/[.*+?^${}()|[\]\\]/g, '\\$&'))

  const re = new RegExp(`@(?:${escaped.join('|')})(?![\\p{L}\\p{N}])`, 'giu')

  const out = []
  let last = 0
  let key = 0
  let m
  while ((m = re.exec(body)) !== null) {
    const at = m.index
    const prev = at === 0 ? '' : body[at - 1]
    if (at !== 0 && !/\s/.test(prev)) continue

    if (at > last) out.push(body.slice(last, at))
    out.push(
      <span key={`mention-${key++}`} className="mention-tag">
        {m[0]}
      </span>
    )
    last = at + m[0].length
  }
  if (last < body.length) out.push(body.slice(last))
  return out
}

/**
 * Activity rows arrive as English prose from the server ("changed status to
 * in_progress", "deleted a comment"). Known actions get a translated
 * template; any raw status key inside the text is swapped for its label, so
 * nothing snake_case reaches the screen.
 */
function useActivityText(t) {
  return useCallback(
    (text) => {
      if (!text) return ''
      const known = t(`ticket.activity.actions.${text}`)
      if (known !== `ticket.activity.actions.${text}`) return known
      const m = /^changed status to (\w+)$/.exec(text)
      if (m) return t('ticket.activity.changedStatus', { status: t(`ticket.statusValue.${m[1]}`) })
      return text.replace(/\b(open|in_progress|on_hold|pending|resolved|closed)\b/g, (s) => t(`ticket.statusValue.${s}`))
    },
    [t]
  )
}

export default function TicketView() {
  const { id } = useParams()
  const { user } = useAuth()
  const { t, lang } = useLang()
  const toast = useToast()
  const [confirm, confirmDialog] = useConfirm()

  const [data, setData] = useState(null)
  const [options, setOptions] = useState(null)
  const [error, setError] = useState('')

  const load = useCallback(() => {
    return api.ticket(id).then(setData).catch((err) => setError(err.message))
  }, [id])

  useEffect(() => { load() }, [load])

  useEffect(() => {
    api.ticketOptions().then(setOptions).catch((err) => setError(err.message))
  }, [])

  if (error) return <div className="alert alert-danger" role="alert">{error}</div>
  if (!data) return <TicketSkeleton />

  const { ticket, comments, attachments, activity, collaborators, tasks, can_manage, is_reporter } = data

  const isFinished = ['closed', 'resolved'].includes(ticket.status)
  const isClosed = ticket.status === 'closed'
  const canEditCollaborators = can_manage || is_reporter
  const teams = options?.teams ?? []
  // Only the projects assigned to the ticket's team; none hides the panel.
  const sendProjects = options?.outbound_webhook?.projects[ticket.team || 'it'] ?? []

  /** Merge a server response into local state, then confirm with a toast. */
  const applyTicket = (res, msg = t('ticket.updated_ok')) => {
    setData((d) => ({ ...d, ticket: res.ticket ?? d.ticket, activity: res.activity ?? d.activity }))
    if (msg) toast(msg)
  }

  return (
    <div className="ticket-view">
      <nav className="crumbs" aria-label={t('common.breadcrumb')}>
        <Link to="/tickets">{t('nav.tickets')}</Link>
        <Icon name="chevronLeft" size={14} className="crumb-sep" />
        <span className="id" translate="no">{ticket.ticket_number}</span>
      </nav>

      <header className="ticket-head">
        {can_manage ? (
          <EditableSubject
            ticketId={ticket.id}
            subject={ticket.subject}
            t={t}
            onSaved={(res) => applyTicket(res)}
          />
        ) : (
          <h1 className="page-title">{ticket.subject}</h1>
        )}

        {can_manage && !isClosed ? (
          <QuickProperties
            ticket={ticket}
            teams={teams}
            options={options}
            currentUserId={user.id}
            t={t}
            onSaved={(res, msg) => {
              applyTicket(res, msg)
              load()
            }}
          />
        ) : (
          <div className="ticket-meta">
            <StatusBadge status={ticket.status} />
            <Priority value={ticket.priority} />
            <span className="meta-item">
              <Icon name="user" />
              {ticket.assigned_name || t('common.unassigned')}
            </span>
            <span className="meta-item" title={fmtDateTime(ticket.created_at)}>
              <Icon name="clock" />
              {t('ticket.openedAgo', { when: fmtRelative(ticket.created_at, lang) })}
            </span>
          </div>
        )}
      </header>

      <div className="ticket-grid">
        <div className="ticket-main">
          <Conversation
            ticket={ticket}
            comments={comments}
            activity={activity}
            options={options}
            ticketId={id}
            currentUserId={user.id}
            isAdmin={user.role === 'system_admin'}
            canManage={can_manage}
            isClosed={isClosed}
            lang={lang}
            t={t}
            confirm={confirm}
            toast={toast}
            onChanged={(res) =>
              setData((d) => ({
                ...d,
                comments: res.comments ?? d.comments,
                activity: res.activity ?? d.activity,
              }))
            }
          />
        </div>

        <aside className="ticket-rail stack">
          {is_reporter && !can_manage && !isClosed && (
            <CloseOwnTicket
              ticketId={ticket.id}
              t={t}
              confirm={confirm}
              onClosed={(res) => {
                applyTicket(res)
                load()
              }}
            />
          )}

          {isClosed && (
            <div className="alert alert-muted">
              <Icon name="lock" />
              <span>{t('ticket.isClosed')}</span>
            </div>
          )}

          <Details
            ticket={ticket}
            teams={teams}
            options={options}
            canEdit={can_manage && !isClosed}
            lang={lang}
            t={t}
            onSaved={(res) => {
              applyTicket(res)
              load()
            }}
          />

          {can_manage && (
            <RelatedTasks tasks={tasks ?? []} ticketId={ticket.id} canCreate={!isFinished} t={t} />
          )}

          {can_manage && !isFinished && sendProjects.length > 0 && (
            <SendTicket
              key={ticket.team}
              ticketId={ticket.id}
              name={options.outbound_webhook.name}
              projects={sendProjects}
              lastSent={activity.find((a) => a.action === 'sent by webhook')}
              lang={lang}
              t={t}
              confirm={confirm}
              onSent={(res) => applyTicket(res, null)}
            />
          )}

          <Attachments
            ticketId={id}
            attachments={attachments}
            maxMb={options?.max_upload_mb ?? 10}
            canUpload={!isClosed}
            t={t}
            toast={toast}
            onChange={(next) => setData((d) => ({ ...d, attachments: next }))}
          />

          <Collaborators
            ticketId={id}
            collaborators={collaborators}
            users={options?.users ?? []}
            reporterId={ticket.reporter_id}
            canEdit={canEditCollaborators}
            canAdd={canEditCollaborators && !isFinished}
            t={t}
            onChange={(res) =>
              setData((d) => ({
                ...d,
                collaborators: res.collaborators,
                activity: res.activity ?? d.activity,
              }))
            }
          />
        </aside>
      </div>

      {confirmDialog}
    </div>
  )
}

function TicketSkeleton() {
  return (
    <div className="ticket-view" aria-busy="true">
      <div className="skeleton" style={{ height: 14, width: 140, marginBottom: 12 }} />
      <div className="skeleton" style={{ height: 30, width: '55%', marginBottom: 16 }} />
      <div className="ticket-grid">
        <div className="skeleton" style={{ height: 380 }} />
        <div className="skeleton" style={{ height: 300 }} />
      </div>
    </div>
  )
}

/* ── Header: inline status / priority / assignee ───────────────────────
   Each control saves on change (the API accepts partial updates) and
   reverts if the server refuses — the most frequent staff action is one
   click, at the top of the page. */

function QuickProperties({ ticket, teams, options, currentUserId, t, onSaved }) {
  const [busy, setBusy] = useState('')
  const teamCfg = teams.find((tm) => tm.id === (ticket.team || 'it'))
  const assignable = teamCfg?.assignable ?? options?.assignable ?? []
  const toast = useToast()

  const save = async (field, value, label) => {
    setBusy(field)
    try {
      const res = await api.updateTicket(ticket.id, { [field]: value })
      onSaved(res, t('ticket.fieldUpdated', { field: label }))
    } catch (e) {
      toast(e.message, { tone: 'error', timeout: 7000 })
    } finally {
      setBusy('')
    }
  }

  const isMine = ticket.assigned_to_id === currentUserId
  const canTakeIt = !isMine && assignable.some((a) => a.id === currentUserId)

  return (
    <div className="quick-props">
      <label className={`prop prop-status prop-${ticket.status}`}>
        <span className="prop-label">{t('ticket.status')}</span>
        <select
          className="prop-select"
          value={ticket.status}
          disabled={!!busy}
          onChange={(e) => save('status', e.target.value, t('ticket.status'))}
        >
          {STATUSES.map((s) => (
            <option key={s} value={s}>{t(`ticket.statusValue.${s}`)}</option>
          ))}
        </select>
      </label>

      <label className={`prop prop-priority prop-p-${ticket.priority}`}>
        <span className="prop-label">{t('ticket.priority')}</span>
        <select
          className="prop-select"
          value={ticket.priority}
          disabled={!!busy}
          onChange={(e) => save('priority', e.target.value, t('ticket.priority'))}
        >
          {PRIORITIES.map((p) => (
            <option key={p} value={p}>{t(`ticket.priorityValue.${p}`)}</option>
          ))}
        </select>
      </label>

      <label className="prop">
        <span className="prop-label">{t('ticket.assignedTo')}</span>
        <select
          className="prop-select"
          value={ticket.assigned_to_id ?? ''}
          disabled={!!busy}
          onChange={(e) =>
            e.target.value && save('assigned_to_id', Number(e.target.value), t('ticket.assignedTo'))
          }
        >
          {!ticket.assigned_to_id && <option value="">{t('common.unassigned')}</option>}
          {assignable.map((a) => (
            <option key={a.id} value={a.id}>{a.display_name}</option>
          ))}
        </select>
      </label>

      {canTakeIt && (
        <button
          className="btn btn-secondary btn-sm"
          disabled={!!busy}
          onClick={() => save('assigned_to_id', currentUserId, t('ticket.assignedTo'))}
        >
          <Icon name="userCheck" />
          {t('ticket.assignToMe')}
        </button>
      )}

      {busy && <span className="spinner text-muted" aria-label={t('common.saving')} />}
    </div>
  )
}

/* ── Conversation: description, comments and activity as one timeline ── */

function Conversation({
  ticket, comments, activity, options, ticketId, currentUserId, isAdmin, canManage,
  isClosed, lang, t, confirm, toast, onChanged,
}) {
  const activityText = useActivityText(t)
  const [editingId, setEditingId] = useState(null)
  const [editBody, setEditBody] = useState('')
  const [busy, setBusy] = useState(false)

  // One chronological stream. Activity rows have no ids, so they're keyed by
  // position; comments keep their own.
  const items = useMemo(() => {
    const list = [
      ...comments.map((c) => ({ kind: 'comment', at: c.created_at, c })),
      ...activity
        // Comment activity duplicates the comment itself, which is already here.
        .filter((a) => !['commented', 'internal note', 'created', 'ticket_created'].includes(a.action))
        .map((a, i) => ({ kind: 'event', at: a.created_at, a, key: `ev-${i}` })),
    ]
    return list.sort((x, y) => String(x.at).localeCompare(String(y.at)))
  }, [comments, activity])

  const saveEdit = async (commentId) => {
    setBusy(true)
    try {
      const res = await api.editComment(ticketId, commentId, editBody)
      onChanged(res)
      setEditingId(null)
      toast(t('ticket.comments.saved'))
    } catch (e) {
      toast(e.message, { tone: 'error', timeout: 7000 })
    } finally {
      setBusy(false)
    }
  }

  const remove = async (commentId) => {
    const ok = await confirm({
      title: t('ticket.comments.deleteTitle'),
      message: t('ticket.comments.confirmDelete'),
      confirmLabel: t('ticket.comments.delete'),
      danger: true,
    })
    if (!ok) return
    setBusy(true)
    try {
      const res = await api.deleteComment(ticketId, commentId)
      onChanged(res)
      toast(t('ticket.comments.deleted'))
    } catch (e) {
      toast(e.message, { tone: 'error', timeout: 7000 })
    } finally {
      setBusy(false)
    }
  }

  return (
    <section className="card conversation" aria-label={t('ticket.conversation')}>
      {/* The original request is the first message. */}
      <article className="msg msg-first">
        <Avatar name={ticket.reporter_name} />
        <div className="msg-main">
          <header className="msg-head">
            <strong>{ticket.reporter_name}</strong>
            <span className="text-muted small">{t('ticket.reported')}</span>
            <time className="text-muted small" title={fmtDateTime(ticket.created_at)}>
              {fmtRelative(ticket.created_at, lang)}
            </time>
          </header>
          <p className="preserve msg-body">{ticket.description}</p>
          {ticket.category_data && Object.keys(ticket.category_data).length > 0 && (
            <CategoryDetails ticket={ticket} options={options} lang={lang} t={t} />
          )}
        </div>
      </article>

      <ol className="timeline">
        {items.map((it) => {
          if (it.kind === 'event') {
            const a = it.a
            return (
              <li key={it.key} className="event">
                <span className="event-dot" aria-hidden="true" />
                <span>
                  <strong>{a.user_name || t('ticket.comments.system')}</strong>{' '}
                  {activityText(a.action)}
                  {a.detail && <span className="text-muted"> · {activityText(a.detail)}</span>}
                </span>
                <time className="text-muted" title={fmtDateTime(a.created_at)}>
                  {fmtRelative(a.created_at, lang)}
                </time>
              </li>
            )
          }

          const c = it.c
          const mine = c.user_id === currentUserId
          const canTouch = (mine || isAdmin) && !isClosed
          const editing = editingId === c.id
          return (
            <li key={c.id} className={`msg ${c.is_internal ? 'is-internal' : ''}`}>
              <Avatar name={c.author_name} />
              <div className="msg-main">
                <header className="msg-head">
                  <strong>{c.author_name || t('ticket.comments.system')}</strong>
                  {c.is_internal && (
                    <span className="internal-tag">
                      <Icon name="lock" size={12} />
                      {t('ticket.comments.internalTag')}
                    </span>
                  )}
                  <time className="text-muted small" title={fmtDateTime(c.created_at)}>
                    {fmtRelative(c.created_at, lang)}
                  </time>
                  {canTouch && !editing && (
                    <span className="msg-actions">
                      <button
                        type="button"
                        className="btn btn-quiet btn-sm btn-icon"
                        onClick={() => {
                          setEditingId(c.id)
                          setEditBody(c.body)
                        }}
                        aria-label={t('ticket.comments.edit')}
                        title={t('ticket.comments.edit')}
                      >
                        <Icon name="edit" />
                      </button>
                      <button
                        type="button"
                        className="btn btn-quiet btn-sm btn-icon"
                        onClick={() => remove(c.id)}
                        disabled={busy}
                        aria-label={t('ticket.comments.delete')}
                        title={t('ticket.comments.delete')}
                      >
                        <Icon name="trash" />
                      </button>
                    </span>
                  )}
                </header>

                {editing ? (
                  <div className="comment-edit">
                    <textarea
                      className="input"
                      rows={4}
                      value={editBody}
                      onChange={(e) => setEditBody(e.target.value)}
                      aria-label={t('ticket.comments.edit')}
                      autoFocus
                    />
                    <div className="row-actions">
                      <button
                        type="button"
                        className="btn btn-sm btn-primary"
                        onClick={() => saveEdit(c.id)}
                        disabled={busy || !editBody.trim()}
                      >
                        {t('ticket.comments.saveEdit')}
                      </button>
                      <button type="button" className="btn btn-sm btn-secondary" onClick={() => setEditingId(null)}>
                        {t('ticket.comments.cancelEdit')}
                      </button>
                    </div>
                  </div>
                ) : (
                  <p className="preserve msg-body">{markMentions(c.body, c.mentions)}</p>
                )}
              </div>
            </li>
          )
        })}
      </ol>

      {!isClosed && (
        <Composer ticketId={ticketId} canManage={canManage} t={t} toast={toast} onChanged={onChanged} />
      )}
    </section>
  )
}

function Avatar({ name = '' }) {
  const parts = name.trim().split(/\s+/).filter(Boolean)
  const ini = ((parts[0]?.[0] || '') + (parts[1]?.[0] || '')).toUpperCase() || '·'
  // A stable hue per person, so a long thread is easy to follow.
  let h = 0
  for (const ch of name) h = (h * 31 + ch.charCodeAt(0)) % 360
  return (
    <span className="msg-avatar" style={{ background: `hsl(${h} 45% 92%)`, color: `hsl(${h} 45% 30%)` }} aria-hidden="true">
      {ini}
    </span>
  )
}

/* ── Composer: Reply / Internal note ─────────────────────────────────────
   The mode is chosen *before* typing and tints the whole box, so an
   internal note can't be posted to the reporter by a missed checkbox. */

function Composer({ ticketId, canManage, t, toast, onChanged }) {
  const [body, setBody] = useState('')
  const [internal, setInternal] = useState(false)
  const [busy, setBusy] = useState(false)

  const boxRef = useRef(null)
  const [mentionQuery, setMentionQuery] = useState(null) // null = picker closed
  const [candidates, setCandidates] = useState([])
  const [highlight, setHighlight] = useState(0)

  /**
   * Find an @mention being typed at the caret. The @ must start a word; what
   * follows may be any script and spaces (display names), capped at 30
   * characters and 3 words — past that the person is writing prose.
   */
  const detectMention = (text, caret) => {
    const upto = text.slice(0, caret)
    const m = /(?:^|\s)@([^@\n]{0,30})$/u.exec(upto)
    if (!m) return null
    const q = m[1]
    if (q.split(/\s+/).length > 3) return null
    return q
  }

  const onBodyChange = (e) => {
    const text = e.target.value
    setBody(text)
    setMentionQuery(detectMention(text, e.target.selectionStart))
    setHighlight(0)
  }

  useEffect(() => {
    if (mentionQuery === null) {
      setCandidates([])
      return
    }
    let cancelled = false
    api
      .mentionable(ticketId, mentionQuery)
      .then((res) => {
        if (cancelled) return
        const found = res.users ?? []
        setCandidates(found)
        if (found.length === 0 && /\s/.test(mentionQuery)) setMentionQuery(null)
      })
      .catch(() => { if (!cancelled) setCandidates([]) })
    return () => { cancelled = true }
  }, [mentionQuery, ticketId])

  const insertMention = (person) => {
    const el = boxRef.current
    const caret = el ? el.selectionStart : body.length
    const before = body.slice(0, caret).replace(/@([^@\n]{0,30})$/u, `@${person.display_name} `)
    const next = before + body.slice(caret)
    setBody(next)
    setMentionQuery(null)
    requestAnimationFrame(() => {
      if (!el) return
      el.focus()
      el.selectionStart = el.selectionEnd = before.length
    })
  }

  const onKeyDown = (e) => {
    // Ctrl/Cmd+Enter sends.
    if ((e.ctrlKey || e.metaKey) && e.key === 'Enter' && body.trim()) {
      e.preventDefault()
      submit()
      return
    }
    if (mentionQuery === null || candidates.length === 0) return
    if (e.key === 'ArrowDown') {
      e.preventDefault()
      setHighlight((h) => (h + 1) % candidates.length)
    } else if (e.key === 'ArrowUp') {
      e.preventDefault()
      setHighlight((h) => (h - 1 + candidates.length) % candidates.length)
    } else if (e.key === 'Enter' || e.key === 'Tab') {
      e.preventDefault()
      insertMention(candidates[highlight])
    } else if (e.key === 'Escape') {
      setMentionQuery(null)
    }
  }

  const submit = async (e) => {
    e?.preventDefault()
    if (!body.trim()) return
    setBusy(true)
    try {
      const res = await api.addComment(ticketId, { body, is_internal: internal })
      onChanged(res)
      toast(
        res.mentioned?.length
          ? t('ticket.comments.mentionedOk', { names: res.mentioned.join(', ') })
          : internal
          ? t('ticket.comments.noteAdded')
          : t('ticket.comments.replySent')
      )
      setBody('')
      setInternal(false)
      setMentionQuery(null)
    } catch (e2) {
      toast(e2.message, { tone: 'error', timeout: 7000 })
    } finally {
      setBusy(false)
    }
  }

  const listId = 'mention-list'
  const activeId = candidates[highlight] ? `mention-${candidates[highlight].id}` : undefined

  return (
    <form className={`composer ${internal ? 'is-internal' : ''}`} onSubmit={submit}>
      {canManage && (
        <div className="segmented composer-mode" role="group" aria-label={t('ticket.comments.mode')}>
          <button type="button" aria-pressed={!internal} onClick={() => setInternal(false)}>
            <Icon name="message" size={14} />
            {t('ticket.comments.reply')}
          </button>
          <button type="button" aria-pressed={internal} onClick={() => setInternal(true)}>
            <Icon name="lock" size={14} />
            {t('ticket.comments.internalNote')}
          </button>
        </div>
      )}

      <div className="mention-wrap">
        <textarea
          ref={boxRef}
          className="input"
          rows={4}
          value={body}
          onChange={onBodyChange}
          onKeyDown={onKeyDown}
          onBlur={() => setTimeout(() => setMentionQuery(null), 150)}
          placeholder={internal ? t('ticket.comments.internalPlaceholder') : t('ticket.comments.placeholder')}
          aria-label={internal ? t('ticket.comments.internalNote') : t('ticket.comments.reply')}
          role="combobox"
          aria-expanded={mentionQuery !== null}
          aria-controls={listId}
          aria-autocomplete="list"
          aria-activedescendant={mentionQuery !== null ? activeId : undefined}
        />

        {mentionQuery !== null && (
          <ul id={listId} className="mention-list" role="listbox">
            {candidates.length === 0 ? (
              <li className="mention-empty">{t('ticket.comments.mentionNone')}</li>
            ) : (
              candidates.map((c, i) => (
                <li
                  key={c.id}
                  id={`mention-${c.id}`}
                  role="option"
                  aria-selected={i === highlight}
                  className={`mention-item ${i === highlight ? 'is-on' : ''}`}
                  onMouseDown={(e) => e.preventDefault()}
                  onClick={() => insertMention(c)}
                  onMouseEnter={() => setHighlight(i)}
                >
                  <span className="mention-name">{c.display_name}</span>
                  <span className="mention-user mono">@{c.username}</span>
                </li>
              ))
            )}
          </ul>
        )}
      </div>

      <div className="composer-foot">
        <p className="hint">
          {internal ? t('ticket.comments.internalHint') : t('ticket.comments.mentionHint')}
        </p>
        <button className="btn btn-primary" disabled={busy || !body.trim()}>
          {busy && <span className="spinner" aria-hidden="true" />}
          {busy
            ? t('ticket.comments.adding')
            : internal
            ? t('ticket.comments.addNote')
            : t('ticket.comments.sendReply')}
        </button>
      </div>
    </form>
  )
}

/* ── Category details (inside the first message) ───────────────────── */

function CategoryDetails({ ticket, options, lang, t }) {
  const d = ticket.category_data
  const schema = options?.category_forms?.[ticket.category] ?? []
  const label = (field) => (lang === 'he' ? field.label_he : field.label_en) || field.label_en || field.id

  return (
    <dl className="detail-list category-details">
      {d.problem_type && (<><dt>{t('ticket.category_fields.problem')}</dt><dd>{d.problem_type}</dd></>)}
      {d.affected_users && (<><dt>{t('ticket.category_fields.affected')}</dt><dd>{d.affected_users}</dd></>)}
      {d.vlan && (<><dt>{t('ticket.category_fields.vlan')}</dt><dd className="mono">{d.vlan}</dd></>)}
      {d.hw_type && (<><dt>{t('ticket.category_fields.device')}</dt><dd>{d.hw_type}</dd></>)}
      {d.production_impact && (<><dt>{t('ticket.category_fields.impact')}</dt><dd>{d.production_impact}</dd></>)}
      {d.platform && (<><dt>{t('ticket.category_fields.platform')}</dt><dd>{d.platform}</dd></>)}
      {d.source && (<><dt>{t('ticket.new.source')}</dt><dd>{d.source}</dd></>)}
      {d.account && (
        <>
          <dt>{t('ticket.new.account')}</dt>
          <dd>{d.account === '__new__' ? t('ticket.new.newAccount') : d.account}</dd>
        </>
      )}
      {d.new_account_description && (
        <>
          <dt>{t('ticket.new.newAccountDescription')}</dt>
          <dd className="preserve">{d.new_account_description}</dd>
        </>
      )}

      {schema.map((field) => {
        const value = d[field.id]
        if (value === undefined || value === null || value === '') return null
        let shown = value
        if (field.type === 'checkbox') {
          shown = value ? t('common.yes') : t('common.no')
        } else if (field.type === 'multiselect' && Array.isArray(value)) {
          if (value.length === 0) return null
          shown = value.join(', ')
        }
        return (
          <Fragment key={field.id}>
            <dt>{label(field)}</dt>
            <dd className={field.type === 'textarea' ? 'preserve' : undefined}>{shown}</dd>
          </Fragment>
        )
      })}
    </dl>
  )
}

/* ── Rail: details (team & category editable for staff) ─────────────── */

function Details({ ticket, teams, options, canEdit, lang, t, onSaved }) {
  const [editing, setEditing] = useState(false)
  const [form, setForm] = useState({ team: ticket.team || 'it', category: ticket.category || '' })
  const [busy, setBusy] = useState(false)
  const toast = useToast()

  useEffect(() => {
    setForm({ team: ticket.team || 'it', category: ticket.category || '' })
  }, [ticket.team, ticket.category])

  const teamCfg = teams.find((tm) => tm.id === form.team)
  const categories = teamCfg?.categories ?? options?.categories ?? []

  const submit = async (e) => {
    e.preventDefault()
    setBusy(true)
    try {
      const res = await api.updateTicket(ticket.id, {
        team: form.team,
        category: form.category || null,
      })
      onSaved(res)
      setEditing(false)
    } catch (e2) {
      toast(e2.message, { tone: 'error', timeout: 7000 })
    } finally {
      setBusy(false)
    }
  }

  return (
    <section className="card">
      <div className="card-header">
        {t('ticket.information')}
        {canEdit && !editing && (
          <button className="btn btn-quiet btn-sm" onClick={() => setEditing(true)}>
            <Icon name="edit" />
            {t('common.edit')}
          </button>
        )}
      </div>

      {editing ? (
        <form className="card-body" onSubmit={submit}>
          {teams.length > 1 && (
            <div className="field">
              <label className="label" htmlFor="u-team">{t('common.team')}</label>
              <select
                id="u-team"
                className="select"
                value={form.team}
                onChange={(e) => setForm({ team: e.target.value, category: '' })}
              >
                {teams.map((tm) => (
                  <option key={tm.id} value={tm.id}>{teamLabel(teams, tm.id, lang)}</option>
                ))}
              </select>
              {form.team !== (ticket.team || 'it') && <p className="hint">{t('ticket.teamMoveHint')}</p>}
            </div>
          )}

          <div className="field">
            <label className="label" htmlFor="u-category">{t('ticket.category')}</label>
            <select
              id="u-category"
              className="select"
              value={form.category}
              onChange={(e) => setForm((f) => ({ ...f, category: e.target.value }))}
            >
              <option value="">{t('common.none')}</option>
              {categories.map((c) => (
                <option key={c} value={c}>{c}</option>
              ))}
            </select>
          </div>

          <div className="row-actions">
            <button className="btn btn-primary btn-sm" disabled={busy}>
              {busy ? t('common.saving') : t('ticket.saveChanges')}
            </button>
            <button type="button" className="btn btn-secondary btn-sm" onClick={() => setEditing(false)}>
              {t('common.cancel')}
            </button>
          </div>
        </form>
      ) : (
        <div className="card-body">
          <dl className="detail-list">
            <dt>{t('ticket.number')}</dt>
            <dd className="mono" translate="no">{ticket.ticket_number}</dd>

            <dt>{t('common.team')}</dt>
            <dd>{teamLabel(teams, ticket.team || 'it', lang)}</dd>

            <dt>{t('ticket.category')}</dt>
            <dd>{ticket.category || t('common.none')}</dd>

            {ticket.department && (<><dt>{t('ticket.department')}</dt><dd>{ticket.department}</dd></>)}
            {ticket.room_name && (<><dt>{t('ticket.room')}</dt><dd>{ticket.room_name}</dd></>)}
            {ticket.asset_id && (<><dt>{t('ticket.asset')}</dt><dd className="mono">{ticket.asset_id}</dd></>)}

            <dt>{t('ticket.reporter')}</dt>
            <dd>{ticket.reporter_name}</dd>

            <dt>{t('ticket.opened')}</dt>
            <dd>{fmtDateTime(ticket.created_at)}</dd>

            <dt>{t('ticket.updated')}</dt>
            <dd>{fmtDateTime(ticket.updated_at)}</dd>
          </dl>
        </div>
      )}
    </section>
  )
}

function RelatedTasks({ tasks, ticketId, canCreate, t }) {
  return (
    <section className="card">
      <div className="card-header">
        <span className="card-title">
          {t('ticket.tasks.title')}
          <span className="count">{tasks.length}</span>
        </span>
        {canCreate && (
          <Link to={`/task/new?ticket_id=${ticketId}`} className="btn btn-quiet btn-sm">
            <Icon name="plus" />
            {t('ticket.tasks.create')}
          </Link>
        )}
      </div>
      <div className="card-body">
        {tasks.length === 0 ? (
          <p className="text-muted small rail-empty">{t('ticket.tasks.none')}</p>
        ) : (
          <ul className="rail-list">
            {tasks.map((tk) => (
              <li key={tk.id}>
                <Link to={`/task/${tk.id}`} className="rail-link">
                  <span className="id">{tk.task_number}</span>
                  <span>{tk.title}</span>
                </Link>
                <StatusBadge status={tk.status} kind="task" />
              </li>
            ))}
          </ul>
        )}
      </div>
    </section>
  )
}

/**
 * Sends the ticket to the configured outside system, which opens a task.
 * `projects` are the ones the ticket's team may send to.
 */
function SendTicket({ ticketId, name, projects, lastSent, lang, t, confirm, onSent }) {
  const [project, setProject] = useState('')
  const [busy, setBusy] = useState(false)
  const toast = useToast()

  const send = async (e) => {
    e.preventDefault()
    if (lastSent) {
      const ok = await confirm({
        title: t('ticket.send.againTitle'),
        message: t('ticket.send.againText'),
        confirmLabel: t('ticket.send.again'),
      })
      if (!ok) return
    }
    setBusy(true)
    try {
      onSent(await api.sendTicket(ticketId, project))
      setProject('')
      toast(t('ticket.send.sent', { name }))
    } catch (err) {
      toast(err.message, { tone: 'error', timeout: 7000 })
    } finally {
      setBusy(false)
    }
  }

  return (
    <section className="card">
      <div className="card-header">{t('ticket.send.title', { name })}</div>
      <div className="card-body">
        <form className="send-ticket" onSubmit={send}>
          <select
            className="select"
            value={project}
            disabled={busy}
            onChange={(e) => setProject(e.target.value)}
            aria-label={t('ticket.send.project')}
          >
            <option value="">{t('ticket.send.pickProject')}</option>
            {projects.map((p) => (
              <option key={p} value={p}>{p}</option>
            ))}
          </select>
          <button className="btn btn-secondary" disabled={busy || !project}>
            {busy ? t('ticket.send.sending') : t('ticket.send.button')}
          </button>
        </form>
        {lastSent && (
          <p className="text-muted small send-last">
            {t('ticket.send.lastSent', {
              when: fmtRelative(lastSent.created_at, lang),
              detail: lastSent.detail,
            })}
          </p>
        )}
      </div>
    </section>
  )
}

/* ── Attachments: drop zone ─────────────────────────────────────────── */

function Attachments({ ticketId, attachments, maxMb, canUpload, t, toast, onChange }) {
  const [busy, setBusy] = useState(false)
  const [drag, setDrag] = useState(false)
  const inputRef = useRef(null)

  const uploadFiles = async (files) => {
    const list = Array.from(files || [])
    if (!list.length) return
    setBusy(true)
    try {
      for (const file of list) {
        if (file.size > maxMb * 1024 * 1024) {
          toast(`${file.name}: ${t('ticket.attachments.tooLarge', { mb: maxMb })}`, { tone: 'error', timeout: 7000 })
          continue
        }
        const res = await api.uploadAttachment(ticketId, file)
        onChange(res.attachments)
      }
    } catch (e) {
      toast(e.message, { tone: 'error', timeout: 7000 })
    } finally {
      setBusy(false)
      if (inputRef.current) inputRef.current.value = ''
    }
  }

  return (
    <section className="card">
      <div className="card-header">
        <span className="card-title">
          {t('ticket.attachments.title')}
          <span className="count">{attachments.length}</span>
        </span>
      </div>
      <div className="card-body">
        {attachments.length > 0 && (
          <ul className="file-list">
            {attachments.map((a) => (
              <li key={a.id}>
                <Icon name="file" />
                <span className="file-main">
                  <a href={`/uploads/${a.stored_name}`} download={a.original_name}>
                    {a.original_name}
                  </a>
                  <span className="cell-sub">
                    {a.size_str} · {a.uploader_name} · {fmtDate(a.uploaded_at)}
                  </span>
                </span>
              </li>
            ))}
          </ul>
        )}

        {canUpload ? (
          <label
            className={`dropzone ${drag ? 'is-drag' : ''} ${busy ? 'is-busy' : ''}`}
            onDragOver={(e) => {
              e.preventDefault()
              setDrag(true)
            }}
            onDragLeave={() => setDrag(false)}
            onDrop={(e) => {
              e.preventDefault()
              setDrag(false)
              uploadFiles(e.dataTransfer.files)
            }}
          >
            <input
              ref={inputRef}
              type="file"
              multiple
              className="sr-only"
              onChange={(e) => uploadFiles(e.target.files)}
              disabled={busy}
            />
            {busy ? <span className="spinner" aria-hidden="true" /> : <Icon name="upload" />}
            <span>
              {busy ? t('ticket.attachments.uploading') : t('ticket.attachments.drop')}
            </span>
            <span className="cell-sub">{t('ticket.attachments.maxSize', { mb: maxMb })}</span>
          </label>
        ) : (
          attachments.length === 0 && <p className="text-muted small rail-empty">{t('ticket.attachments.none')}</p>
        )}
      </div>
    </section>
  )
}

function Collaborators({ ticketId, collaborators, users, reporterId, canEdit, canAdd, t, onChange }) {
  const [selected, setSelected] = useState('')
  const [busy, setBusy] = useState(false)
  const toast = useToast()

  const add = async () => {
    if (!selected) return
    setBusy(true)
    try {
      const res = await api.addCollaborator(ticketId, Number(selected))
      onChange(res)
      setSelected('')
    } catch (e) {
      toast(e.message, { tone: 'error', timeout: 7000 })
    } finally {
      setBusy(false)
    }
  }

  const remove = async (userId) => {
    setBusy(true)
    try {
      const res = await api.removeCollaborator(ticketId, userId)
      onChange(res)
    } catch (e) {
      toast(e.message, { tone: 'error', timeout: 7000 })
    } finally {
      setBusy(false)
    }
  }

  const existing = new Set(collaborators.map((c) => c.user_id))
  const addable = users.filter((u) => u.id !== reporterId && !existing.has(u.id))

  return (
    <section className="card">
      <div className="card-header">{t('ticket.collaborators.title')}</div>
      <div className="card-body">
        {collaborators.length === 0 ? (
          <p className="text-muted small rail-empty">{t('ticket.collaborators.none')}</p>
        ) : (
          <ul className="rail-list">
            {collaborators.map((c) => (
              <li key={c.user_id}>
                <span className="collab">
                  <Avatar name={c.display_name} />
                  {c.display_name}
                </span>
                {canEdit && (
                  <button
                    className="btn btn-quiet btn-sm btn-icon"
                    onClick={() => remove(c.user_id)}
                    disabled={busy}
                    aria-label={t('ticket.collaborators.remove', { name: c.display_name })}
                    title={t('ticket.collaborators.remove', { name: c.display_name })}
                  >
                    <Icon name="x" />
                  </button>
                )}
              </li>
            ))}
          </ul>
        )}

        {canAdd && addable.length > 0 && (
          <div className="collab-add">
            <select
              className="select"
              value={selected}
              onChange={(e) => setSelected(e.target.value)}
              aria-label={t('ticket.collaborators.addSomeone')}
            >
              <option value="">{t('ticket.collaborators.addSomeone')}</option>
              {addable.map((u) => (
                <option key={u.id} value={u.id}>{u.display_name}</option>
              ))}
            </select>
            <button className="btn btn-secondary" onClick={add} disabled={!selected || busy}>
              {t('common.add')}
            </button>
          </div>
        )}
      </div>
    </section>
  )
}

/**
 * Inline subject editor — staff/admin only. Enter or Save commits, Escape or
 * Cancel reverts. Sends only the subject, so no other field is touched.
 */
function EditableSubject({ ticketId, subject, t, onSaved }) {
  const [editing, setEditing] = useState(false)
  const [value, setValue] = useState(subject)
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')

  useEffect(() => { setValue(subject) }, [subject])

  const cancel = () => { setValue(subject); setEditing(false); setErr('') }

  const save = async () => {
    const s = value.trim()
    if (!s) {
      setErr(t('ticket.subjectEmpty'))
      return
    }
    if (s === subject) { setEditing(false); return }
    setBusy(true)
    setErr('')
    try {
      const res = await api.updateTicket(ticketId, { subject: s })
      onSaved(res)
      setEditing(false)
    } catch (e) {
      setErr(e.message)
    } finally {
      setBusy(false)
    }
  }

  if (!editing) {
    return (
      <div className="subject-row">
        <h1 className="page-title">{subject}</h1>
        <button
          type="button"
          className="btn btn-quiet btn-sm btn-icon subject-edit"
          onClick={() => setEditing(true)}
          aria-label={t('ticket.editSubject')}
          title={t('ticket.editSubject')}
        >
          <Icon name="edit" />
        </button>
      </div>
    )
  }

  return (
    <div className="subject-editor">
      <div className="subject-editor-row">
        <input
          className="input subject-input"
          value={value}
          autoFocus
          aria-label={t('ticket.subject')}
          aria-invalid={!!err}
          onChange={(e) => setValue(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === 'Enter') { e.preventDefault(); save() }
            else if (e.key === 'Escape') cancel()
          }}
        />
        <button className="btn btn-primary" onClick={save} disabled={busy}>
          {busy ? t('common.saving') : t('common.save')}
        </button>
        <button className="btn btn-secondary" onClick={cancel} disabled={busy}>
          {t('common.cancel')}
        </button>
      </div>
      {err && <p className="field-error" role="alert">{err}</p>}
    </div>
  )
}

/**
 * Lets a reporter close their own ticket when it's sorted. Sends only
 * status=closed; the server allows this one transition for a reporter.
 */
function CloseOwnTicket({ ticketId, t, confirm, onClosed }) {
  const [busy, setBusy] = useState(false)
  const toast = useToast()

  const close = async () => {
    const ok = await confirm({
      title: t('ticket.closeOwn.title'),
      message: t('ticket.closeOwn.confirm'),
      confirmLabel: t('ticket.closeOwn.button'),
    })
    if (!ok) return
    setBusy(true)
    try {
      const res = await api.updateTicket(ticketId, { status: 'closed' })
      onClosed(res)
    } catch (e) {
      toast(e.message, { tone: 'error', timeout: 7000 })
    } finally {
      setBusy(false)
    }
  }

  return (
    <section className="card close-own">
      <div className="card-body">
        <p className="small">{t('ticket.closeOwn.lead')}</p>
        <button className="btn btn-secondary btn-block" onClick={close} disabled={busy}>
          <Icon name="check" />
          {busy ? t('ticket.closeOwn.closing') : t('ticket.closeOwn.button')}
        </button>
      </div>
    </section>
  )
}
