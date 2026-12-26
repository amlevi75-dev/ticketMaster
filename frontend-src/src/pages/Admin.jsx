import { useEffect, useMemo, useRef, useState } from 'react'
import { api } from '../api/client'
import { Icon, Priority, StatusBadge, teamLabel, useConfirm, useToast } from '../components/ui'
import { useLang } from '../i18n/LangContext'
import './Admin.css'

export default function Admin() {
  const { t, lang } = useLang()
  const [data, setData] = useState(null)
  const [error, setError] = useState('')

  useEffect(() => {
    api.admin().then(setData).catch((err) => setError(err.message))
  }, [])

  if (error) return <div className="alert alert-danger" role="alert">{error}</div>
  if (!data) {
    return (
      <div className="stack" aria-busy="true">
        <div className="skeleton" style={{ height: 30, width: 220 }} />
        <div className="skeleton" style={{ height: 360 }} />
      </div>
    )
  }

  return (
    <div className="stack">
      <div className="page-head">
        <div>
          <h1 className="page-title">{t('admin.title')}</h1>
          <p className="page-sub">{t('admin.lead')}</p>
        </div>
      </div>

      {!data.is_admin && <div className="alert alert-muted">{t('admin.readOnly')}</div>}

      <LicenseBanner license={data.license} t={t} />

      <AdSyncPanel canEdit={data.is_admin} t={t} />

      <UsersPanel
        users={data.users}
        roles={data.roles}
        teams={data.teams ?? []}
        canEdit={data.is_admin}
        currentUserId={data.current_user_id}
        t={t}
        lang={lang}
        onChanged={(users) => setData((d) => ({ ...d, users }))}
      />

      <div className="admin-grid">
        <TeamsPanel
          teams={data.teams ?? []}
          canEdit={data.is_admin}
          lang={lang}
          t={t}
          onChanged={(teams) => setData((d) => ({ ...d, teams }))}
        />
        <SlaPanel
          rows={data.sla}
          canEdit={data.is_admin}
          t={t}
          onSaved={(sla) => setData((d) => ({ ...d, sla }))}
        />
        <DepartmentsPanel
          departments={data.departments ?? []}
          canEdit={data.is_admin}
          t={t}
          onChanged={(departments) => setData((d) => ({ ...d, departments }))}
        />
        <RoomsPanel
          rooms={data.rooms}
          canEdit={data.is_admin}
          t={t}
          onChanged={(rooms) => setData((d) => ({ ...d, rooms }))}
        />
      </div>

      <CategoryFormsBuilder
        allCategories={data.all_categories ?? []}
        forms={data.category_forms ?? {}}
        fieldTypes={data.field_types ?? ['text', 'textarea', 'select', 'multiselect', 'checkbox']}
        sharedLists={{
          social_media_platforms: 'social_media_platforms',
          social_media_sources: 'social_media_sources',
          social_media_accounts: 'social_media_accounts',
        }}
        canEdit={data.is_admin}
        t={t}
        onChanged={(category_forms) => setData((d) => ({ ...d, category_forms }))}
      />

      <TeamCategoriesPanel
        teams={data.teams ?? []}
        allCategories={data.all_categories ?? []}
        teamCategories={data.team_categories ?? {}}
        canEdit={data.is_admin}
        lang={lang}
        t={t}
        onChanged={(res) =>
          setData((d) => ({
            ...d,
            team_categories: res.team_categories ?? d.team_categories,
            all_categories: res.all_categories ?? d.all_categories,
          }))
        }
      />

      {data.webhook && (
        <WebhookPanel
          webhook={data.webhook}
          teams={data.teams ?? []}
          lang={lang}
          t={t}
          onChanged={(webhook) => setData((d) => ({ ...d, webhook }))}
        />
      )}
    </div>
  )
}

/* ── AD sync ─────────────────────────────────────────────────────────── */

