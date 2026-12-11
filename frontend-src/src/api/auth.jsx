/**
 * Auth context.
 *
 * With the token in an httpOnly cookie, there is nothing for this file to
 * store — the browser holds the credential and sends it automatically. All
 * this does is ask the server who is signed in and remember the answer.
 */

import { createContext, useContext, useEffect, useState } from 'react'
import { api } from './client'

const AuthContext = createContext(null)

export function AuthProvider({ children }) {
  const [user, setUser] = useState(null)
  // True until the first /auth/me settles. Without it a refresh would flash
  // the login screen at someone who is already signed in.
  const [loading, setLoading] = useState(true)

  useEffect(() => {
    api
      .me()
      .then(setUser)
      .catch(() => setUser(null)) // no cookie, or it expired
      .finally(() => setLoading(false))
  }, [])

  const login = async (username, password) => {
    const data = await api.login(username, password)
    setUser(data.user)
    return data.user
  }

  const logout = async () => {
    // The server clears the cookie — the client cannot, since it is httpOnly.
    try {
      await api.logout()
    } finally {
      setUser(null)
    }
  }

  const canManage = user && ['it_staff', 'system_admin'].includes(user.role)
  const isAdmin = user && user.role === 'system_admin'

  return (
    <AuthContext.Provider value={{ user, loading, login, logout, canManage, isAdmin }}>
      {children}
    </AuthContext.Provider>
  )
}

export function useAuth() {
  const ctx = useContext(AuthContext)
  if (!ctx) throw new Error('useAuth must be used inside <AuthProvider>')
  return ctx
}
