import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { api } from '../api/client'
import BarList from '../components/BarList'
import { EmptyState, Icon, Priority, StatusBadge, teamLabel } from '../components/ui'
import { useLang } from '../i18n/LangContext'
import { fmtDateTime, fmtRelative } from '../utils/datetime'
import './Dashboard.css'

const DAY_OPTIONS = [7, 30, 90, 180, 365]
const SLA_TARGET = 80

function Kpi({ label, value, unit, hint, alert, to }) {
  const body = (
    <>
      <div className="kpi-label">{label}</div>
      <div className="kpi-value">
        {value}
        {unit && <span className="kpi-unit">{unit}</span>}
      </div>
      {hint && <div className="kpi-hint">{hint}</div>}
    </>
  )
  const cls = `kpi ${alert ? 'is-alert' : ''}`
  return to ? <Link to={to} className={cls}>{body}</Link> : <div className={cls}>{body}</div>
}

export default function Dashboard() {
  const { t, lang } = useLang()
  const [data, setData] = useState(null)
  const [days, setDays] = useState(30)
  const [team, setTeam] = useState('')
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(true)

  useEffect(() => {
    setLoading(true)
    setError('')
    api
      .dashboard({ days, team })
      .then(setData)
      .catch((err) => setError(err.message))
      .finally(() => setLoading(false))
  }, [days, team])

  if (error) return <div className="alert alert-danger" role="alert">{error}</div>
  if (!data) return <DashboardSkeleton />

  return data.basic_mode ? (
    <BasicDashboard data={data} t={t} lang={lang} />
  ) : (
    <StaffDashboard
      data={data}
      refreshing={loading}
      days={days}
      onDaysChange={setDays}
      team={team}
      onTeamChange={setTeam}
      t={t}
      lang={lang}
    />
  )
}

function DashboardSkeleton() {
  return (
    <div className="stack" aria-busy="true">
      <div className="skeleton" style={{ height: 32, width: 220 }} />
      <div className="skeleton" style={{ height: 96 }} />
      <div className="skeleton" style={{ height: 280 }} />
    </div>
  )
}

/* ── Basic user ──────────────────────────────────────────────────────────
   Someone who only files tickets needs two things: a fast way to report a
   problem, and where their open requests stand. Counts come last. */

function BasicDashboard({ data, t, lang }) {
  const { overview, my_tickets } = data
  const active = my_tickets.filter((tk) => !['resolved', 'closed'].includes(tk.status))
  const recent = my_tickets.filter((tk) => ['resolved', 'closed'].includes(tk.status)).slice(0, 5)

  return (
    <div className="stack">
      <section className="report-cta">
        <div>
          <h1 className="page-title">{t('dashboard.myTitle')}</h1>
          <p className="page-sub">{t('dashboard.reportLead')}</p>
        </div>
        <Link to="/ticket/new" className="btn btn-primary btn-lg">
          <Icon name="plus" />
          {t('dashboard.reportProblem')}
        </Link>
      </section>

      <p className="summary-line">
        {t('dashboard.summary', {
          open: overview.open,
          resolved: overview.resolved,
          total: overview.total,
        })}
      </p>

      <section className="card">
        <div className="card-header">
          <span className="card-title">
            {t('dashboard.activeTickets')}
            <span className="count">{active.length}</span>
          </span>
          <Link to="/tickets" className="btn btn-quiet btn-sm">
            {t('dashboard.seeAll')}
            <Icon name="arrowRight" className="flip-rtl" />
          </Link>
        </div>
        {active.length === 0 ? (
          <EmptyState icon="check" title={t('dashboard.nothingOpen')}>
            {t('dashboard.nothingOpenHint')}
          </EmptyState>
        ) : (
          <TicketTable rows={active} t={t} lang={lang} showPriority={false} />
        )}
      </section>

      {recent.length > 0 && (
        <section className="card">
          <div className="card-header">{t('dashboard.recentlyDone')}</div>
          <TicketTable rows={recent} t={t} lang={lang} showPriority={false} />
        </section>
      )}
    </div>
  )
}

