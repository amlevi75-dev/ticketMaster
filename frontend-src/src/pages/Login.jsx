import { useEffect, useRef, useState } from 'react'
import { useNavigate, useSearchParams } from 'react-router-dom'
import { api } from '../api/client'
import { useAuth } from '../api/auth'
import { APP_NAME } from '../branding'
import { Icon, LogoMark } from '../components/ui'
import { useLang } from '../i18n/LangContext'
import './Login.css'

export default function Login() {
  const { login } = useAuth()
  const { t, lang, setLang, languages } = useLang()
  const navigate = useNavigate()
  const [params] = useSearchParams()

  const [username, setUsername] = useState('')
  const [password, setPassword] = useState('')
  // A failed SSO round trip comes back as a query parameter, since the
  // redirect from ADFS can't carry state any other way.
  const [error, setError] = useState(params.get('sso_error') || '')
  const [fieldErr, setFieldErr] = useState({})
  const [busy, setBusy] = useState(false)
  const [sso, setSso] = useState(null)
  const userRef = useRef(null)
  const passRef = useRef(null)

  useEffect(() => {
    // If SSO isn't configured this quietly returns disabled.
    api.ssoStatus().then(setSso).catch(() => setSso({ enabled: false }))
  }, [])

  // Focus the username only on a fine pointer with no SSO button above it —
  // on phones autofocus pops the keyboard over everything.
  useEffect(() => {
    if (sso && !sso.enabled && window.matchMedia?.('(pointer: fine)').matches) {
      userRef.current?.focus()
    }
  }, [sso])

  const handleSubmit = async (e) => {
    e.preventDefault()
    const errs = {}
    if (!username.trim()) errs.username = t('login.needUsername')
    if (!password) errs.password = t('login.needPassword')
    setFieldErr(errs)
    if (errs.username) return userRef.current?.focus()
    if (errs.password) return passRef.current?.focus()

    setError('')
    setBusy(true)
    try {
      await login(username, password)
      navigate('/dashboard')
    } catch (err) {
      setError(err.message || t('login.failed'))
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="login-page">
      <aside className="login-aside" aria-hidden="true">
        <div className="login-aside-inner">
          <LogoMark size={44} />
          <p className="login-aside-name" translate="no">{APP_NAME}</p>
          <p className="login-aside-line">{t('login.tagline')}</p>
        </div>
      </aside>

      <main className="login-main">
        <div className="login-lang segmented" role="group" aria-label={t('common.language')}>
          {Object.entries(languages).map(([code, meta]) => (
            <button key={code} onClick={() => setLang(code)} aria-pressed={lang === code} lang={code}>
              {meta.name}
            </button>
          ))}
        </div>

        <div className="login-box">
          <div className="login-brand">
            <span className="login-mark"><LogoMark size={36} /></span>
            <h1 className="login-title">{t('login.heading')}</h1>
            <p className="login-sub">{t('login.subtitle')}</p>
          </div>

          {error && (
            <div className="alert alert-danger" role="alert">
              {error}
            </div>
          )}

          {sso?.enabled && (
            <>
              <a className="btn btn-primary login-submit" href="/api/v1/auth/sso/login">
                {sso.label || t('login.sso')}
              </a>
              <div className="login-divider">
                <span>{t('login.or')}</span>
              </div>
            </>
          )}

          <form onSubmit={handleSubmit} noValidate>
            <div className="field">
              <label className="label" htmlFor="username">{t('login.username')}</label>
              <input
                ref={userRef}
                id="username"
                name="username"
                className="input input-lg"
                type="text"
                value={username}
                onChange={(e) => setUsername(e.target.value)}
                autoComplete="username"
                spellCheck={false}
                autoCapitalize="none"
                aria-invalid={!!fieldErr.username}
                aria-describedby={fieldErr.username ? 'username-err' : undefined}
              />
              {fieldErr.username && (
                <p id="username-err" className="field-error">{fieldErr.username}</p>
              )}
            </div>

            <div className="field">
              <label className="label" htmlFor="password">{t('login.password')}</label>
              <input
                ref={passRef}
                id="password"
                name="password"
                className="input input-lg"
                type="password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                autoComplete="current-password"
                aria-invalid={!!fieldErr.password}
                aria-describedby={fieldErr.password ? 'password-err' : undefined}
              />
              {fieldErr.password && (
                <p id="password-err" className="field-error">{fieldErr.password}</p>
              )}
            </div>

            <button
              type="submit"
              className={`btn ${sso?.enabled ? 'btn-secondary' : 'btn-primary'} login-submit`}
              disabled={busy}
            >
              {busy && <span className="spinner" aria-hidden="true" />}
              {busy ? t('login.signingIn') : t('login.signIn')}
            </button>
          </form>

          <p className="login-foot">
            <Icon name="lock" size={14} />
            {t('login.secured')}
          </p>
        </div>
      </main>
    </div>
  )
}
