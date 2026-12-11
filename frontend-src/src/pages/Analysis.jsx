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

      <div className={`grid grid-2 ${loading && data ? 'is-refreshing' : ''}`}>
        <section className="card">
          <div className="card-header">{t(`analysis.view.${view}`)}</div>
          <div className="card-body">
            {loading && !data ? (
              <div className="skeleton" style={{ height: 220 }} />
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

      {chart.length > 0 && (
        <section className="card">
          <div className="card-header">{t('analysis.theNumbers')}</div>
          <div className="table-wrap">
            <table className="table">
              <thead>
                <tr>
                  <th>{t(`analysis.view.${view}`)}</th>
                  <th className="num">{t('analysis.total')}</th>
                  <th className="num">{t('analysis.share')}</th>
                </tr>
              </thead>
              <tbody>
                {items.map((r) => (
                  <tr key={r.label}>
                    <td>
                      <span className="legend-dot" style={{ background: r.color }} aria-hidden="true" />
                      {r.label}
                    </td>
                    <td className="num">{r.value}</td>
                    <td className="num text-muted">
                      {Math.round((r.value / Math.max(1, items.reduce((s, x) => s + x.value, 0))) * 100)}%
                    </td>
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
