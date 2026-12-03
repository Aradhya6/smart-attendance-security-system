import React from 'react'
import { AlertCircle, CheckCircle2, Info, Loader2, X } from 'lucide-react'

export function PageHeader({ title, subtitle, actions }) {
  return (
    <div className="page-header">
      <div>
        <h1 className="page-title">{title}</h1>
        {subtitle && <p className="page-subtitle">{subtitle}</p>}
      </div>
      {actions && <div className="page-actions">{actions}</div>}
    </div>
  )
}

export function StatCard({ label, value, hint, icon: Icon, tone = 'info' }) {
  const toneStyles = {
    info: { bg: 'var(--accent-soft)', color: 'var(--accent)' },
    success: { bg: 'var(--success-soft)', color: 'var(--success)' },
    warning: { bg: 'var(--warning-soft)', color: 'var(--warning)' },
    danger: { bg: 'var(--danger-soft)', color: 'var(--danger)' },
    critical: { bg: 'var(--critical-soft)', color: 'var(--critical)' },
  }[tone] || { bg: 'var(--accent-soft)', color: 'var(--accent)' }

  return (
    <div className="stat-card">
      <div>
        <div className="stat-label">{label}</div>
        <div className="stat-value">{value}</div>
        {hint && <div className="stat-hint">{hint}</div>}
      </div>
      {Icon && (
        <div className="stat-icon" style={{ background: toneStyles.bg, color: toneStyles.color }}>
          <Icon size={20} />
        </div>
      )}
    </div>
  )
}

export function Badge({ children, tone = 'neutral' }) {
  return <span className={`badge badge-${tone}`}>{children}</span>
}

export function severityTone(severity) {
  switch ((severity || '').toUpperCase()) {
    case 'CRITICAL': return 'critical'
    case 'HIGH': return 'danger'
    case 'MEDIUM': return 'warning'
    case 'LOW': return 'info'
    default: return 'neutral'
  }
}

export function statusTone(status) {
  switch ((status || '').toUpperCase()) {
    case 'ACTIVE':
    case 'RUNNING':
    case 'ONLINE':
    case 'PRESENT':
    case 'RESOLVED':
    case 'RECOGNIZED':
    case 'STUDENT':
      return 'success'
    case 'ACKNOWLEDGED':
    case 'LATE':
    case 'STARTING':
      return 'warning'
    case 'NEW':
    case 'BLACKLISTED':
    case 'BLACKLISTED_PERSON':
    case 'ERROR':
      return 'critical'
    case 'UNKNOWN':
    case 'UNKNOWN_PERSON':
    case 'INACTIVE':
      return 'danger'
    default:
      return 'neutral'
  }
}

export function Banner({ type = 'info', message, onClose }) {
  if (!message) return null
  const Icon = type === 'error' ? AlertCircle : type === 'success' ? CheckCircle2 : Info
  return (
    <div className={`banner banner-${type}`} role="alert">
      <div style={{ display: 'flex', alignItems: 'center', gap: 9 }}>
        <Icon size={16} style={{ flexShrink: 0 }} />
        <span>{message}</span>
      </div>
      {onClose && (
        <button
          type="button"
          onClick={onClose}
          style={{ background: 'transparent', border: 'none', color: 'inherit', cursor: 'pointer', padding: 2 }}
          aria-label="Dismiss"
        >
          <X size={15} />
        </button>
      )}
    </div>
  )
}

export function LoadingBlock({ label = 'Loading...' }) {
  return (
    <div className="empty-state">
      <Loader2 size={26} className="spin" style={{ color: 'var(--accent)' }} />
      <div className="empty-state-title">{label}</div>
    </div>
  )
}

export function EmptyState({ icon: Icon, title, description, action }) {
  return (
    <div className="empty-state">
      {Icon && <Icon size={34} style={{ opacity: 0.45 }} />}
      <div className="empty-state-title">{title}</div>
      {description && <div style={{ fontSize: 13, marginBottom: action ? 14 : 0 }}>{description}</div>}
      {action}
    </div>
  )
}

export function Modal({ open, title, onClose, children }) {
  if (!open) return null
  return (
    <div className="modal-backdrop" onClick={onClose}>
      <div className="modal-card" onClick={(e) => e.stopPropagation()}>
        <div className="modal-header">
          <h3 className="modal-title">{title}</h3>
          <button
            type="button"
            onClick={onClose}
            className="btn btn-secondary btn-sm"
            aria-label="Close modal"
          >
            <X size={15} />
          </button>
        </div>
        {children}
      </div>
    </div>
  )
}

export function formatDateTime(iso) {
  if (!iso) return '—'
  try {
    const d = new Date(iso)
    if (Number.isNaN(d.getTime())) return String(iso).slice(0, 19).replace('T', ' ')
    return d.toLocaleString()
  } catch {
    return String(iso)
  }
}
