import React, { useCallback, useEffect, useState } from 'react'
import { Activity, RefreshCw, Settings } from 'lucide-react'
import { useTheme } from '../context/ThemeContext'
import { API_BASE_URL, api } from '../services/api'
import { Badge, Banner, LoadingBlock, PageHeader } from '../components/UI'

export default function SettingsPage() {
  const { theme, toggleTheme } = useTheme()
  const [health, setHealth] = useState(null)
  const [dbHealth, setDbHealth] = useState(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')

  const loadHealth = useCallback(async () => {
    setLoading(true)
    setError('')
    try {
      const [h, d] = await Promise.all([api.health(), api.healthDb()])
      setHealth(h)
      setDbHealth(d)
    } catch (err) {
      setError(err.message)
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    loadHealth()
  }, [loadHealth])

  return (
    <div>
      <PageHeader
        title="System Settings & Health"
        subtitle="Live backend connectivity, database readiness, and frontend configuration."
        actions={
          <button type="button" className="btn btn-secondary" onClick={loadHealth}>
            <RefreshCw size={15} />
            <span>Check Health</span>
          </button>
        }
      />

      <Banner
        type="info"
        message="Backend note: Recognition thresholds and runtime settings are configured via backend environment variables (.env); no backend /settings update API exists in the current FastAPI server."
      />
      <Banner type="error" message={error} onClose={() => setError('')} />

      {loading ? (
        <LoadingBlock label="Checking system health..." />
      ) : (
        <div className="grid-2">
          <div className="card">
            <div className="card-title">
              <span style={{ display: 'inline-flex', alignItems: 'center', gap: 8 }}>
                <Activity size={17} /> Backend &amp; Database Status
              </span>
            </div>
            <div className="form-grid" style={{ fontSize: 13.5 }}>
              <div>
                <strong>API Status:</strong><br />
                <Badge tone={health?.status === 'ok' ? 'success' : 'danger'}>{health?.status || 'unknown'}</Badge>
              </div>
              <div>
                <strong>Backend Version:</strong><br />
                {health?.version || '—'}
              </div>
              <div>
                <strong>Environment:</strong><br />
                {health?.env || '—'}
              </div>
              <div>
                <strong>PostgreSQL + pgvector:</strong><br />
                <Badge tone={dbHealth?.db === 'connected' ? 'success' : 'danger'}>{dbHealth?.db || 'disconnected'}</Badge>
              </div>
            </div>
          </div>

          <div className="card">
            <div className="card-title">
              <span style={{ display: 'inline-flex', alignItems: 'center', gap: 8 }}>
                <Settings size={17} /> Frontend Configuration
              </span>
            </div>
            <div className="field">
              <div className="field-label">Configured API Base URL (VITE_API_BASE_URL)</div>
              <code>{API_BASE_URL}</code>
            </div>
            <div className="field" style={{ marginBottom: 0 }}>
              <div className="field-label">UI Appearance</div>
              <button type="button" className="btn btn-secondary btn-sm" onClick={toggleTheme} style={{ width: 'fit-content' }}>
                Current Theme: {theme.toUpperCase()} (Click to toggle)
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  )
}
