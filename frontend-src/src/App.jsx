import { lazy, Suspense } from 'react'
import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom'
import { AuthProvider, useAuth } from './api/auth'
import Layout from './components/Layout'
import Dashboard from './pages/Dashboard'
import Login from './pages/Login'
import NewTask from './pages/NewTask'
import NewTicket from './pages/NewTicket'
import TaskView from './pages/TaskView'
import TasksList from './pages/TasksList'
import TicketView from './pages/TicketView'
import TicketsList from './pages/TicketsList'

// Lazy-loaded: these pull in the charting library / heavier admin UI, which
// shouldn't ship in the initial bundle (login, tickets) seen by every user.
const Analysis = lazy(() => import('./pages/Analysis'))
const Admin = lazy(() => import('./pages/Admin'))

function RequireAuth({ children }) {
  const { user, loading } = useAuth()
  if (loading) return null
  return user ? children : <Navigate to="/login" replace />
}

/** Tasks and analysis are IT-only, same as the routes behind them. */
function RequireIT({ children }) {
  const { user, loading, canManage } = useAuth()
  if (loading) return null
  if (!user) return <Navigate to="/login" replace />
  return canManage ? children : <Navigate to="/dashboard" replace />
}

function PublicOnly({ children }) {
  const { user, loading } = useAuth()
  if (loading) return null
  return user ? <Navigate to="/dashboard" replace /> : children
}

export default function App() {
  return (
    <BrowserRouter>
      <AuthProvider>
        <Suspense fallback={null}>
        <Routes>
          <Route path="/login" element={<PublicOnly><Login /></PublicOnly>} />

          <Route element={<RequireAuth><Layout /></RequireAuth>}>
            <Route path="/dashboard" element={<Dashboard />} />
            <Route path="/tickets" element={<TicketsList />} />
            <Route path="/ticket/new" element={<NewTicket />} />
            <Route path="/ticket/:id" element={<TicketView />} />

            <Route path="/tasks" element={<RequireIT><TasksList /></RequireIT>} />
            <Route path="/task/new" element={<RequireIT><NewTask /></RequireIT>} />
            <Route path="/task/:id" element={<RequireIT><TaskView /></RequireIT>} />

            <Route path="/analysis" element={<RequireIT><Analysis /></RequireIT>} />
            <Route path="/admin" element={<RequireIT><Admin /></RequireIT>} />
          </Route>

          <Route path="*" element={<Navigate to="/dashboard" replace />} />
        </Routes>
        </Suspense>
      </AuthProvider>
    </BrowserRouter>
  )
}
