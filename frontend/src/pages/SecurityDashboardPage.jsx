import React, { useCallback, useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import {
  Activity,
  AlertTriangle,
  Camera,
  CheckCircle,
  Eye,
  MapPin,
  RefreshCw,
  Shield,
  ShieldBan,
  UserX,
} from 'lucide-react'
import {
  Bar,
  BarChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts'
import { api } from '../services/api'
import {
  Badge,
  Banner,
  EmptyState,
  LoadingBlock,
  PageHeader,
  StatCard,
  formatDateTime,
  severityTone,
  statusTone,
} from '../components/UI'

export default function SecurityDashboardPage() {
  const [summary, setSummary] = useState(null)
  const [alerts, setAlerts] = useState([])
  const [events, setEvents] = useState([])
  const [workers, setWorkers] = useState([])
  const [cameras, setCameras] = useState([])
  const [loading, setLoading] = useState(true)
  const [actingId, setActingId] = useState('')
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')

  const loadData = useCallback(async () => {
    setError('')
    try {
      const [sumRes, alertRes, eventRes, workerRes, camRes] = await Promise.all([
        api.getSecuritySummary(),
        api.listAlerts(),
        api.listSecurityEvents({ limit: 15 }),
        api.listWorkers(),
        api.listCameras(),
      ])
      setSummary(sumRes)
      setAlerts(alertRes || [])
      setEvents(eventRes || [])
      setWorkers(workerRes || [])
      setCameras(camRes || [])
    } catch (err) {
      setError(err.message)
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    loadData()
  }, [loadData])

  const quickAck = async (alertId) => {
    setActingId(alertId)
    setError('')
    try {
      await api.acknowledgeAlert(alertId)
      setNotice('Alert acknowledged.')
      await loadData()
    } catch (err) {
      setError(err.message)
    } finally {
      setActingId('')
    }
  }

  if (loading) return <LoadingBlock label="Loading Security Command Dashboard..." />

  const openAlerts = alerts.filter((a) => a.status !== 'RESOLVED')
  const securityWorkers = workers.filter((w) => w.mode === 'security' && w.status === 'RUNNING')

  const chartData = [
    { metric: 'New Alerts', value: summary?.active_alerts || 0 },
    { metric: 'Acknowledged', value: summary?.acknowledged_alerts || 0 },
    { metric: 'Blacklist', value: summary?.active_blacklist || 0 },
    { metric: 'Unknown Today', value: summary?.unknown_today || 0 },
    { metric: 'Blacklisted Today', value: summary?.blacklisted_today || 0 },
    { metric: 'Events (1h)', value: summary?.events_last_hour || 0 },
  ]

  return (
    <div>
      <PageHeader
        title="Security Operations Dashboard"
        subtitle="Designated cabin surveillance overview, active alerts queue, blacklist status, and recent detections."
        actions={
          <>
            <Link to="/security/monitoring" className="btn btn-primary">
              <Shield size={15} />
              <span>Open Live Monitoring</span>
            </Link>
            <button type="button" className="btn btn-secondary" onClick={loadData}>
              <RefreshCw size={15} />
              <span>Refresh</span>
            </button>
          </>
        }
      />

      <Banner type="error" message={error} onClose={() => setError('')} />
      <Banner type="success" message={notice} onClose={() => setNotice('')} />

      <div className="grid-kpi">
        <StatCard label="New Alerts" value={summary?.active_alerts || 0} icon={AlertTriangle} tone="critical" />
        <StatCard label="Acknowledged" value={summary?.acknowledged_alerts || 0} icon={Shield} tone="warning" />
        <StatCard label="Active Blacklist" value={summary?.active_blacklist || 0} icon={ShieldBan} tone="danger" />
        <StatCard label="Unknown Today" value={summary?.unknown_today || 0} icon={UserX} tone="warning" />
        <StatCard label="Blacklisted Today" value={summary?.blacklisted_today || 0} icon={ShieldBan} tone="critical" />
        <StatCard
          label="Security Streams"
          value={securityWorkers.length}
          hint={`${cameras.length} camera(s) registered`}
          icon={Camera}
          tone="info"
        />
      </div>

      <div className="grid-2">
        <div className="card">
          <div className="card-title">
            <span>Security Telemetry</span>
            <Badge tone="info">{summary?.events_last_hour || 0} events / 1h</Badge>
          </div>
          <div style={{ width: '100%', height: 250 }}>
            <ResponsiveContainer>
              <BarChart data={chartData} margin={{ top: 10, right: 12, left: -16, bottom: 5 }}>
                <CartesianGrid strokeDasharray="3 3" stroke="var(--border-color)" />
                <XAxis dataKey="metric" tick={{ fontSize: 11 }} />
                <YAxis allowDecimals={false} tick={{ fontSize: 11 }} />
                <Tooltip />
                <Bar dataKey="value" fill="#dc2626" radius={[6, 6, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </div>

        <div className="card">
          <div className="card-title">
            <span>Quick Security Actions</span>
            <Activity size={16} style={{ color: 'var(--text-muted)' }} />
          </div>
          <div className="grid-2" style={{ gap: 10, marginBottom: 0 }}>
            <Link to="/security/monitoring" className="card" style={{ padding: 14 }}>
              <div style={{ display: 'flex', alignItems: 'center', gap: 8, fontWeight: 600 }}>
                <Shield size={16} style={{ color: 'var(--accent)' }} />
                <span>Cabin Live Stream</span>
              </div>
              <div style={{ fontSize: 12, color: 'var(--text-muted)', marginTop: 4 }}>
                Start security worker or scan an image
              </div>
            </Link>
            <Link to="/security/blacklist" className="card" style={{ padding: 14 }}>
              <div style={{ display: 'flex', alignItems: 'center', gap: 8, fontWeight: 600 }}>
                <ShieldBan size={16} style={{ color: 'var(--danger)' }} />
                <span>Blacklist Registry</span>
              </div>
              <div style={{ fontSize: 12, color: 'var(--text-muted)', marginTop: 4 }}>
                Enroll photo embeddings or deactivate
              </div>
            </Link>
            <Link to="/security/events" className="card" style={{ padding: 14 }}>
              <div style={{ display: 'flex', alignItems: 'center', gap: 8, fontWeight: 600 }}>
                <Eye size={16} style={{ color: 'var(--warning)' }} />
                <span>Detection Events</span>
              </div>
              <div style={{ fontSize: 12, color: 'var(--text-muted)', marginTop: 4 }}>
                Inspect recognized &amp; unknown sightings
              </div>
            </Link>
            <Link to="/security/tracking" className="card" style={{ padding: 14 }}>
              <div style={{ display: 'flex', alignItems: 'center', gap: 8, fontWeight: 600 }}>
                <MapPin size={16} style={{ color: 'var(--success)' }} />
                <span>Movement Tracking</span>
              </div>
              <div style={{ fontSize: 12, color: 'var(--text-muted)', marginTop: 4 }}>
                Search camera-wise person history
              </div>
            </Link>
          </div>
        </div>
      </div>

      <div className="grid-2">
        <div className="card">
          <div className="card-title">
            <span>Unresolved Security Alerts ({openAlerts.length})</span>
            <Link to="/security/alerts" style={{ fontSize: 12.5, color: 'var(--accent)' }}>
              View All →
            </Link>
          </div>
          {openAlerts.length === 0 ? (
            <EmptyState title="No unresolved alerts" description="All security alerts have been resolved." />
          ) : (
            <div className="table-wrap">
              <table className="table">
                <thead>
                  <tr>
                    <th>Severity</th>
                    <th>Type</th>
                    <th>Person</th>
                    <th>Status</th>
                    <th>Count</th>
                    <th>Action</th>
                  </tr>
                </thead>
                <tbody>
                  {openAlerts.slice(0, 8).map((a) => (
                    <tr key={a.id}>
                      <td><Badge tone={severityTone(a.severity)}>{a.severity}</Badge></td>
                      <td>{a.alert_type}</td>
                      <td>{a.person_name || 'Unknown'}</td>
                      <td><Badge tone={statusTone(a.status)}>{a.status}</Badge></td>
                      <td>{a.occurrence_count}</td>
                      <td>
                        {a.status === 'NEW' ? (
                          <button
                            type="button"
                            className="btn btn-secondary btn-sm"
                            disabled={actingId === a.id}
                            onClick={() => quickAck(a.id)}
                          >
                            <CheckCircle size={13} />
                            <span>Ack</span>
                          </button>
                        ) : (
                          <Link to="/security/alerts" className="btn btn-secondary btn-sm">
                            Resolve
                          </Link>
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>

        <div className="card">
          <div className="card-title">
            <span>Latest Detection Events ({events.length})</span>
            <Link to="/security/events" style={{ fontSize: 12.5, color: 'var(--accent)' }}>
              Full Log →
            </Link>
          </div>
          {events.length === 0 ? (
            <EmptyState title="No detection events recorded yet" />
          ) : (
            <div className="table-wrap">
              <table className="table">
                <thead>
                  <tr>
                    <th>Type</th>
                    <th>Person</th>
                    <th>Location</th>
                    <th>Similarity</th>
                    <th>Time</th>
                  </tr>
                </thead>
                <tbody>
                  {events.slice(0, 8).map((ev) => (
                    <tr key={ev.id}>
                      <td><Badge tone={statusTone(ev.event_type)}>{ev.event_type}</Badge></td>
                      <td>{ev.person_name || 'Unknown Person'}</td>
                      <td>{ev.camera_location || ev.camera_name || '—'}</td>
                      <td>{ev.similarity != null ? Number(ev.similarity).toFixed(3) : '—'}</td>
                      <td>{formatDateTime(ev.occurred_at)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      </div>
    </div>
  )
}