function AdSyncPanel({ canEdit, t }) {
  const [busy, setBusy] = useState(false)
  const [result, setResult] = useState(null)
  const [err, setErr] = useState('')
  const toast = useToast()

  async function run() {
    setBusy(true)
    setErr('')
    setResult(null)
    try {
      const res = await api.adSync()
      setResult(res)
      if (res.ok) {
        toast(t('admin.adSync.done', { checked: res.checked, missing: res.missing_count }))
      }
    } catch (e) {
      setErr(e.message)
    } finally {
      setBusy(false)
    }
  }

  return (
    <section className="card">
      <div className="card-header people-head">
        <span className="card-title">{t('admin.adSync.title')}</span>
        <button
          type="button"
          className="btn btn-secondary btn-sm"
          onClick={run}
          disabled={busy || !canEdit}
        >
          <Icon name="search" /> {busy ? t('admin.adSync.running') : t('admin.adSync.button')}
        </button>
      </div>

      <p className="page-sub" style={{ margin: '0 0 12px' }}>{t('admin.adSync.lead')}</p>

      {err && <div className="alert alert-danger" role="alert">{err}</div>}

      {result && !result.ok && (
        <div className="alert alert-muted" role="alert">
          {result.error || t('admin.adSync.unavailable')}
        </div>
      )}

      {result && result.ok && result.missing_count === 0 && (
        <div className="alert alert-muted">
          {t('admin.adSync.allPresent', { checked: result.checked })}
        </div>
      )}

      {result && result.ok && result.missing_count > 0 && (
        <>
          <div className="alert alert-danger" role="alert" style={{ marginBottom: 12 }}>
            {t('admin.adSync.summary', { checked: result.checked, missing: result.missing_count })}
          </div>
          <div className="table-wrap">
            <table className="table">
              <thead>
                <tr>
                  <th>{t('admin.adSync.colName')}</th>
                  <th>{t('admin.adSync.colUsername')}</th>
                  <th>{t('admin.adSync.colEmail')}</th>
                  <th>{t('admin.adSync.colRole')}</th>
                </tr>
              </thead>
              <tbody>
                {result.missing.map((u) => (
                  <tr key={u.id}>
                    <td>
                      {u.display_name || u.username}
                      {u.local_account && (
                        <span className="badge" style={{ marginInlineStart: 8 }}>
                          {t('admin.adSync.localBadge')}
                        </span>
                      )}
                    </td>
                    <td>{u.username}</td>
                    <td>{u.email}</td>
                    <td>{t(`admin.roles.${u.role}`)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      )}
    </section>
  )
}

/* ── Users ───────────────────────────────────────────────────────────── */

function UsersPanel({ users, roles, teams, canEdit, currentUserId, t, lang, onChanged }) {
  const [query, setQuery] = useState('')
  const [roleFilter, setRoleFilter] = useState('')
  const [statusFilter, setStatusFilter] = useState('active')
  const [busyId, setBusyId] = useState(null)
  const [pwUser, setPwUser] = useState(null)
  const toast = useToast()
  const [confirm, confirmDialog] = useConfirm()

  const filtered = useMemo(() => {
    const q = query.toLowerCase().trim()
    return users.filter((u) => {
      if (roleFilter && u.role !== roleFilter) return false
      if (statusFilter === 'active' && !u.is_active) return false
      if (statusFilter === 'inactive' && u.is_active) return false
      if (!q) return true
      return (
        u.display_name?.toLowerCase().includes(q) ||
        u.username?.toLowerCase().includes(q) ||
        u.email?.toLowerCase().includes(q)
      )
    })
  }, [users, query, roleFilter, statusFilter])

  // Access changes are confirmed: a stray arrow key on a focused select used
  // to demote someone instantly.
  const changeRole = async (u, role) => {
    const ok = await confirm({
      title: t('admin.confirmRoleTitle'),
      message: t('admin.confirmRole', {
        name: u.display_name,
        from: t(`admin.roles.${u.role}`),
        to: t(`admin.roles.${role}`),
      }),
      confirmLabel: t('admin.changeRole'),
    })
    if (!ok) return
    setBusyId(u.id)
    try {
      const res = await api.setUserRole(u.id, role)
      onChanged(res.users)
      toast(t('admin.roleChanged', { name: u.display_name, role: t(`admin.roles.${role}`) }))
    } catch (e) {
      toast(e.message, { tone: 'error', timeout: 7000 })
    } finally {
      setBusyId(null)
    }
  }

  const changeTeam = async (u, team) => {
    const ok = await confirm({
      title: t('admin.confirmTeamTitle'),
      message: t('admin.confirmTeam', { name: u.display_name, team: teamLabel(teams, team, lang) }),
      confirmLabel: t('admin.moveTeam'),
    })
    if (!ok) return
    setBusyId(u.id)
    try {
      const res = await api.setUserTeam(u.id, team)
      onChanged(res.users)
      toast(t('admin.teamChanged', { name: u.display_name }))
    } catch (e) {
      toast(e.message, { tone: 'error', timeout: 7000 })
    } finally {
      setBusyId(null)
    }
  }

  return (
    <section className="card">
      <div className="card-header people-head">
        <span className="card-title">
          {t('admin.people')}
          <span className="count">{filtered.length}</span>
        </span>
        <div className="people-tools">
          <div className="filter-search people-search">
            <Icon name="search" />
            <input
              className="input"
              type="search"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder={t('admin.searchPeople')}
              aria-label={t('admin.searchPeople')}
              autoComplete="off"
              spellCheck={false}
            />
          </div>
          <select className="select" value={roleFilter} onChange={(e) => setRoleFilter(e.target.value)} aria-label={t('admin.role')}>
            <option value="">{t('admin.allRoles')}</option>
            {roles.map((r) => (
              <option key={r} value={r}>{t(`admin.roles.${r}`)}</option>
            ))}
          </select>
          <select className="select" value={statusFilter} onChange={(e) => setStatusFilter(e.target.value)} aria-label={t('admin.status')}>
            <option value="active">{t('admin.activeOnly')}</option>
            <option value="inactive">{t('admin.inactiveOnly')}</option>
            <option value="">{t('admin.everyone')}</option>
          </select>
        </div>
      </div>

      <div className="table-wrap">
        <table className="table">
          <thead>
            <tr>
              <th>{t('admin.name')}</th>
              <th>{t('admin.email')}</th>
              <th>{t('admin.role')}</th>
              <th>{t('common.team')}</th>
              <th>{t('admin.status')}</th>
              {canEdit && <th><span className="sr-only">{t('admin.actions')}</span></th>}
            </tr>
          </thead>
          <tbody>
            {filtered.length === 0 ? (
              <tr>
                <td className="empty" colSpan={canEdit ? 6 : 5}>
                  {query ? t('admin.noMatch', { query }) : t('admin.noneHere')}
                </td>
              </tr>
            ) : (
              filtered.map((u) => {
                const isSelf = u.id === currentUserId
                return (
                  <tr key={u.id}>
                    <td>
                      <span className="person">
                        {u.display_name}
                        {isSelf && <span className="you">{t('common.you')}</span>}
                      </span>
                      <span className="cell-sub mono">{u.username}</span>
                    </td>
                    <td className="small">{u.email}</td>
                    <td>
                      {canEdit && !isSelf ? (
                        <select
                          className="select select-compact"
                          value={u.role}
                          onChange={(e) => changeRole(u, e.target.value)}
                          disabled={busyId === u.id}
                          aria-label={t('admin.roleFor', { name: u.display_name })}
                        >
                          {roles.map((r) => (
                            <option key={r} value={r}>{t(`admin.roles.${r}`)}</option>
                          ))}
                        </select>
                      ) : (
                        // You can't change your own role — say so instead of
                        // letting the server refuse it.
                        <span className="chip" title={isSelf ? t('admin.ownRole') : undefined}>
                          {t(`admin.roles.${u.role}`)}
                        </span>
                      )}
                    </td>
                    <td>
                      {canEdit && teams.length > 1 ? (
                        <select
                          className="select select-compact"
                          value={u.team || 'it'}
                          onChange={(e) => changeTeam(u, e.target.value)}
                          disabled={busyId === u.id}
                          aria-label={t('admin.teamFor', { name: u.display_name })}
                        >
                          {teams.map((tm) => (
                            <option key={tm.id} value={tm.id}>{teamLabel(teams, tm.id, lang)}</option>
                          ))}
                        </select>
                      ) : (
                        <span className="chip">{teamLabel(teams, u.team || 'it', lang)}</span>
                      )}
                    </td>
                    <td>
                      <StatusBadge status={u.is_active ? 'active' : 'inactive'} kind="admin" />
                    </td>
                    {canEdit && (
                      <td className="nowrap">
                        <button
                          className="btn btn-quiet btn-sm"
                          onClick={() => setPwUser(u)}
                          disabled={busyId === u.id}
                        >
                          <Icon name="key" />
                          {t('admin.resetPassword')}
                        </button>
                      </td>
                    )}
                  </tr>
                )
              })
            )}
          </tbody>
        </table>
      </div>

      {pwUser && (
        <PasswordDialog
          user={pwUser}
          t={t}
          onClose={() => setPwUser(null)}
          onDone={() => {
            toast(t('admin.resetPasswordDone', { name: pwUser.display_name }))
            setPwUser(null)
          }}
        />
      )}
      {confirmDialog}
    </section>
  )
}

/* ── Password reset ──────────────────────────────────────────────────── */

function generatePassword() {
  const chars = 'ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnpqrstuvwxyz23456789'
  const buf = new Uint32Array(14)
  crypto.getRandomValues(buf)
  return Array.from(buf, (n) => chars[n % chars.length]).join('')
}

function PasswordDialog({ user, t, onClose, onDone }) {
  const ref = useRef(null)
  const [pw, setPw] = useState('')
  const [pw2, setPw2] = useState('')
  const [show, setShow] = useState(false)
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')

  useEffect(() => {
    ref.current?.showModal?.()
  }, [])

  const tooShort = pw.length > 0 && pw.length < 6
  const mismatch = pw2.length > 0 && pw !== pw2

  const generate = () => {
    const p = generatePassword()
    setPw(p)
    setPw2(p)
    setShow(true)
  }

  const submit = async (e) => {
    e.preventDefault()
    if (pw.length < 6) return setErr(t('admin.pwTooShort'))
    if (pw !== pw2) return setErr(t('admin.pwMismatch'))
    setBusy(true)
    setErr('')
    try {
      await api.resetUserPassword(user.id, pw)
      onDone()
    } catch (e2) {
      setErr(e2.message)
      setBusy(false)
    }
  }

  return (
    <dialog
      ref={ref}
      className="dialog"
      onCancel={(e) => {
        e.preventDefault()
        onClose()
      }}
      aria-labelledby="pw-title"
    >
      <form onSubmit={submit} noValidate>
        <div className="dialog-body">
          <h2 id="pw-title" className="dialog-title">{t('admin.resetPasswordFor', { name: user.display_name })}</h2>
          <p className="dialog-text">{t('admin.pwLead')}</p>

          {err && <div className="alert alert-danger" role="alert" style={{ marginTop: 14 }}>{err}</div>}

          <div className="field" style={{ marginTop: 16 }}>
            <label className="label" htmlFor="pw1">{t('admin.newPassword')}</label>
            <div className="pw-row">
              <input
                id="pw1"
                className="input mono"
                type={show ? 'text' : 'password'}
                value={pw}
                onChange={(e) => setPw(e.target.value)}
                autoComplete="new-password"
                spellCheck={false}
                aria-invalid={tooShort || undefined}
                autoFocus
              />
              <button type="button" className="btn btn-secondary" onClick={() => setShow((s) => !s)}>
                {show ? t('admin.hide') : t('admin.show')}
              </button>
            </div>
            <p className={tooShort ? 'field-error' : 'hint'}>{t('admin.pwRule')}</p>
          </div>

          <div className="field">
            <label className="label" htmlFor="pw2">{t('admin.confirmPassword')}</label>
            <input
              id="pw2"
              className="input mono"
              type={show ? 'text' : 'password'}
              value={pw2}
              onChange={(e) => setPw2(e.target.value)}
              autoComplete="new-password"
              spellCheck={false}
              aria-invalid={mismatch || undefined}
            />
            {mismatch && <p className="field-error">{t('admin.pwMismatch')}</p>}
          </div>

          <div className="pw-tools">
            <button type="button" className="link-btn" onClick={generate}>{t('admin.generate')}</button>
            {pw && show && (
              <button type="button" className="link-btn" onClick={() => navigator.clipboard?.writeText(pw)}>
                {t('admin.copy')}
              </button>
            )}
          </div>
        </div>
        <div className="dialog-actions">
          <button type="button" className="btn btn-secondary" onClick={onClose}>{t('common.cancel')}</button>
          <button className="btn btn-primary" disabled={busy || !pw || !pw2}>
            {busy ? t('common.saving') : t('admin.setPassword')}
          </button>
        </div>
      </form>
    </dialog>
  )
}

/* ── SLA ─────────────────────────────────────────────────────────────── */

function formatMinutes(m) {
  if (!m && m !== 0) return '—'
  if (m < 60) return `${m} min`
  if (m >= 2880 && m % 1440 === 0) return `${m / 1440} d`
  const h = Math.floor(m / 60)
  const r = m % 60
  return r ? `${h} h ${r} min` : `${h} h`
}

function SlaPanel({ rows, canEdit, t, onSaved }) {
  const [draft, setDraft] = useState(rows)
  const [busy, setBusy] = useState(false)
  const toast = useToast()

  // Edited in hours (what people think in); stored in minutes (what the API expects).
  const set = (priority, field) => (e) => {
    const hours = Number(e.target.value)
    const minutes = Math.max(1, Math.round(hours * 60))
    setDraft((d) => d.map((r) => (r.priority === priority ? { ...r, [field]: minutes } : r)))
  }

  const dirty = useMemo(() => JSON.stringify(draft) !== JSON.stringify(rows), [draft, rows])

  const submit = async (e) => {
    e.preventDefault()
    setBusy(true)
    try {
      const res = await api.updateSla(draft)
      onSaved(res.sla)
      toast(t('admin.saved'))
    } catch (e2) {
      toast(e2.message, { tone: 'error', timeout: 7000 })
    } finally {
      setBusy(false)
    }
  }

  const cell = (r, field) =>
    canEdit ? (
      <span className="hours-input">
        <input
          className="input input-num"
          type="number"
          min="0.25"
          step="0.25"
          inputMode="decimal"
          value={+(r[field] / 60).toFixed(2)}
          onChange={set(r.priority, field)}
          aria-label={`${t(`ticket.priorityValue.${r.priority}`)} — ${field === 'first_response_minutes' ? t('admin.firstResponse') : t('admin.resolution')} (${t('admin.hours')})`}
        />
        <span className="text-muted small">{t('admin.hoursShort')}</span>
        <span className="cell-sub">{formatMinutes(r[field])}</span>
      </span>
    ) : (
      formatMinutes(r[field])
    )

  return (
    <section className="card">
      <div className="card-header">{t('admin.responseTargets')}</div>
      <form onSubmit={submit}>
        <div className="table-wrap">
          <table className="table sla-table">
            <thead>
              <tr>
                <th>{t('admin.priority')}</th>
                <th>{t('admin.firstResponse')}</th>
                <th>{t('admin.resolution')}</th>
              </tr>
            </thead>
            <tbody>
              {draft.map((r) => (
                <tr key={r.priority}>
                  <td><Priority value={r.priority} /></td>
                  <td>{cell(r, 'first_response_minutes')}</td>
                  <td>{cell(r, 'resolution_minutes')}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <div className="card-footer sla-foot">
          <p className="hint" style={{ margin: 0 }}>{t('admin.hoursHint')}</p>
          {canEdit && (
            <div className="row-actions">
              {dirty && (
                <button type="button" className="btn btn-secondary btn-sm" onClick={() => setDraft(rows)}>
                  {t('common.reset')}
                </button>
              )}
              <button className="btn btn-primary btn-sm" disabled={busy || !dirty}>
                {busy ? t('common.saving') : t('admin.saveTargets')}
              </button>
            </div>
          )}
        </div>
      </form>
    </section>
  )
}

/* ── Departments (editable; stored in the database) ──────────────────── */

function DepartmentsPanel({ departments, canEdit, t, onChanged }) {
  const [name, setName] = useState('')
  const [busy, setBusy] = useState(false)
  const toast = useToast()
  const [confirm, confirmDialog] = useConfirm()

  const add = async (e) => {
    e.preventDefault()
    const value = name.trim()
    if (!value) return
    if (departments.some((d) => d.name.toLowerCase() === value.toLowerCase())) {
      toast(t('admin.departmentExists', { name: value }), { tone: 'error' })
      return
    }
    setBusy(true)
    try {
      const res = await api.addDepartment(value)
      onChanged(res.departments)
      setName('')
      toast(t('admin.departmentAdded', { name: value }))
    } catch (err) {
      toast(err.message, { tone: 'error', timeout: 7000 })
    } finally {
      setBusy(false)
    }
  }

  const remove = async (d) => {
    const ok = await confirm({
      title: t('admin.removeDepartmentTitle'),
      message: t('admin.confirmRemoveDepartment', { name: d.name }),
      confirmLabel: t('common.remove'),
    })
    if (!ok) return
    setBusy(true)
    try {
      const res = await api.deleteDepartment(d.id)
      onChanged(res.departments)
      toast(t('admin.departmentRemoved', { name: d.name }))
    } catch (err) {
      toast(err.message, { tone: 'error', timeout: 7000 })
    } finally {
      setBusy(false)
    }
  }

  return (
    <section className="card">
      <div className="card-header">
        <span className="card-title">
          {t('admin.departments')}
          <span className="count">{departments.length}</span>
        </span>
      </div>
      <div className="card-body">
        {!canEdit && (
          <p className="hint" style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
            <Icon name="lock" size={13} /> {t('admin.departmentsReadOnly')}
          </p>
        )}

        {departments.length === 0 ? (
          <p className="text-muted">{t('admin.noDepartments')}</p>
        ) : (
          <ul style={{ listStyle: 'none', margin: 0, padding: 0, display: 'flex', flexDirection: 'column', gap: 6 }}>
            {departments.map((d) => (
              <li
                key={d.id}
                style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 12 }}
              >
                <span>{d.name}</span>
                {canEdit && (
                  <button
                    type="button"
                    className="btn btn-quiet btn-sm"
                    onClick={() => remove(d)}
                    disabled={busy}
                    aria-label={t('admin.removeDepartment', { name: d.name })}
                  >
                    {t('common.remove')}
                  </button>
                )}
              </li>
            ))}
          </ul>
        )}

        {canEdit && (
          <form onSubmit={add} style={{ display: 'flex', gap: 8, marginTop: 14 }}>
            <input
              className="input"
              style={{ flex: 1 }}
              value={name}
              onChange={(e) => setName(e.target.value)}
              placeholder={t('admin.departmentName')}
              aria-label={t('admin.departmentName')}
              maxLength={60}
              autoComplete="off"
              spellCheck={false}
            />
            <button className="btn btn-primary btn-sm" disabled={busy || !name.trim()}>
              {busy ? t('common.saving') : t('common.add')}
            </button>
          </form>
        )}
      </div>
      {confirmDialog}
    </section>
  )
}

/* ── Rooms (editable; stored in the database) ────────────────────────── */

function RoomsPanel({ rooms, canEdit, t, onChanged }) {
  const [name, setName] = useState('')
  const [floor, setFloor] = useState('')
  const [busy, setBusy] = useState(false)
  const toast = useToast()
  const [confirm, confirmDialog] = useConfirm()

  const add = async (e) => {
    e.preventDefault()
    const value = name.trim()
    if (!value) return
    if (rooms.some((r) => r.name.toLowerCase() === value.toLowerCase())) {
      toast(t('admin.roomExists', { name: value }), { tone: 'error' })
      return
    }
    setBusy(true)
    try {
      const res = await api.addRoom(value, floor.trim() || null)
      onChanged(res.rooms)
      setName('')
      setFloor('')
      toast(t('admin.roomAdded', { name: value }))
    } catch (err) {
      toast(err.message, { tone: 'error', timeout: 7000 })
    } finally {
      setBusy(false)
    }
  }

  const remove = async (r) => {
    const ok = await confirm({
      title: t('admin.removeRoomTitle'),
      message: t('admin.confirmRemoveRoom', { name: r.name }),
      confirmLabel: t('common.remove'),
    })
    if (!ok) return
    setBusy(true)
    try {
      const res = await api.deleteRoom(r.id)
      onChanged(res.rooms)
      toast(t('admin.roomRemoved', { name: r.name }))
    } catch (err) {
      toast(err.message, { tone: 'error', timeout: 7000 })
    } finally {
      setBusy(false)
    }
  }

  return (
    <section className="card">
      <div className="card-header">
        <span className="card-title">
          {t('admin.rooms')}
          <span className="count">{rooms.length}</span>
        </span>
      </div>
      <div className="card-body">
        {!canEdit && (
          <p className="hint" style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
            <Icon name="lock" size={13} /> {t('admin.roomsReadOnly')}
          </p>
        )}

        {rooms.length === 0 ? (
          <p className="text-muted">{t('admin.noRooms')}</p>
        ) : (
          <ul style={{ listStyle: 'none', margin: 0, padding: 0, display: 'flex', flexDirection: 'column', gap: 6 }}>
            {rooms.map((r) => (
              <li
                key={r.id ?? r.name}
                style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 12 }}
              >
                <span>
                  {r.name}
                  {r.floor && <span className="text-muted"> · {t('admin.floor')} {r.floor}</span>}
                </span>
                {canEdit && r.id != null && (
                  <button
                    type="button"
                    className="btn btn-quiet btn-sm"
                    onClick={() => remove(r)}
                    disabled={busy}
                    aria-label={t('admin.removeRoom', { name: r.name })}
                  >
                    {t('common.remove')}
                  </button>
                )}
              </li>
            ))}
          </ul>
        )}

        {canEdit && (
          <form onSubmit={add} style={{ display: 'flex', gap: 8, marginTop: 14, flexWrap: 'wrap' }}>
            <input
              className="input"
              style={{ flex: '1 1 160px' }}
              value={name}
              onChange={(e) => setName(e.target.value)}
              placeholder={t('admin.roomName')}
              aria-label={t('admin.roomName')}
              maxLength={80}
              autoComplete="off"
            />
            <input
              className="input"
              style={{ flex: '0 0 110px' }}
              value={floor}
              onChange={(e) => setFloor(e.target.value)}
              placeholder={t('admin.floor')}
              aria-label={t('admin.floor')}
              maxLength={40}
              autoComplete="off"
            />
            <button className="btn btn-primary btn-sm" disabled={busy || !name.trim()}>
              {busy ? t('common.saving') : t('common.add')}
            </button>
          </form>
        )}
      </div>
      {confirmDialog}
    </section>
  )
}

/* ── Category question-form builder (editable; stored in the database) ── */

function catSlug(s) {
  return (
    (s || '')
      .toString()
      .trim()
      .toLowerCase()
      .replace(/[^a-z0-9]+/g, '_')
      .replace(/^_+|_+$/g, '') || 'field'
  )
}

function coerceEquals(v) {
  if (v === 'true') return true
  if (v === 'false') return false
  if (v !== '' && !Number.isNaN(Number(v))) return Number(v)
  return v
}

function CategoryFormsBuilder({ allCategories, forms, fieldTypes, sharedLists, canEdit, t, onChanged }) {
  const toast = useToast()
  const [category, setCategory] = useState(allCategories[0] ?? '')
  const [fields, setFields] = useState([])
  const [busy, setBusy] = useState(false)

  useEffect(() => {
    const src = forms[category] ?? []
    setFields(
      src.map((f) => ({
        id: f.id ?? '',
        type: f.type ?? 'text',
        label_en: f.label_en ?? '',
        label_he: f.label_he ?? '',
        required: !!f.required,
        optionsText: (f.options ?? []).join('\n'),
        options_from: f.options_from ?? '',
        cond: !!(f.show_if && f.show_if.field),
        cond_field: f.show_if?.field ?? '',
        cond_equals: f.show_if && 'equals' in f.show_if ? String(f.show_if.equals) : '',
      }))
    )
  }, [category, forms])

  const setField = (i, patch) =>
    setFields((fs) => fs.map((f, idx) => (idx === i ? { ...f, ...patch } : f)))
  const addField = () =>
    setFields((fs) => [
      ...fs,
      { id: '', type: 'text', label_en: '', label_he: '', required: false,
        optionsText: '', options_from: '', cond: false, cond_field: '', cond_equals: '' },
    ])
  const removeField = (i) => setFields((fs) => fs.filter((_, idx) => idx !== i))
  const move = (i, d) =>
    setFields((fs) => {
      const n = [...fs]
      const j = i + d
      if (j < 0 || j >= n.length) return n
      ;[n[i], n[j]] = [n[j], n[i]]
      return n
    })

  const idOf = (f) => f.id || catSlug(f.label_en || f.label_he)

  const toPayload = () =>
    fields.map((f) => {
      const out = {
        id: idOf(f),
        type: f.type,
        label_en: f.label_en || f.label_he,
        label_he: f.label_he || f.label_en,
      }
      if (f.type !== 'checkbox' && f.required) out.required = true
      if (f.type === 'select' || f.type === 'multiselect') {
        const opts = f.optionsText.split('\n').map((o) => o.trim()).filter(Boolean)
        if (opts.length) out.options = opts
        else if (f.options_from) out.options_from = f.options_from
      }
      if (f.cond && f.cond_field) {
        out.show_if = { field: f.cond_field, equals: coerceEquals(f.cond_equals) }
      }
      return out
    })

  const save = async () => {
    setBusy(true)
    try {
      const res = await api.saveCategoryForm(category, toPayload())
      onChanged(res.category_forms)
      toast(t('admin.catforms.saved', { category }))
    } catch (e) {
      toast(e.message, { tone: 'error', timeout: 7000 })
    } finally {
      setBusy(false)
    }
  }

  if (allCategories.length === 0) return null
  const fieldIds = fields.map(idOf).filter(Boolean)

  return (
    <section className="card">
      <div className="card-header">
        <span className="card-title">{t('admin.catforms.title')}</span>
      </div>
      <div className="card-body">
        <p className="hint" style={{ marginTop: 0 }}>{t('admin.catforms.lead')}</p>

        <div className="field" style={{ maxWidth: 340 }}>
          <label className="label">{t('admin.catforms.pickCategory')}</label>
          <select className="select" value={category} onChange={(e) => setCategory(e.target.value)}>
            {allCategories.map((c) => (
              <option key={c} value={c}>{c}</option>
            ))}
          </select>
        </div>

        {forms[category]?.length ? (
          <p className="hint" style={{ marginTop: 6 }}>
            {t('admin.catforms.fieldCount', { n: forms[category].length })}
          </p>
        ) : null}

        {!canEdit && (
          <p className="hint" style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
            <Icon name="lock" size={13} /> {t('admin.catforms.readOnly')}
          </p>
        )}

        {fields.length === 0 ? (
          <p className="text-muted" style={{ marginTop: 12 }}>{t('admin.catforms.noFields')}</p>
        ) : (
          <div style={{ display: 'flex', flexDirection: 'column', gap: 14, marginTop: 12 }}>
            {fields.map((f, i) => (
              <div key={i} style={{ border: '1px solid var(--border, #e5e7eb)', borderRadius: 8, padding: 12 }}>
                <div style={{ display: 'flex', gap: 10, flexWrap: 'wrap' }}>
                  <div className="field" style={{ flex: '1 1 180px' }}>
                    <label className="label">{t('admin.catforms.labelEn')}</label>
                    <input className="input" value={f.label_en} disabled={!canEdit}
                      onChange={(e) => setField(i, { label_en: e.target.value })} />
                  </div>
                  <div className="field" style={{ flex: '1 1 180px' }}>
                    <label className="label">{t('admin.catforms.labelHe')}</label>
                    <input className="input" value={f.label_he} disabled={!canEdit} dir="rtl"
                      onChange={(e) => setField(i, { label_he: e.target.value })} />
                  </div>
                  <div className="field" style={{ flex: '0 0 160px' }}>
                    <label className="label">{t('admin.catforms.fieldType')}</label>
                    <select className="select" value={f.type} disabled={!canEdit}
                      onChange={(e) => setField(i, { type: e.target.value })}>
                      {fieldTypes.map((ty) => (
                        <option key={ty} value={ty}>{t(`admin.catforms.types.${ty}`)}</option>
                      ))}
                    </select>
                  </div>
                </div>

                <div style={{ display: 'flex', gap: 10, flexWrap: 'wrap', marginTop: 8, alignItems: 'flex-end' }}>
                  <div className="field" style={{ flex: '0 0 210px' }}>
                    <label className="label">{t('admin.catforms.fieldId')}</label>
                    <input className="input mono" value={f.id} disabled={!canEdit}
                      placeholder={catSlug(f.label_en || f.label_he)}
                      onChange={(e) => setField(i, { id: e.target.value })} />
                  </div>
                  {f.type !== 'checkbox' && (
                    <label style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
                      <input type="checkbox" checked={f.required} disabled={!canEdit}
                        onChange={(e) => setField(i, { required: e.target.checked })} />
                      {t('admin.catforms.required')}
                    </label>
                  )}
                </div>

                {(f.type === 'select' || f.type === 'multiselect') && (
                  <div style={{ display: 'flex', gap: 10, flexWrap: 'wrap', marginTop: 8 }}>
                    <div className="field" style={{ flex: '1 1 240px' }}>
                      <label className="label">{t('admin.catforms.options')}</label>
                      <textarea className="input" rows={3} value={f.optionsText} disabled={!canEdit}
                        onChange={(e) => setField(i, { optionsText: e.target.value })} />
                    </div>
                    <div className="field" style={{ flex: '0 0 230px' }}>
                      <label className="label">{t('admin.catforms.optionsFrom')}</label>
                      <select className="select" value={f.options_from} disabled={!canEdit}
                        onChange={(e) => setField(i, { options_from: e.target.value })}>
                        <option value="">{t('admin.catforms.optionsFromNone')}</option>
                        {Object.keys(sharedLists).map((k) => (
                          <option key={k} value={k}>{k}</option>
                        ))}
                      </select>
                    </div>
                  </div>
                )}

                <div style={{ display: 'flex', gap: 10, flexWrap: 'wrap', marginTop: 8, alignItems: 'flex-end' }}>
                  <label style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
                    <input type="checkbox" checked={f.cond} disabled={!canEdit}
                      onChange={(e) => setField(i, { cond: e.target.checked })} />
                    {t('admin.catforms.showIf')}
                  </label>
                  {f.cond && (
                    <>
                      <div className="field" style={{ flex: '0 0 190px' }}>
                        <label className="label">{t('admin.catforms.showIfField')}</label>
                        <select className="select" value={f.cond_field} disabled={!canEdit}
                          onChange={(e) => setField(i, { cond_field: e.target.value })}>
                          <option value="">—</option>
                          {fieldIds.filter((id) => id !== idOf(f)).map((id) => (
                            <option key={id} value={id}>{id}</option>
                          ))}
                        </select>
                      </div>
                      <div className="field" style={{ flex: '0 0 160px' }}>
                        <label className="label">{t('admin.catforms.showIfEquals')}</label>
                        <input className="input" value={f.cond_equals} disabled={!canEdit}
                          placeholder="true"
                          onChange={(e) => setField(i, { cond_equals: e.target.value })} />
                      </div>
                    </>
                  )}
                  {canEdit && (
                    <div style={{ marginInlineStart: 'auto', display: 'flex', gap: 6 }}>
                      <button type="button" className="btn btn-quiet btn-sm" onClick={() => move(i, -1)} disabled={i === 0} aria-label="up">↑</button>
                      <button type="button" className="btn btn-quiet btn-sm" onClick={() => move(i, 1)} disabled={i === fields.length - 1} aria-label="down">↓</button>
                      <button type="button" className="btn btn-quiet btn-sm" onClick={() => removeField(i)}>{t('common.remove')}</button>
                    </div>
                  )}
                </div>
              </div>
            ))}
          </div>
        )}

        {canEdit && (
          <div style={{ display: 'flex', gap: 8, marginTop: 14 }}>
            <button type="button" className="btn btn-secondary btn-sm" onClick={addField}>
              {t('admin.catforms.addField')}
            </button>
            <button type="button" className="btn btn-primary btn-sm" onClick={save} disabled={busy}>
              {busy ? t('common.saving') : t('admin.catforms.save')}
            </button>
          </div>
        )}
      </div>
    </section>
  )
}

/* ── Teams (editable; stored in the database) ────────────────────────── */

function TeamsPanel({ teams, canEdit, lang, t, onChanged }) {
  const toast = useToast()
  const [confirm, confirmDialog] = useConfirm()
  const [drafts, setDrafts] = useState({})
  const [nid, setNid] = useState('')
  const [nname, setNname] = useState('')
  const [nnameHe, setNnameHe] = useState('')
  const [nnotify, setNnotify] = useState('')
  const [busy, setBusy] = useState(false)

  useEffect(() => {
    const d = {}
    teams.forEach((tm) => { d[tm.id] = { name: tm.name ?? '', name_he: tm.name_he ?? '', notify_email: tm.notify_email ?? '' } })
    setDrafts(d)
  }, [teams])

  const saveRow = async (tm) => {
    const d = drafts[tm.id] || {}
    if (!(d.name || '').trim()) {
      toast(t('admin.teamsPanel.nameReq'), { tone: 'error' })
      return
    }
    setBusy(true)
    try {
      const res = await api.saveTeam(
        tm.id, d.name.trim(), (d.name_he || '').trim() || null, (d.notify_email || '').trim() || null,
      )
      onChanged(res.teams)
      toast(t('admin.teamsPanel.saved', { name: d.name.trim() }))
    } catch (e) {
      toast(e.message, { tone: 'error', timeout: 7000 })
    } finally {
      setBusy(false)
    }
  }

  const remove = async (tm) => {
    const ok = await confirm({
      title: t('admin.teamsPanel.removeTitle'),
      message: t('admin.teamsPanel.confirmRemove', { name: tm.name || tm.id }),
      confirmLabel: t('common.remove'),
    })
    if (!ok) return
    setBusy(true)
    try {
      const res = await api.deleteTeam(tm.id)
      onChanged(res.teams)
      toast(t('admin.teamsPanel.removed', { name: tm.name || tm.id }))
    } catch (e) {
      toast(e.message, { tone: 'error', timeout: 7000 })
    } finally {
      setBusy(false)
    }
  }

  const add = async (e) => {
    e.preventDefault()
    const id = nid.trim().toLowerCase()
    if (!id || !nname.trim()) return
    setBusy(true)
    try {
      const res = await api.saveTeam(id, nname.trim(), nnameHe.trim() || null, nnotify.trim() || null)
      onChanged(res.teams)
      setNid(''); setNname(''); setNnameHe(''); setNnotify('')
      toast(t('admin.teamsPanel.saved', { name: nname.trim() }))
    } catch (e2) {
      toast(e2.message, { tone: 'error', timeout: 7000 })
    } finally {
      setBusy(false)
    }
  }

  return (
    <section className="card">
      <div className="card-header">
        <span className="card-title">
          {t('admin.teamsPanel.title')}
          <span className="count">{teams.length}</span>
        </span>
      </div>
      <div className="card-body">
        {!canEdit && (
          <p className="hint" style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
            <Icon name="lock" size={13} /> {t('admin.teamsPanel.readOnly')}
          </p>
        )}

        <ul style={{ listStyle: 'none', margin: 0, padding: 0, display: 'flex', flexDirection: 'column', gap: 12 }}>
          {teams.map((tm) => {
            const d = drafts[tm.id] || { name: tm.name ?? '', name_he: tm.name_he ?? '' }
            const set = (patch) => setDrafts((x) => ({ ...x, [tm.id]: { ...d, ...patch } }))
            return (
              <li key={tm.id} style={{ display: 'flex', gap: 8, alignItems: 'flex-end', flexWrap: 'wrap' }}>
                <span className="chip mono" title={t('admin.teamsPanel.id')}>{tm.id}</span>
                <div className="field" style={{ flex: '1 1 130px' }}>
                  <label className="label">{t('admin.teamsPanel.name')}</label>
                  <input className="input" value={d.name} disabled={!canEdit}
                    onChange={(e) => set({ name: e.target.value })} />
                </div>
                <div className="field" style={{ flex: '1 1 130px' }}>
                  <label className="label">{t('admin.teamsPanel.nameHe')}</label>
                  <input className="input" dir="rtl" value={d.name_he} disabled={!canEdit}
                    onChange={(e) => set({ name_he: e.target.value })} />
                </div>
                <div className="field" style={{ flex: '1 1 180px' }}>
                  <label className="label">{t('admin.teamsPanel.notifyEmail')}</label>
                  <input className="input" type="email" value={d.notify_email} disabled={!canEdit}
                    placeholder={t('admin.teamsPanel.notifyPlaceholder')}
                    onChange={(e) => set({ notify_email: e.target.value })} />
                </div>
                {canEdit && (
                  <div style={{ display: 'flex', gap: 6 }}>
                    <button type="button" className="btn btn-secondary btn-sm" onClick={() => saveRow(tm)} disabled={busy}>
                      {t('common.save')}
                    </button>
                    <button type="button" className="btn btn-quiet btn-sm" onClick={() => remove(tm)} disabled={busy}>
                      {t('common.remove')}
                    </button>
                  </div>
                )}
              </li>
            )
          })}
        </ul>

        {canEdit && (
          <form onSubmit={add} style={{ display: 'flex', gap: 8, marginTop: 14, alignItems: 'flex-end', flexWrap: 'wrap', borderTop: '1px solid var(--border, #e5e7eb)', paddingTop: 12 }}>
            <div className="field" style={{ flex: '0 0 110px' }}>
              <label className="label">{t('admin.teamsPanel.id')}</label>
              <input className="input mono" value={nid} onChange={(e) => setNid(e.target.value)} placeholder="ops" maxLength={32} autoComplete="off" />
            </div>
            <div className="field" style={{ flex: '1 1 130px' }}>
              <label className="label">{t('admin.teamsPanel.name')}</label>
              <input className="input" value={nname} onChange={(e) => setNname(e.target.value)} placeholder="Operations" autoComplete="off" />
            </div>
            <div className="field" style={{ flex: '1 1 130px' }}>
              <label className="label">{t('admin.teamsPanel.nameHe')}</label>
              <input className="input" dir="rtl" value={nnameHe} onChange={(e) => setNnameHe(e.target.value)} autoComplete="off" />
            </div>
            <div className="field" style={{ flex: '1 1 160px' }}>
              <label className="label">{t('admin.teamsPanel.notifyEmail')}</label>
              <input className="input" type="email" value={nnotify} onChange={(e) => setNnotify(e.target.value)}
                placeholder={t('admin.teamsPanel.notifyPlaceholder')} autoComplete="off" />
            </div>
            <button className="btn btn-primary btn-sm" disabled={busy || !nid.trim() || !nname.trim()}>
              {t('common.add')}
            </button>
          </form>
        )}
        <p className="hint" style={{ marginTop: 10 }}>{t('admin.teamsPanel.note')}</p>
      </div>
      {confirmDialog}
    </section>
  )
}

/* ── Team → categories (editable; stored in the database) ────────────── */

function TeamCategoriesPanel({ teams, allCategories, teamCategories, canEdit, lang, t, onChanged }) {
  const toast = useToast()
  const [team, setTeam] = useState(teams[0]?.id ?? '')
  const [checked, setChecked] = useState(() => new Set())
  const [extra, setExtra] = useState([])
  const [newCat, setNewCat] = useState('')
  const [busy, setBusy] = useState(false)

  useEffect(() => {
    setChecked(new Set(teamCategories[team] ?? []))
    setExtra([])
    setNewCat('')
  }, [team, teamCategories])

  if (teams.length === 0) return null

  const universe = [
    ...new Set([...(allCategories || []), ...extra, ...(teamCategories[team] || [])]),
  ]

  const toggle = (c) =>
    setChecked((s) => {
      const n = new Set(s)
      if (n.has(c)) n.delete(c)
      else n.add(c)
      return n
    })

  const addNew = () => {
    const c = newCat.trim()
    if (!c) return
    if (!universe.includes(c)) setExtra((x) => [...x, c])
    setChecked((s) => new Set(s).add(c))
    setNewCat('')
  }

  const save = async () => {
    const cats = universe.filter((c) => checked.has(c))
    setBusy(true)
    try {
      const res = await api.saveTeamCategories(team, cats)
      onChanged(res)
      toast(t('admin.teamcats.saved', { team: teamLabel(teams, team, lang) }))
    } catch (e) {
      toast(e.message, { tone: 'error', timeout: 7000 })
    } finally {
      setBusy(false)
    }
  }

  return (
    <section className="card">
      <div className="card-header">
        <span className="card-title">{t('admin.teamcats.title')}</span>
      </div>
      <div className="card-body">
        <p className="hint" style={{ marginTop: 0 }}>{t('admin.teamcats.lead')}</p>

        <div className="field" style={{ maxWidth: 260 }}>
          <label className="label">{t('admin.teamcats.pickTeam')}</label>
          <select className="select" value={team} onChange={(e) => setTeam(e.target.value)}>
            {teams.map((tm) => (
              <option key={tm.id} value={tm.id}>{teamLabel(teams, tm.id, lang)}</option>
            ))}
          </select>
        </div>

        {!canEdit && (
          <p className="hint" style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
            <Icon name="lock" size={13} /> {t('admin.teamcats.readOnly')}
          </p>
        )}

        {universe.length === 0 ? (
          <p className="text-muted" style={{ marginTop: 12 }}>{t('admin.teamcats.universeEmpty')}</p>
        ) : (
          <div style={{ display: 'flex', flexWrap: 'wrap', gap: '8px 18px', marginTop: 12 }}>
            {universe.map((c) => (
              <label key={c} style={{ display: 'flex', alignItems: 'center', gap: 6, flex: '0 0 auto' }}>
                <input type="checkbox" checked={checked.has(c)} disabled={!canEdit} onChange={() => toggle(c)} />
                {c}
              </label>
            ))}
          </div>
        )}

        {canEdit && (
          <div style={{ display: 'flex', gap: 8, marginTop: 16, flexWrap: 'wrap', alignItems: 'flex-end' }}>
            <div className="field" style={{ flex: '1 1 200px', maxWidth: 280 }}>
              <label className="label">{t('admin.teamcats.addCategory')}</label>
              <input
                className="input"
                value={newCat}
                onChange={(e) => setNewCat(e.target.value)}
                onKeyDown={(e) => { if (e.key === 'Enter') { e.preventDefault(); addNew() } }}
                placeholder={t('admin.teamcats.addPlaceholder')}
                maxLength={60}
                autoComplete="off"
              />
            </div>
            <button type="button" className="btn btn-secondary btn-sm" onClick={addNew} disabled={!newCat.trim()}>
              {t('common.add')}
            </button>
            <button type="button" className="btn btn-primary btn-sm" onClick={save} disabled={busy} style={{ marginInlineStart: 'auto' }}>
              {busy ? t('common.saving') : t('admin.teamcats.save')}
            </button>
          </div>
        )}
        <p className="hint" style={{ marginTop: 10 }}>{t('admin.teamcats.note')}</p>
      </div>
    </section>
  )
}

/* ── Outbound webhook (system admins only) ───────────────────────────── */

function WebhookPanel({ webhook, teams, lang, t, onChanged }) {
  const toast = useToast()
  const [name, setName] = useState(webhook.name)
  const [url, setUrl] = useState(webhook.url)
  const [token, setToken] = useState('')
  const [busy, setBusy] = useState(false)

  const save = async (e) => {
    e.preventDefault()
    setBusy(true)
    try {
      const res = await api.saveWebhook({ name, url, token })
      onChanged(res.webhook)
      setName(res.webhook.name)
      setUrl(res.webhook.url)
      setToken('')
      toast(t('admin.webhook.saved'))
    } catch (err) {
      toast(err.message, { tone: 'error', timeout: 7000 })
    } finally {
      setBusy(false)
    }
  }

  return (
    <section className="card">
      <div className="card-header">
        <span className="card-title">{t('admin.webhook.title')}</span>
      </div>
      <div className="card-body">
        <p className="hint" style={{ marginTop: 0 }}>{t('admin.webhook.lead')}</p>

        <form className="webhook-form" onSubmit={save}>
          <div className="field">
            <label className="label" htmlFor="wh-name">{t('admin.webhook.name')}</label>
            <input id="wh-name" className="input" value={name} maxLength={60} required
              onChange={(e) => setName(e.target.value)} autoComplete="off" />
          </div>
          <div className="field webhook-url">
            <label className="label" htmlFor="wh-url">{t('admin.webhook.url')}</label>
            <input id="wh-url" className="input mono" type="url" dir="ltr" value={url} maxLength={500}
              onChange={(e) => setUrl(e.target.value)}
              placeholder="https://kairos.company.com/api/webhooks/tickets" autoComplete="off" />
          </div>
          <div className="field">
            <label className="label" htmlFor="wh-token">{t('admin.webhook.token')}</label>
            <input id="wh-token" className="input" type="password" dir={token ? 'ltr' : undefined} value={token} maxLength={500}
              onChange={(e) => setToken(e.target.value)}
              placeholder={webhook.has_token ? t('admin.webhook.tokenSet') : ''}
              autoComplete="new-password" />
          </div>
          <button className="btn btn-primary" disabled={busy || !name.trim()}>
            {busy ? t('common.saving') : t('common.save')}
          </button>
        </form>
        <p className="hint">{t('admin.webhook.urlHint')}</p>

        <h3 className="webhook-subhead">{t('admin.webhook.projectsTitle')}</h3>
        <p className="hint">{t('admin.webhook.projectsLead')}</p>
        <ul className="team-projects">
          {teams.map((tm) => (
            <TeamProjects
              key={tm.id}
              teamId={tm.id}
              label={teamLabel(teams, tm.id, lang)}
              projects={webhook.team_projects[tm.id] ?? []}
              t={t}
              onChanged={onChanged}
            />
          ))}
        </ul>
      </div>
    </section>
  )
}

/** One team's projects. Adding and removing save straight away. */
function TeamProjects({ teamId, label, projects, t, onChanged }) {
  const toast = useToast()
  const [draft, setDraft] = useState('')
  const [busy, setBusy] = useState(false)

  const save = async (next) => {
    setBusy(true)
    try {
      const res = await api.saveTeamProjects(teamId, next)
      onChanged(res.webhook)
      setDraft('')
      toast(t('admin.webhook.projectsSaved', { team: label }))
    } catch (err) {
      toast(err.message, { tone: 'error', timeout: 7000 })
    } finally {
      setBusy(false)
    }
  }

  const add = (e) => {
    e.preventDefault()
    const value = draft.trim()
    if (value) save([...projects, value])
  }

  return (
    <li>
      <strong>{label}</strong>
      <div className="team-projects-list">
        {projects.length === 0 && (
          <span className="text-muted small">{t('admin.webhook.noProjects')}</span>
        )}
        {projects.map((p) => (
          <span key={p} className="chip">
            {p}
            <button
              type="button"
              className="chip-remove"
              onClick={() => save(projects.filter((x) => x !== p))}
              disabled={busy}
              aria-label={t('admin.webhook.removeProject', { project: p, team: label })}
            >
              ×
            </button>
          </span>
        ))}
      </div>
      <form onSubmit={add}>
        <input
          className="input"
          value={draft}
          onChange={(e) => setDraft(e.target.value)}
          placeholder={t('admin.webhook.projectName')}
          aria-label={t('admin.webhook.addProjectFor', { team: label })}
          maxLength={200}
          autoComplete="off"
        />
        <button className="btn btn-secondary" disabled={busy || !draft.trim()}>
          {t('common.add')}
        </button>
      </form>
    </li>
  )
}

/* ── License status banner ───────────────────────────────────────────── */

function LicenseBanner({ license, t }) {
  if (!license) return null
  const used = license.seats_used ?? 0
  const limit = license.seats_limit ?? license.max_staff_seats ?? 0
  const full = used >= limit
  const danger = !!license.expired
  const cls = danger ? 'alert alert-danger' : 'alert alert-muted'
  return (
    <div className={cls} role="status"
      style={{ display: 'flex', gap: 12, alignItems: 'center', flexWrap: 'wrap' }}>
      <strong>{t('admin.license.seats', { used, limit })}</strong>
      {license.is_free_tier ? (
        <span>
          {license.expired
            ? t('admin.license.expired', { date: license.expires || '' })
            : t('admin.license.free')}
        </span>
      ) : (
        <span>
          {t('admin.license.licensedTo', { name: license.licensee || '—' })}
          {' · '}
          {license.expires
            ? t('admin.license.expires', { date: license.expires })
            : t('admin.license.perpetual')}
        </span>
      )}
      {full && !license.is_free_tier && <span>· {t('admin.license.full')}</span>}
    </div>
  )
}
