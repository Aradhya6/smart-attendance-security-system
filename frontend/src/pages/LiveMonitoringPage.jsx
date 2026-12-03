import React, { useCallback, useEffect, useState } from 'react'
import { AlertTriangle, Play, RefreshCw, ScanFace, Shield, ShieldBan, Square } from 'lucide-react'
import { useAuth } from '../context/AuthContext'
import { api, getStreamUrl } from '../services/api'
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

export default function LiveMonitoringPage() {
  const { isAdmin, isSecurity } = useAuth()
  const canControlSecurityCam = isAdmin || isSecurity
  const [summary, setSummary] = useState(null)
  const [cameras, setCameras] = useState([])
  const [workers, setWorkers] = useState([])
  const [alerts, setAlerts] = useState([])
  const [events, setEvents] = useState([])
  const [selectedCameraId, setSelectedCameraId] = useState('')
  const [streamUrl, setStreamUrl] = useState('')
  const [loading, setLoading] = useState(true)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')

  // Single-image security scan
  const [scanFile, setScanFile] = useState(null)
  const [scanResult, setScanResult] = useState(null)
  const [scanning, setScanning] = useState(false)

  const loadAll = useCallback(async () => {
    try {
      const [sumRes, camRes, workerRes, alertRes, eventRes] = await Promise.all([
        api.getSecuritySummary(),
        api.listCameras(),
        api.listWorkers(),
        api.listAlerts({ status: 'NEW' }),
        api.listSecurityEvents({ limit: 15 }),
      ])
      setSummary(sumRes)
      setCameras(camRes || [])
      setWorkers(workerRes || [])
      setAlerts(alertRes || [])
      setEvents(eventRes || [])
      setSelectedCameraId((prev) => {
        if (prev && camRes.some((c) => c.id === prev)) return prev
        return camRes[0]?.id || ''
      })
    } catch (err) {
      setError(err.message)
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    loadAll()
  }, [loadAll])

  const matchingWorker = workers.find((w) => w.camera_id === selectedCameraId)
  const isRunning = matchingWorker?.status === 'RUNNING'

  useEffect(() => {
    let active = true
    if (isRunning && selectedCameraId) {
      api.getStreamTicket(selectedCameraId)
        .then((ticket) => {
          if (active) setStreamUrl(getStreamUrl(selectedCameraId, ticket))
        })
        .catch((err) => {
          if (active) setError(`Stream error: ${err.message}`)
        })
    } else {
      setStreamUrl('')
    }
    return () => { active = false }
  }, [isRunning, selectedCameraId])

  useEffect(() => {
    if (!isRunning) return undefined
    const id = setInterval(() => {
      loadAll()
    }, 5000)
    return () => clearInterval(id)
  }, [isRunning, loadAll])

  const handleStartSecurity = async () => {
    if (!selectedCameraId) return
    setBusy(true)
    setError('')
    setNotice('')
    try {
      const res = await api.startWorker(selectedCameraId, { mode: 'security' })
      setNotice(`Security monitoring started (${res.status}).`)
      await loadAll()
    } catch (err) {
      setError(err.message)
    } finally {
      setBusy(false)
    }
  }

  const handleStopSecurity = async () => {
    if (!selectedCameraId) return
    setBusy(true)
    setError('')
    setNotice('')
    try {
      const res = await api.stopWorker(selectedCameraId)
      setNotice(`Camera worker ${res.status}.`)
      setStreamUrl('')
      await loadAll()
    } catch (err) {
      setError(err.message)
    } finally {
      setBusy(false)
    }
  }

  const handleSecurityScan = async (e) => {
    e.preventDefault()
    if (!scanFile) return
    setScanning(true)
    setError('')
    try {
      const res = await api.securityIdentifyImage(scanFile, selectedCameraId || undefined)
      setScanResult(res)
      await loadAll()
    } catch (err) {
      setError(err.message)
    } finally {
      setScanning(false)
    }
  }

  if (loading) return <LoadingBlock label="Loading security monitoring..." />

  const selectedCamera = cameras.find((c) => c.id === selectedCameraId)

  return (
    <div>
      <PageHeader
        title="Security Monitoring (Designated Cabin Cameras)"
        subtitle="Restricted to designated important persons' cabin/gate cameras. Detects students, unknown visitors, and blacklisted individuals."
        actions={
          <button type="button" className="btn btn-secondary" onClick={loadAll}>
            <RefreshCw size={15} />
            <span>Refresh</span>
          </button>
        }
      />

      <Banner type="error" message={error} onClose={() => setError('')} />
      <Banner type="success" message={notice} onClose={() => setNotice('')} />

      <div className="grid-kpi">
        <StatCard label="New Alerts" value={summary?.active_alerts || 0} icon={AlertTriangle} tone="critical" />
        <StatCard label="Acknowledged" value={summary?.acknowledged_alerts || 0} icon={Shield} tone="warning" />
        <StatCard label="Active Blacklist" value={summary?.active_blacklist || 0} icon={ShieldBan} tone="danger" />
        <StatCard label="Events (Last 1h)" value={summary?.events_last_hour || 0} tone="info" />
      </div>

      <div className="card" style={{ marginBottom: 20 }}>
        <div className="form-grid" style={{ alignItems: 'end' }}>
          <div className="field" style={{ marginBottom: 0 }}>
            <label className="field-label">Designated Security Camera</label>
            <select
              className="select"
              value={selectedCameraId}
              onChange={(e) => setSelectedCameraId(e.target.value)}
            >
              {cameras.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.name} — {c.location} ({c.source_type})
                </option>
              ))}
            </select>
          </div>

          <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', alignItems: 'center' }}>
            {canControlSecurityCam ? (
              <>
                <button
                  type="button"
                  className="btn btn-primary"
                  disabled={!selectedCameraId || isRunning || busy}
                  onClick={handleStartSecurity}
                >
                  <Play size={15} />
                  <span>Start Security Monitoring</span>
                </button>
                <button
                  type="button"
                  className="btn btn-danger"
                  disabled={!isRunning || busy}
                  onClick={handleStopSecurity}
                >
                  <Square size={15} />
                  <span>Stop</span>
                </button>
              </>
            ) : (
              <span style={{ fontSize: 12.5, color: 'var(--text-muted)' }}>ADMIN or SECURITY role required to start/stop security camera workers.</span>
            )}
            <Badge tone={isRunning ? 'success' : 'neutral'}>
              {isRunning
                ? `RUNNING (${matchingWorker?.mode || 'security'}) · ${(matchingWorker?.fps || 0).toFixed(1)} FPS`
                : `${matchingWorker?.status || 'STOPPED'} · ${selectedCamera?.location || '—'}`}
            </Badge>
          </div>
        </div>
      </div>

      {isRunning && (
        <div className="grid-2" style={{ marginBottom: 20 }}>
          <div className="card">
            <div className="card-title">
              <span>Live Security Feed</span>
              <Badge tone="critical">Green: Student · Red: Unknown · Dark Red: Blacklisted</Badge>
            </div>
            {streamUrl ? (
              <img src={streamUrl} alt="Live security camera stream" className="stream-frame" style={{ borderColor: 'var(--danger)' }} />
            ) : (
              <LoadingBlock label="Connecting to security stream..." />
            )}
          </div>

          <div className="card">
            <div className="card-title">
              <span>Active NEW Alerts ({alerts.length})</span>
            </div>
            {alerts.length === 0 ? (
              <EmptyState title="No active NEW alerts" description="Any blacklisted or unknown detection will appear here." />
            ) : (
              <div className="table-wrap">
                <table className="table">
                  <thead>
                    <tr>
                      <th>Severity</th>
                      <th>Type</th>
                      <th>Person</th>
                      <th>Count</th>
                      <th>Last Seen</th>
                    </tr>
                  </thead>
                  <tbody>
                    {alerts.slice(0, 10).map((a) => (
                      <tr key={a.id}>
                        <td><Badge tone={severityTone(a.severity)}>{a.severity}</Badge></td>
                        <td>{a.alert_type}</td>
                        <td>{a.person_name || 'Unknown'}</td>
                        <td>{a.occurrence_count}</td>
                        <td>{formatDateTime(a.last_seen_at)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        </div>
      )}

      <div className="grid-2">
        <div className="card">
          <div className="card-title">
            <span style={{ display: 'inline-flex', alignItems: 'center', gap: 8 }}>
              <ScanFace size={17} /> Single-Image Security Scan (/security/identify)
            </span>
          </div>
          <p style={{ fontSize: 13, color: 'var(--text-muted)', marginTop: 0 }}>
            Upload a frame/photo to run the full ArcFace + pgvector SecurityVisionPipeline against the designated camera.
          </p>
          <form onSubmit={handleSecurityScan} style={{ display: 'flex', flexWrap: 'wrap', gap: 10, alignItems: 'center', marginBottom: 14 }}>
            <input
              type="file"
              accept="image/jpeg,image/png"
              onChange={(e) => setScanFile(e.target.files?.[0] || null)}
            />
            <button type="submit" className="btn btn-primary" disabled={!scanFile || scanning}>
              {scanning ? 'Scanning...' : 'Run Security Scan'}
            </button>
          </form>

          {scanResult && (
            <div>
              {scanResult.annotated_image_b64 && (
                <img
                  src={`data:image/jpeg;base64,${scanResult.annotated_image_b64}`}
                  alt="Annotated scan output"
                  style={{ width: '100%', maxHeight: 300, objectFit: 'contain', borderRadius: 8, marginBottom: 12, background: '#090d16' }}
                />
              )}
              {scanResult.faces?.length === 0 ? (
                <div style={{ fontSize: 13, color: 'var(--text-muted)' }}>No faces detected in image.</div>
              ) : (
                <div className="table-wrap">
                  <table className="table">
                    <thead>
                      <tr>
                        <th>Kind</th>
                        <th>Person</th>
                        <th>Similarity</th>
                        <th>Suspicious</th>
                      </tr>
                    </thead>
                    <tbody>
                      {scanResult.faces.map((f, idx) => (
                        <tr key={idx}>
                          <td><Badge tone={statusTone(f.kind)}>{f.kind}</Badge></td>
                          <td>{f.person_name}</td>
                          <td>{Number(f.similarity).toFixed(4)}</td>
                          <td>{f.is_suspicious ? 'Yes' : 'No'}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
              {scanResult.alerts?.length > 0 && (
                <div style={{ marginTop: 10 }}>
                  <Badge tone="critical">Generated / Updated {scanResult.alerts.length} Security Alert(s)</Badge>
                </div>
              )}
            </div>
          )}
        </div>

        <div className="card">
          <div className="card-title">
            <span>Recent Security Events ({events.length})</span>
          </div>
          {events.length === 0 ? (
            <EmptyState title="No detection events yet" />
          ) : (
            <div className="table-wrap" style={{ maxHeight: 420 }}>
              <table className="table">
                <thead>
                  <tr>
                    <th>Type</th>
                    <th>Person</th>
                    <th>Camera / Location</th>
                    <th>Score</th>
                    <th>Time</th>
                  </tr>
                </thead>
                <tbody>
                  {events.map((ev) => (
                    <tr key={ev.id}>
                      <td><Badge tone={statusTone(ev.event_type)}>{ev.event_type}</Badge></td>
                      <td>{ev.person_name || 'Unknown Person'}</td>
                      <td>{ev.camera_location || ev.camera_name || ev.camera_id?.slice(0, 8)}</td>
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