function TicketTable({ rows, t, lang, showPriority = true }) {
  return (
    <div className="table-wrap">
      <table className="table">
        <thead>
          <tr>
            <th>{t('ticket.subject')}</th>
            {showPriority && <th>{t('ticket.priority')}</th>}
            <th>{t('ticket.status')}</th>
            <th>{t('ticket.created')}</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((tk) => (
            <tr key={tk.id} className="row-link">
              <td>
                <Link to={`/ticket/${tk.id}`} className="row-anchor">{tk.subject}</Link>
                <span className="cell-sub id">{tk.ticket_number}</span>
              </td>
              {showPriority && <td><Priority value={tk.priority} /></td>}
              <td><StatusBadge status={tk.status} /></td>
              <td className="nowrap text-muted" title={fmtDateTime(tk.created_at)}>
                {fmtRelative(tk.created_at, lang)}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

/* ── IT staff / admin ─────────────────────────────────────────────────── */

function StaffDashboard({ data, refreshing, days, onDaysChange, team, onTeamChange, t, lang }) {
  const {
    overview,
    assigned_to_me,
    categories,
    sla,
    requesters,
    assignees,
    rooms,
    task_stats,
    pending_tasks,
  } = data

  const catItems = (categories || [])
    .map((c) => ({ label: c.category || t('common.none'), value: c.total }))
    .sort((a, b) => b.value - a.value)

  const roomItems = (rooms || [])
    .map((r) => ({ label: r.room, value: r.total }))
    .sort((a, b) => b.value - a.value)

  return (
    <div className={`stack ${refreshing ? 'is-refreshing' : ''}`}>
      <div className="page-head">
        <div>
          <h1 className="page-title">{t('dashboard.title')}</h1>
          <p className="page-sub">{t(`dashboard.period.${days}`)}</p>
        </div>
        <div className="head-actions">
          {(data.teams?.length ?? 0) > 1 &&
            (data.can_switch_team ? (
              <select
                className="select select-inline"
                value={team}
                onChange={(e) => onTeamChange(e.target.value)}
                aria-label={t('common.team')}
              >
                <option value="">{t('common.allTeams')}</option>
                {data.teams.map((tm) => (
                  <option key={tm.id} value={tm.id}>{teamLabel(data.teams, tm.id, lang)}</option>
                ))}
              </select>
            ) : (
              // Staff can't switch, but should still see whose numbers these are.
              <span className="chip chip-lg">
                {t('common.viewingTeam', { team: teamLabel(data.teams, data.team, lang) })}
              </span>
            ))}
          <select
            className="select select-inline"
            value={days}
            onChange={(e) => onDaysChange(Number(e.target.value))}
            aria-label={t('dashboard.timePeriod')}
          >
            {DAY_OPTIONS.map((d) => (
              <option key={d} value={d}>{t(`dashboard.period.${d}`)}</option>
            ))}
          </select>
        </div>
      </div>

      <div className="kpis">
        <Kpi label={t('dashboard.open')} value={overview.open} to="/tickets" />
        <Kpi
          label={t('dashboard.unassigned')}
          value={overview.unassigned}
          alert={overview.unassigned > 0}
          hint={overview.unassigned > 0 ? t('dashboard.needsOwner') : t('dashboard.allOwned')}
          to="/tickets?assignment=unassigned"
        />
        <Kpi label={t('dashboard.avgAck')} value={overview.avg_ack_h} unit="h" />
        <Kpi label={t('dashboard.avgClose')} value={overview.avg_close_h} unit="h" />
        <Kpi
          label={t('dashboard.closed')}
          value={overview.closed}
          hint={t('dashboard.ofTotal', { n: overview.total })}
        />
      </div>

      <div className="dash-main">
        <section className="card">
          <div className="card-header">
            <span className="card-title">
              {t('dashboard.assignedToMe')}
              <span className="count">{assigned_to_me?.length ?? 0}</span>
            </span>
            <Link to="/tickets?view=my" className="btn btn-quiet btn-sm">
              {t('dashboard.seeAll')}
              <Icon name="arrowRight" className="flip-rtl" />
            </Link>
          </div>
          {!assigned_to_me?.length ? (
            <EmptyState icon="check" title={t('dashboard.nothingAssigned')} />
          ) : (
            <TicketTable rows={assigned_to_me.slice(0, 8)} t={t} lang={lang} />
          )}
        </section>

        {task_stats && (
          <section className="card">
            <div className="card-header">
              <span className="card-title">{t('nav.tasks')}</span>
              <Link to="/tasks" className="btn btn-quiet btn-sm">
                {t('dashboard.seeAll')}
                <Icon name="arrowRight" className="flip-rtl" />
              </Link>
            </div>
            <div className="card-body task-summary">
              <Link to="/tasks?status=pending" className="task-big">
                <span className="kpi-value">{pending_tasks}</span>
                <span className="kpi-label">{t('dashboard.myPendingTasks')}</span>
              </Link>
              <dl className="detail-list task-dl">
                <dt>{t('dashboard.pending')}</dt>
                <dd className="num-cell">{task_stats.pending}</dd>
                <dt>{t('dashboard.completed')}</dt>
                <dd className="num-cell">{task_stats.completed}</dd>
                <dt>{t('dashboard.totalTasks')}</dt>
                <dd className="num-cell">{task_stats.total}</dd>
              </dl>
            </div>
          </section>
        )}
      </div>

      <div className="grid grid-2">
        <section className="card">
          <div className="card-header">{t('dashboard.byCategory')}</div>
          <div className="card-body">
            {catItems.length === 0 ? (
              <EmptyState icon="chart" title={t('dashboard.noTicketsPeriod')} />
            ) : (
              <BarList items={catItems} />
            )}
          </div>
        </section>

        {sla && Object.keys(sla).length > 0 && (
          <section className="card">
            <div className="card-header">
              <span className="card-title">{t('dashboard.slaCompliance')}</span>
              <span className="small text-muted">{t('dashboard.slaTarget', { pct: SLA_TARGET })}</span>
            </div>
            <div className="table-wrap">
              <table className="table sla-table">
                <thead>
                  <tr>
                    <th>{t('ticket.priority')}</th>
                    <th>{t('dashboard.firstResponse')}</th>
                    <th>{t('dashboard.resolution')}</th>
                  </tr>
                </thead>
                <tbody>
                  {['high', 'medium', 'low']
                    .filter((p) => sla[p])
                    .map((p) => (
                      <tr key={p}>
                        <td>
                          <Priority value={p} />
                          <span className="cell-sub">
                            {t('dashboard.targets', {
                              fr: sla[p].fr_target,
                              res: (sla[p].res_target / 60).toFixed(0),
                            })}
                          </span>
                        </td>
                        <td><SlaBar label={t('dashboard.firstResponse')} pct={sla[p].fr_pct} /></td>
                        <td><SlaBar label={t('dashboard.resolution')} pct={sla[p].res_pct} /></td>
                      </tr>
                    ))}
                </tbody>
              </table>
            </div>
          </section>
        )}
      </div>

      <section className="card">
        <div className="card-header">{t('dashboard.staffPerformance')}</div>
        <div className="table-wrap">
          <table className="table">
            <thead>
              <tr>
                <th>{t('admin.name')}</th>
                <th className="num">{t('dashboard.assigned')}</th>
                <th className="num">{t('dashboard.resolved')}</th>
                <th className="num">{t('dashboard.pending')}</th>
                <th className="num">{t('dashboard.avgClose')}</th>
              </tr>
            </thead>
            <tbody>
              {!assignees?.length ? (
                <tr><td className="empty" colSpan={5}>{t('dashboard.noData')}</td></tr>
              ) : (
                assignees.map((a) => (
                  <tr key={a.name}>
                    <td>{a.name}</td>
                    <td className="num">{a.total}</td>
                    <td className="num">{a.resolved}</td>
                    <td className="num">{a.pending}</td>
                    <td className="num">{a.avg_close_h}h</td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </section>

      <div className="grid grid-2">
        <section className="card">
          <div className="card-header">{t('dashboard.byRequester')}</div>
          <div className="table-wrap">
            <table className="table">
              <thead>
                <tr>
                  <th>{t('admin.name')}</th>
                  <th className="num">{t('dashboard.total')}</th>
                  <th className="num">{t('dashboard.open')}</th>
                  <th className="num">{t('dashboard.avgClose')}</th>
                </tr>
              </thead>
              <tbody>
                {!requesters?.length ? (
                  <tr><td className="empty" colSpan={4}>{t('dashboard.noData')}</td></tr>
                ) : (
                  requesters.map((r) => (
                    <tr key={r.name}>
                      <td>{r.name}</td>
                      <td className="num">{r.total}</td>
                      <td className="num">{r.open}</td>
                      <td className="num">{r.avg_close_h}h</td>
                    </tr>
                  ))
                )}
              </tbody>
            </table>
          </div>
        </section>

        <section className="card">
          <div className="card-header">{t('dashboard.byRoom')}</div>
          <div className="card-body">
            {roomItems.length === 0 ? (
              <EmptyState icon="chart" title={t('dashboard.noRooms')} />
            ) : (
              <BarList items={roomItems} color="#0e9384" />
            )}
          </div>
        </section>
      </div>
    </div>
  )
}

function SlaBar({ label, pct }) {
  const ok = pct >= SLA_TARGET
  return (
    <div className="sla-cell">
      <div
        className="sla-track"
        role="progressbar"
        aria-valuenow={pct}
        aria-valuemin={0}
        aria-valuemax={100}
        aria-label={label}
      >
        <div className={`sla-fill ${ok ? 'is-ok' : 'is-bad'}`} style={{ width: `${pct}%` }} />
        <span className="sla-target" style={{ insetInlineStart: `${SLA_TARGET}%` }} aria-hidden="true" />
      </div>
      <span className={`sla-pct ${ok ? 'is-ok' : 'is-bad'}`}>
        {!ok && <Icon name="alert" size={13} />}
        {pct}%
      </span>
    </div>
  )
}

