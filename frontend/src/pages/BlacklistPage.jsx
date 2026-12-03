import React, { useCallback, useEffect, useState } from 'react'
import { Eye, Plus, RefreshCw, ShieldBan, ShieldOff } from 'lucide-react'
import { useAuth } from '../context/AuthContext'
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

export default function BlacklistPage() {
  const { isAdmin, isSecurity } = useAuth()
  const canModifyBlacklist = isAdmin || isSecurity
  const [entries, setEntries] = useState([])
  const [statusFilter, setStatusFilter] = useState('ACTIVE')
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')

  // Enroll Modal
  const [enrollOpen, setEnrollOpen] = useState(false)
  const [form, setForm] = useState({
    fullName: '',
    reason: '',
    severity: 'CRITICAL',
    category: '',
    notes: '',
  })
  const [photoFile, setPhotoFile] = useState(null)
  const [photoPreview, setPhotoPreview] = useState('')
  const [submitting, setSubmitting] = useState(false)

  // Detection History Modal
  const [historyEntry, setHistoryEntry] = useState(null)
  const [historyEvents, setHistoryEvents] = useState([])
  const [historyLoading, setHistoryLoading] = useState(false)

  const loadBlacklist = useCallback(async () => {
    setLoading(true)
    setError('')
    try {
      const data = await api.listBlacklist(statusFilter || undefined)
      setEntries(data || [])
    } catch (err) {
      setError(err.message)
    } finally {
      setLoading(false)
    }
  }, [statusFilter])

  useEffect(() => {
    loadBlacklist()
  }, [loadBlacklist])

  const handlePhotoChange = (file) => {
    setPhotoFile(file || null)
    setPhotoPreview(file ? URL.createObjectURL(file) : '')
  }

  const handleEnroll = async (e) => {
    e.preventDefault()
    if (!photoFile) {
      setError('A clear face photograph is required for blacklist enrollment.')
      return
    }
    setSubmitting(true)
    setError('')
    setNotice('')
    try {
      const created = await api.enrollBlacklist({
        fullName: form.fullName.trim(),
        reason: form.reason.trim(),
        severity: form.severity,
        category: form.category.trim() || undefined,
        notes: form.notes.trim() || undefined,
        photo: photoFile,
      })
      setNotice(
        `Enrolled '${created.full_name}' (${created.severity}) with 512-d ArcFace embedding (quality ${(created.quality_score || 0).toFixed(2)}).`,
      )
      setEnrollOpen(false)
      setForm({ fullName: '', reason: '', severity: 'CRITICAL', category: '', notes: '' })
      setPhotoFile(null)
      setPhotoPreview('')
      await loadBlacklist()
    } catch (err) {
      setError(err.message)
    } finally {
      setSubmitting(false)
    }
  }

  const handleDeactivate = async (entry) => {
    setError('')
    setNotice('')
    try {
      await api.deactivateBlacklist(entry.id)
      setNotice(`Deactivated '${entry.full_name}' and its face embeddings.`)
      await loadBlacklist()
    } catch (err) {
      setError(err.message)
    }
  }

  const openHistoryModal = async (entry) => {
    setHistoryEntry(entry)
    setHistoryEvents([])
    setHistoryLoading(true)
    try {
      const evs = await api.listSecurityEvents({ limit: 100, event_type: 'BLACKLISTED' })
      setHistoryEvents(
        (evs || []).filter(
          (e) => e.blacklist_entry_id === entry.id || e.person_name === entry.full_name,
        ),
      )
    } catch (err) {
      setError(err.message)
    } finally {
      setHistoryLoading(false)
    }
  }

  return (
    <div>
      <PageHeader
        title="Blacklist Management"
        subtitle="Manage restricted individuals, enroll face embeddings from photographs, inspect sightings, or deactivate entries."
        actions={
          <>
            <button type="button" className="btn btn-secondary" onClick={loadBlacklist}>
              <RefreshCw size={15} />
              <span>Refresh</span>
            </button>
            {canModifyBlacklist && (
              <button type="button" className="btn btn-primary" onClick={() => setEnrollOpen(true)}>
                <Plus size={15} />
                <span>Enroll Blacklist Person</span>
              </button>
            )}
          </>
        }
      />

      <Banner type="error" message={error} onClose={() => setError('')} />
      <Banner type="success" message={notice} onClose={() => setNotice('')} />

      <div className="card" style={{ marginBottom: 18 }}>
        <div className="field" style={{ maxWidth: 260, marginBottom: 0 }}>
          <label className="field-label">Filter Status</label>
          <select className="select" value={statusFilter} onChange={(e) => setStatusFilter(e.target.value)}>
            <option value="ACTIVE">ACTIVE</option>
            <option value="INACTIVE">INACTIVE</option>
            <option value="">All Entries</option>
          </select>
        </div>
      </div>

      <div className="card">
        {loading ? (
          <LoadingBlock label="Loading blacklist registry..." />
        ) : entries.length === 0 ? (
          <EmptyState
            icon={ShieldBan}
            title="No blacklist entries found"
            description="No entries match the current status filter."
          />
        ) : (
          <div className="table-wrap">
            <table className="table">
              <thead>
                <tr>
                  <th>Full Name</th>
                  <th>Severity</th>
                  <th>Category</th>
                  <th>Reason</th>
                  <th>Status</th>
                  <th>Face Embedding</th>
                  <th>Created At</th>
                  <th>Actions</th>
                </tr>
              </thead>
              <tbody>
                {entries.map((b) => (
                  <tr key={b.id}>
                    <td><strong>{b.full_name}</strong></td>
                    <td><Badge tone={severityTone(b.severity)}>{b.severity}</Badge></td>
                    <td>{b.category || '—'}</td>
                    <td>{b.reason}</td>
                    <td><Badge tone={statusTone(b.status)}>{b.status}</Badge></td>
                    <td>
                      <Badge tone={b.has_face_embedding ? 'success' : 'warning'}>
                        {b.has_face_embedding ? `Enrolled (${b.embedding_count || 1})` : 'Missing'}
                      </Badge>
                    </td>
                    <td>{formatDateTime(b.created_at)}</td>
                    <td>
                      <div style={{ display: 'flex', gap: 6 }}>
                        <button
                          type="button"
                          className="btn btn-secondary btn-sm"
                          onClick={() => openHistoryModal(b)}
                        >
                          <Eye size={13} />
                          <span>Detections</span>
                        </button>
                        {canModifyBlacklist && b.status === 'ACTIVE' && (
                          <button
                            type="button"
                            className="btn btn-danger btn-sm"
                            onClick={() => handleDeactivate(b)}
                          >
                            <ShieldOff size={13} />
                            <span>Deactivate</span>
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

      {/* Enroll Modal */}
      <Modal open={enrollOpen} title="Enroll Blacklist Person with Photo" onClose={() => setEnrollOpen(false)}>
        <form onSubmit={handleEnroll}>
          <div className="form-grid">
            <div className="field">
              <label className="field-label">Full Name *</label>
              <input
                className="input"
                value={form.fullName}
                onChange={(e) => setForm({ ...form, fullName: e.target.value })}
                required
              />
            </div>
            <div className="field">
              <label className="field-label">Severity *</label>
              <select
                className="select"
                value={form.severity}
                onChange={(e) => setForm({ ...form, severity: e.target.value })}
              >
                <option value="CRITICAL">CRITICAL</option>
                <option value="HIGH">HIGH</option>
              </select>
            </div>
          </div>

          <div className="form-grid">
            <div className="field">
              <label className="field-label">Reason *</label>
              <input
                className="input"
                value={form.reason}
                onChange={(e) => setForm({ ...form, reason: e.target.value })}
                required
              />
            </div>
            <div className="field">
              <label className="field-label">Category (Optional)</label>
              <input
                className="input"
                value={form.category}
                onChange={(e) => setForm({ ...form, category: e.target.value })}
                placeholder="e.g. INTRUDER, BANNED"
              />
            </div>
          </div>

          <div className="field">
            <label className="field-label">Notes (Optional)</label>
            <textarea
              className="textarea"
              rows={2}
              value={form.notes}
              onChange={(e) => setForm({ ...form, notes: e.target.value })}
            />
          </div>

          <div className="field">
            <label className="field-label">Clear Face Photograph (JPEG / PNG, max 5 MB) *</label>
            <input
              type="file"
              accept="image/jpeg,image/png"
              onChange={(e) => handlePhotoChange(e.target.files?.[0])}
              required
            />
          </div>

          {photoPreview && (
            <div style={{ marginBottom: 14 }}>
              <img
                src={photoPreview}
                alt="Blacklist preview"
                style={{ maxWidth: 240, borderRadius: 8, border: '1px solid var(--border-color)' }}
              />
            </div>
          )}

          <div style={{ display: 'flex', justifyContent: 'flex-end', gap: 10 }}>
            <button type="button" className="btn btn-secondary" onClick={() => setEnrollOpen(false)}>
              Cancel
            </button>
            <button type="submit" className="btn btn-primary" disabled={submitting}>
              {submitting ? 'Enrolling...' : 'Validate & Enroll'}
            </button>
          </div>
        </form>
      </Modal>

      {/* Detection History Modal */}
      <Modal
        open={Boolean(historyEntry)}
        title={historyEntry ? `Detection History — ${historyEntry.full_name}` : 'Detection History'}
        onClose={() => setHistoryEntry(null)}
      >
        {historyLoading ? (
          <LoadingBlock label="Fetching detection history..." />
        ) : historyEvents.length === 0 ? (
          <EmptyState title="No blacklist sightings recorded" description="No BLACKLISTED detection events match this entry." />
        ) : (
          <div className="table-wrap">
            <table className="table">
              <thead>
                <tr>
                  <th>Time</th>
                  <th>Camera</th>
                  <th>Location</th>
                  <th>Similarity</th>
                  <th>Track ID</th>
                </tr>
              </thead>
              <tbody>
                {historyEvents.map((ev) => (
                  <tr key={ev.id}>
                    <td>{formatDateTime(ev.occurred_at)}</td>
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
      </Modal>
    </div>
  )
}
