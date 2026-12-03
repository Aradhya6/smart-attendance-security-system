import React, { useEffect, useState } from 'react'
import { Link, Navigate, useNavigate } from 'react-router-dom'
import { ArrowLeft, GraduationCap, KeyRound, Mail, RefreshCw, Shield, ShieldCheck, UserCog } from 'lucide-react'
import { useAuth } from '../context/AuthContext'
import { api } from '../services/api'
import PasswordInput from '../components/PasswordInput'
import { Banner } from '../components/UI'

const EMAIL_PATTERN = /^[^\s@]+@[^\s@]+\.[^\s@]+$/

export default function ForgotPasswordPage() {
  const { isAuthenticated, homePath } = useAuth()
  const navigate = useNavigate()

  const [step, setStep] = useState(1) // 1 = email, 2 = verify OTP, 3 = reset password
  const [email, setEmail] = useState('')
  const [otp, setOtp] = useState('')
  const [resetToken, setResetToken] = useState('')
  const [newPassword, setNewPassword] = useState('')
  const [confirmPassword, setConfirmPassword] = useState('')

  const [cooldown, setCooldown] = useState(0)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [resetDone, setResetDone] = useState(false)

  useEffect(() => {
    if (cooldown <= 0) return undefined
    const timer = setInterval(() => {
      setCooldown((c) => (c <= 1 ? 0 : c - 1))
    }, 1000)
    return () => clearInterval(timer)
  }, [cooldown])

  useEffect(() => {
    if (!resetDone) return undefined
    const timer = setTimeout(() => {
      navigate('/login', { replace: true })
    }, 2200)
    return () => clearTimeout(timer)
  }, [resetDone, navigate])

  if (isAuthenticated) {
    return <Navigate to={homePath} replace />
  }

  const handleRequestOtp = async (e) => {
    e?.preventDefault()
    setError('')
    setNotice('')
    const cleanEmail = email.trim().toLowerCase()
    if (!cleanEmail || !EMAIL_PATTERN.test(cleanEmail)) {
      setError('Please enter a valid registered email address.')
      return
    }
    setBusy(true)
    try {
      const res = await api.forgotPassword(cleanEmail)
      setEmail(cleanEmail)
      setCooldown(res.cooldown_seconds || 60)
      setNotice(res.message || 'Verification code sent. Valid for 5 minutes.')
      setStep(2)
    } catch (err) {
      setError(err.message)
    } finally {
      setBusy(false)
    }
  }

  const handleVerifyOtp = async (e) => {
    e.preventDefault()
    setError('')
    setNotice('')
    const cleanOtp = otp.trim()
    if (!/^\d{6}$/.test(cleanOtp)) {
      setError('Please enter the 6-digit numeric verification code.')
      return
    }
    setBusy(true)
    try {
      const res = await api.verifyResetOtp(email, cleanOtp)
      setResetToken(res.reset_token)
      setNotice(res.message || 'Code verified. Set your new password.')
      setStep(3)
    } catch (err) {
      setError(err.message)
    } finally {
      setBusy(false)
    }
  }

  const handleResetPassword = async (e) => {
    e.preventDefault()
    setError('')
    setNotice('')
    if (newPassword.length < 8) {
      setError('New password must be at least 8 characters.')
      return
    }
    if (newPassword !== confirmPassword) {
      setError('Passwords do not match.')
      return
    }
    setBusy(true)
    try {
      const res = await api.resetPassword(email, resetToken, newPassword)
      setNotice(res.message || 'Password reset successfully. Redirecting to Sign In...')
      setResetDone(true)
    } catch (err) {
      setError(err.message)
    } finally {
      setBusy(false)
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
              <h2 className="portal-card-title">Password Recovery</h2>
              <p className="portal-card-sub">Reset your account password via 6-digit email OTP</p>
            </div>
          </div>

          <div className="otp-stepper">
            <div className={`otp-step ${step === 1 ? 'active' : 'done'}`}>1. Email</div>
            <div className={`otp-step ${step === 2 ? 'active' : step > 2 ? 'done' : ''}`}>2. Verify OTP</div>
            <div className={`otp-step ${step === 3 ? (resetDone ? 'done' : 'active') : ''}`}>3. New Password</div>
          </div>

          <Banner type="error" message={error} onClose={() => setError('')} />
          <Banner type="success" message={notice} onClose={() => setNotice('')} />

          {step === 1 && (
            <form onSubmit={handleRequestOtp}>
              <div className="field">
                <label className="field-label" htmlFor="reset-email">Registered Email Address</label>
                <div style={{ position: 'relative' }}>
                  <Mail size={16} style={{ position: 'absolute', left: 11, top: 10, color: 'var(--text-muted)' }} />
                  <input
                    id="reset-email"
                    className="input"
                    style={{ paddingLeft: 34 }}
                    type="email"
                    value={email}
                    onChange={(e) => setEmail(e.target.value)}
                    placeholder="name@campus.edu"
                    required
                  />
                </div>
              </div>
              <button
                type="submit"
                className="btn btn-primary"
                disabled={busy}
                style={{ width: '100%', padding: '10px 16px', background: '#1d4ed8' }}
              >
                {busy ? 'Sending Code...' : 'Send 6-Digit OTP'}
              </button>
            </form>
          )}

          {step === 2 && (
            <form onSubmit={handleVerifyOtp}>
              <p style={{ fontSize: 13, color: 'var(--text-muted)', marginTop: 0 }}>
                Enter the 6-digit code sent to <strong>{email}</strong>. Code expires in 5 minutes.
              </p>
              <div className="field">
                <label className="field-label" htmlFor="reset-otp">6-Digit Verification Code</label>
                <div style={{ position: 'relative' }}>
                  <KeyRound size={16} style={{ position: 'absolute', left: 11, top: 10, color: 'var(--text-muted)' }} />
                  <input
                    id="reset-otp"
                    className="input"
                    style={{ paddingLeft: 34, letterSpacing: '0.22em', fontWeight: 700 }}
                    type="text"
                    inputMode="numeric"
                    maxLength={6}
                    value={otp}
                    onChange={(e) => setOtp(e.target.value.replace(/\D/g, '').slice(0, 6))}
                    placeholder="000000"
                    required
                  />
                </div>
              </div>

              <div style={{ display: 'flex', gap: 10 }}>
                <button
                  type="submit"
                  className="btn btn-primary"
                  disabled={busy}
                  style={{ flex: 1, background: '#1d4ed8' }}
                >
                  {busy ? 'Verifying...' : 'Verify OTP'}
                </button>
                <button
                  type="button"
                  className="btn btn-secondary"
                  disabled={busy || cooldown > 0}
                  onClick={handleRequestOtp}
                >
                  <RefreshCw size={14} />
                  <span>{cooldown > 0 ? `Resend (${cooldown}s)` : 'Resend OTP'}</span>
                </button>
              </div>
            </form>
          )}

          {step === 3 && !resetDone && (
            <form onSubmit={handleResetPassword}>
              <div className="field">
                <label className="field-label" htmlFor="reset-new-pw">New Password</label>
                <PasswordInput
                  id="reset-new-pw"
                  value={newPassword}
                  onChange={(e) => setNewPassword(e.target.value)}
                  placeholder="Min 8 characters"
                  autoComplete="new-password"
                  required
                />
              </div>
              <div className="field">
                <label className="field-label" htmlFor="reset-confirm-pw">Confirm New Password</label>
                <PasswordInput
                  id="reset-confirm-pw"
                  value={confirmPassword}
                  onChange={(e) => setConfirmPassword(e.target.value)}
                  placeholder="Re-enter new password"
                  autoComplete="new-password"
                  required
                />
              </div>
              <button
                type="submit"
                className="btn btn-primary"
                disabled={busy}
                style={{ width: '100%', padding: '10px 16px', background: '#1d4ed8' }}
              >
                {busy ? 'Updating Password...' : 'Reset Password'}
              </button>
            </form>
          )}

          {resetDone && (
            <Link
              to="/login"
              className="btn btn-primary"
              style={{ width: '100%', padding: '10px 16px', background: '#1d4ed8' }}
            >
              Proceed to Sign In
            </Link>
          )}

          <div
            style={{
              marginTop: 18,
              paddingTop: 14,
              borderTop: '1px solid var(--border-color)',
              textAlign: 'center',
              fontSize: 13,
            }}
          >
            <Link
              to="/login"
              style={{ color: '#1d4ed8', fontWeight: 600, display: 'inline-flex', alignItems: 'center', gap: 5 }}
            >
              <ArrowLeft size={14} />
              <span>Back to Sign In</span>
            </Link>
          </div>
        </div>
      </div>
    </div>
  )
}
