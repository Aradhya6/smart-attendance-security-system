import React, { useCallback, useEffect, useState } from 'react'
import {
  ArrowLeftRight,
  Bell,
  CalendarClock,
  CalendarDays,
  Check,
  Plus,
  RefreshCw,
  Settings2,
  UserCheck,
  X,
  XCircle,
} from 'lucide-react'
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
} from '../components/UI'

const DAYS = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday']

const statusToneForChange = (s) => {
  if (s === 'APPROVED') return 'success'
  if (s === 'REJECTED' || s === 'CANCELLED') return 'danger'
  return 'warning'
}

export default function TimetablePage() {
  const { isAdmin, isFaculty, isStudent } = useAuth()
  const [entries, setEntries] = useState([])
  const [subjects, setSubjects] = useState([])
  const [facultyList, setFacultyList] = useState([])
  const [cameras, setCameras] = useState([])
  const [changes, setChanges] = useState([])
  const [notifications, setNotifications] = useState([])
  const [threshold, setThreshold] = useState({ required_percentage: 75, warning_margin: 5 })
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')

  // Modals (Admin)
  const [subjectModal, setSubjectModal] = useState(false)
  const [facultyModal, setFacultyModal] = useState(false)
  const [entryModal, setEntryModal] = useState(false)
  const [enrollModal, setEnrollModal] = useState(false)
  const [thresholdModal, setThresholdModal] = useState(false)

  // Schedule change modal (Admin & Faculty)
  const [changeModal, setChangeModal] = useState(null) // { type: 'SWAP'|'SUBSTITUTION'|'CANCELLATION'|'RESCHEDULE', entry }

  // Forms
  const [newSubj, setNewSubj] = useState({ code: '', name: '', department: 'CSE', year: 1, semester: 1, credits: 3 })
  const [newFac, setNewFac] = useState({ faculty_code: '', name: '', email: '', department: 'CSE', designation: 'Assistant Professor' })
  const [newEntry, setNewEntry] = useState({
    subject_id: '',
    faculty_id: '',
    classroom: 'LH-101',
    camera_id: '',
    department: 'CSE',
    year: 1,
    section: 'A',
    semester: 1,
    day_of_week: 0,
    lecture_number: 1,
    start_time: '09:00',
    end_time: '10:00',
  })
  const [enrollForm, setEnrollForm] = useState({ subject_id: '', department: 'CSE', year: 1, section: 'A', semester: 1 })
  const [changeForm, setChangeForm] = useState({
    lecture_date: new Date().toISOString().slice(0, 10),
    target_timetable_entry_id: '',
    target_faculty_id: '',
    proposed_date: new Date().toISOString().slice(0, 10),
    proposed_start_time: '11:00',
    proposed_end_time: '12:00',
    proposed_classroom: '',
    reason: '',
  })

  const loadAll = useCallback(async () => {
    setError('')
    try {
      const promises = [
        api.listTimetable(),
        api.listScheduleNotifications(),
        api.getAttendanceThreshold(),
      ]
      if (isAdmin || isFaculty) {
        promises.push(api.listScheduleChanges(), api.listFaculty(), api.listSubjects())
      }
      if (isAdmin) {
        promises.push(api.listCameras())
      }
      const res = await Promise.all(promises)
      setEntries(res[0] || [])
      setNotifications(res[1] || [])
      if (res[2]) setThreshold(res[2])
      if (isAdmin || isFaculty) {
        setChanges(res[3] || [])
        setFacultyList(res[4] || [])
        setSubjects(res[5] || [])
      }
      if (isAdmin) {
        setCameras(res[6] || [])
      }
    } catch (err) {
      setError(err.message)
    } finally {
      setLoading(false)
    }
  }, [isAdmin, isFaculty])

  useEffect(() => {
    loadAll()
  }, [loadAll])

  const handleCreateSubject = async (e) => {
    e.preventDefault()
    setError('')
    try {
      await api.createSubject({
        ...newSubj,
        year: Number(newSubj.year),
        semester: Number(newSubj.semester),
        credits: Number(newSubj.credits),
      })
      setNotice(`Subject ${newSubj.code.toUpperCase()} created.`)
      setSubjectModal(false)
      setNewSubj({ code: '', name: '', department: 'CSE', year: 1, semester: 1, credits: 3 })
      await loadAll()
    } catch (err) {
      setError(err.message)
    }
  }

  const handleCreateFaculty = async (e) => {
    e.preventDefault()
    setError('')
    try {
      await api.createFaculty({ ...newFac, create_user_account: true })
      setNotice(`Faculty ${newFac.name} created with portal login (${newFac.faculty_code.toUpperCase()}).`)
      setFacultyModal(false)
      setNewFac({ faculty_code: '', name: '', email: '', department: 'CSE', designation: 'Assistant Professor' })
      await loadAll()
    } catch (err) {
      setError(err.message)
    }
  }

  const handleCreateEntry = async (e) => {
    e.preventDefault()
    setError('')
    try {
      await api.createTimetableEntry({
        ...newEntry,
        camera_id: newEntry.camera_id || null,
        year: Number(newEntry.year),
        semester: Number(newEntry.semester),
        day_of_week: Number(newEntry.day_of_week),
        lecture_number: Number(newEntry.lecture_number),
      })
      setNotice('Timetable slot created.')
      setEntryModal(false)
      await loadAll()
    } catch (err) {
      setError(err.message)
    }
  }

  const handleEnrollCohort = async (e) => {
    e.preventDefault()
    setError('')
    try {
      const res = await api.enrollCohort({
        ...enrollForm,
        year: Number(enrollForm.year),
        semester: Number(enrollForm.semester),
      })
      setNotice(`Enrolled ${res.enrolled_count} student(s) in selected subject.`)
      setEnrollModal(false)
    } catch (err) {
      setError(err.message)
    }
  }

  const handleSaveThreshold = async (e) => {
    e.preventDefault()
    setError('')
    try {
      await api.updateAttendanceThreshold({
        required_percentage: Number(threshold.required_percentage),
        warning_margin: Number(threshold.warning_margin),
      })
      setNotice('Attendance threshold settings updated.')
      setThresholdModal(false)
    } catch (err) {
      setError(err.message)
    }
  }

  const handleSubmitChange = async (e) => {
    e.preventDefault()
    if (!changeModal) return
    setError('')
    try {
      const { type, entry } = changeModal
      if (type === 'SWAP') {
        await api.requestSwap({
          timetable_entry_id: entry.id,
          target_timetable_entry_id: changeForm.target_timetable_entry_id,
          lecture_date: changeForm.lecture_date,
          reason: changeForm.reason || null,
        })
      } else if (type === 'SUBSTITUTION') {
        await api.requestSubstitution({
          timetable_entry_id: entry.id,
          lecture_date: changeForm.lecture_date,
          target_faculty_id: changeForm.target_faculty_id,
          reason: changeForm.reason || null,
        })
      } else if (type === 'CANCELLATION') {
        await api.requestCancellation({
          timetable_entry_id: entry.id,
          lecture_date: changeForm.lecture_date,
          reason: changeForm.reason,
        })
      } else if (type === 'RESCHEDULE') {
        await api.requestReschedule({
          timetable_entry_id: entry.id,
          lecture_date: changeForm.lecture_date,
          proposed_date: changeForm.proposed_date,
          proposed_start_time: changeForm.proposed_start_time,
          proposed_end_time: changeForm.proposed_end_time,
          proposed_classroom: changeForm.proposed_classroom || null,
          reason: changeForm.reason || null,
        })
      }
      setNotice(`${type} request submitted.`)
      setChangeModal(null)
      await loadAll()
    } catch (err) {
      setError(err.message)
    }
  }

  const handlePeerDecision = async (id, approve) => {
    setError('')
    try {
      await api.peerRespondChange(id, { approve })
      setNotice(approve ? 'Confirmed schedule change request.' : 'Declined schedule change request.')
      await loadAll()
    } catch (err) {
      setError(err.message)
    }
  }

  const handleAdminDecision = async (id, approve) => {
    setError('')
    try {
      await api.adminDecideChange(id, { approve })
      setNotice(approve ? 'Schedule change approved and applied.' : 'Schedule change rejected.')
      await loadAll()
    } catch (err) {
      setError(err.message)
    }
  }

  const handleMarkRead = async (id) => {
    try {
      await api.markNotificationRead(id)
      setNotifications((prev) => prev.map((n) => (n.id === id ? { ...n, is_read: true } : n)))
    } catch {
      // non-fatal
    }
  }

  if (loading) return <LoadingBlock label="Loading timetable & schedules..." />

  return (
    <div>
      <PageHeader
        title={isStudent ? 'My Class Timetable' : isFaculty ? 'Faculty Timetable & Schedule Requests' : 'Timetable & Faculty Scheduling'}
        subtitle={
          isStudent
            ? 'Weekly class timetable and schedule change notifications.'
            : 'Manage subjects, faculty assignments, classroom slots, swaps, substitutions, cancellations, and reschedules.'
        }
        actions={
          <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
            {isAdmin && (
              <>
                <button type="button" className="btn btn-secondary btn-sm" onClick={() => setSubjectModal(true)}>
                  <Plus size={14} /> Subject
                </button>
                <button type="button" className="btn btn-secondary btn-sm" onClick={() => setFacultyModal(true)}>
                  <Plus size={14} /> Faculty
                </button>
                <button type="button" className="btn btn-secondary btn-sm" onClick={() => setEnrollModal(true)}>
                  <UserCheck size={14} /> Enroll Cohort
                </button>
                <button type="button" className="btn btn-secondary btn-sm" onClick={() => setThresholdModal(true)}>
                  <Settings2 size={14} /> Threshold ({threshold.required_percentage}%)
                </button>
                <button type="button" className="btn btn-primary btn-sm" onClick={() => setEntryModal(true)}>
                  <Plus size={14} /> Add Lecture Slot
                </button>
              </>
            )}
            <button type="button" className="btn btn-secondary btn-sm" onClick={loadAll}>
              <RefreshCw size={14} /> Refresh
            </button>
          </div>
        }
      />

      <Banner type="error" message={error} onClose={() => setError('')} />
      <Banner type="success" message={notice} onClose={() => setNotice('')} />

      {notifications.length > 0 && (
        <div className="card" style={{ marginBottom: 18 }}>
          <div className="card-header">
            <h3 className="card-title"><Bell size={16} style={{ marginRight: 6 }} />Schedule Notifications</h3>
            <Badge tone="info">{notifications.filter((n) => !n.is_read).length} unread</Badge>
          </div>
          <div style={{ display: 'grid', gap: 8 }}>
            {notifications.slice(0, 6).map((n) => (
              <div
                key={n.id}
                style={{
                  padding: '10px 12px',
                  borderRadius: 8,
                  border: '1px solid var(--border-color)',
                  background: n.is_read ? 'transparent' : 'var(--bg-subtle)',
                  display: 'flex',
                  justifyContent: 'space-between',
                  alignItems: 'center',
                  gap: 12,
                }}
              >
                <div>
                  <div style={{ fontWeight: 600, fontSize: 13.5 }}>{n.title}</div>
                  <div style={{ fontSize: 12.5, color: 'var(--text-secondary)' }}>{n.message}</div>
                  <div style={{ fontSize: 11.5, color: 'var(--text-muted)' }}>{formatDateTime(n.created_at)}</div>
                </div>
                {!n.is_read && (
                  <button type="button" className="btn btn-secondary btn-sm" onClick={() => handleMarkRead(n.id)}>
                    Mark Read
                  </button>
                )}
              </div>
            ))}
          </div>
        </div>
      )}

      <div className="card" style={{ marginBottom: 20 }}>
        <div className="card-header">
          <div>
            <h3 className="card-title"><CalendarDays size={16} style={{ marginRight: 6 }} />Weekly Timetable</h3>
            <span className="card-sub">
              {entries.length} scheduled teaching slot(s) · Non-teaching breaks: 11:50–12:20 (Tea Break), 13:15–14:00 (Lunch Break)
            </span>
          </div>
        </div>

        {entries.length === 0 ? (
          <EmptyState
            icon={CalendarDays}
            title="No timetable entries found"
            description={isAdmin ? 'Add subjects, faculty, and lecture slots to build the weekly timetable.' : 'No scheduled classes found for your account.'}
          />
        ) : (
          <div className="table-wrap">
            <table className="table">
              <thead>
                <tr>
                  <th>Day</th>
                  <th>Lecture</th>
                  <th>Time</th>
                  <th>Subject</th>
                  <th>Class</th>
                  <th>Faculty</th>
                  <th>Classroom</th>
                  {(isAdmin || isFaculty) && <th>Schedule Actions</th>}
                </tr>
              </thead>
              <tbody>
                {entries.map((e) => (
                  <tr key={e.id}>
                    <td><strong>{DAYS[e.day_of_week] || e.day_of_week}</strong></td>
                    <td>
                      Lecture {e.lecture_number}
                      {e.session_type && e.session_type !== 'LECTURE' && (
                        <div style={{ marginTop: 2 }}><Badge tone="info">{e.session_type}</Badge></div>
                      )}
                    </td>
                    <td>{String(e.start_time).slice(0, 5)} – {String(e.end_time).slice(0, 5)}</td>
                    <td>
                      <strong>{e.subject_name}</strong>
                      <div style={{ fontSize: 12, color: 'var(--text-muted)' }}>{e.subject_code}</div>
                    </td>
                    <td>{e.department}-{e.section} (Yr {e.year})</td>
                    <td>{e.faculty_name}</td>
                    <td>{e.classroom}</td>
                    {(isAdmin || isFaculty) && (
                      <td>
                        <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>
                          <button
                            type="button"
                            className="btn btn-secondary btn-sm"
                            onClick={() => setChangeModal({ type: 'SUBSTITUTION', entry: e })}
                          >
                            Sub
                          </button>
                          <button
                            type="button"
                            className="btn btn-secondary btn-sm"
                            onClick={() => setChangeModal({ type: 'SWAP', entry: e })}
                          >
                            <ArrowLeftRight size={12} /> Swap
                          </button>
                          <button
                            type="button"
                            className="btn btn-secondary btn-sm"
                            onClick={() => setChangeModal({ type: 'RESCHEDULE', entry: e })}
                          >
                            <CalendarClock size={12} /> Reschedule
                          </button>
                          <button
                            type="button"
                            className="btn btn-danger btn-sm"
                            onClick={() => setChangeModal({ type: 'CANCELLATION', entry: e })}
                          >
                            <XCircle size={12} /> Cancel
                          </button>
                        </div>
                      </td>
                    )}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {(isAdmin || isFaculty) && (
        <div className="card">
          <div className="card-header">
            <h3 className="card-title">Schedule Change Requests &amp; Audit History</h3>
            <span className="card-sub">{changes.length} request(s)</span>
          </div>
          {changes.length === 0 ? (
            <EmptyState
              icon={CalendarClock}
              title="No schedule change requests"
              description="Swaps, substitutions, cancellations, and reschedules will appear here."
            />
          ) : (
            <div className="table-wrap">
              <table className="table">
                <thead>
                  <tr>
                    <th>Type</th>
                    <th>Subject</th>
                    <th>Original Faculty</th>
                    <th>Target Faculty</th>
                    <th>Original Slot</th>
                    <th>Proposed Slot</th>
                    <th>Reason</th>
                    <th>Status</th>
                    <th>Actions</th>
                  </tr>
                </thead>
                <tbody>
                  {changes.map((c) => (
                    <tr key={c.id}>
                      <td><Badge tone="info">{c.request_type}</Badge></td>
                      <td>{c.subject_code}</td>
                      <td>{c.original_faculty_name || '—'}</td>
                      <td>{c.target_faculty_name || '—'}</td>
                      <td>{c.original_date} {c.original_start_time ? String(c.original_start_time).slice(0, 5) : ''}</td>
                      <td>{c.proposed_date ? `${c.proposed_date} ${c.proposed_start_time ? String(c.proposed_start_time).slice(0, 5) : ''}` : '—'}</td>
                      <td>{c.reason || c.rejection_reason || '—'}</td>
                      <td><Badge tone={statusToneForChange(c.status)}>{c.status}</Badge></td>
                      <td>
                        <div style={{ display: 'flex', gap: 6 }}>
                          {c.status === 'PENDING_PEER' && (
                            <>
                              <button type="button" className="btn btn-primary btn-sm" onClick={() => handlePeerDecision(c.id, true)}>
                                <Check size={12} /> Confirm
                              </button>
                              <button type="button" className="btn btn-danger btn-sm" onClick={() => handlePeerDecision(c.id, false)}>
                                <X size={12} /> Decline
                              </button>
                            </>
                          )}
                          {isAdmin && c.status === 'PENDING_ADMIN' && (
                            <>
                              <button type="button" className="btn btn-primary btn-sm" onClick={() => handleAdminDecision(c.id, true)}>
                                <Check size={12} /> Approve
                              </button>
                              <button type="button" className="btn btn-danger btn-sm" onClick={() => handleAdminDecision(c.id, false)}>
                                <X size={12} /> Reject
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
          )}
        </div>
      )}

      {/* Create Subject Modal */}
      <Modal open={subjectModal} title="Add Subject" onClose={() => setSubjectModal(false)}>
        <form onSubmit={handleCreateSubject}>
          <div className="form-grid">
            <div className="field">
              <label className="field-label">Subject Code *</label>
              <input className="input" value={newSubj.code} onChange={(e) => setNewSubj({ ...newSubj, code: e.target.value })} placeholder="e.g. DBMS" required />
            </div>
            <div className="field">
              <label className="field-label">Subject Name *</label>
              <input className="input" value={newSubj.name} onChange={(e) => setNewSubj({ ...newSubj, name: e.target.value })} placeholder="Database Management Systems" required />
            </div>
          </div>
          <div className="form-grid">
            <div className="field">
              <label className="field-label">Department *</label>
              <input className="input" value={newSubj.department} onChange={(e) => setNewSubj({ ...newSubj, department: e.target.value })} required />
            </div>
            <div className="field">
              <label className="field-label">Year *</label>
              <input type="number" min={1} max={8} className="input" value={newSubj.year} onChange={(e) => setNewSubj({ ...newSubj, year: e.target.value })} required />
            </div>
            <div className="field">
              <label className="field-label">Semester *</label>
              <input type="number" min={1} max={16} className="input" value={newSubj.semester} onChange={(e) => setNewSubj({ ...newSubj, semester: e.target.value })} required />
            </div>
          </div>
          <div style={{ display: 'flex', justifyContent: 'flex-end', gap: 10 }}>
            <button type="button" className="btn btn-secondary" onClick={() => setSubjectModal(false)}>Cancel</button>
            <button type="submit" className="btn btn-primary">Create Subject</button>
          </div>
        </form>
      </Modal>

      {/* Create Faculty Modal */}
      <Modal open={facultyModal} title="Add Faculty Member" onClose={() => setFacultyModal(false)}>
        <form onSubmit={handleCreateFaculty}>
          <div className="form-grid">
            <div className="field">
              <label className="field-label">Faculty Code *</label>
              <input className="input" value={newFac.faculty_code} onChange={(e) => setNewFac({ ...newFac, faculty_code: e.target.value })} placeholder="e.g. FAC001" required />
            </div>
            <div className="field">
              <label className="field-label">Full Name *</label>
              <input className="input" value={newFac.name} onChange={(e) => setNewFac({ ...newFac, name: e.target.value })} required />
            </div>
          </div>
          <div className="form-grid">
            <div className="field">
              <label className="field-label">Email *</label>
              <input type="email" className="input" value={newFac.email} onChange={(e) => setNewFac({ ...newFac, email: e.target.value })} required />
            </div>
            <div className="field">
              <label className="field-label">Department *</label>
              <input className="input" value={newFac.department} onChange={(e) => setNewFac({ ...newFac, department: e.target.value })} required />
            </div>
          </div>
          <div style={{ display: 'flex', justifyContent: 'flex-end', gap: 10 }}>
            <button type="button" className="btn btn-secondary" onClick={() => setFacultyModal(false)}>Cancel</button>
            <button type="submit" className="btn btn-primary">Create Faculty</button>
          </div>
        </form>
      </Modal>

      {/* Create Timetable Entry Modal */}
      <Modal open={entryModal} title="Add Lecture Slot" onClose={() => setEntryModal(false)}>
        <form onSubmit={handleCreateEntry}>
          <div className="form-grid">
            <div className="field">
              <label className="field-label">Subject *</label>
              <select className="select" value={newEntry.subject_id} onChange={(e) => setNewEntry({ ...newEntry, subject_id: e.target.value })} required>
                <option value="">Select subject</option>
                {subjects.map((s) => <option key={s.id} value={s.id}>{s.code} — {s.name}</option>)}
              </select>
            </div>
            <div className="field">
              <label className="field-label">Faculty *</label>
              <select className="select" value={newEntry.faculty_id} onChange={(e) => setNewEntry({ ...newEntry, faculty_id: e.target.value })} required>
                <option value="">Select faculty</option>
                {facultyList.map((f) => <option key={f.id} value={f.id}>{f.name} ({f.faculty_code})</option>)}
              </select>
            </div>
          </div>
          <div className="form-grid">
            <div className="field">
              <label className="field-label">Classroom *</label>
              <input className="input" value={newEntry.classroom} onChange={(e) => setNewEntry({ ...newEntry, classroom: e.target.value })} required />
            </div>
            <div className="field">
              <label className="field-label">Classroom Camera</label>
              <select className="select" value={newEntry.camera_id} onChange={(e) => setNewEntry({ ...newEntry, camera_id: e.target.value })}>
                <option value="">Any / Unbound</option>
                {cameras.map((c) => <option key={c.id} value={c.id}>{c.name} ({c.location})</option>)}
              </select>
            </div>
          </div>
          <div className="form-grid">
            <div className="field">
              <label className="field-label">Department *</label>
              <input className="input" value={newEntry.department} onChange={(e) => setNewEntry({ ...newEntry, department: e.target.value })} required />
            </div>
            <div className="field">
              <label className="field-label">Year *</label>
              <input type="number" min={1} max={8} className="input" value={newEntry.year} onChange={(e) => setNewEntry({ ...newEntry, year: e.target.value })} required />
            </div>
            <div className="field">
              <label className="field-label">Section *</label>
              <input className="input" value={newEntry.section} onChange={(e) => setNewEntry({ ...newEntry, section: e.target.value })} required />
            </div>
          </div>
          <div className="form-grid">
            <div className="field">
              <label className="field-label">Day *</label>
              <select className="select" value={newEntry.day_of_week} onChange={(e) => setNewEntry({ ...newEntry, day_of_week: e.target.value })}>
                {DAYS.map((d, i) => <option key={d} value={i}>{d}</option>)}
              </select>
            </div>
            <div className="field">
              <label className="field-label">Lecture # *</label>
              <input type="number" min={1} max={12} className="input" value={newEntry.lecture_number} onChange={(e) => setNewEntry({ ...newEntry, lecture_number: e.target.value })} required />
            </div>
            <div className="field">
              <label className="field-label">Start Time *</label>
              <input type="time" className="input" value={newEntry.start_time} onChange={(e) => setNewEntry({ ...newEntry, start_time: e.target.value })} required />
            </div>
            <div className="field">
              <label className="field-label">End Time *</label>
              <input type="time" className="input" value={newEntry.end_time} onChange={(e) => setNewEntry({ ...newEntry, end_time: e.target.value })} required />
            </div>
          </div>
          <div style={{ display: 'flex', justifyContent: 'flex-end', gap: 10 }}>
            <button type="button" className="btn btn-secondary" onClick={() => setEntryModal(false)}>Cancel</button>
            <button type="submit" className="btn btn-primary">Add Slot</button>
          </div>
        </form>
      </Modal>

      {/* Enroll Cohort Modal */}
      <Modal open={enrollModal} title="Enroll Class Cohort in Subject" onClose={() => setEnrollModal(false)}>
        <form onSubmit={handleEnrollCohort}>
          <div className="field">
            <label className="field-label">Subject *</label>
            <select className="select" value={enrollForm.subject_id} onChange={(e) => setEnrollForm({ ...enrollForm, subject_id: e.target.value })} required>
              <option value="">Select subject</option>
              {subjects.map((s) => <option key={s.id} value={s.id}>{s.code} — {s.name}</option>)}
            </select>
          </div>
          <div className="form-grid">
            <div className="field">
              <label className="field-label">Department *</label>
              <input className="input" value={enrollForm.department} onChange={(e) => setEnrollForm({ ...enrollForm, department: e.target.value })} required />
            </div>
            <div className="field">
              <label className="field-label">Year *</label>
              <input type="number" min={1} max={8} className="input" value={enrollForm.year} onChange={(e) => setEnrollForm({ ...enrollForm, year: e.target.value })} required />
            </div>
            <div className="field">
              <label className="field-label">Section *</label>
              <input className="input" value={enrollForm.section} onChange={(e) => setEnrollForm({ ...enrollForm, section: e.target.value })} required />
            </div>
          </div>
          <div style={{ display: 'flex', justifyContent: 'flex-end', gap: 10 }}>
            <button type="button" className="btn btn-secondary" onClick={() => setEnrollModal(false)}>Cancel</button>
            <button type="submit" className="btn btn-primary">Enroll Students</button>
          </div>
        </form>
      </Modal>

      {/* Threshold Settings Modal */}
      <Modal open={thresholdModal} title="Attendance Threshold Settings" onClose={() => setThresholdModal(false)}>
        <form onSubmit={handleSaveThreshold}>
          <div className="form-grid">
            <div className="field">
              <label className="field-label">Required Attendance (%) *</label>
              <input type="number" step="0.5" min={1} max={100} className="input" value={threshold.required_percentage} onChange={(e) => setThreshold({ ...threshold, required_percentage: e.target.value })} required />
            </div>
            <div className="field">
              <label className="field-label">Amber Warning Margin (%) *</label>
              <input type="number" step="0.5" min={0} max={30} className="input" value={threshold.warning_margin} onChange={(e) => setThreshold({ ...threshold, warning_margin: e.target.value })} required />
            </div>
          </div>
          <div style={{ display: 'flex', justifyContent: 'flex-end', gap: 10 }}>
            <button type="button" className="btn btn-secondary" onClick={() => setThresholdModal(false)}>Cancel</button>
            <button type="submit" className="btn btn-primary">Save Settings</button>
          </div>
        </form>
      </Modal>

      {/* Schedule Change Modal */}
      <Modal
        open={Boolean(changeModal)}
        title={changeModal ? `${changeModal.type}: ${changeModal.entry.subject_code}` : 'Schedule Change'}
        onClose={() => setChangeModal(null)}
      >
        {changeModal && (
          <form onSubmit={handleSubmitChange}>
            <div className="field">
              <label className="field-label">Lecture Date *</label>
              <input type="date" className="input" value={changeForm.lecture_date} onChange={(e) => setChangeForm({ ...changeForm, lecture_date: e.target.value })} required />
            </div>

            {changeModal.type === 'SUBSTITUTION' && (
              <div className="field">
                <label className="field-label">Replacement Faculty *</label>
                <select className="select" value={changeForm.target_faculty_id} onChange={(e) => setChangeForm({ ...changeForm, target_faculty_id: e.target.value })} required>
                  <option value="">Select replacement faculty</option>
                  {facultyList.filter((f) => f.id !== changeModal.entry.faculty_id).map((f) => (
                    <option key={f.id} value={f.id}>{f.name} ({f.department})</option>
                  ))}
                </select>
              </div>
            )}

            {changeModal.type === 'SWAP' && (
              <div className="field">
                <label className="field-label">Swap With Lecture Slot *</label>
                <select className="select" value={changeForm.target_timetable_entry_id} onChange={(e) => setChangeForm({ ...changeForm, target_timetable_entry_id: e.target.value })} required>
                  <option value="">Select target slot</option>
                  {entries.filter((x) => x.id !== changeModal.entry.id && x.faculty_id !== changeModal.entry.faculty_id).map((x) => (
                    <option key={x.id} value={x.id}>
                      {DAYS[x.day_of_week]} {String(x.start_time).slice(0, 5)} — {x.subject_code} ({x.faculty_name})
                    </option>
                  ))}
                </select>
              </div>
            )}

            {changeModal.type === 'RESCHEDULE' && (
              <div className="form-grid">
                <div className="field">
                  <label className="field-label">New Date *</label>
                  <input type="date" className="input" value={changeForm.proposed_date} onChange={(e) => setChangeForm({ ...changeForm, proposed_date: e.target.value })} required />
                </div>
                <div className="field">
                  <label className="field-label">New Start *</label>
                  <input type="time" className="input" value={changeForm.proposed_start_time} onChange={(e) => setChangeForm({ ...changeForm, proposed_start_time: e.target.value })} required />
                </div>
                <div className="field">
                  <label className="field-label">New End *</label>
                  <input type="time" className="input" value={changeForm.proposed_end_time} onChange={(e) => setChangeForm({ ...changeForm, proposed_end_time: e.target.value })} required />
                </div>
                <div className="field">
                  <label className="field-label">Classroom (optional)</label>
                  <input className="input" value={changeForm.proposed_classroom} onChange={(e) => setChangeForm({ ...changeForm, proposed_classroom: e.target.value })} placeholder={changeModal.entry.classroom} />
                </div>
              </div>
            )}

            <div className="field">
              <label className="field-label">Reason {changeModal.type === 'CANCELLATION' ? '*' : '(optional)'}</label>
              <input
                className="input"
                value={changeForm.reason}
                onChange={(e) => setChangeForm({ ...changeForm, reason: e.target.value })}
                required={changeModal.type === 'CANCELLATION'}
                placeholder="Provide reason for schedule change"
              />
            </div>

            <div style={{ display: 'flex', justifyContent: 'flex-end', gap: 10 }}>
              <button type="button" className="btn btn-secondary" onClick={() => setChangeModal(null)}>Cancel</button>
              <button type="submit" className="btn btn-primary">Submit Request</button>
            </div>
          </form>
        )}
      </Modal>
    </div>
  )
}
