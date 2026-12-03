import React, { useCallback, useEffect, useRef, useState } from 'react'
import {
  Camera,
  Check,
  Copy,
  Edit3,
  ImagePlus,
  Plus,
  Search,
  Trash2,
  UserCheck,
  Users,
} from 'lucide-react'
import { useAuth } from '../context/AuthContext'
import { api, getStreamUrl } from '../services/api'
import {
  Badge,
  Banner,
  EmptyState,
  LoadingBlock,
  Modal,
  PageHeader,
  formatDateTime,
  statusTone,
} from '../components/UI'

export default function StudentsPage() {
  const { isAdmin } = useAuth()
  const [students, setStudents] = useState([])
  const [total, setTotal] = useState(0)
  const [page, setPage] = useState(1)
  const [q, setQ] = useState('')
  const [department, setDepartment] = useState('')
  const [statusFilter, setStatusFilter] = useState('')
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')

  // Register Student Modal
  const [createOpen, setCreateOpen] = useState(false)
  const [newStu, setNewStu] = useState({
    name: '',
    email: '',
    department: '',
    year: 1,
    consent: true,
    consent_version: 'v1.0',
  })
  const [creating, setCreating] = useState(false)
  const [createdCredentials, setCreatedCredentials] = useState(null)
  const [copiedField, setCopiedField] = useState('')

  // Detail / Edit Modal
  const [selected, setSelected] = useState(null)
  const [editForm, setEditForm] = useState(null)
  const [studentAttendance, setStudentAttendance] = useState([])
  const [faceStatus, setFaceStatus] = useState(null)
  const [savingEdit, setSavingEdit] = useState(false)

  // Photo Face Enrollment Modal
  const [photoStudent, setPhotoStudent] = useState(null)
  const [photoFile, setPhotoFile] = useState(null)
  const [photoPreview, setPhotoPreview] = useState('')
  const [uploadingPhoto, setUploadingPhoto] = useState(false)

  // Webcam Face Session Modal
  const [webcamStudent, setWebcamStudent] = useState(null)
  const [targetSamples, setTargetSamples] = useState(10)
  const [faceSession, setFaceSession] = useState(null)
  const [webcamBusy, setWebcamBusy] = useState(false)
  const captureInFlightRef = useRef(false)
  const activeSessionIdRef = useRef(null)

  const loadStudents = useCallback(async () => {
    setLoading(true)
    setError('')
    try {
      const params = { page, size: 20 }
      if (q.trim()) params.q = q.trim()
      if (department.trim()) params.department = department.trim()
      if (statusFilter) params.status = statusFilter
      const res = await api.listStudents(params)
      setStudents(res.items || [])
      setTotal(res.total || 0)
    } catch (err) {
      setError(err.message)
    } finally {
      setLoading(false)
    }
  }, [page, q, department, statusFilter])

  useEffect(() => {
    loadStudents()
  }, [loadStudents])

  const openDetailModal = async (stu) => {
    setSelected(stu)
    setEditForm({
      name: stu.name,
      department: stu.department,
      year: stu.year,
      status: stu.status,
      consent: Boolean(stu.consent_given_at),
      consent_version: stu.consent_version || 'v1.0',
    })
    setStudentAttendance([])
    setFaceStatus(null)
    try {
      const [fStat, att] = await Promise.all([
        api.getFaceStatus(stu.id),
        api.listAttendance({ student_id: stu.student_id, size: 10 }),
      ])
      setFaceStatus(fStat)
      setStudentAttendance(att || [])
    } catch {
      // Non-fatal in modal
    }
  }

  const handleCreateStudent = async (e) => {
    e.preventDefault()
    setCreating(true)
    setError('')
    setNotice('')
    try {
      const created = await api.createStudent({
        name: newStu.name,
        email: newStu.email,
        department: newStu.department,
        year: Number(newStu.year),
        consent: newStu.consent,
        consent_version: newStu.consent_version,
      })
      setNotice(`Registered student ${created.name} (${created.student_id}).`)
      setCreateOpen(false)
      setCreatedCredentials(created)
      setCopiedField('')
      setNewStu({ name: '', email: '', department: '', year: 1, consent: true, consent_version: 'v1.0' })
      await loadStudents()
    } catch (err) {
      setError(err.message)
    } finally {
      setCreating(false)
    }
  }

  const handleSaveEdit = async (e) => {
    e.preventDefault()
    if (!selected || !editForm) return
    setSavingEdit(true)
    setError('')
    setNotice('')
    try {
      const updated = await api.updateStudent(selected.id, {
        ...editForm,
        year: Number(editForm.year),
      })
      setSelected(updated)
      setNotice(`Updated ${updated.name} (${updated.student_id}).`)
      await loadStudents()
    } catch (err) {
      setError(err.message)
    } finally {
      setSavingEdit(false)
    }
  }

  const handleDeactivate = async (stu) => {
    setError('')
    setNotice('')
    try {
      await api.deactivateStudent(stu.id)
      setNotice(`Student ${stu.student_id} deactivated.`)
      setSelected(null)
      await loadStudents()
    } catch (err) {
      setError(err.message)
    }
  }

  const handleDeleteBiometrics = async (stu) => {
    setError('')
    setNotice('')
    try {
      await api.deleteFaceBiometrics(stu.id)
      setNotice(`Deleted face embeddings for ${stu.name}.`)
      const fStat = await api.getFaceStatus(stu.id)
      setFaceStatus(fStat)
      await loadStudents()
    } catch (err) {
      setError(err.message)
    }
  }

  const openPhotoModal = (stu) => {
    setPhotoStudent(stu)
    setPhotoFile(null)
    setPhotoPreview('')
  }

  const handlePhotoSelect = (file) => {
    setPhotoFile(file || null)
    if (file) {
      const url = URL.createObjectURL(file)
      setPhotoPreview(url)
    } else {
      setPhotoPreview('')
    }
  }

  const handleUploadPhoto = async (e) => {
    e.preventDefault()
    if (!photoStudent || !photoFile) return
    setUploadingPhoto(true)
    setError('')
    setNotice('')
    try {
      const res = await api.uploadFacePhoto(photoStudent.id, photoFile)
      setNotice(
        `Face registered for ${photoStudent.name}: ${res.stored_count} embedding stored (quality ${(res.quality_score || 0).toFixed(2)}).`,
      )
      setPhotoStudent(null)
      await loadStudents()
    } catch (err) {
      setError(err.message)
    } finally {
      setUploadingPhoto(false)
    }
  }

  const openWebcamModal = (stu) => {
    captureInFlightRef.current = false
    activeSessionIdRef.current = null
    setWebcamStudent(stu)
    setFaceSession(null)
    setTargetSamples(10)
  }

  const startWebcamSession = async () => {
    if (!webcamStudent) return
    const clampedTarget = Math.min(50, Math.max(5, Number(targetSamples) || 10))
    setTargetSamples(clampedTarget)
    setWebcamBusy(true)
    setError('')
    try {
      const sess = await api.createFaceSession(webcamStudent.id, clampedTarget, '0')
      const ticket = await api.getStreamTicket('0')
      captureInFlightRef.current = false
      activeSessionIdRef.current = sess.session_id
      setFaceSession({
        sessionId: sess.session_id,
        targetSamples: sess.target_samples,
        currentSamples: sess.current_samples || 0,
        prompt: 'Look directly at the camera',
        streamUrl: getStreamUrl('0', ticket),
      })
    } catch (err) {
      setError(err.message)
    } finally {
      setWebcamBusy(false)
    }
  }

  const captureSample = async () => {
    if (!webcamStudent || !faceSession) return
    if (captureInFlightRef.current) return
    if (faceSession.currentSamples >= faceSession.targetSamples) return

    const sessionId = faceSession.sessionId
    captureInFlightRef.current = true
    setWebcamBusy(true)
    setError('')
    try {
      const res = await api.captureFaceSample(webcamStudent.id, sessionId)
      if (activeSessionIdRef.current !== sessionId) return
      setFaceSession((prev) => {
        if (!prev || prev.sessionId !== sessionId) return prev
        const nextCount = Math.min(res.current_samples, prev.targetSamples)
        return {
          ...prev,
          currentSamples: nextCount,
          prompt: res.pose_prompt,
          lastEvalImage: res.evaluated_image_b64 || prev.lastEvalImage,
          lastQuality: res.quality_score,
          lastFrameDims: res.frame_dimensions,
          lastCropDims: res.crop_dimensions,
        }
      })
      if (!res.accepted && res.reason && res.reason !== 'TARGET_SAMPLES_REACHED') {
        setError(
          `Sample rejected: ${res.reason}${res.quality_score != null ? ` (Laplacian: ${res.quality_score})` : ''}`,
        )
      }
    } catch (err) {
      if (activeSessionIdRef.current === sessionId) {
        setError(err.message)
      }
    } finally {
      captureInFlightRef.current = false
      setWebcamBusy(false)
    }
  }

  const commitSession = async () => {
    if (!webcamStudent || !faceSession) return
    setWebcamBusy(true)
    setError('')
    try {
      const res = await api.commitFaceSession(webcamStudent.id, faceSession.sessionId)
      activeSessionIdRef.current = null
      captureInFlightRef.current = false
      setNotice(
        `Saved ${res.stored_count} embeddings for ${webcamStudent.name} (${res.rejected_count} rejected).`,
      )
      setFaceSession(null)
      setWebcamStudent(null)
      await loadStudents()
    } catch (err) {
      setError(err.message)
    } finally {
      setWebcamBusy(false)
    }
  }

  const cancelSession = async () => {
    activeSessionIdRef.current = null
    captureInFlightRef.current = false
    if (webcamStudent && faceSession) {
      try {
        await api.cancelFaceSession(webcamStudent.id, faceSession.sessionId)
      } catch {
        // ignore cleanup error
      }
    }
    setFaceSession(null)
    setWebcamStudent(null)
  }

  const totalPages = Math.max(1, Math.ceil(total / 20))

  return (
    <div>
      <PageHeader
        title="Student Management"
        subtitle={`${total} student(s) in directory · Manage profiles, DPDP biometric consent, and ArcFace enrollment.`}
        actions={
          isAdmin && (
            <button type="button" className="btn btn-primary" onClick={() => setCreateOpen(true)}>
              <Plus size={15} />
              <span>Register Student</span>
            </button>
          )
        }
      />

      <Banner type="error" message={error} onClose={() => setError('')} />
      <Banner type="success" message={notice} onClose={() => setNotice('')} />

      <div className="card" style={{ marginBottom: 18 }}>
        <div className="form-grid" style={{ alignItems: 'end' }}>
          <div className="field" style={{ marginBottom: 0 }}>
            <label className="field-label">Search Name or ID</label>
            <div style={{ position: 'relative' }}>
              <Search size={15} style={{ position: 'absolute', left: 10, top: 10, color: 'var(--text-muted)' }} />
              <input
                className="input"
                style={{ paddingLeft: 32 }}
                placeholder="Search students..."
                value={q}
                onChange={(e) => { setQ(e.target.value); setPage(1) }}
              />
            </div>
          </div>

          <div className="field" style={{ marginBottom: 0 }}>
            <label className="field-label">Department</label>
            <input
              className="input"
              placeholder="Filter department"
              value={department}
              onChange={(e) => { setDepartment(e.target.value); setPage(1) }}
            />
          </div>

          <div className="field" style={{ marginBottom: 0 }}>
            <label className="field-label">Status</label>
            <select
              className="select"
              value={statusFilter}
              onChange={(e) => { setStatusFilter(e.target.value); setPage(1) }}
            >
              <option value="">All Statuses</option>
              <option value="ACTIVE">ACTIVE</option>
              <option value="INACTIVE">INACTIVE</option>
            </select>
          </div>
        </div>
      </div>

      <div className="card">
        {loading ? (
          <LoadingBlock label="Loading students..." />
        ) : students.length === 0 ? (
          <EmptyState
            icon={Users}
            title="No students found"
            description="Try adjusting your search filters or register a new student."
          />
        ) : (
          <>
            <div className="table-wrap">
              <table className="table">
                <thead>
                  <tr>
                    <th>Student ID</th>
                    <th>Name</th>
                    <th>Department</th>
                    <th>Year</th>
                    <th>Status</th>
                    <th>Consent</th>
                    <th>Face Enrolled</th>
                    <th>Actions</th>
                  </tr>
                </thead>
                <tbody>
                  {students.map((s) => (
                    <tr key={s.id}>
                      <td><strong>{s.student_id}</strong></td>
                      <td>{s.name}</td>
                      <td>{s.department}</td>
                      <td>{s.year}</td>
                      <td><Badge tone={statusTone(s.status)}>{s.status}</Badge></td>
                      <td>
                        <Badge tone={s.consent_given_at ? 'success' : 'warning'}>
                          {s.consent_given_at ? 'Consented' : 'Missing'}
                        </Badge>
                      </td>
                      <td>
                        <Badge tone={s.face_registered ? 'success' : 'neutral'}>
                          {s.face_registered ? `Yes (${s.sample_count})` : 'Not Enrolled'}
                        </Badge>
                      </td>
                      <td>
                        <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>
                          <button type="button" className="btn btn-secondary btn-sm" onClick={() => openDetailModal(s)}>
                            <Edit3 size={13} />
                            <span>Details</span>
                          </button>
                          {isAdmin && (
                            <>
                              <button
                                type="button"
                                className="btn btn-secondary btn-sm"
                                disabled={!s.consent_given_at || s.status !== 'ACTIVE'}
                                title={!s.consent_given_at ? 'Consent required' : 'Enroll face via photo upload'}
                                onClick={() => openPhotoModal(s)}
                              >
                                <ImagePlus size={13} />
                                <span>Photo</span>
                              </button>
                              <button
                                type="button"
                                className="btn btn-secondary btn-sm"
                                disabled={!s.consent_given_at || s.status !== 'ACTIVE'}
                                title={!s.consent_given_at ? 'Consent required' : 'Enroll face via webcam session'}
                                onClick={() => openWebcamModal(s)}
                              >
                                <Camera size={13} />
                                <span>Webcam</span>
                              </button>
                            </>
                          )}
                        </div>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>

            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginTop: 14 }}>
              <span style={{ fontSize: 12.5, color: 'var(--text-muted)' }}>
                Page {page} of {totalPages} ({total} total)
              </span>
              <div style={{ display: 'flex', gap: 8 }}>
                <button
                  type="button"
                  className="btn btn-secondary btn-sm"
                  disabled={page <= 1}
                  onClick={() => setPage((p) => Math.max(1, p - 1))}
                >
                  Previous
                </button>
                <button
                  type="button"
                  className="btn btn-secondary btn-sm"
                  disabled={page >= totalPages}
                  onClick={() => setPage((p) => p + 1)}
                >
                  Next
                </button>
              </div>
            </div>
          </>
        )}
      </div>

      {/* Register Student Modal */}
      <Modal open={createOpen} title="Register New Student" onClose={() => setCreateOpen(false)}>
        <form onSubmit={handleCreateStudent}>
          <Banner
            type="info"
            message="A unique Student Login ID (e.g., UUID26001) and temporary password will be generated automatically."
          />
          <div className="form-grid">
            <div className="field">
              <label className="field-label">Full Name *</label>
              <input
                className="input"
                value={newStu.name}
                onChange={(e) => setNewStu({ ...newStu, name: e.target.value })}
                placeholder="Student full name"
                required
              />
            </div>
            <div className="field">
              <label className="field-label">Student Email *</label>
              <input
                type="email"
                className="input"
                value={newStu.email}
                onChange={(e) => setNewStu({ ...newStu, email: e.target.value })}
                placeholder="student@campus.edu"
                required
              />
            </div>
          </div>
          <div className="form-grid">
            <div className="field">
              <label className="field-label">Department *</label>
              <input
                className="input"
                value={newStu.department}
                onChange={(e) => setNewStu({ ...newStu, department: e.target.value })}
                required
              />
            </div>
            <div className="field">
              <label className="field-label">Year of Study *</label>
              <input
                type="number"
                min={1}
                max={8}
                className="input"
                value={newStu.year}
                onChange={(e) => setNewStu({ ...newStu, year: e.target.value })}
                required
              />
            </div>
          </div>
          <div className="field">
            <label style={{ display: 'flex', alignItems: 'center', gap: 8, fontSize: 13.5, cursor: 'pointer' }}>
              <input
                type="checkbox"
                checked={newStu.consent}
                onChange={(e) => setNewStu({ ...newStu, consent: e.target.checked })}
              />
              <span>Student has granted Biometric Consent (DPDP Act compliance)</span>
            </label>
          </div>
          <div className="field">
            <label className="field-label">Consent Version</label>
            <input
              className="input"
              value={newStu.consent_version}
              onChange={(e) => setNewStu({ ...newStu, consent_version: e.target.value })}
            />
          </div>
          <div style={{ display: 'flex', justifyContent: 'flex-end', gap: 10 }}>
            <button type="button" className="btn btn-secondary" onClick={() => setCreateOpen(false)}>Cancel</button>
            <button type="submit" className="btn btn-primary" disabled={creating}>
              {creating ? 'Registering...' : 'Create Student'}
            </button>
          </div>
        </form>
      </Modal>

      {/* One-Time Student Credentials Modal */}
      <Modal
        open={Boolean(createdCredentials)}
        title="Student Account Provisioned"
        onClose={() => setCreatedCredentials(null)}
      >
        {createdCredentials && (
          <div>
            <Banner
              type="warning"
              message="Save or share these credentials now. The temporary password is shown only once and cannot be viewed again. The student will be required to change it on first login."
            />
            <div style={{ display: 'grid', gap: 12, marginBottom: 18 }}>
              <div style={{ padding: 12, borderRadius: 8, background: 'var(--bg-subtle)', border: '1px solid var(--border)' }}>
                <div style={{ fontSize: 12, color: 'var(--text-muted)', marginBottom: 4 }}>Student Name &amp; Email</div>
                <div style={{ fontWeight: 600 }}>{createdCredentials.name}</div>
                <div style={{ fontSize: 13, color: 'var(--text-secondary)' }}>{createdCredentials.email}</div>
              </div>

              <div style={{ padding: 12, borderRadius: 8, background: 'var(--bg-subtle)', border: '1px solid var(--border)', display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 10 }}>
                <div>
                  <div style={{ fontSize: 12, color: 'var(--text-muted)', marginBottom: 2 }}>Student Login ID</div>
                  <div style={{ fontSize: 18, fontWeight: 700, fontFamily: 'monospace' }}>{createdCredentials.student_id}</div>
                </div>
                <button
                  type="button"
                  className="btn btn-secondary btn-sm"
                  onClick={() => {
                    navigator.clipboard?.writeText(createdCredentials.student_id)
                    setCopiedField('id')
                  }}
                >
                  {copiedField === 'id' ? <Check size={14} /> : <Copy size={14} />}
                  {copiedField === 'id' ? 'Copied' : 'Copy ID'}
                </button>
              </div>

              <div style={{ padding: 12, borderRadius: 8, background: 'var(--bg-subtle)', border: '1px solid var(--border)', display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 10 }}>
                <div>
                  <div style={{ fontSize: 12, color: 'var(--text-muted)', marginBottom: 2 }}>Initial Temporary Password</div>
                  <div style={{ fontSize: 16, fontWeight: 700, fontFamily: 'monospace' }}>{createdCredentials.temporary_password}</div>
                </div>
                <button
                  type="button"
                  className="btn btn-secondary btn-sm"
                  onClick={() => {
                    navigator.clipboard?.writeText(createdCredentials.temporary_password)
                    setCopiedField('pw')
                  }}
                >
                  {copiedField === 'pw' ? <Check size={14} /> : <Copy size={14} />}
                  {copiedField === 'pw' ? 'Copied' : 'Copy Password'}
                </button>
              </div>
            </div>

            <div style={{ display: 'flex', justifyContent: 'flex-end' }}>
              <button type="button" className="btn btn-primary" onClick={() => setCreatedCredentials(null)}>
                Done
              </button>
            </div>
          </div>
        )}
      </Modal>

      {/* Detail / Edit Modal */}
      <Modal
        open={Boolean(selected)}
        title={selected ? `${selected.name} (${selected.student_id})` : 'Student Details'}
        onClose={() => setSelected(null)}
      >
        {selected && editForm && (
          <div>
            <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', marginBottom: 14 }}>
              <Badge tone={statusTone(selected.status)}>{selected.status}</Badge>
              <Badge tone={faceStatus?.registered ? 'success' : 'neutral'}>
                <UserCheck size={12} />
                {faceStatus?.registered ? `Enrolled (${faceStatus.sample_count} samples)` : 'No Face Embeddings'}
              </Badge>
              {faceStatus?.model_name && <Badge tone="info">{faceStatus.model_name}</Badge>}
            </div>

            <form onSubmit={handleSaveEdit}>
              <div className="form-grid">
                <div className="field">
                  <label className="field-label">Full Name</label>
                  <input
                    className="input"
                    disabled={!isAdmin}
                    value={editForm.name}
                    onChange={(e) => setEditForm({ ...editForm, name: e.target.value })}
                  />
                </div>
                <div className="field">
                  <label className="field-label">Department</label>
                  <input
                    className="input"
                    disabled={!isAdmin}
                    value={editForm.department}
                    onChange={(e) => setEditForm({ ...editForm, department: e.target.value })}
                  />
                </div>
                <div className="field">
                  <label className="field-label">Year</label>
                  <input
                    type="number"
                    min={1}
                    max={8}
                    className="input"
                    disabled={!isAdmin}
                    value={editForm.year}
                    onChange={(e) => setEditForm({ ...editForm, year: e.target.value })}
                  />
                </div>
                <div className="field">
                  <label className="field-label">Status</label>
                  <select
                    className="select"
                    disabled={!isAdmin}
                    value={editForm.status}
                    onChange={(e) => setEditForm({ ...editForm, status: e.target.value })}
                  >
                    <option value="ACTIVE">ACTIVE</option>
                    <option value="INACTIVE">INACTIVE</option>
                  </select>
                </div>
              </div>
              {isAdmin && (
                <div style={{ display: 'flex', flexWrap: 'wrap', gap: 8, marginBottom: 18 }}>
                  <button type="submit" className="btn btn-primary btn-sm" disabled={savingEdit}>
                    {savingEdit ? 'Saving...' : 'Save Changes'}
                  </button>
                  <button
                    type="button"
                    className="btn btn-secondary btn-sm"
                    onClick={() => handleDeleteBiometrics(selected)}
                  >
                    <Trash2 size={13} />
                    <span>Withdraw Face Biometrics</span>
                  </button>
                  {selected.status === 'ACTIVE' && (
                    <button
                      type="button"
                      className="btn btn-danger btn-sm"
                      onClick={() => handleDeactivate(selected)}
                    >
                      Deactivate Student
                    </button>
                  )}
                </div>
              )}
            </form>

            <h4 style={{ margin: '10px 0 8px', fontSize: 13.5 }}>Recent Attendance History</h4>
            {studentAttendance.length === 0 ? (
              <div style={{ fontSize: 12.5, color: 'var(--text-muted)' }}>No attendance records yet for this student.</div>
            ) : (
              <div className="table-wrap">
                <table className="table">
                  <thead>
                    <tr>
                      <th>Date</th>
                      <th>Session</th>
                      <th>Status</th>
                      <th>Method</th>
                      <th>Time</th>
                    </tr>
                  </thead>
                  <tbody>
                    {studentAttendance.map((a) => (
                      <tr key={a.id}>
                        <td>{a.attendance_date}</td>
                        <td>{a.session_label}</td>
                        <td><Badge tone={statusTone(a.status)}>{a.status}</Badge></td>
                        <td>{a.method}</td>
                        <td>{formatDateTime(a.marked_at)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        )}
      </Modal>

      {/* Photo Upload Face Modal */}
      <Modal
        open={Boolean(photoStudent)}
        title={photoStudent ? `Enroll Face Photo — ${photoStudent.name}` : 'Enroll Face Photo'}
        onClose={() => setPhotoStudent(null)}
      >
        <form onSubmit={handleUploadPhoto}>
          <p style={{ fontSize: 13, color: 'var(--text-muted)', marginTop: 0 }}>
            Upload a clear, well-lit JPEG or PNG photograph with a single face (max 5 MB).
            The backend generates and stores a 512-d normalized ArcFace embedding without saving the raw photo.
          </p>
          <div className="field">
            <label className="field-label">Select Face Photo</label>
            <input
              type="file"
              accept="image/jpeg,image/png"
              onChange={(e) => handlePhotoSelect(e.target.files?.[0])}
              required
            />
          </div>
          {photoPreview && (
            <div style={{ marginBottom: 14 }}>
              <img
                src={photoPreview}
                alt="Preview"
                style={{ maxWidth: 260, borderRadius: 8, border: '1px solid var(--border-color)' }}
              />
            </div>
          )}
          <div style={{ display: 'flex', justifyContent: 'flex-end', gap: 10 }}>
            <button type="button" className="btn btn-secondary" onClick={() => setPhotoStudent(null)}>
              Cancel
            </button>
            <button type="submit" className="btn btn-primary" disabled={!photoFile || uploadingPhoto}>
              {uploadingPhoto ? 'Processing...' : 'Validate & Register Face'}
            </button>
          </div>
        </form>
      </Modal>

      {/* Webcam Face Session Modal */}
      <Modal
        open={Boolean(webcamStudent)}
        title={webcamStudent ? `Webcam Face Session — ${webcamStudent.name}` : 'Webcam Enrollment'}
        onClose={cancelSession}
      >
        {webcamStudent && (
          <div>
            {!faceSession ? (
              <div>
                <p style={{ fontSize: 13, color: 'var(--text-muted)', marginTop: 0 }}>
                  Start an interactive webcam capture session on camera device 0, capture samples across poses, and commit embeddings to PostgreSQL.
                </p>
                <div className="field">
                  <label className="field-label">Target Samples (5–50)</label>
                  <input
                    type="number"
                    min={5}
                    max={50}
                    className="input"
                    value={targetSamples}
                    onChange={(e) => setTargetSamples(Number(e.target.value))}
                  />
                </div>
                <div style={{ display: 'flex', justifyContent: 'flex-end', gap: 10 }}>
                  <button type="button" className="btn btn-secondary" onClick={cancelSession}>Cancel</button>
                  <button type="button" className="btn btn-primary" disabled={webcamBusy} onClick={startWebcamSession}>
                    {webcamBusy ? 'Starting...' : 'Start Camera Session'}
                  </button>
                </div>
              </div>
            ) : (
              <div>
                <img src={faceSession.streamUrl} alt="Webcam registration preview" className="stream-frame" style={{ marginBottom: 12 }} />
                <div style={{ marginBottom: 12 }}>
                  <div style={{ fontSize: 13.5, fontWeight: 600, marginBottom: 4 }}>
                    Prompt: {faceSession.prompt}
                  </div>
                  <div style={{ fontSize: 12.5, color: 'var(--text-muted)' }}>
                    Captured {Math.min(faceSession.currentSamples, faceSession.targetSamples)} / {faceSession.targetSamples} samples
                    {faceSession.lastFrameDims && ` · Frame: ${faceSession.lastFrameDims}`}
                    {faceSession.lastCropDims && ` · Face Crop: ${faceSession.lastCropDims}`}
                    {faceSession.lastQuality != null && ` · Sharpness: ${faceSession.lastQuality}`}
                  </div>
                </div>
                {faceSession.currentSamples >= faceSession.targetSamples && (
                  <Banner
                    type="success"
                    message={`Target sample count reached (${faceSession.targetSamples} / ${faceSession.targetSamples}). Click Commit & Save Embeddings to finish.`}
                  />
                )}
                {faceSession.lastEvalImage && (
                  <div style={{ marginBottom: 12 }}>
                    <div style={{ fontSize: 12, fontWeight: 600, color: 'var(--text-muted)', marginBottom: 4 }}>
                      Last Evaluated Face Crop (Blur Check)
                    </div>
                    <img
                      src={`data:image/jpeg;base64,${faceSession.lastEvalImage}`}
                      alt="Evaluated face crop"
                      style={{ width: 150, borderRadius: 8, border: '1px solid var(--border-color)' }}
                    />
                  </div>
                )}
                <div style={{ display: 'flex', flexWrap: 'wrap', gap: 8 }}>
                  <button
                    type="button"
                    className="btn btn-secondary"
                    disabled={webcamBusy || faceSession.currentSamples >= faceSession.targetSamples}
                    onClick={captureSample}
                  >
                    {faceSession.currentSamples >= faceSession.targetSamples ? 'Target Reached' : 'Capture Sample'}
                  </button>
                  {faceSession.currentSamples >= faceSession.targetSamples && (
                    <button type="button" className="btn btn-primary" disabled={webcamBusy} onClick={commitSession}>
                      {webcamBusy ? 'Saving...' : 'Commit & Save Embeddings'}
                    </button>
                  )}
                  <button type="button" className="btn btn-danger" onClick={cancelSession}>
                    Cancel Session
                  </button>
                </div>
              </div>
            )}
          </div>
        )}
      </Modal>
    </div>
  )
}
