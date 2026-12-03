import React, { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { KeyRound, LogOut, ShieldCheck } from 'lucide-react'
import { useAuth } from '../context/AuthContext'
import { api } from '../services/api'
import PasswordInput from '../components/PasswordInput'
import { Banner } from '../components/UI'

export default function ChangePasswordPage() {
  const { user, homePath, mustChangePassword, refreshProfile, logout } = useAuth()
  const navigate = useNavigate()

  const [currentPassword, setCurrentPassword] = useState('')
  const [newPassword, setNewPassword] = useState('')
  const [confirmPassword, setConfirmPassword] = useState('')
  const [submitting, setSubmitting] = useState(false)
  const [error, setError] = useState('')

  const handleSubmit = async (e) => {
    e.preventDefault()
    setError('')

    if (!currentPassword) {
      setError('Please enter your current or temporary password.')
      return
    }
    if (newPassword.length < 8) {
      setError('New password must be at least 8 characters.')
      return
    }
    if (newPassword !== confirmPassword) {
      setError('New passwords do not match.')
      return
    }
    if (newPassword === currentPassword) {
      setError('New password must be different from your current password.')
      return
    }

    setSubmitting(true)
    try {
      await api.changePassword(currentPassword, newPassword)
      await refreshProfile()
      navigate(homePath, { replace: true })
    } catch (err) {
      setError(err.message || 'Failed to update password.')
    } finally {
      setSubmitting(false)
    }
  }

  const handleLogout = async () => {
    await logout()
    navigate('/login', { replace: true })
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
        </div>
      </div>

      <div className="portal-form-pane">
        <div className="portal-card">
          <div className="portal-card-header">
            <div>
              <h2 className="portal-card-title">
                {mustChangePassword ? 'Set Your New Password' : 'Change Password'}
              </h2>
              <p className="portal-card-sub">
                Signed in as <strong>{user?.username}</strong>
              </p>
            </div>
          </div>

          {mustChangePassword && (
            <Banner
              type="warning"
              message="For account security, you must replace your temporary password before accessing your portal."
            />
          )}
          <Banner type="error" message={error} onClose={() => setError('')} />

          <form onSubmit={handleSubmit}>
            <div className="field">
              <label className="field-label" htmlFor="cp-current">
                {mustChangePassword ? 'Temporary Password *' : 'Current Password *'}
              </label>
              <PasswordInput
                id="cp-current"
                value={currentPassword}
                onChange={(e) => setCurrentPassword(e.target.value)}
                placeholder="Enter current password"
                autoComplete="current-password"
                required
              />
            </div>

            <div className="field">
              <label className="field-label" htmlFor="cp-new">New Password *</label>
              <PasswordInput
                id="cp-new"
                value={newPassword}
                onChange={(e) => setNewPassword(e.target.value)}
                placeholder="Min 8 characters"
                autoComplete="new-password"
                required
              />
            </div>

            <div className="field">
              <label className="field-label" htmlFor="cp-confirm">Confirm New Password *</label>
              <PasswordInput
                id="cp-confirm"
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
              style={{ width: '100%', padding: '10px 14px' }}
              disabled={submitting}
            >
              <KeyRound size={16} />
              {submitting ? 'Updating Password...' : 'Update Password & Continue'}
            </button>
          </form>

          <div className="portal-card-footer" style={{ marginTop: 14 }}>
            <button
              type="button"
              className="btn btn-secondary btn-sm"
              style={{ width: '100%' }}
              onClick={handleLogout}
            >
              <LogOut size={14} />
              Sign Out
            </button>
          </div>
        </div>
      </div>
    </div>
  )
}
