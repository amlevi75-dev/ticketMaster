import { useEffect, useRef, useState } from 'react'
import { Link, Outlet, useLocation, useNavigate } from 'react-router-dom'
import { useAuth } from '../api/auth'
import { APP_NAME } from '../branding'
import { useLang } from '../i18n/LangContext'
import { Icon, LogoMark } from './ui'
import './Layout.css'

function initials(name = '') {
  const parts = name.trim().split(/\s+/).filter(Boolean)
  return ((parts[0]?.[0] || '') + (parts[1]?.[0] || '')).toUpperCase() || '?'
}

export default function Layout() {
  const { user, logout, canManage, isAdmin } = useAuth()
  const { t, lang, setLang, languages } = useLang()
  const navigate = useNavigate()
  const location = useLocation()

  const [drawerOpen, setDrawerOpen] = useState(false)
  const [menuOpen, setMenuOpen] = useState(false)
  const menuRef = useRef(null)

  // Close the drawer and the user menu on every navigation.
  useEffect(() => {
    setDrawerOpen(false)
    setMenuOpen(false)
  }, [location.pathname, location.search])

  // Close the user menu on outside click / Escape.
  useEffect(() => {
    if (!menuOpen) return
    const onDown = (e) => {
      if (menuRef.current && !menuRef.current.contains(e.target)) setMenuOpen(false)
    }
    const onKey = (e) => e.key === 'Escape' && setMenuOpen(false)
    document.addEventListener('mousedown', onDown)
    document.addEventListener('keydown', onKey)
    return () => {
      document.removeEventListener('mousedown', onDown)
      document.removeEventListener('keydown', onKey)
    }
  }, [menuOpen])

  const handleLogout = () => {
    logout()
    navigate('/login')
  }

  // Ticket views share /tickets and differ only by ?view=, which NavLink's
  // pathname-based matching can't tell apart — so active state is computed.
  const path = location.pathname
  const view = new URLSearchParams(location.search).get('view') || 'all'
  const isActive = (target, targetView) => {
    if (target === '/tickets') return path === '/tickets' && view === (targetView || 'all')
    if (target === '/tasks') return path === '/tasks' || path.startsWith('/task/')
    return path === target
  }

  const item = (to, icon, label, targetView) => {
    const href = targetView ? `${to}?view=${targetView}` : to
    const active = isActive(to, targetView)
    return (
      <Link to={href} className={`nav-link ${active ? 'active' : ''}`} aria-current={active ? 'page' : undefined}>
        <Icon name={icon} />
        <span>{label}</span>
      </Link>
    )
  }

  const langSwitch = (
    <div className="lang-switch segmented" role="group" aria-label={t('common.language')}>
      {Object.entries(languages).map(([code, meta]) => (
        <button key={code} onClick={() => setLang(code)} aria-pressed={lang === code} lang={code}>
          {meta.name}
        </button>
      ))}
    </div>
  )

  return (
    <div className="app">
      <a className="skip-link" href="#main">{t('common.skipToContent')}</a>

      <header className="navbar">
        <button
          className="nav-toggle"
          onClick={() => setDrawerOpen((o) => !o)}
          aria-expanded={drawerOpen}
          aria-controls="sidebar"
          aria-label={t('common.menu')}
        >
          <Icon name={drawerOpen ? 'x' : 'menu'} size={20} />
        </button>

        <Link className="brand" to="/dashboard" translate="no">
          <LogoMark size={28} />
          <span>{APP_NAME}</span>
        </Link>

        {user && (
          <div className="navbar-right">
            <div className="hide-mobile">{langSwitch}</div>

            <div className="user-menu" ref={menuRef}>
              <button
                className="user-btn"
                onClick={() => setMenuOpen((o) => !o)}
                aria-expanded={menuOpen}
                aria-haspopup="menu"
              >
                <span className="avatar" aria-hidden="true">{initials(user.display_name)}</span>
                <span className="user-meta hide-mobile">
                  <span className="user-name">{user.display_name}</span>
                  <span className="user-role">{t(`admin.roles.${user.role}`)}</span>
                </span>
                <Icon name="chevronDown" size={14} className="hide-mobile" />
              </button>

              {menuOpen && (
                <div className="menu" role="menu">
                  <div className="menu-head">
                    <strong>{user.display_name}</strong>
                    <span>{t(`admin.roles.${user.role}`)}</span>
                  </div>
                  <div className="menu-section show-mobile">
                    <span className="menu-label">{t('common.language')}</span>
                    {langSwitch}
                  </div>
                  <button className="menu-item" role="menuitem" onClick={handleLogout}>
                    <Icon name="logout" className="flip-rtl" />
                    {t('common.signOut')}
                  </button>
                </div>
              )}
            </div>
          </div>
        )}
      </header>

      <div className="shell">
        <nav id="sidebar" className={`sidebar ${drawerOpen ? 'is-open' : ''}`} aria-label={t('common.mainNav')}>
          <Link to="/ticket/new" className="btn btn-primary nav-cta">
            <Icon name="plus" />
            {t('nav.newTicket')}
          </Link>

          {item('/dashboard', 'dashboard', t('nav.dashboard'))}

          <div className="nav-section">{t('nav.tickets')}</div>
          {canManage ? (
            <>
              {item('/tickets', 'inbox', t('nav.allTickets'))}
              {item('/tickets', 'userCheck', t('dashboard.assignedToMe'), 'my')}
              {item('/tickets', 'user', t('nav.myTickets'), 'reported')}
            </>
          ) : (
            item('/tickets', 'inbox', t('nav.myTickets'))
          )}

          {canManage && (
            <>
              <div className="nav-section">{t('nav.tasks')}</div>
              {item('/tasks', 'checkSquare', t('nav.myTasks'))}

              <div className="nav-section">{t('nav.reports')}</div>
              {item('/analysis', 'chart', t('nav.analysis'))}
            </>
          )}

          {isAdmin && (
            <>
              <div className="nav-section">{t('nav.admin')}</div>
              {item('/admin', 'settings', t('nav.systemAdmin'))}
            </>
          )}
        </nav>

        {drawerOpen && <div className="scrim" onClick={() => setDrawerOpen(false)} aria-hidden="true" />}

        <main id="main" className="main" tabIndex={-1}>
          <Outlet />
        </main>
      </div>
    </div>
  )
}
