import React, { useEffect, useState } from 'react'
import { Link, Navigate, useNavigate } from 'react-router-dom'
import { GraduationCap, Mail, Shield, ShieldCheck, User, UserCog } from 'lucide-react'
import { getHomePathForRole, useAuth } from '../context/AuthContext'
import { api } from '../services/api'
import PasswordInput from '../components/PasswordInput'
import { Badge, Banner } from '../components/UI'

const ROLE_OPTIONS = [
  { value: 'ADMIN', label: 'Admin', icon: UserCog },
  { value: 'SECURITY', label: 'Security', icon: Shield },
  { value: 'STUDENT', label: 'Student', icon: GraduationCap },
]

const EMAIL_PATTERN = /^[^\s@]+@[^\s@]+\.[^\s@]+$/

export default function SignupPage() {
  const { isAuthenticated, homePath, signup } = useAuth()
  const navigate = useNavigate()

  const [role, setRole] = useState('STUDENT')
  const [username, setUsername] = useState('')
  const [email, setEmail] = useState('')
  const [studentId, setStudentId] = useState('')
  const [password, setPassword] = useState('')
  const [confirmPassword, setConfirmPassword] = useState('')
  const [submitting, setSubmitting] = useState(false)
  const [error, setError] = useState('')
  const [apiStatus, setApiStatus] = useState('checking')

  useEffect(() => {
    api.health()
      .then(() => setApiStatus('online'))
      .catch(() => setApiStatus('offline'))
  }, [])

  if (isAuthenticated) {
    return <Navigate to={homePath} replace />
  }

  const handleSubmit = async (e) => {
    e.preventDefault()
    setError('')

    const cleanUser = username.trim()
    const cleanEmail = email.trim().toLowerCase()

    if (!cleanUser) {
      setError('Username is required.')
      return
    }
    if (!cleanEmail || !EMAIL_PATTERN.test(cleanEmail)) {
      setError('Please enter a valid institutional or personal email address.')
      return
    }
    if (role === 'STUDENT' && !studentId.trim()) {
      setError('Student ID is required for Student registration.')
      return
    }
    if (password.length < 8) {
      setError('Password must be at least 8 characters.')
      return
    }
    if (password !== confirmPassword) {
      setError('Passwords do not match.')
      return
    }

    setSubmitting(true)
    try {
      const me = await signup({
        username: cleanUser,
        password,
        email: cleanEmail,
        role,
        student_id: role === 'STUDENT' ? studentId.trim() : null,
      })
      navigate(getHomePathForRole(me.role), { replace: true })
    } catch (err) {
      setError(err.message || 'Registration failed.')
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
        <div className="portal-card portal-card-wide">
          <div className="portal-card-header">
            <div>
              <h2 className="portal-card-title">Account Registration</h2>
              <p className="portal-card-sub">Select your campus role and enter your details</p>
            </div>
            <Badge tone={apiStatus === 'online' ? 'success' : apiStatus === 'offline' ? 'danger' : 'neutral'}>
              {apiStatus === 'online' ? 'API Online' : apiStatus === 'offline' ? 'API Offline' : 'Checking'}
            </Badge>
          </div>

          <Banner type="error" message={error} onClose={() => setError('')} />

          <div className="portal-role-grid">
            {ROLE_OPTIONS.map((opt) => {
              const Icon = opt.icon
              const active = role === opt.value
              return (
                <button
                  key={opt.value}
                  type="button"
                  onClick={() => setRole(opt.value)}
                  className={`portal-role-btn ${active ? 'active' : ''}`}
                >
                  <Icon size={20} />
                  <span>{opt.label}</span>
                </button>
              )
            })}
          </div>

          <form onSubmit={handleSubmit}>
            <div className="form-grid">
              <div className="field" style={{ marginBottom: 12 }}>
                <label className="field-label" htmlFor="signup-username">Username *</label>
                <div style={{ position: 'relative' }}>
                  <User size={15} style={{ position: 'absolute', left: 11, top: 10, color: 'var(--text-muted)' }} />
                  <input
                    id="signup-username"
                    className="input"
                    style={{ paddingLeft: 34 }}
                    type="text"
                    autoComplete="username"
                    value={username}
                    onChange={(e) => setUsername(e.target.value)}
                    placeholder="3-64 characters"
                    required
                  />
                </div>
              </div>

              <div className="field" style={{ marginBottom: 12 }}>
                <label className="field-label" htmlFor="signup-email">Email Address *</label>
                <div style={{ position: 'relative' }}>
                  <Mail size={15} style={{ position: 'absolute', left: 11, top: 10, color: 'var(--text-muted)' }} />
                  <input
                    id="signup-email"
                    className="input"
                    style={{ paddingLeft: 34 }}
                    type="email"
                    autoComplete="email"
                    value={email}
                    onChange={(e) => setEmail(e.target.value)}
                    placeholder="name@campus.edu"
                    required
                  />
                </div>
              </div>
            </div>

            {role === 'STUDENT' && (
              <div className="field">
                <label className="field-label" htmlFor="signup-student-id">Registered Student ID *</label>
                <div style={{ position: 'relative' }}>
                  <GraduationCap size={15} style={{ position: 'absolute', left: 11, top: 10, color: 'var(--text-muted)' }} />
                  <input
                    id="signup-student-id"
                    className="input"
                    style={{ paddingLeft: 34 }}
                    type="text"
                    value={studentId}
                    onChange={(e) => setStudentId(e.target.value)}
                    placeholder="Existing Student ID (e.g. 001)"
                    required
                  />
                </div>
              </div>
            )}

            <div className="form-grid">
              <div className="field" style={{ marginBottom: 12 }}>
                <label className="field-label" htmlFor="signup-password">Password *</label>
                <PasswordInput
                  id="signup-password"
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  placeholder="Min 8 characters"
                  autoComplete="new-password"
                  required
                />
              </div>

              <div className="field" style={{ marginBottom: 12 }}>
                <label className="field-label" htmlFor="signup-confirm">Confirm Password *</label>
                <PasswordInput
                  id="signup-confirm"
                  value={confirmPassword}
                  onChange={(e) => setConfirmPassword(e.target.value)}
                  placeholder="Re-enter password"
                  autoComplete="new-password"
                  required
                />
              </div>
            </div>

            <button
              type="submit"
              className="btn btn-primary"
              disabled={submitting}
              style={{ width: '100%', marginTop: 8, padding: '10px 16px', background: '#1d4ed8' }}
            >
              {submitting ? 'Creating Account...' : `Register ${role.charAt(0) + role.slice(1).toLowerCase()} Account`}
            </button>
          </form>

          <div
            style={{
              marginTop: 18,
              paddingTop: 14,
              borderTop: '1px solid var(--border-color)',
              textAlign: 'center',
              fontSize: 13,
              color: 'var(--text-muted)',
            }}
          >
            Already registered?{' '}
            <Link to="/login" style={{ color: '#1d4ed8', fontWeight: 600 }}>
              Back to Sign In
            </Link>
          </div>
        </div>
      </div>
    </div>
  )
}
