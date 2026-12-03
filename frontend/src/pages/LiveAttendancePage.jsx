import React, { useCallback, useEffect, useState } from 'react'
import { Play, RefreshCw, ScanFace, Square, Video } from 'lucide-react'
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
  statusTone,
} from '../components/UI'

export default function LiveAttendancePage() {
  const { isAdmin } = useAuth()
  const [cameras, setCameras] = useState([])
  const [workers, setWorkers] = useState([])
  const [selectedCameraId, setSelectedCameraId] = useState('')
  const [activeLecture, setActiveLecture] = useState(null)
  const [manualFallback, setManualFallback] = useState(false)
  const [sessionLabel, setSessionLabel] = useState('')
  const [streamUrl, setStreamUrl] = useState('')
  const [records, setRecords] = useState([])
  const [activeStudents, setActiveStudents] = useState([])
  const [loading, setLoading] = useState(true)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')

  // Single-image identify tester
  const [scanFile, setScanFile] = useState(null)
  const [scanResult, setScanResult] = useState(null)
  const [scanning, setScanning] = useState(false)

  const today = new Date().toISOString().slice(0, 10)

  const loadState = useCallback(async () => {
    try {
      const [camList, workerList, stuList, activeLec] = await Promise.all([
        api.listCameras(),
        api.listWorkers(),
        api.listStudents({ status: 'ACTIVE', size: 100 }),
        api.getActiveLecture(selectedCameraId || undefined).catch(() => null),
      ])
      setCameras(camList || [])
      setWorkers(workerList || [])
      setActiveStudents(stuList?.items || [])
      setActiveLecture(activeLec || null)
      if (activeLec?.session_label && !manualFallback) {
        setSessionLabel(activeLec.session_label)
      }

      setSelectedCameraId((prev) => {
        if (prev && camList.some((c) => c.id === prev)) return prev
        const webcam = camList.find((c) => /laptop|webcam/i.test(c.name))
        return webcam?.id || camList[0]?.id || ''
      })
    } catch (err) {
      setError(err.message)
    } finally {
      setLoading(false)
    }
  }, [])

  const loadSessionAttendance = useCallback(async () => {
    const labelToQuery = activeLecture?.session_label || (manualFallback ? sessionLabel : '')
    if (!labelToQuery) {
      setRecords([])
      return
    }
    try {
      const data = await api.listAttendance({
        session_label: labelToQuery,
        from_date: today,
        to_date: today,
        size: 200,
      })
      setRecords(data || [])
    } catch (err) {
      setError(err.message)
    }
  }, [activeLecture, manualFallback, sessionLabel, today])

  useEffect(() => {
    loadState()
  }, [loadState])

  useEffect(() => {
    loadSessionAttendance()
  }, [loadSessionAttendance])

  const matchingWorker = workers.find((w) => w.camera_id === selectedCameraId)
  const isRunning = matchingWorker?.status === 'RUNNING'

  // Request a fresh single-use MJPEG ticket whenever worker enters RUNNING
  useEffect(() => {
    let active = true
    if (isRunning && selectedCameraId) {
      api.getStreamTicket(selectedCameraId)
        .then((ticket) => {
          if (active) setStreamUrl(getStreamUrl(selectedCameraId, ticket))
        })
        .catch((err) => {
          if (active) setError(`Stream ticket error: ${err.message}`)
        })
    } else {
      setStreamUrl('')
    }
    return () => { active = false }
  }, [isRunning, selectedCameraId])

  // Poll attendance while worker is running
  useEffect(() => {
    if (!isRunning) return undefined
    const id = setInterval(() => {
      loadSessionAttendance()
      api.listWorkers().then(setWorkers).catch(() => {})
    }, 5000)
    return () => clearInterval(id)
  }, [isRunning, loadSessionAttendance])

  const handleStart = async () => {
    if (!selectedCameraId) return
    const effectiveLabel = activeLecture?.session_label || (manualFallback ? sessionLabel.trim() : '')
    if (!activeLecture && !effectiveLabel) {
      setError('No active timetable lecture found. Attendance cannot start outside scheduled lecture hours unless manual fallback is enabled.')
      return
    }
    setBusy(true)
    setError('')
    setNotice('')
    try {
      const res = await api.startWorker(selectedCameraId, {
        sessionLabel: effectiveLabel,
        mode: 'attendance',
        requireTimetable: !manualFallback,
      })
      setNotice(`Attendance worker ${res.status} (${effectiveLabel}).`)
      await loadState()
      await loadSessionAttendance()
    } catch (err) {
      setError(err.message)
    } finally {
      setBusy(false)
    }
  }

  const handleStop = async () => {
    if (!selectedCameraId) return
    setBusy(true)
    setError('')
    setNotice('')
    try {
      const res = await api.stopWorker(selectedCameraId)
      setNotice(`Attendance worker ${res.status}.`)
      setStreamUrl('')
      await loadState()
      await loadSessionAttendance()
    } catch (err) {
      setError(err.message)
    } finally {
      setBusy(false)
    }
  }

  const handleIdentifyImage = async (e) => {
    e.preventDefault()
    if (!scanFile) return
    setScanning(true)
    setError('')
    try {
      const res = await api.identifyAttendanceImage(scanFile)
      setScanResult(res)
    } catch (err) {
      setError(err.message)
    } finally {
      setScanning(false)
    }
  }

  if (loading) return <LoadingBlock label="Loading live attendance controls..." />

  const selectedCamera = cameras.find((c) => c.id === selectedCameraId)
  const presentIds = new Set(records.map((r) => r.student_id))
  const unmarked = activeStudents.filter((s) => !presentIds.has(s.student_id))

  return (
    <div>
      <PageHeader
        title="Live Attendance Recognition"
        subtitle="Start the attendance camera worker to stream annotated frames and mark verified students automatically."
        actions={
          <button
            type="button"
            className="btn btn-secondary"
            onClick={() => { loadState(); loadSessionAttendance() }}
          >
            <RefreshCw size={15} />
            <span>Refresh</span>
          </button>
        }
      />

      <Banner type="error" message={error} onClose={() => setError('')} />
      <Banner type="success" message={notice} onClose={() => setNotice('')} />

      {!isAdmin && (
        <Banner
          type="info"
          message="OPERATOR mode: you can view live attendance streams and records. Only ADMIN users can start or stop camera workers."
        />
      )}

      <div className="card" style={{ marginBottom: 20 }}>
        <div className="form-grid" style={{ alignItems: 'end' }}>
          <div className="field" style={{ marginBottom: 0 }}>
            <label className="field-label">Camera Device</label>
            <select
              className="select"
              value={selectedCameraId}
              onChange={(e) => setSelectedCameraId(e.target.value)}
            >
              {cameras.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.name} ({c.location} — {c.source_type})
                </option>
              ))}
            </select>
          </div>

          <div className="field" style={{ marginBottom: 0 }}>
            <label className="field-label">Active Timetable Session</label>
            {activeLecture ? (
              <div style={{ padding: '8px 12px', borderRadius: 8, background: 'var(--bg-subtle)', border: '1px solid var(--border)' }}>
                <div style={{ fontWeight: 700, fontSize: 13.5 }}>
                  {activeLecture.subject_name} ({activeLecture.subject_code})
                </div>
                <div style={{ fontSize: 12, color: 'var(--text-secondary)', marginTop: 2 }}>
                  {activeLecture.department}-{activeLecture.section} (Year {activeLecture.year}) · {activeLecture.actual_faculty_name}
                  {activeLecture.actual_faculty_id !== activeLecture.original_faculty_id && ` (Sub for ${activeLecture.original_faculty_name})`}
                </div>
                <div style={{ fontSize: 12, color: 'var(--text-muted)', marginTop: 2 }}>
                  {activeLecture.classroom} · {activeLecture.lecture_date} · {String(activeLecture.start_time).slice(0, 5)}–{String(activeLecture.end_time).slice(0, 5)}
                </div>
                <div style={{ fontSize: 11.5, fontFamily: 'monospace', color: 'var(--primary)', marginTop: 4 }}>
                  {activeLecture.session_label}
                </div>
              </div>
            ) : (
              <div>
                <div style={{ fontSize: 12.5, color: 'var(--warning)', marginBottom: 6 }}>
                  No active scheduled lecture at this time.
                </div>
                {isAdmin && (
                  <label style={{ display: 'flex', alignItems: 'center', gap: 6, fontSize: 12, marginBottom: 6, cursor: 'pointer' }}>
                    <input
                      type="checkbox"
                      checked={manualFallback}
                      onChange={(e) => setManualFallback(e.target.checked)}
                      disabled={isRunning}
                    />
                    <span>Authorized Manual Session Fallback</span>
                  </label>
                )}
                {manualFallback && (
                  <input
                    className="input"
                    value={sessionLabel}
                    onChange={(e) => setSessionLabel(e.target.value)}
                    placeholder="Manual session label"
                    disabled={isRunning}
                  />
                )}
              </div>
            )}
          </div>

          <div style={{ display: 'flex', gap: 8, alignItems: 'center' }}>
            {isAdmin && (
              <>
                <button
                  type="button"
                  className="btn btn-primary"
                  disabled={!selectedCameraId || isRunning || busy}
                  onClick={handleStart}
                >
                  <Play size={15} />
                  <span>Start Attendance</span>
                </button>
                <button
                  type="button"
                  className="btn btn-danger"
                  disabled={!isRunning || busy}
                  onClick={handleStop}
                >
                  <Square size={15} />
                  <span>Stop</span>
                </button>
              </>
            )}
            <Badge tone={isRunning ? 'success' : 'neutral'}>
              {isRunning
                ? `RUNNING (${matchingWorker?.mode || 'attendance'}) · ${(matchingWorker?.fps || 0).toFixed(1)} FPS`
                : `${matchingWorker?.status || 'STOPPED'} · ${selectedCamera?.name || 'No Camera'}`}
            </Badge>
          </div>
        </div>
      </div>

      {isRunning ? (
        <div className="grid-2">
          <div className="card">
            <div className="card-title">
              <span>Live MJPEG Stream</span>
              <Badge tone="success">Green: Confirmed Student · Red: Unknown</Badge>
            </div>
            {streamUrl ? (
              <img src={streamUrl} alt="Live attendance stream" className="stream-frame" />
            ) : (
              <LoadingBlock label="Connecting to camera stream..." />
            )}
          </div>

          <div className="card">
            <div className="card-title">
              <span>Session Attendance ({records.length})</span>
              <Badge tone="info">{sessionLabel || 'DEFAULT'}</Badge>
            </div>
            {records.length === 0 ? (
              <EmptyState icon={Video} title="Waiting for detections" description="Confirmed students will appear here automatically." />
            ) : (
              <div className="table-wrap">
                <table className="table">
                  <thead>
                    <tr>
                      <th>ID</th>
                      <th>Name</th>
                      <th>Status</th>
                      <th>Score</th>
                      <th>Time</th>
                    </tr>
                  </thead>
                  <tbody>
                    {records.map((r) => (
                      <tr key={r.id}>
                        <td><strong>{r.student_id}</strong></td>
                        <td>{r.full_name}</td>
                        <td><Badge tone={statusTone(r.status)}>{r.status}</Badge></td>
                        <td>{Number(r.similarity).toFixed(2)}</td>
                        <td>{formatDateTime(r.marked_at)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        </div>
      ) : (
        <div className="grid-2">
          <div className="card">
            <div className="card-title">
              <span>Session Summary ({sessionLabel || 'DEFAULT'})</span>
              <Badge tone="neutral">{today}</Badge>
            </div>
            <div className="grid-2" style={{ marginBottom: 14 }}>
              <StatCard label="Marked Present / Late" value={records.length} tone="success" />
              <StatCard label="Active Students" value={activeStudents.length} tone="info" />
            </div>
            {records.length === 0 ? (
              <EmptyState title="No marks for this session today" />
            ) : (
              <div className="table-wrap">
                <table className="table">
                  <thead>
                    <tr>
                      <th>Student ID</th>
                      <th>Name</th>
                      <th>Status</th>
                      <th>Similarity</th>
                      <th>Time</th>
                    </tr>
                  </thead>
                  <tbody>
                    {records.map((r) => (
                      <tr key={r.id}>
                        <td><strong>{r.student_id}</strong></td>
                        <td>{r.full_name}</td>
                        <td><Badge tone={statusTone(r.status)}>{r.status}</Badge></td>
                        <td>{Number(r.similarity).toFixed(3)}</td>
                        <td>{formatDateTime(r.marked_at)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>

          <div className="card">
            <div className="card-title">
              <span>Unmarked Active Students ({unmarked.length})</span>
            </div>
            {unmarked.length === 0 ? (
              <EmptyState title="All active students accounted for" />
            ) : (
              <div className="table-wrap" style={{ maxHeight: 340 }}>
                <table className="table">
                  <thead>
                    <tr>
                      <th>Student ID</th>
                      <th>Name</th>
                      <th>Department</th>
                      <th>Year</th>
                    </tr>
                  </thead>
                  <tbody>
                    {unmarked.map((s) => (
                      <tr key={s.id}>
                        <td><strong>{s.student_id}</strong></td>
                        <td>{s.name}</td>
                        <td>{s.department}</td>
                        <td>{s.year}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        </div>
      )}

      {isAdmin && (
        <div className="card" style={{ marginTop: 18 }}>
          <div className="card-title">
            <span style={{ display: 'inline-flex', alignItems: 'center', gap: 8 }}>
              <ScanFace size={17} /> Single-Image Recognition Test (/recognition/identify)
            </span>
          </div>
          <form onSubmit={handleIdentifyImage} style={{ display: 'flex', flexWrap: 'wrap', gap: 10, alignItems: 'center' }}>
            <input
              type="file"
              accept="image/jpeg,image/png"
              onChange={(e) => setScanFile(e.target.files?.[0] || null)}
            />
            <button type="submit" className="btn btn-secondary" disabled={!scanFile || scanning}>
              {scanning ? 'Identifying...' : 'Identify Faces'}
            </button>
          </form>
          {scanResult && (
            <div style={{ marginTop: 14 }}>
              {scanResult.faces?.length === 0 ? (
                <div style={{ fontSize: 13, color: 'var(--text-muted)' }}>No faces detected in uploaded image.</div>
              ) : (
                <div className="table-wrap">
                  <table className="table">
                    <thead>
                      <tr>
                        <th>Kind</th>
                        <th>Student ID</th>
                        <th>Name</th>
                        <th>Similarity</th>
                        <th>BBox</th>
                      </tr>
                    </thead>
                    <tbody>
                      {scanResult.faces.map((f, idx) => (
                        <tr key={idx}>
                          <td><Badge tone={statusTone(f.kind)}>{f.kind}</Badge></td>
                          <td>{f.student_id || '—'}</td>
                          <td>{f.name || 'Unknown'}</td>
                          <td>{Number(f.similarity).toFixed(4)}</td>
                          <td>{JSON.stringify(f.bbox)}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </div>
          )}
        </div>
      )}
    </div>
  )
}
