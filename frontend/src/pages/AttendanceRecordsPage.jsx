import React, { useCallback, useEffect, useState } from 'react'
import { ClipboardCheck, Download, Plus, RefreshCw } from 'lucide-react'
import { useAuth } from '../context/AuthContext'
import { api } from '../services/api'
import {
  Badge,
  Banner,
  EmptyState,
  LoadingBlock,
  Modal,
  PageHeader,
  StatCard,
  formatDateTime,
  statusTone,
} from '../components/UI'

export default function AttendanceRecordsPage() {
  const { isAdmin } = useAuth()
  const today = new Date().toISOString().slice(0, 10)
  const sevenDaysAgo = new Date(Date.now() - 7 * 86400000).toISOString().slice(0, 10)

  const [fromDate, setFromDate] = useState(sevenDaysAgo)
  const [toDate, setToDate] = useState(today)
  const [studentId, setStudentId] = useState('')
  const [department, setDepartment] = useState('')
  const [sessionLabel, setSessionLabel] = useState('')
  const [records, setRecords] = useState([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')

  // Manual attendance modal
  const [manualOpen, setManualOpen] = useState(false)
  const [manualSid, setManualSid] = useState('')
  const [manualReason, setManualReason] = useState('')
  const [manualDate, setManualDate] = useState(today)
  const [manualSession, setManualSession] = useState('DEFAULT')
  const [savingManual, setSavingManual] = useState(false)

  const loadRecords = useCallback(async () => {
    setLoading(true)
    setError('')
    try {
      const params = { from_date: fromDate, to_date: toDate, size: 200 }
      if (studentId.trim()) params.student_id = studentId.trim()
      if (department.trim()) params.department = department.trim()
      if (sessionLabel.trim()) params.session_label = sessionLabel.trim()
      const data = await api.listAttendance(params)
      setRecords(data || [])
    } catch (err) {
      setError(err.message)
    } finally {
      setLoading(false)
    }
  }, [fromDate, toDate, studentId, department, sessionLabel])

  useEffect(() => {
    loadRecords()
  }, [loadRecords])

  const handleManualSubmit = async (e) => {
    e.preventDefault()
    if (!manualSid.trim() || !manualReason.trim()) {
      setError('Student ID and reason are required.')
      return
    }
    setSavingManual(true)
    setError('')
    setNotice('')
    try {
      const res = await api.manualAttendance({
        student_id: manualSid.trim(),
        reason: manualReason.trim(),
        attendance_date: manualDate,
        session_label: manualSession.trim() || 'DEFAULT',
      })
      if (res.marked) {
        setNotice(`Marked ${manualSid.trim()} present for ${res.attendance_date}.`)
      } else {
        setNotice(`${manualSid.trim()} already has an attendance record for ${res.attendance_date}.`)
      }
      setManualOpen(false)
      setManualSid('')
      setManualReason('')
      await loadRecords()
    } catch (err) {
      setError(err.message)
    } finally {
      setSavingManual(false)
    }
  }

  const exportCsv = () => {
    const header = ['Student ID', 'Name', 'Date', 'Session', 'Status', 'Method', 'Similarity', 'Marked At']
    const lines = [
      header.join(','),
      ...records.map((r) => [
        `"${r.student_id}"`,
        `"${(r.full_name || '').replace(/"/g, '""')}"`,
        r.attendance_date,
        `"${r.session_label}"`,
        r.status,
        r.method,
        Number(r.similarity).toFixed(3),
        `"${r.marked_at}"`,
      ].join(',')),
    ]
    const blob = new Blob([lines.join('\n')], { type: 'text/csv;charset=utf-8;' })
    const url = URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url
    a.download = `attendance_${fromDate}_to_${toDate}.csv`
    a.click()
    URL.revokeObjectURL(url)
  }

  const uniqueStudents = new Set(records.map((r) => r.student_id)).size
  const presentCount = records.filter((r) => r.status === 'PRESENT').length
  const lateCount = records.filter((r) => r.status === 'LATE').length

  return (
    <div>
      <PageHeader
        title="Attendance Records"
        subtitle="Filter attendance history by date range, student ID, department, or session."
        actions={
          <>
            <button type="button" className="btn btn-secondary" onClick={exportCsv} disabled={records.length === 0}>
              <Download size={15} />
              <span>Export CSV</span>
            </button>
            {isAdmin && (
              <button type="button" className="btn btn-primary" onClick={() => setManualOpen(true)}>
                <Plus size={15} />
                <span>Manual Mark</span>
              </button>
            )}
          </>
        }
      />

      <Banner type="error" message={error} onClose={() => setError('')} />
      <Banner type="success" message={notice} onClose={() => setNotice('')} />

      <div className="grid-kpi">
        <StatCard label="Total Records" value={records.length} tone="info" />
        <StatCard label="Unique Students" value={uniqueStudents} tone="info" />
        <StatCard label="Present" value={presentCount} tone="success" />
        <StatCard label="Late" value={lateCount} tone="warning" />
      </div>

      <div className="card" style={{ marginBottom: 18 }}>
        <div className="form-grid" style={{ alignItems: 'end' }}>
          <div className="field" style={{ marginBottom: 0 }}>
            <label className="field-label">From Date</label>
            <input type="date" className="input" value={fromDate} onChange={(e) => setFromDate(e.target.value)} />
          </div>
          <div className="field" style={{ marginBottom: 0 }}>
            <label className="field-label">To Date</label>
            <input type="date" className="input" value={toDate} onChange={(e) => setToDate(e.target.value)} />
          </div>
          <div className="field" style={{ marginBottom: 0 }}>
            <label className="field-label">Student ID</label>
            <input
              className="input"
              placeholder="e.g. 001"
              value={studentId}
              onChange={(e) => setStudentId(e.target.value)}
            />
          </div>
          <div className="field" style={{ marginBottom: 0 }}>
            <label className="field-label">Department</label>
            <input
              className="input"
              placeholder="e.g. Computer Science"
              value={department}
              onChange={(e) => setDepartment(e.target.value)}
            />
          </div>
          <div className="field" style={{ marginBottom: 0 }}>
            <label className="field-label">Session</label>
            <input
              className="input"
              placeholder="e.g. DEFAULT"
              value={sessionLabel}
              onChange={(e) => setSessionLabel(e.target.value)}
            />
          </div>
          <div>
            <button type="button" className="btn btn-primary" onClick={loadRecords} style={{ width: '100%' }}>
              <RefreshCw size={15} />
              <span>Apply Filters</span>
            </button>
          </div>
        </div>
      </div>

      <div className="card">
        {loading ? (
          <LoadingBlock label="Fetching attendance records..." />
        ) : records.length === 0 ? (
          <EmptyState
            icon={ClipboardCheck}
            title="No attendance records found"
            description="Adjust the date range or filters to view matching attendance history."
          />
        ) : (
          <div className="table-wrap">
            <table className="table">
              <thead>
                <tr>
                  <th>Student ID</th>
                  <th>Name</th>
                  <th>Date</th>
                  <th>Session</th>
                  <th>Status</th>
                  <th>Method</th>
                  <th>Similarity</th>
                  <th>Marked At</th>
                </tr>
              </thead>
              <tbody>
                {records.map((r) => (
                  <tr key={r.id}>
                    <td><strong>{r.student_id}</strong></td>
                    <td>{r.full_name}</td>
                    <td>{r.attendance_date}</td>
                    <td>{r.session_label}</td>
                    <td><Badge tone={statusTone(r.status)}>{r.status}</Badge></td>
                    <td><Badge tone="neutral">{r.method}</Badge></td>
                    <td>{Number(r.similarity).toFixed(3)}</td>
                    <td>{formatDateTime(r.marked_at)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      <Modal open={manualOpen} title="Manual Attendance Mark" onClose={() => setManualOpen(false)}>
        <form onSubmit={handleManualSubmit}>
          <div className="field">
            <label className="field-label">Student ID *</label>
            <input
              className="input"
              value={manualSid}
              onChange={(e) => setManualSid(e.target.value)}
              placeholder="Business student ID (e.g. 001)"
              required
            />
          </div>
          <div className="form-grid">
            <div className="field">
              <label className="field-label">Attendance Date</label>
              <input
                type="date"
                className="input"
                value={manualDate}
                onChange={(e) => setManualDate(e.target.value)}
              />
            </div>
            <div className="field">
              <label className="field-label">Session Label</label>
              <input
                className="input"
                value={manualSession}
                onChange={(e) => setManualSession(e.target.value)}
              />
            </div>
          </div>
          <div className="field">
            <label className="field-label">Reason (Audited) *</label>
            <input
              className="input"
              value={manualReason}
              onChange={(e) => setManualReason(e.target.value)}
              placeholder="e.g. Camera offline during morning check-in"
              required
            />
          </div>
          <div style={{ display: 'flex', justifyContent: 'flex-end', gap: 10 }}>
            <button type="button" className="btn btn-secondary" onClick={() => setManualOpen(false)}>
              Cancel
            </button>
            <button type="submit" className="btn btn-primary" disabled={savingManual}>
              {savingManual ? 'Saving...' : 'Mark Present'}
            </button>
          </div>
        </form>
      </Modal>
    </div>
  )
}
