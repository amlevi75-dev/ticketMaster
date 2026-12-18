import { useEffect, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import {
  Area,
  AreaChart,
  Bar,
  BarChart,
  CartesianGrid,
  Legend,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts'
import { api } from '../api/client'
import BarList from '../components/BarList'
import { EmptyState, Icon, PRIORITY_COLORS, SERIES_COLORS, STATUS_COLORS, teamLabel } from '../components/ui'
import { useLang } from '../i18n/LangContext'
import { fmtShortDate } from '../utils/datetime'
import './Dashboard.css'
import './Analysis.css'

const ENTITIES = ['tickets', 'tasks']
const PERIODS = ['7', '30', '90', 'all']

// Views are fixed per entity, so the "Break down" menu never flickers to a
// stale list while a new response is loading.
const VIEWS = {
  tickets: ['status', 'priority', 'type', 'room', 'requester', 'assignee'],
  tasks: ['status', 'priority', 'assignee', 'creator'],
}

const AXIS = { fontSize: 12, fill: '#5b6472' }

/** Map a chart label back to a status/priority key, so colours match badges. */
function colorFor(view, label, i, t, entity) {
  const keys = view === 'status'
    ? Object.keys(STATUS_COLORS)
    : view === 'priority'
    ? Object.keys(PRIORITY_COLORS)
    : null
  if (keys) {
    const kind = entity === 'tasks' ? 'task' : 'ticket'
    const match = keys.find(
      (k) =>
        k === label ||
        t(`${kind}.statusValue.${k}`) === label ||
        t(`ticket.priorityValue.${k}`) === label ||
        k.replace('_', ' ') === String(label).toLowerCase()
    )
    if (match) return view === 'status' ? STATUS_COLORS[match] : PRIORITY_COLORS[match]
  }
  return SERIES_COLORS[i % SERIES_COLORS.length]
}

function downloadCsv(filename, rows) {
  const esc = (v) => `"${String(v ?? '').replace(/"/g, '""')}"`
  const csv = rows.map((r) => r.map(esc).join(',')).join('\r\n')
  // BOM so Excel opens Hebrew text correctly.
  const blob = new Blob(['﻿' + csv], { type: 'text/csv;charset=utf-8' })
  const url = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = url
  a.download = filename
  a.click()
  URL.revokeObjectURL(url)
}

function fmtMins(m) {
  const n = Number(m) || 0
  if (n <= 0) return '—'
  if (n < 60) return `${Math.round(n)}m`
  const h = Math.floor(n / 60)
  const r = Math.round(n % 60)
  if (h >= 48) return `${(h / 24).toFixed(1)}d`
  return r ? `${h}h ${r}m` : `${h}h`
}

export default function Analysis() {
  const { t, lang } = useLang()
  const [params, setParams] = useSearchParams()
  const [data, setData] = useState(null)
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(true)

  const entity = params.get('entity') ?? 'tickets'
  const view = params.get('view') ?? 'status'
  const days = params.get('days') ?? '30'
  const team = params.get('team') ?? ''

  const setParam = (key, value) => {
    const next = new URLSearchParams(params)
    next.set(key, value)
    if (key === 'entity') next.set('view', 'status')
    setParams(next)
  }

  useEffect(() => {
    setLoading(true)
    setError('')
    api
      .analysis({ entity, view, days, team })
      .then(setData)
      .catch((err) => setError(err.message))
      .finally(() => setLoading(false))
  }, [entity, view, days, team])

  const chart = data?.chart ?? []
  const trend = (data?.trend ?? []).map((d) => ({ ...d, label: fmtShortDate(d.date, lang) }))
  const bySource = data?.tasks_by_source ?? { ticket_tasks: [] }
  const total = data?.rows?.length ?? 0
  const views = data?.available_views ?? VIEWS[entity] ?? ['status']
  const ops = data?.ops ?? null
  const scorecard = data?.scorecard ?? null
  const isMttr = view.startsWith('mttr_')

  const items = chart
    .map((r, i) => ({ label: r.label, value: r.value, color: colorFor(view, r.label, i, t, entity) }))
    .sort((a, b) => b.value - a.value)

  const sourceItems = [...new Set(bySource.ticket_tasks.map((x) => x.category))]
    .filter(Boolean)
    .map((cat) => ({
      label: cat,
      value: bySource.ticket_tasks.find((x) => x.category === cat)?.task_count ?? 0,
    }))
    .sort((a, b) => b.value - a.value)

  const exportCsv = () =>
    downloadCsv(`${entity}-${view}-${days}.csv`, [
      [t(`analysis.view.${view}`), t('analysis.total')],
      ...chart.map((r) => [r.label, r.value]),
    ])

  return (
    <div className="stack">
      <div className="page-head">
        <div>
          <h1 className="page-title">{t('analysis.title')}</h1>
          <p className="page-sub" aria-live="polite">
            {loading
              ? t('common.loading')
              : t(`analysis.countIn.${entity}`, { n: total, period: t(`analysis.periods.${days}`).toLowerCase() })}
          </p>
        </div>
        <button className="btn btn-secondary" onClick={exportCsv} disabled={!chart.length}>
          <Icon name="download" />
          {t('analysis.exportCsv')}
        </button>
      </div>

      <section className="card">
        <div className="filterbar analysis-filters">
          <div className="segmented" role="group" aria-label={t('analysis.data')}>
            {ENTITIES.map((e2) => (
              <button key={e2} aria-pressed={entity === e2} onClick={() => setParam('entity', e2)}>
                {t(`analysis.entity.${e2}`)}
              </button>
            ))}
          </div>

          <select className="select" value={view} onChange={(e) => setParam('view', e.target.value)} aria-label={t('analysis.breakDown')}>
            {views.map((v) => (
              <option key={v} value={v}>{t(`analysis.view.${v}`)}</option>
            ))}
          </select>

          <select className="select" value={days} onChange={(e) => setParam('days', e.target.value)} aria-label={t('analysis.period')}>
            {PERIODS.map((p2) => (
              <option key={p2} value={p2}>{t(`analysis.periods.${p2}`)}</option>
            ))}
          </select>

          {(data?.teams?.length ?? 0) > 1 &&
            (data.can_switch_team ? (
              <select className="select" value={team} onChange={(e) => setParam('team', e.target.value)} aria-label={t('common.team')}>
                <option value="">{t('common.allTeams')}</option>
                {data.teams.map((tm) => (
                  <option key={tm.id} value={tm.id}>{teamLabel(data.teams, tm.id, lang)}</option>
                ))}
              </select>
            ) : (
              <span className="chip chip-lg">{teamLabel(data.teams, data.team, lang)}</span>
            ))}
        </div>
      </section>

      {error && <div className="alert alert-danger" role="alert">{error}</div>}

      {entity === 'tickets' && ops && (
        <div className="grid grid-3">
          <section className="card stat-tile">
            <div className="card-body">
              <div className="stat-value">{ops.open_backlog}</div>
              <div className="stat-label">{t('analysis.ops.backlog')}</div>
            </div>
          </section>
          <section className="card stat-tile">
            <div className="card-body">
              <div className="stat-value" style={{ color: ops.overdue > 0 ? '#dc3545' : undefined }}>{ops.overdue}</div>
              <div className="stat-label">{t('analysis.ops.overdue')}</div>
            </div>
          </section>
          <section className="card stat-tile">
            <div className="card-body">
              <div className="stat-value">{ops.pending_on_user}</div>
              <div className="stat-label">{t('analysis.ops.pendingUser')}</div>
            </div>
          </section>
        </div>
      )}

      <div className={`grid grid-2 ${loading && data ? 'is-refreshing' : ''}`}>
        <section className="card">
          <div className="card-header">{isMttr ? t('analysis.heatmap.title') : t(`analysis.view.${view}`)}</div>
          <div className="card-body">
            {loading && !data ? (
              <div className="skeleton" style={{ height: 220 }} />
            ) : isMttr ? (
              <Heatmap data={data?.heatmap ?? []} lang={lang} t={t} />
            ) : items.length === 0 ? (
              <EmptyState icon="chart" title={t('analysis.nothingPeriod')} />
            ) : (
              <BarList items={items} />
            )}
          </div>
        </section>

        <section className="card">
          <div className="card-header">
            {entity === 'tasks' ? t('analysis.tasksPerDay') : t('analysis.openVsTotal')}
          </div>
          <div className="card-body chart-body">
            {loading && !data ? (
              <div className="skeleton" style={{ height: 240, width: '100%' }} />
            ) : trend.length === 0 ? (
              <EmptyState icon="chart" title={t('analysis.noTrend')} />
            ) : entity === 'tasks' ? (
              <ResponsiveContainer width="100%" height={260}>
                <BarChart data={trend} margin={{ top: 8, right: 8, left: -16, bottom: 0 }}>
                  <CartesianGrid vertical={false} stroke="#e7eaef" />
                  <XAxis dataKey="label" tick={AXIS} tickLine={false} axisLine={false} minTickGap={24} reversed={lang === 'he'} />
                  <YAxis allowDecimals={false} tick={AXIS} tickLine={false} axisLine={false} orientation={lang === 'he' ? 'right' : 'left'} />
                  <Tooltip cursor={{ fill: '#f0f2f5' }} />
                  <Bar dataKey="task_count" name={t('analysis.created')} fill={SERIES_COLORS[0]} radius={[3, 3, 0, 0]} animationDuration={400} />
                </BarChart>
              </ResponsiveContainer>
            ) : (
              <ResponsiveContainer width="100%" height={260}>
                <AreaChart data={trend} margin={{ top: 8, right: 8, left: -16, bottom: 0 }}>
                  <CartesianGrid vertical={false} stroke="#e7eaef" />
                  <XAxis dataKey="label" tick={AXIS} tickLine={false} axisLine={false} minTickGap={24} reversed={lang === 'he'} />
                  <YAxis allowDecimals={false} tick={AXIS} tickLine={false} axisLine={false} orientation={lang === 'he' ? 'right' : 'left'} />
                  <Tooltip />
                  <Legend iconType="circle" wrapperStyle={{ fontSize: 13, color: '#141a26' }} />
                  <Area type="monotone" dataKey="total" name={t('analysis.total')} stroke={SERIES_COLORS[0]} fill={SERIES_COLORS[0]} fillOpacity={0.08} strokeWidth={2} animationDuration={400} />
                  <Area type="monotone" dataKey="open_count" name={t('analysis.open')} stroke={STATUS_COLORS.in_progress} fill={STATUS_COLORS.in_progress} fillOpacity={0.12} strokeWidth={2} animationDuration={400} />
                </AreaChart>
              </ResponsiveContainer>
            )}
          </div>
        </section>
      </div>

      {sourceItems.length > 0 && (
        <section className="card">
          <div className="card-header">{t('analysis.whereTasksFrom')}</div>
          <div className="card-body">
            <BarList items={sourceItems} color="#0e9384" />
          </div>
        </section>
      )}

      {entity === 'tickets' && scorecard && scorecard.length > 0 && (
        <section className="card">
          <div className="card-header">{t('analysis.scorecard.title')}</div>
          <div className="table-wrap">
            <table className="table">
              <thead>
                <tr>
                  <th>{t('analysis.scorecard.tech')}</th>
                  <th className="num">{t('analysis.scorecard.assigned')}</th>
                  <th className="num">{t('analysis.scorecard.resolved')}</th>
                  <th className="num">{t('analysis.scorecard.frt')}</th>
                  <th className="num">{t('analysis.scorecard.aht')}</th>
                </tr>
              </thead>
              <tbody>
                {scorecard.map((r) => (
                  <tr key={r.name}>
                    <td>{r.name}</td>
                    <td className="num">{r.assigned}</td>
                    <td className="num">{r.resolved}</td>
                    <td className="num">{fmtMins(r.frt_min)}</td>
                    <td className="num">{fmtMins(r.aht_min)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      )}

      {chart.length > 0 && (
        <section className="card">
          <div className="card-header">
            {isMttr ? t(`analysis.view.${view}`) : t('analysis.theNumbers')}
          </div>
          <div className="table-wrap">
            <table className="table">
              <thead>
                <tr>
                  <th>{t(`analysis.view.${view}`)}</th>
                  <th className="num">{isMttr ? t('analysis.scorecard.mttr') : t('analysis.total')}</th>
                  {!isMttr && <th className="num">{t('analysis.share')}</th>}
                </tr>
              </thead>
              <tbody>
                {items.map((r) => (
                  <tr key={r.label}>
                    <td>
                      <span className="legend-dot" style={{ background: r.color }} aria-hidden="true" />
                      {r.label}
                    </td>
                    <td className="num">{isMttr ? fmtMins(r.value) : r.value}</td>
                    {!isMttr && (
                      <td className="num text-muted">
                        {Math.round((r.value / Math.max(1, items.reduce((s, x) => s + x.value, 0))) * 100)}%
                      </td>
                    )}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      )}
    </div>
  )
}

/* ── Tickets by day-of-week × hour-of-day heatmap ─────────────────────── */

const DOW_LABELS = {
  en: ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat'],
  he: ['א', 'ב', 'ג', 'ד', 'ה', 'ו', 'ש'],
}

function Heatmap({ data, lang, t }) {
  const days = DOW_LABELS[lang] || DOW_LABELS.en
  const grid = {}
  let max = 0
  for (const r of data || []) {
    const n = Number(r.n) || 0
    grid[`${Number(r.dow)}_${Number(r.hour)}`] = n
    if (n > max) max = n
  }
  if (!data || data.length === 0 || max === 0) {
    return <p className="text-muted">{t('analysis.nothingPeriod')}</p>
  }
  const bg = (n) => (n ? `rgba(13,110,253,${(0.12 + 0.88 * (n / max)).toFixed(2)})` : 'transparent')
  const hours = Array.from({ length: 24 }, (_, i) => i)
  return (
    <div style={{ overflowX: 'auto' }}>
      <table style={{ borderCollapse: 'collapse', fontSize: 11 }}>
        <thead>
          <tr>
            <th />
            {hours.map((h) => (
              <th key={h} style={{ padding: 0, width: 16, color: 'var(--muted,#5b6472)', fontWeight: 400, textAlign: 'center' }}>
                {h % 3 === 0 ? h : ''}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {days.map((label, d) => (
            <tr key={d}>
              <td style={{ padding: '0 6px', color: 'var(--muted,#5b6472)', whiteSpace: 'nowrap' }}>{label}</td>
              {hours.map((h) => {
                const n = grid[`${d}_${h}`] || 0
                return (
                  <td
                    key={h}
                    title={`${label} ${String(h).padStart(2, '0')}:00 · ${n}`}
                    style={{ width: 16, height: 16, background: bg(n), border: '1px solid var(--line,#eceff2)' }}
                  />
                )
              })}
            </tr>
          ))}
        </tbody>
      </table>
      <p className="hint" style={{ marginTop: 8 }}>{t('analysis.heatmap.hint')}</p>
    </div>
  )
}
