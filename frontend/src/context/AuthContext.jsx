import React, { createContext, useCallback, useContext, useEffect, useState } from 'react'
import { api, getStoredToken, getStoredUser, setStoredToken, setStoredUser } from '../services/api'

const AuthContext = createContext(null)

export function getHomePathForRole(role) {
  switch ((role || '').toUpperCase()) {
    case 'SECURITY':
      return '/security'
    case 'STUDENT':
      return '/student'
    case 'FACULTY':
      return '/timetable'
    default:
      return '/'
  }
}

export function AuthProvider({ children }) {
  const [user, setUser] = useState(() => getStoredUser())
  const [loading, setLoading] = useState(() => Boolean(getStoredToken()))
  const [sessionNotice, setSessionNotice] = useState('')

  const refreshProfile = useCallback(async () => {
    const token = getStoredToken()
    if (!token) {
      setUser(null)
      setLoading(false)
      return
    }
    try {
      const me = await api.getMe()
      setUser(me)
      setStoredUser(me)
    } catch {
      setStoredToken(null)
      setStoredUser(null)
      setUser(null)
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    refreshProfile()
  }, [refreshProfile])

  useEffect(() => {
    const onExpired = (ev) => {
      setUser(null)
      setSessionNotice(ev.detail || 'Your session expired. Please sign in again.')
    }
    window.addEventListener('sas:session-expired', onExpired)
    return () => window.removeEventListener('sas:session-expired', onExpired)
  }, [])

  const login = async (username, password) => {
    setSessionNotice('')
    const me = await api.login(username, password)
    setUser(me)
    return me
  }

  const signup = async (payload) => {
    setSessionNotice('')
    const me = await api.signup(payload)
    setUser(me)
    return me
  }

  const logout = async () => {
    await api.logout()
    setUser(null)
    setSessionNotice('')
  }

  return (
    <AuthContext.Provider
      value={{
        user,
        role: user?.role || 'OPERATOR',
        isAuthenticated: Boolean(user),
        isAdmin: user?.role === 'ADMIN',
        isSecurity: user?.role === 'SECURITY',
        isStudent: user?.role === 'STUDENT',
        isFaculty: user?.role === 'FACULTY',
        mustChangePassword: Boolean(user?.must_change_password),
        homePath: getHomePathForRole(user?.role),
        loading,
        sessionNotice,
        clearSessionNotice: () => setSessionNotice(''),
        refreshProfile,
        login,
        signup,
        logout,
      }}
    >
      {children}
    </AuthContext.Provider>
  )
}

export function useAuth() {
  const ctx = useContext(AuthContext)
  if (!ctx) throw new Error('useAuth must be used inside AuthProvider')
  return ctx
}
