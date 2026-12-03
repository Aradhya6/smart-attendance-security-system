import React, { useCallback, useEffect, useState } from 'react'
import { Camera, RefreshCw } from 'lucide-react'
import { api } from '../services/api'
import {
  Badge,
  Banner,
  EmptyState,
  LoadingBlock,
  PageHeader,
  statusTone,
} from '../components/UI'

export default function CamerasPage() {
  const [cameras, setCameras] = useState([])
  const [workers, setWorkers] = useState([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')

  const loadData = useCallback(async () => {
    setLoading(true)
    setError('')
    try {
      const [cams, wrks] = await Promise.all([api.listCameras(), api.listWorkers()])
      setCameras(cams || [])
      setWorkers(wrks || [])
    } catch (err) {
      setError(err.message)
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    loadData()
  }, [loadData])

  if (loading) return <LoadingBlock label="Loading cameras and workers..." />

  return (
    <div>
      <PageHeader
        title="Camera Devices & Workers"
        subtitle="Registered camera records from PostgreSQL and live background worker telemetry."
        actions={
          <button type="button" className="btn btn-secondary" onClick={loadData}>
            <RefreshCw size={15} />
            <span>Refresh</span>
          </button>
        }
      />

      <Banner type="error" message={error} onClose={() => setError('')} />

      <div className="card" style={{ marginBottom: 20 }}>
        <div className="card-title">Registered Cameras ({cameras.length})</div>
        {cameras.length === 0 ? (
          <EmptyState icon={Camera} title="No cameras registered" />
        ) : (
          <div className="table-wrap">
            <table className="table">
              <thead>
                <tr>
                  <th>Name</th>
                  <th>Location</th>
                  <th>Source Type</th>
                  <th>Source URL / Index</th>
                  <th>Enabled</th>
                  <th>Camera Status</th>
                  <th>Active Worker</th>
                </tr>
              </thead>
              <tbody>
                {cameras.map((c) => {
                  const worker = workers.find((w) => w.camera_id === c.id)
                  return (
                    <tr key={c.id}>
                      <td><strong>{c.name}</strong></td>
                      <td>{c.location}</td>
                      <td>{c.source_type}</td>
                      <td><code>{c.source_url || '—'}</code></td>
                      <td><Badge tone={c.enabled ? 'success' : 'neutral'}>{c.enabled ? 'Enabled' : 'Disabled'}</Badge></td>
                      <td><Badge tone={statusTone(c.status)}>{c.status}</Badge></td>
                      <td>
                        {worker ? (
                          <Badge tone={statusTone(worker.status)}>
                            {worker.status} ({worker.mode || 'attendance'} · {(worker.fps || 0).toFixed(1)} FPS)
                          </Badge>
                        ) : (
                          <Badge tone="neutral">STOPPED</Badge>
                        )}
                      </td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
          </div>
        )}
      </div>

      <div className="card">
        <div className="card-title">Running Camera Workers ({workers.length})</div>
        {workers.length === 0 ? (
          <EmptyState
            icon={Camera}
            title="No camera workers currently active"
            description="Start a worker from Live Attendance or Security Monitoring."
          />
        ) : (
          <div className="table-wrap">
            <table className="table">
              <thead>
                <tr>
                  <th>Camera ID</th>
                  <th>Mode</th>
                  <th>Status</th>
                  <th>FPS</th>
                  <th>Last Error</th>
                </tr>
              </thead>
              <tbody>
                {workers.map((w) => (
                  <tr key={w.camera_id}>
                    <td><code>{w.camera_id}</code></td>
                    <td><Badge tone="info">{w.mode || 'attendance'}</Badge></td>
                    <td><Badge tone={statusTone(w.status)}>{w.status}</Badge></td>
                    <td>{(w.fps || 0).toFixed(1)}</td>
                    <td>{w.last_error || '—'}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </div>
  )
}
