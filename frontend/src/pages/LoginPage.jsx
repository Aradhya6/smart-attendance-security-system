import React, { useEffect, useState } from 'react'
import { Link, Navigate, useLocation, useNavigate } from 'react-router-dom'
import { GraduationCap, Shield, ShieldCheck, User, UserCog, UserPlus } from 'lucide-react'
import { useAuth } from '../context/AuthContext'
import { api } from '../services/api'
import PasswordInput from '../components/PasswordInput'
import { Badge, Banner } from '../components/UI'

export default function LoginPage() {
  const { isAuthenticated, homePath, mustChangePassword, login, sessionNotice, clearSessionNotice } = useAuth()
  const navigate = useNavigate()
  const location = useLocation()
  const [signupSuccess, setSignupSuccess] = useState(() => location.state?.signupSuccess || '')
  const [username, setUsername] = useState('')
  const [password, setPassword] = useState('')
  const [submitting, setSubmitting] = useState(false)
  const [error, setError] = useState('')
  const [apiStatus, setApiStatus] = useState('checking')

  useEffect(() => {
    api.health()
      .then(() => setApiStatus('online'))
      .catch(() => setApiStatus('offline'))
  }, [])

  if (isAuthenticated) {
    return <Navigate to={mustChangePassword ? '/change-password' : homePath} replace />
  }

  const handleSubmit = async (e) => {
    e.preventDefault()
    if (!username.trim() || !password) {
      setError('Please enter both username and password.')
      return
    }
    setSubmitting(true)
    setError('')
    try {
      const me = await login(username.trim(), password)
      if (me.must_change_password) {
        navigate('/change-password', { replace: true })
        return
      }
      const dest =
        me.role === 'SECURITY'
          ? '/security'
          : me.role === 'STUDENT'
            ? '/student'
            : me.role === 'FACULTY'
              ? '/timetable'
              : '/'
      navigate(dest, { replace: true })
    } catch (err) {
      setError(err.message || 'Sign-in failed.')
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <div className="portal-auth-page">
      <div className="portal-hero">
        <div className="portal-hero-inner">
          <div className="portal-crest">
            <ShieldCheck size={34} />
          </div>
          <h1 className="portal-brand-title">Smart Attendance &amp; Security</h1>
          <p className="portal-brand-subtitle">Campus Biometric Operations Console</p>
          <div className="portal-divider" />
          <div className="portal-pill-row">
            <span className="portal-pill"><UserCog size={14} /> Admin Portal</span>
            <span className="portal-pill"><Shield size={14} /> Security Portal</span>
            <span className="portal-pill"><GraduationCap size={14} /> Student Portal</span>
          </div>
        </div>
      </div>

      <div className="portal-form-pane">
        <div className="portal-card">
          <div className="portal-card-header">
            <div>
              <h2 className="portal-card-title">Portal Sign In</h2>
              <p className="portal-card-sub">Enter your institutional credentials</p>
            </div>
            <Badge tone={apiStatus === 'online' ? 'success' : apiStatus === 'offline' ? 'danger' : 'neutral'}>
              {apiStatus === 'online' ? 'API Online' : apiStatus === 'offline' ? 'API Offline' : 'Checking'}
            </Badge>
          </div>

          <Banner type="success" message={signupSuccess} onClose={() => setSignupSuccess('')} />
          <Banner type="warning" message={sessionNotice} onClose={clearSessionNotice} />
          <Banner type="error" message={error} onClose={() => setError('')} />

          <form onSubmit={handleSubmit}>
            <div className="field">
              <label className="field-label" htmlFor="login-username">Username or Student ID</label>
              <div style={{ position: 'relative' }}>
                <User
                  size={16}
                  style={{ position: 'absolute', left: 11, top: 10, color: 'var(--text-muted)' }}
                />
                <input
                  id="login-username"
                  className="input"
                  style={{ paddingLeft: 34 }}
                  type="text"
                  autoComplete="username"
                  value={username}
                  onChange={(e) => setUsername(e.target.value)}
                  placeholder="Enter username or Student ID (e.g. UUID26001)"
                />
              </div>
            </div>

            <div className="field">
              <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}>
                <label className="field-label" htmlFor="login-password">Password</label>
                <Link
                  to="/forgot-password"
                  style={{ fontSize: 12.5, fontWeight: 600, color: '#1d4ed8' }}
                >
                  Forgot Password?
                </Link>
              </div>
              <PasswordInput
                id="login-password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                placeholder="Enter password"
                autoComplete="current-password"
              />
            </div>

            <button
              type="submit"
              className="btn btn-primary"
              disabled={submitting}
              style={{ width: '100%', marginTop: 10, padding: '10px 16px', background: '#1d4ed8' }}
            >
              {submitting ? 'Signing in...' : 'Sign In'}
            </button>
          </form>

          <div
            style={{
              marginTop: 20,
              paddingTop: 16,
              borderTop: '1px solid var(--border-color)',
              textAlign: 'center',
              fontSize: 13,
              color: 'var(--text-muted)',
            }}
          >
            New to the campus portal?{' '}
            <Link
              to="/signup"
              style={{ color: '#1d4ed8', fontWeight: 600, display: 'inline-flex', alignItems: 'center', gap: 5 }}
            >
              <UserPlus size={14} />
              <span>Register an account</span>
            </Link>
          </div>
        </div>
      </div>
    </div>
  )
}
