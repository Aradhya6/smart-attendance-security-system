import React, { useCallback, useEffect, useState } from 'react'
import { AlertTriangle, CheckCircle, Eye, RefreshCw, ShieldCheck } from 'lucide-react'
import { api } from '../services/api'
import {
  Badge,
  Banner,
  EmptyState,
  LoadingBlock,
  Modal,
  PageHeader,
  formatDateTime,
  severityTone,
  statusTone,
} from '../components/UI'

export default function AlertsPage() {
  const [alerts, setAlerts] = useState([])
  const [statusFilter, setStatusFilter] = useState('')
  const [severityFilter, setSeverityFilter] = useState('')
  const [fromDate, setFromDate] = useState('')
  const [toDate, setToDate] = useState('')
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')

  const [detailAlert, setDetailAlert] = useState(null)
  const [resolutionNote, setResolutionNote] = useState('Verified by security operator')
  const [acting, setActing] = useState(false)

  const loadAlerts = useCallback(async () => {
    setLoading(true)
    setError('')
    try {
      const params = {}
      if (statusFilter) params.status = statusFilter
      if (severityFilter) params.severity = severityFilter
      const data = await api.listAlerts(params)
      setAlerts(data || [])
    } catch (err) {
      setError(err.message)
    } finally {
      setLoading(false)
    }
  }, [statusFilter, severityFilter])

  useEffect(() => {
    loadAlerts()
  }, [loadAlerts])

  const filteredAlerts = alerts.filter((a) => {
    const dt = (a.last_seen_at || a.first_seen_at || '').slice(0, 10)
    if (fromDate && dt && dt < fromDate) return false
    if (toDate && dt && dt > toDate) return false
    return true
  })

  const handleAcknowledge = async (alertId) => {
    setActing(true)
    setError('')
    setNotice('')
    try {
      const updated = await api.acknowledgeAlert(alertId)
      setNotice('Alert acknowledged.')
      if (detailAlert?.id === alertId) setDetailAlert(updated)
      await loadAlerts()
    } catch (err) {
      setError(err.message)
    } finally {
      setActing(false)
    }
  }

  const handleResolve = async (e) => {
    e.preventDefault()
    if (!detailAlert) return
    setActing(true)
    setError('')
    setNotice('')
    try {
      const updated = await api.resolveAlert(detailAlert.id, resolutionNote.trim() || 'Resolved')
      setNotice('Alert resolved.')
      setDetailAlert(updated)
      await loadAlerts()
    } catch (err) {
      setError(err.message)
    } finally {
      setActing(false)
    }
  }

  return (
    <div>
      <PageHeader
        title="Security Alerts"
        subtitle="Review deduplicated intrusion and blacklist alerts, inspect occurrence history, acknowledge, and resolve."
        actions={
          <button type="button" className="btn btn-secondary" onClick={loadAlerts}>
            <RefreshCw size={15} />
            <span>Refresh</span>
          </button>
        }
      />

      <Banner type="error" message={error} onClose={() => setError('')} />
      <Banner type="success" message={notice} onClose={() => setNotice('')} />

      <div className="card" style={{ marginBottom: 18 }}>
        <div className="form-grid" style={{ alignItems: 'end' }}>
          <div className="field" style={{ marginBottom: 0 }}>
            <label className="field-label">Status</label>
            <select className="select" value={statusFilter} onChange={(e) => setStatusFilter(e.target.value)}>
              <option value="">All Statuses</option>
              <option value="NEW">NEW</option>
              <option value="ACKNOWLEDGED">ACKNOWLEDGED</option>
              <option value="RESOLVED">RESOLVED</option>
            </select>
          </div>
          <div className="field" style={{ marginBottom: 0 }}>
            <label className="field-label">Severity</label>
            <select className="select" value={severityFilter} onChange={(e) => setSeverityFilter(e.target.value)}>
              <option value="">All Severities</option>
              <option value="CRITICAL">CRITICAL</option>
              <option value="HIGH">HIGH</option>
              <option value="MEDIUM">MEDIUM</option>
              <option value="LOW">LOW</option>
            </select>
          </div>
          <div className="field" style={{ marginBottom: 0 }}>
            <label className="field-label">From Date (Client Filter)</label>
            <input type="date" className="input" value={fromDate} onChange={(e) => setFromDate(e.target.value)} />
          </div>
          <div className="field" style={{ marginBottom: 0 }}>
            <label className="field-label">To Date (Client Filter)</label>
            <input type="date" className="input" value={toDate} onChange={(e) => setToDate(e.target.value)} />
          </div>
        </div>
      </div>

      <div className="card">
        {loading ? (
          <LoadingBlock label="Loading security alerts..." />
        ) : filteredAlerts.length === 0 ? (
          <EmptyState
            icon={AlertTriangle}
            title="No security alerts found"
            description="No alerts match the selected status, severity, or date filters."
          />
        ) : (
          <div className="table-wrap">
            <table className="table">
              <thead>
                <tr>
                  <th>Severity</th>
                  <th>Type</th>
                  <th>Status</th>
                  <th>Person</th>
                  <th>Location</th>
                  <th>Occurrences</th>
                  <th>Max Similarity</th>
                  <th>Last Seen</th>
                  <th>Actions</th>
                </tr>
              </thead>
              <tbody>
                {filteredAlerts.map((a) => (
                  <tr key={a.id}>
                    <td><Badge tone={severityTone(a.severity)}>{a.severity}</Badge></td>
                    <td>{a.alert_type}</td>
                    <td><Badge tone={statusTone(a.status)}>{a.status}</Badge></td>
                    <td>{a.person_name || 'Unknown'}</td>
                    <td>{a.camera_location || a.camera_id?.slice(0, 8)}</td>
                    <td>{a.occurrence_count}</td>
                    <td>{a.max_similarity != null ? Number(a.max_similarity).toFixed(3) : '—'}</td>
                    <td>{formatDateTime(a.last_seen_at)}</td>
                    <td>
                      <div style={{ display: 'flex', gap: 6 }}>
                        <button
                          type="button"
                          className="btn btn-secondary btn-sm"
                          onClick={() => {
                            setDetailAlert(a)
                            setResolutionNote(a.resolution_note || 'Verified by security operator')
                          }}
                        >
                          <Eye size={13} />
                          <span>Inspect</span>
                        </button>
                        {a.status === 'NEW' && (
                          <button
                            type="button"
                            className="btn btn-secondary btn-sm"
                            disabled={acting}
                            onClick={() => handleAcknowledge(a.id)}
                          >
                            <CheckCircle size={13} />
                            <span>Ack</span>
                          </button>
                        )}
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      <Modal
        open={Boolean(detailAlert)}
        title="Security Alert Details"
        onClose={() => setDetailAlert(null)}
      >
        {detailAlert && (
          <div>
            <div style={{ display: 'flex', gap: 8, marginBottom: 14, flexWrap: 'wrap' }}>
              <Badge tone={severityTone(detailAlert.severity)}>{detailAlert.severity}</Badge>
              <Badge tone={statusTone(detailAlert.status)}>{detailAlert.status}</Badge>
              <Badge tone="neutral">{detailAlert.alert_type}</Badge>
            </div>

            <div className="form-grid" style={{ fontSize: 13, marginBottom: 16 }}>
              <div><strong>Alert ID:</strong><br />{detailAlert.id}</div>
              <div><strong>Person:</strong><br />{detailAlert.person_name || 'Unknown'}</div>
              <div><strong>Camera Location:</strong><br />{detailAlert.camera_location || detailAlert.camera_id}</div>
              <div><strong>Occurrences:</strong><br />{detailAlert.occurrence_count}</div>
              <div><strong>First Seen:</strong><br />{formatDateTime(detailAlert.first_seen_at)}</div>
              <div><strong>Last Seen:</strong><br />{formatDateTime(detailAlert.last_seen_at)}</div>
              <div><strong>Acknowledged At:</strong><br />{formatDateTime(detailAlert.acknowledged_at)}</div>
              <div><strong>Resolved At:</strong><br />{formatDateTime(detailAlert.resolved_at)}</div>
            </div>

            {detailAlert.status !== 'RESOLVED' ? (
              <form onSubmit={handleResolve}>
                <div className="field">
                  <label className="field-label">Resolution Note</label>
                  <input
                    className="input"
                    value={resolutionNote}
                    onChange={(e) => setResolutionNote(e.target.value)}
                    required
                  />
                </div>
                <div style={{ display: 'flex', justifyContent: 'flex-end', gap: 8 }}>
                  {detailAlert.status === 'NEW' && (
                    <button
                      type="button"
                      className="btn btn-secondary"
                      disabled={acting}
                      onClick={() => handleAcknowledge(detailAlert.id)}
                    >
                      <CheckCircle size={15} />
                      <span>Acknowledge</span>
                    </button>
                  )}
                  <button type="submit" className="btn btn-primary" disabled={acting}>
                    <ShieldCheck size={15} />
                    <span>{acting ? 'Saving...' : 'Resolve Alert'}</span>
                  </button>
                </div>
              </form>
            ) : (
              <div className="banner banner-success" style={{ marginBottom: 0 }}>
                <span><strong>Resolution Note:</strong> {detailAlert.resolution_note || 'Resolved'}</span>
              </div>
            )}
          </div>
        )}
      </Modal>
    </div>
  )
}
