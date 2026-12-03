import React, { useCallback, useEffect, useState } from 'react'
import { Eye, RefreshCw, Search } from 'lucide-react'
import { api } from '../services/api'
import {
  Badge,
  Banner,
  EmptyState,
  LoadingBlock,
  PageHeader,
  formatDateTime,
  statusTone,
} from '../components/UI'

export default function DetectionEventsPage() {
  const [events, setEvents] = useState([])
  const [cameras, setCameras] = useState([])
  const [eventType, setEventType] = useState('')
  const [cameraId, setCameraId] = useState('')
  const [limit, setLimit] = useState(50)
  const [search, setSearch] = useState('')
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')

  const loadData = useCallback(async () => {
    setLoading(true)
    setError('')
    try {
      const params = { limit }
      if (eventType) params.event_type = eventType
      if (cameraId) params.camera_id = cameraId
      const [evRes, camRes] = await Promise.all([
        api.listSecurityEvents(params),
        api.listCameras(),
      ])
      setEvents(evRes || [])
      setCameras(camRes || [])
    } catch (err) {
      setError(err.message)
    } finally {
      setLoading(false)
    }
  }, [limit, eventType, cameraId])

  useEffect(() => {
    loadData()
  }, [loadData])

  const filtered = events.filter((ev) => {
    if (!search.trim()) return true
    const q = search.trim().toLowerCase()
    return (
      (ev.person_name || '').toLowerCase().includes(q) ||
      (ev.student_code || '').toLowerCase().includes(q) ||
      (ev.track_id || '').toLowerCase().includes(q) ||
      (ev.camera_location || '').toLowerCase().includes(q) ||
      (ev.camera_name || '').toLowerCase().includes(q)
    )
  })

  return (
    <div>
      <PageHeader
        title="Detection Events"
        subtitle="Audit log of raw face recognition events across cameras."
        actions={
          <button type="button" className="btn btn-secondary" onClick={loadData}>
            <RefreshCw size={15} />
            <span>Refresh</span>
          </button>
        }
      />

      <Banner type="error" message={error} onClose={() => setError('')} />

      <div className="card" style={{ marginBottom: 18 }}>
        <div className="form-grid" style={{ alignItems: 'end' }}>
          <div className="field" style={{ marginBottom: 0 }}>
            <label className="field-label">Search Person / Track / Location</label>
            <div style={{ position: 'relative' }}>
              <Search size={15} style={{ position: 'absolute', left: 10, top: 10, color: 'var(--text-muted)' }} />
              <input
                className="input"
                style={{ paddingLeft: 32 }}
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                placeholder="Filter visible events..."
              />
            </div>
          </div>

          <div className="field" style={{ marginBottom: 0 }}>
            <label className="field-label">Event Type</label>
            <select className="select" value={eventType} onChange={(e) => setEventType(e.target.value)}>
              <option value="">All Types</option>
              <option value="BLACKLISTED">BLACKLISTED</option>
              <option value="UNKNOWN">UNKNOWN</option>
              <option value="RECOGNIZED">RECOGNIZED</option>
            </select>
          </div>

          <div className="field" style={{ marginBottom: 0 }}>
            <label className="field-label">Camera</label>
            <select className="select" value={cameraId} onChange={(e) => setCameraId(e.target.value)}>
              <option value="">All Cameras</option>
              {cameras.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.name} ({c.location})
                </option>
              ))}
            </select>
          </div>

          <div className="field" style={{ marginBottom: 0 }}>
            <label className="field-label">Limit</label>
            <select className="select" value={limit} onChange={(e) => setLimit(Number(e.target.value))}>
              <option value={25}>25</option>
              <option value={50}>50</option>
              <option value={100}>100</option>
              <option value={200}>200</option>
            </select>
          </div>
        </div>
      </div>

      <div className="card">
        {loading ? (
          <LoadingBlock label="Loading detection events..." />
        ) : filtered.length === 0 ? (
          <EmptyState icon={Eye} title="No detection events found" description="No events match the current filter criteria." />
        ) : (
          <div className="table-wrap">
            <table className="table">
              <thead>
                <tr>
                  <th>Timestamp</th>
                  <th>Event Type</th>
                  <th>Person</th>
                  <th>Student Code</th>
                  <th>Camera</th>
                  <th>Location</th>
                  <th>Similarity</th>
                  <th>Track ID</th>
                </tr>
              </thead>
              <tbody>
                {filtered.map((ev) => (
                  <tr key={ev.id}>
                    <td>{formatDateTime(ev.occurred_at)}</td>
                    <td><Badge tone={statusTone(ev.event_type)}>{ev.event_type}</Badge></td>
                    <td><strong>{ev.person_name || 'Unknown Person'}</strong></td>
                    <td>{ev.student_code || '—'}</td>
                    <td>{ev.camera_name || ev.camera_id?.slice(0, 8)}</td>
                    <td>{ev.camera_location || '—'}</td>
                    <td>{ev.similarity != null ? Number(ev.similarity).toFixed(3) : '—'}</td>
                    <td>{ev.track_id || '—'}</td>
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
