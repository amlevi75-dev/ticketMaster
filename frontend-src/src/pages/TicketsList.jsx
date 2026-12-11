import { useEffect, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { api } from '../api/client'
import { useAuth } from '../api/auth'
import { EmptyState, Icon, Priority, SkeletonRows, StatusBadge, teamLabel } from '../components/ui'
import { useLang } from '../i18n/LangContext'
import { fmtDateTime, fmtRelative } from '../utils/datetime'
import './Tickets.css'

const STATUS_VALUES = ['not_closed', 'open', 'in_progress', 'on_hold', 'resolved', 'closed']
const SORT_VALUES = ['created_desc', 'created_asc', 'priority', 'status']

export default function TicketsList() {
  const { user, canManage, isAdmin } = useAuth()
  const { t, lang } = useLang()

  // The URL is the source of truth for filters, so a filtered view can be
  // bookmarked, shared, and survives a refresh.
  const [params, setParams] = useSearchParams()

  const [data, setData] = useState(null)
  const [options, setOptions] = useState(null)
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(true)

  // Quick find filters the already-loaded list instantly (no refetch per key).
  const [search, setSearch] = useState('')

  const filters = {
    status: params.get('status') ?? 'not_closed',
    category: params.get('category') ?? '',
    room: params.get('room') ?? '',
    assignment: params.get('assignment') ?? '',
    assignee_id: params.get('assignee_id') ?? '',
    sort: params.get('sort') ?? 'created_desc',
    view: params.get('view') ?? 'all',
    team: params.get('team') ?? '',
  }

  // Secondary filters live behind "More filters" — open it automatically
  // when one of them is already set, so a shared link never hides its state.
  const secondaryActive = [filters.category, filters.room, filters.assignment, filters.team]
    .filter(Boolean).length + (filters.sort !== 'created_desc' ? 1 : 0)
  const [moreOpen, setMoreOpen] = useState(secondaryActive > 0)

  const setFilter = (key, value) => {
    const next = new URLSearchParams(params)
    if (value) next.set(key, value)
    else next.delete(key)
    setParams(next)
  }

  const clearFilters = () => {
    setSearch('')
    const next = new URLSearchParams()
    if (filters.view !== 'all') next.set('view', filters.view)
    setParams(next)
  }

  useEffect(() => {
    api.ticketOptions().then(setOptions).catch(() => {})
  }, [])

  useEffect(() => {
    setLoading(true)
    setError('')
    // 'all' is the URL-safe sentinel for "no status filter"; the API expects
    // the param omitted entirely, so translate at this boundary.
    api
      .tickets({ ...filters, status: filters.status === 'all' ? '' : filters.status })
      .then(setData)
      .catch((err) => setError(err.message))
      .finally(() => setLoading(false))
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [params.toString()])

  const teams = options?.teams ?? []
  const effectiveTeamId = isAdmin ? filters.team : (user?.team || 'it')
  const effectiveTeam = teams.find((tm) => tm.id === effectiveTeamId)

  const filterCategories = effectiveTeam
    ? effectiveTeam.categories
    : [...new Set(teams.flatMap((tm) => tm.categories ?? []))]
  const categoryOptions = filterCategories.length ? filterCategories : options?.categories ?? []

  const filterAssignable = effectiveTeam
    ? effectiveTeam.assignable
    : (options?.assignable ?? [])

  const q = search.trim().toLowerCase()
  const shownTickets = q
    ? (data?.tickets ?? []).filter(
        (tk) =>
          (tk.ticket_number || '').toLowerCase().includes(q) ||
          (tk.subject || '').toLowerCase().includes(q)
      )
    : data?.tickets ?? []

  // Active filter chips — each one removable on its own.
  const chips = []
  if (filters.status !== 'not_closed')
    chips.push({ key: 'status', label: `${t('ticket.status')}: ${filters.status === 'all' ? t('ticket.filters.allStatuses') : t(`ticket.statusValue.${filters.status}`)}` })
  if (filters.assignee_id) {
    const a = filterAssignable.find((x) => String(x.id) === filters.assignee_id)
    chips.push({ key: 'assignee_id', label: `${t('ticket.filters.assignee')}: ${a?.display_name ?? filters.assignee_id}` })
  }
  if (filters.category) chips.push({ key: 'category', label: `${t('ticket.category')}: ${filters.category}` })
  if (filters.room) chips.push({ key: 'room', label: `${t('ticket.room')}: ${filters.room}` })
  if (filters.assignment) chips.push({ key: 'assignment', label: t(`ticket.filters.${filters.assignment}`) })
  if (filters.team) chips.push({ key: 'team', label: `${t('common.team')}: ${teamLabel(teams, filters.team, lang)}` })
  if (filters.sort !== 'created_desc') chips.push({ key: 'sort', label: `${t('ticket.filters.sortBy')}: ${t(`ticket.sort.${filters.sort}`)}` })

  const title =
    canManage && filters.view === 'my'
      ? t('dashboard.assignedToMe')
      : filters.view === 'reported' || !canManage
      ? t('nav.myTickets')
      : t('nav.allTickets')

  return (
    <div className="stack">
      <div className="page-head">
        <div>
          <h1 className="page-title">{title}</h1>
          <p className="page-sub" aria-live="polite">
            {loading ? t('common.loading') : t('ticket.count', { n: shownTickets.length })}
          </p>
        </div>
        <Link to="/ticket/new" className="btn btn-primary">
          <Icon name="plus" />
          {t('nav.newTicket')}
        </Link>
      </div>

      <section className="card" aria-label={t('ticket.filters.label')}>
        <div className="filterbar">
          <div className="filter-search">
            <Icon name="search" />
            <input
              id="f-search"
              className="input"
              type="search"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder={t('ticket.filters.searchPlaceholder')}
              aria-label={t('common.search')}
              autoComplete="off"
              spellCheck={false}
            />
          </div>

          <select
            className="select"
            value={filters.status}
            onChange={(e) => setFilter('status', e.target.value === 'not_closed' ? '' : e.target.value)}
            aria-label={t('ticket.status')}
          >
            <option value="all">{t('ticket.filters.allStatuses')}</option>
            {STATUS_VALUES.map((v) => (
              <option key={v} value={v}>{t(`ticket.statusValue.${v}`)}</option>
            ))}
          </select>

          {canManage && (
            <select
              className="select"
              value={filters.assignee_id}
              onChange={(e) => setFilter('assignee_id', e.target.value)}
              aria-label={t('ticket.filters.assignee')}
            >
              <option value="">{t('ticket.filters.anyAssignee')}</option>
              {filterAssignable.map((a) => (
                <option key={a.id} value={a.id}>{a.display_name}</option>
              ))}
            </select>
          )}

          <button
            className={`btn btn-secondary ${moreOpen ? 'is-on' : ''}`}
            onClick={() => setMoreOpen((o) => !o)}
            aria-expanded={moreOpen}
            aria-controls="more-filters"
          >
            <Icon name="filter" />
            {t('ticket.filters.more')}
            {secondaryActive > 0 && <span className="count count-primary">{secondaryActive}</span>}
          </button>
        </div>

        {moreOpen && (
          <div id="more-filters" className="filter-more">
            <div className="field">
              <label className="label" htmlFor="f-category">{t('ticket.category')}</label>
              <select id="f-category" className="select" value={filters.category} onChange={(e) => setFilter('category', e.target.value)}>
                <option value="">{t('ticket.filters.allCategories')}</option>
                {categoryOptions.map((c) => (
                  <option key={c} value={c}>{c}</option>
                ))}
              </select>
            </div>

            <div className="field">
              <label className="label" htmlFor="f-room">{t('ticket.room')}</label>
              <select id="f-room" className="select" value={filters.room} onChange={(e) => setFilter('room', e.target.value)}>
                <option value="">{t('ticket.filters.allRooms')}</option>
                {options?.rooms?.map((r) => (
                  <option key={r.name} value={r.name}>{r.name}</option>
                ))}
              </select>
            </div>

            {canManage && (
              <div className="field">
                <label className="label" htmlFor="f-assignment">{t('ticket.filters.assignment')}</label>
                <select id="f-assignment" className="select" value={filters.assignment} onChange={(e) => setFilter('assignment', e.target.value)}>
                  <option value="">{t('common.all')}</option>
                  <option value="assigned">{t('ticket.filters.assigned')}</option>
                  <option value="unassigned">{t('ticket.filters.unassigned')}</option>
                </select>
              </div>
            )}

            {isAdmin && teams.length > 1 && (
              <div className="field">
                <label className="label" htmlFor="f-team">{t('common.team')}</label>
                <select id="f-team" className="select" value={filters.team} onChange={(e) => setFilter('team', e.target.value)}>
                  <option value="">{t('common.allTeams')}</option>
                  {teams.map((tm) => (
                    <option key={tm.id} value={tm.id}>{teamLabel(teams, tm.id, lang)}</option>
                  ))}
                </select>
              </div>
            )}

            <div className="field">
              <label className="label" htmlFor="f-sort">{t('ticket.filters.sortBy')}</label>
              <select id="f-sort" className="select" value={filters.sort} onChange={(e) => setFilter('sort', e.target.value === 'created_desc' ? '' : e.target.value)}>
                {SORT_VALUES.map((v) => (
                  <option key={v} value={v}>{t(`ticket.sort.${v}`)}</option>
                ))}
              </select>
            </div>
          </div>
        )}

        {(chips.length > 0 || q) && (
          <div className="filter-chips">
            {chips.map((c) => (
              <span key={c.key} className="filter-chip">
                {c.label}
                <button onClick={() => setFilter(c.key, '')} aria-label={t('ticket.filters.remove', { name: c.label })}>
                  <Icon name="x" size={12} />
                </button>
              </span>
            ))}
            <button className="link-btn small" onClick={clearFilters}>{t('common.clear_filters')}</button>
          </div>
        )}
      </section>

      {/* The quick find only covers what's loaded; say so when a status
          filter could be hiding the ticket someone is looking for. */}
      {q && filters.status !== 'all' && (
        <p className="search-scope small text-muted">
          {t('ticket.filters.searchScope')}{' '}
          <button className="link-btn" onClick={() => setFilter('status', 'all')}>
            {t('ticket.filters.searchAll')}
          </button>
        </p>
      )}

      {error && <div className="alert alert-danger" role="alert">{error}</div>}

      <section className={`card ${loading && data ? 'is-refreshing' : ''}`}>
        <div className="table-wrap">
          <table className="table tickets-table">
            <thead>
              <tr>
                <th>{t('ticket.subject')}</th>
                <th>{t('ticket.category')}</th>
                <th>{t('ticket.priority')}</th>
                <th>{t('ticket.status')}</th>
                {canManage && <th>{t('ticket.assignedTo')}</th>}
                <th>{t('ticket.reporter')}</th>
                <th>{t('ticket.created')}</th>
              </tr>
            </thead>
            <tbody>
              {loading && !data ? (
                <SkeletonRows rows={6} cols={canManage ? 7 : 6} />
              ) : !shownTickets.length ? (
                <tr>
                  <td colSpan={canManage ? 7 : 6}>
                    <EmptyState icon="inbox" title={t('ticket.none')}>
                      {(chips.length > 0 || q) && (
                        <button className="link-btn" onClick={clearFilters}>{t('ticket.clearThem')}</button>
                      )}
                    </EmptyState>
                  </td>
                </tr>
              ) : (
                shownTickets.map((tk) => (
                  <tr key={tk.id} className="row-link">
                    <td className="col-subject">
                      <Link to={`/ticket/${tk.id}`} className="row-anchor">{tk.subject}</Link>
                      <span className="cell-sub id">{tk.ticket_number}</span>
                    </td>
                    <td className="col-category">{tk.category && <span className="chip">{tk.category}</span>}</td>
                    <td className="col-priority"><Priority value={tk.priority} /></td>
                    <td className="col-status"><StatusBadge status={tk.status} /></td>
                    {canManage && (
                      <td className="col-assignee nowrap">
                        {tk.assigned_name || <span className="unassigned">{t('common.unassigned')}</span>}
                      </td>
                    )}
                    <td className="col-reporter nowrap">{tk.reporter_name}</td>
                    <td className="col-date nowrap text-muted" title={fmtDateTime(tk.created_at)}>
                      {fmtRelative(tk.created_at, lang)}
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
