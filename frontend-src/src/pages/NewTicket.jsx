import { useEffect, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { api } from '../api/client'
import { useAuth } from '../api/auth'
import { Icon, teamLabel, useConfirm, useUnsavedWarning } from '../components/ui'
import { useLang } from '../i18n/LangContext'
import './Tickets.css'

const HW_TYPES = ['Desktop', 'Laptop', 'Monitor', 'Mobile', 'Switch', 'Router', 'Other']

const IMPACTS = [
  { value: 'No Impact', key: 'none' },
  { value: 'Minor Impact', key: 'minor' },
  { value: 'Major Impact', key: 'major' },
  { value: 'Critical', key: 'critical' },
]

const EMPTY = {
  subject: '',
  description: '',
  priority: 'low',
  team: '',
  department: '',
  category: '',
  room_name: '',
  asset_id: '',
  on_behalf_user_id: '',
  problem_type: '',
  platform: '',
  source: '',
  account: '',
  new_account_description: '',
  category_answers: {},
  affected_users: '',
  vlan: '',
  hw_type: '',
  production_impact: '',
}

/** Visible fields of a config-defined category form (show_if applied). */
function visibleFields(schema, answers) {
  return (schema || []).filter((field) => {
    const cond = field.show_if
    if (!cond) return true
    const trigger = answers[cond.field]
    if ('contains' in cond) {
      // A multiselect's answer is an array; "contains" needs its own check.
      return Array.isArray(trigger) && trigger.includes(cond.contains)
    }
    return trigger === cond.equals
  })
}

/** A labelled field with its error and hint wired up for screen readers. */
function Field({ id, label, required, error, hint, children, className = '' }) {
  return (
    <div className={`field ${className}`}>
      <label className="label" htmlFor={id}>
        {label} {required && <span className="req" aria-hidden="true">*</span>}
      </label>
      {children}
      {error && (
        <p id={`${id}-err`} className="field-error">
          <Icon name="alert" size={14} />
          {error}
        </p>
      )}
      {hint && !error && <p id={`${id}-hint`} className="hint">{hint}</p>}
    </div>
  )
}

/** Props that connect a control to its Field's error/hint. */
const describe = (id, errors, hint) => ({
  id,
  'aria-invalid': !!errors[id] || undefined,
  'aria-describedby': errors[id] ? `${id}-err` : hint ? `${id}-hint` : undefined,
})

/**
 * Renders a category's config-defined question form. The schema comes from
 * config.yaml (category_forms), so a new category's questions never need a
 * frontend change; labels are per-language literal text from the config.
 */
function DynamicCategoryFields({ schema, options, answers, onChange, lang, t, errors }) {
  const label = (field) =>
    (lang === 'he' ? field.label_he : field.label_en) || field.label_en || field.id
  const hint = (field) => (lang === 'he' ? field.hint_he : field.hint_en) || field.hint_en || null

  const visible = visibleFields(schema, answers)
  if (visible.length === 0) return null

  return (
    <>
      {visible.map((field) => {
        const value = answers[field.id]
        const id = `cf-${field.id}`

        if (field.type === 'checkbox') {
          return (
            <div className="field" key={field.id}>
              <label className="check">
                <input
                  id={id}
                  type="checkbox"
                  checked={!!value}
                  onChange={(e) => onChange(field.id, e.target.checked)}
                />
                {label(field)}
              </label>
              {hint(field) && <p className="hint">{hint(field)}</p>}
            </div>
          )
        }

        if (field.type === 'multiselect') {
          // A checkbox group, not <select multiple> — nobody discovers
          // Ctrl/Cmd-click, so it quietly loses selections.
          const opts = field.options_from ? (options[field.options_from] ?? []) : (field.options ?? [])
          const selected = Array.isArray(value) ? value : []
          const toggle = (opt) =>
            onChange(field.id, selected.includes(opt) ? selected.filter((v) => v !== opt) : [...selected, opt])
          return (
            <fieldset className="field fieldset-plain" key={field.id} aria-describedby={errors[id] ? `${id}-err` : undefined}>
              <legend className="label">
                {label(field)} {field.required && <span className="req" aria-hidden="true">*</span>}
              </legend>
              <div className="checkbox-group" id={id} tabIndex={-1}>
                {opts.map((opt) => (
                  <label key={opt} className="check">
                    <input type="checkbox" checked={selected.includes(opt)} onChange={() => toggle(opt)} />
                    {opt}
                  </label>
                ))}
              </div>
              {errors[id] && <p id={`${id}-err`} className="field-error"><Icon name="alert" size={14} />{errors[id]}</p>}
              {hint(field) && !errors[id] && <p className="hint">{hint(field)}</p>}
            </fieldset>
          )
        }

        if (field.type === 'select') {
          const opts = field.options_from ? (options[field.options_from] ?? []) : (field.options ?? [])
          return (
            <Field key={field.id} id={id} label={label(field)} required={field.required} error={errors[id]} hint={hint(field)}>
              <select
                {...describe(id, errors, hint(field))}
                className="select"
                value={value ?? ''}
                onChange={(e) => onChange(field.id, e.target.value)}
              >
                <option value="">{t('ticket.new.chooseOne')}</option>
                {opts.map((o) => (
                  <option key={o} value={o}>{o}</option>
                ))}
              </select>
            </Field>
          )
        }

        if (field.type === 'textarea') {
          return (
            <Field key={field.id} id={id} label={label(field)} required={field.required} error={errors[id]} hint={hint(field)}>
              <textarea
                {...describe(id, errors, hint(field))}
                className="input"
                rows={4}
                value={value ?? ''}
                onChange={(e) => onChange(field.id, e.target.value)}
              />
            </Field>
          )
        }

        return (
          <Field key={field.id} id={id} label={label(field)} required={field.required} error={errors[id]} hint={hint(field)}>
            <input
              {...describe(id, errors, hint(field))}
              className="input"
              value={value ?? ''}
              onChange={(e) => onChange(field.id, e.target.value)}
            />
          </Field>
        )
      })}
    </>
  )
}

export default function NewTicket() {
  const { canManage } = useAuth()
  const { t, lang } = useLang()
  const navigate = useNavigate()
  const [confirm, confirmDialog] = useConfirm()

  const [options, setOptions] = useState(null)
  const [error, setError] = useState('')
  const [errors, setErrors] = useState({})
  const [busy, setBusy] = useState(false)
  const [form, setForm] = useState(EMPTY)

  const dirty = !!(form.subject || form.description || form.category)
  useUnsavedWarning(dirty && !busy)

  const setValue = (key, value) => {
    setForm((f) => ({ ...f, [key]: value }))
    if (errors[key]) setErrors((e) => ({ ...e, [key]: undefined }))
  }
  const set = (key) => (e) => setValue(key, e.target.value)

  useEffect(() => {
    api
      .ticketOptions()
      .then((opts) => {
        setOptions(opts)
        // Default to the first team so a single-team install never shows a
        // picker doing nothing.
        if (opts.teams?.length) setForm((f) => ({ ...f, team: f.team || opts.teams[0].id }))
      })
      .catch((err) => setError(err.message))
  }, [])

  if (!options) {
    return (
      <div className="form-page" aria-busy="true">
        <div className="skeleton" style={{ height: 30, width: 200, marginBottom: 20 }} />
        <div className="skeleton" style={{ height: 520 }} />
      </div>
    )
  }

  const isNetwork = form.category === 'Network'
  const isHardware = form.category === 'Hardware'
  const isSocialMedia = form.category === 'Social Media'
  const isNewAccount = form.account === '__new__'

  const teams = options.teams ?? []
  const licenseExpired = !!options.license_expired
  const currentTeam = teams.find((tm) => tm.id === form.team) ?? teams[0]
  const showTeamProblem = currentTeam?.problem_types?.length > 0 && !isNetwork
  const hasDepartments = (options.departments?.length ?? 0) > 0
  const dynSchema = options.category_forms?.[form.category] ?? []
  // Guidance copy that hasn't been written yet must not reach users.
  const newAccountGuide = t('ticket.new.newAccountGuide')
  const showNewAccountGuide = newAccountGuide && newAccountGuide !== 'TBD'

  const pickTeam = (e) => {
    const team = e.target.value
    // Categories differ per team; clear rather than submit a mismatch.
    setForm((f) => ({ ...f, team, category: '', problem_type: '', asset_id: '', category_answers: {} }))
  }

  const pickCategory = (e) => {
    setForm((f) => ({ ...f, category: e.target.value, category_answers: {} }))
    if (errors.category) setErrors((x) => ({ ...x, category: undefined }))
  }

  /** Required fields, in on-screen order, so the first error is the first one seen. */
  const validate = () => {
    const req = t('ticket.new.required')
    const e = {}
    if (!form.category) e.category = req
    if (showTeamProblem && !form.problem_type) e.team_problem_type = req
    if (isNetwork && !form.problem_type) e.problem_type = req
    if (isHardware && !form.hw_type) e.hw_type = req
    if (isHardware && !form.production_impact) e.production_impact = req
    if (isSocialMedia) {
      if (!form.platform) e.platform = req
      if (!form.source) e.source = req
      if (!form.account) e.account = req
      if (isNewAccount && !form.new_account_description.trim()) e.new_account_description = req
    }
    for (const field of visibleFields(dynSchema, form.category_answers)) {
      if (!field.required) continue
      const v = form.category_answers[field.id]
      if (v == null || v === '' || (Array.isArray(v) && v.length === 0)) e[`cf-${field.id}`] = req
    }
    if (!form.subject.trim()) e.subject = req
    if (!form.description.trim()) e.description = req
    if (!form.room_name) e.room = req
    if (hasDepartments && !form.department) e.department = req
    return e
  }

  const handleSubmit = async (e) => {
    e.preventDefault()
    setError('')
    const errs = validate()
    setErrors(errs)
    const first = Object.keys(errs)[0]
    if (first) {
      document.getElementById(first)?.focus()
      return
    }

    setBusy(true)
    try {
      const payload = {
        ...form,
        on_behalf_user_id: form.on_behalf_user_id ? Number(form.on_behalf_user_id) : null,
        asset_id: form.asset_id || null,
      }
      const { id } = await api.createTicket(payload)
      navigate(`/ticket/${id}`)
    } catch (err) {
      setError(err.message)
      setBusy(false)
    }
  }

  const cancel = async () => {
    if (dirty) {
      const ok = await confirm({
        title: t('ticket.new.discardTitle'),
        message: t('ticket.new.discardText'),
        confirmLabel: t('ticket.new.discard'),
        cancelLabel: t('ticket.new.keepEditing'),
        danger: true,
      })
      if (!ok) return
    }
    navigate('/tickets')
  }

  return (
    <div className="form-layout">
      <div className="form-page">
        <div className="page-head form-head">
          <div>
            <h1 className="page-title">{t('ticket.new.title')}</h1>
            <p className="page-sub">{t('ticket.new.lead')}</p>
          </div>
        </div>

        {error && <div className="alert alert-danger" role="alert">{error}</div>}

        {licenseExpired && (
          <div className="alert alert-danger" role="alert">{t('ticket.new.licenseExpired')}</div>
        )}

        <form onSubmit={handleSubmit} noValidate className="stack">
          {/* 1 — What is it about */}
          <section className="card">
            <div className="card-header">
              <span className="card-title"><span className="step">1</span>{t('ticket.new.stepAbout')}</span>
            </div>
            <div className="card-body">
              {canManage && options.users?.length > 0 && (
                <Field id="on_behalf" label={t('ticket.new.onBehalf')} hint={t('ticket.new.onBehalfHint')}>
                  <select {...describe('on_behalf', errors, true)} className="select" value={form.on_behalf_user_id} onChange={set('on_behalf_user_id')}>
                    <option value="">{t('ticket.new.myself')}</option>
                    {options.users.map((u) => (
                      <option key={u.id} value={u.id}>
                        {u.display_name} ({u.email})
                      </option>
                    ))}
                  </select>
                </Field>
              )}

              <div className="form-row">
                {teams.length > 1 && (
                  <Field id="team" label={t('common.team')} required hint={t('ticket.new.teamHint')}>
                    <select {...describe('team', errors, true)} className="select" value={form.team} onChange={pickTeam}>
                      {teams.map((tm) => (
                        <option key={tm.id} value={tm.id}>{teamLabel(teams, tm.id, lang)}</option>
                      ))}
                    </select>
                  </Field>
                )}

                <Field id="category" label={t('ticket.category')} required error={errors.category}>
                  <select {...describe('category', errors)} className="select" value={form.category} onChange={pickCategory}>
                    <option value="">{t('ticket.new.chooseOne')}</option>
                    {(currentTeam?.categories ?? options.categories).map((c) => (
                      <option key={c} value={c}>{c}</option>
                    ))}
                  </select>
                </Field>

                {showTeamProblem && (
                  <Field id="team_problem_type" label={t('ticket.new.problemType')} required error={errors.team_problem_type}>
                    <select
                      {...describe('team_problem_type', errors)}
                      className="select"
                      value={form.problem_type}
                      onChange={(e) => {
                        setValue('problem_type', e.target.value)
                        setErrors((x) => ({ ...x, team_problem_type: undefined }))
                      }}
                    >
                      <option value="">{t('ticket.new.chooseOne')}</option>
                      {currentTeam.problem_types.map((pt) => (
                        <option key={pt} value={pt}>{pt}</option>
                      ))}
                    </select>
                  </Field>
                )}
              </div>

              {/* Category-specific questions appear right under the category
                  that triggered them. */}
              {isNetwork && (
                <fieldset className="subform">
                  <legend>{t('ticket.new.networkDetails')}</legend>
                  <div className="form-row">
                    <Field id="problem_type" label={t('ticket.new.problem')} required error={errors.problem_type}>
                      <select {...describe('problem_type', errors)} className="select" value={form.problem_type} onChange={set('problem_type')}>
                        <option value="">{t('ticket.new.chooseOne')}</option>
                        {options.network_problems?.map((p) => (
                          <option key={p} value={p}>{p}</option>
                        ))}
                      </select>
                    </Field>
                    <Field id="affected_users" label={t('ticket.new.whoAffected')}>
                      <select id="affected_users" className="select" value={form.affected_users} onChange={set('affected_users')}>
                        <option value="">{t('ticket.new.chooseOne')}</option>
                        <option value="Just Me">{t('ticket.new.justMe')}</option>
                        <option value="All Room Users">{t('ticket.new.myDepartment')}</option>
                      </select>
                    </Field>
                    <Field id="vlan" label={t('ticket.new.vlan')}>
                      <input id="vlan" className="input" value={form.vlan} onChange={set('vlan')} placeholder={t('ticket.new.vlanHint')} autoComplete="off" spellCheck={false} />
                    </Field>
                  </div>
                </fieldset>
              )}

              {isHardware && (
                <fieldset className="subform">
                  <legend>{t('ticket.new.hardwareDetails')}</legend>
                  <div className="form-row">
                    <Field id="hw_type" label={t('ticket.new.device')} required error={errors.hw_type}>
                      <select {...describe('hw_type', errors)} className="select" value={form.hw_type} onChange={set('hw_type')}>
                        <option value="">{t('ticket.new.chooseOne')}</option>
                        {HW_TYPES.map((h) => (
                          <option key={h} value={h}>{h}</option>
                        ))}
                      </select>
                    </Field>
                    <Field id="production_impact" label={t('ticket.new.impact')} required error={errors.production_impact}>
                      <select {...describe('production_impact', errors)} className="select" value={form.production_impact} onChange={set('production_impact')}>
                        <option value="">{t('ticket.new.chooseOne')}</option>
                        {IMPACTS.map((i) => (
                          <option key={i.value} value={i.value}>{t(`ticket.impact.${i.key}`)}</option>
                        ))}
                      </select>
                    </Field>
                  </div>
                </fieldset>
              )}

              {isSocialMedia && (
                <fieldset className="subform">
                  <legend>{t('ticket.new.socialMediaDetails')}</legend>
                  <div className="form-row">
                    <Field id="platform" label={t('ticket.new.platform')} required error={errors.platform}>
                      <select {...describe('platform', errors)} className="select" value={form.platform} onChange={set('platform')}>
                        <option value="">{t('ticket.new.chooseOne')}</option>
                        {(options.social_media_platforms ?? []).map((p) => (
                          <option key={p} value={p}>{p}</option>
                        ))}
                      </select>
                    </Field>
                    <Field id="source" label={t('ticket.new.source')} required error={errors.source}>
                      <select {...describe('source', errors)} className="select" value={form.source} onChange={set('source')}>
                        <option value="">{t('ticket.new.chooseOne')}</option>
                        {(options.social_media_sources ?? []).map((s) => (
                          <option key={s} value={s}>{s}</option>
                        ))}
                      </select>
                    </Field>
                  </div>
                  <Field id="account" label={t('ticket.new.account')} required error={errors.account}>
                    <select {...describe('account', errors)} className="select" value={form.account} onChange={set('account')}>
                      <option value="">{t('ticket.new.chooseOne')}</option>
                      {(options.social_media_accounts ?? []).map((a) => (
                        <option key={a} value={a}>{a}</option>
                      ))}
                      <option value="__new__">{t('ticket.new.newAccount')}</option>
                    </select>
                  </Field>
                  {isNewAccount && (
                    <Field
                      id="new_account_description"
                      label={t('ticket.new.newAccountDescription')}
                      required
                      error={errors.new_account_description}
                      hint={showNewAccountGuide ? newAccountGuide : null}
                    >
                      {/* Guidance text lives in strings.js under
                          ticket.new.newAccountGuide (en + he). While it is
                          still 'TBD' the hint is simply not shown. */}
                      <textarea
                        {...describe('new_account_description', errors, showNewAccountGuide)}
                        className="input"
                        rows={4}
                        value={form.new_account_description}
                        onChange={set('new_account_description')}
                      />
                    </Field>
                  )}
                </fieldset>
              )}

              {dynSchema.length > 0 && (
                <fieldset className="subform">
                  <legend>{t('ticket.new.additionalDetails')}</legend>
                  <DynamicCategoryFields
                    schema={dynSchema}
                    options={options}
                    answers={form.category_answers}
                    lang={lang}
                    t={t}
                    errors={errors}
                    onChange={(fieldId, value) => {
                      setForm((f) => ({ ...f, category_answers: { ...f.category_answers, [fieldId]: value } }))
                      setErrors((x) => ({ ...x, [`cf-${fieldId}`]: undefined }))
                    }}
                  />
                </fieldset>
              )}
            </div>
          </section>

          {/* 2 — Describe it */}
          <section className="card">
            <div className="card-header">
              <span className="card-title"><span className="step">2</span>{t('ticket.new.stepDescribe')}</span>
            </div>
            <div className="card-body">
              <Field id="subject" label={t('ticket.subject')} required error={errors.subject}>
                <input
                  {...describe('subject', errors)}
                  className="input"
                  value={form.subject}
                  onChange={set('subject')}
                  placeholder={t('ticket.new.subjectPlaceholder')}
                  autoComplete="off"
                  maxLength={200}
                />
              </Field>

              <Field id="description" label={t('ticket.description')} required error={errors.description} hint={t('ticket.new.descriptionShortHint')}>
                <textarea
                  {...describe('description', errors, true)}
                  className="input"
                  rows={7}
                  value={form.description}
                  onChange={set('description')}
                  placeholder={t('ticket.new.descriptionPlaceholder')}
                />
              </Field>
            </div>
          </section>

          {/* 3 — Where, and how urgent */}
          <section className="card">
            <div className="card-header">
              <span className="card-title"><span className="step">3</span>{t('ticket.new.stepWhere')}</span>
            </div>
            <div className="card-body">
              <div className="form-row">
                <Field id="room" label={t('ticket.room')} required error={errors.room}>
                  <select {...describe('room', errors)} className="select" value={form.room_name} onChange={(e) => { setValue('room_name', e.target.value); setErrors((x) => ({ ...x, room: undefined })) }}>
                    <option value="">{t('ticket.new.chooseOne')}</option>
                    {options.rooms.map((r) => (
                      <option key={r.name} value={r.name}>
                        {r.name}{r.floor ? ` (${r.floor})` : ''}
                      </option>
                    ))}
                  </select>
                </Field>

                {hasDepartments && (
                  <Field id="department" label={t('ticket.department')} required error={errors.department}>
                    <select {...describe('department', errors)} className="select" value={form.department} onChange={set('department')}>
                      <option value="">{t('ticket.new.chooseOne')}</option>
                      {options.departments.map((d) => (
                        <option key={d} value={d}>{d}</option>
                      ))}
                    </select>
                  </Field>
                )}
              </div>

              {/* Asset tags are an IT inventory concept; which teams show the
                  field is config (asset_teams). */}
              {currentTeam?.shows_asset !== false && (
                <Field id="asset_id" label={t('ticket.asset')} hint={t('ticket.new.assetHint')}>
                  <input
                    {...describe('asset_id', errors, true)}
                    className="input"
                    value={form.asset_id}
                    onChange={set('asset_id')}
                    placeholder={t('ticket.new.assetPlaceholder')}
                    autoComplete="off"
                  />
                </Field>
              )}

              <fieldset className="field fieldset-plain">
                <legend className="label">{t('ticket.priority')}</legend>
                <div className="segmented priority-pick" role="group">
                  {['low', 'medium', 'high'].map((p) => (
                    <button
                      key={p}
                      type="button"
                      aria-pressed={form.priority === p}
                      onClick={() => setValue('priority', p)}
                    >
                      <span className={`prio prio-${p}`}>{t(`ticket.priorityValue.${p}`)}</span>
                    </button>
                  ))}
                </div>
                <p className="hint">{t('ticket.new.priorityHint')}</p>
              </fieldset>
            </div>
          </section>

          <div className="form-actions">
            <button type="submit" className="btn btn-primary btn-lg" disabled={busy || licenseExpired}>
              {busy && <span className="spinner" aria-hidden="true" />}
              {busy ? t('ticket.new.submitting') : t('ticket.new.submit')}
            </button>
            <button type="button" className="btn btn-secondary btn-lg" onClick={cancel}>
              {t('common.cancel')}
            </button>
          </div>
        </form>
      </div>

      {/* Guidance sits beside the form on wide screens instead of being
          split around the description box. */}
      <aside className="form-guide">
        <div className="card">
          <div className="card-header">
            <span className="card-title"><Icon name="message" />{t('ticket.new.guideTitle')}</span>
          </div>
          <div className="card-body">
            <p className="small text-muted guide-lead">{t('ticket.new.descriptionGuide')}</p>
            <ol className="guide-list">
              <li>{t('ticket.new.descriptionGuide1')}</li>
              <li>{t('ticket.new.descriptionGuide2')}</li>
              <li>{t('ticket.new.descriptionGuide3')}</li>
              <li>{t('ticket.new.descriptionGuide4')}</li>
            </ol>
          </div>
        </div>
      </aside>

      {confirmDialog}
    </div>
  )
}
