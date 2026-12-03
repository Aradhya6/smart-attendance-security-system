import React, { useCallback, useEffect, useState } from 'react'
import {
  CheckCircle2,
  ClipboardList,
  Clock,
  Download,
  GraduationCap,
  RefreshCw,
  UserCheck,
} from 'lucide-react'
import { Cell, Pie, PieChart, ResponsiveContainer, Tooltip } from 'recharts'
import { api } from '../services/api'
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

export default function StudentDashboardPage() {
  const [profile, setProfile] = useState(null)
  const [records, setRecords] = useState([])
  const [fromDate, setFromDate] = useState('')
  const [toDate, setToDate] = useState('')
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')

  const loadData = useCallback(async () => {
    setError('')
    try {
      const params = { size: 100 }
      if (fromDate) params.from_date = fromDate
      if (toDate) params.to_date = toDate
      const [prof, att] = await Promise.all([
        api.getMyStudentProfile(),
        api.getMyAttendance(params),
      ])
      setProfile(prof)
      setRecords(att || [])
    } catch (err) {
      setError(err.message)
    } finally {
      setLoading(false)
    }
  }, [fromDate, toDate])

  useEffect(() => {
    loadData()
  }, [loadData])

  const exportCsv = () => {
    const header = ['Date', 'Session', 'Status', 'Method', 'Similarity', 'Marked At']
    const lines = [
      header.join(','),
      ...records.map((r) => [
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
    a.download = `my_attendance_${profile?.student_id || 'student'}.csv`
    a.click()
    URL.revokeObjectURL(url)
  }

  if (loading) return <LoadingBlock label="Loading your student dashboard..." />

  const presentCount = records.filter((r) => r.status === 'PRESENT').length
  const lateCount = records.filter((r) => r.status === 'LATE').length
  const autoCount = records.filter((r) => r.method === 'AUTO').length

  const chartData = [
    { name: 'Present', value: presentCount, color: '#16a34a' },
    { name: 'Late', value: lateCount, color: '#f59e0b' },
  ].filter((d) => d.value > 0)

  return (
    <div>
      <PageHeader
        title={profile ? `Welcome, ${profile.name}` : 'Student Dashboard'}
        subtitle={
          profile
            ? `Student ID: ${profile.student_id} · ${profile.department} (Year ${profile.year})`
            : 'Personal attendance and biometric enrollment status'
        }
        actions={
          <>
            <button type="button" className="btn btn-secondary" onClick={exportCsv} disabled={records.length === 0}>
              <Download size={15} />
              <span>Export CSV</span>
            </button>
            <button type="button" className="btn btn-secondary" onClick={loadData}>
              <RefreshCw size={15} />
              <span>Refresh</span>
            </button>
          </>
        }
      />

      <Banner type="error" message={error} onClose={() => setError('')} />

      <div className="grid-kpi">
        <StatCard label="Total Sessions Marked" value={records.length} icon={ClipboardList} tone="info" />
        <StatCard label="Present" value={presentCount} icon={CheckCircle2} tone="success" />
        <StatCard label="Late" value={lateCount} icon={Clock} tone="warning" />
        <StatCard
          label="Face Biometrics"
          value={profile?.face_registered ? 'Enrolled' : 'Not Enrolled'}
          hint={profile?.face_registered ? `${profile.sample_count} active sample(s)` : 'Contact Admin to enroll'}
          icon={UserCheck}
          tone={profile?.face_registered ? 'success' : 'warning'}
        />
      </div>

      <div className="grid-2">
        <div className="card">
          <div className="card-title">
            <span style={{ display: 'inline-flex', alignItems: 'center', gap: 8 }}>
              <GraduationCap size={17} /> Student Profile
            </span>
            {profile && <Badge tone={statusTone(profile.status)}>{profile.status}</Badge>}
          </div>
          {profile ? (
            <div className="form-grid" style={{ fontSize: 13.5 }}>
              <div><strong>Student ID:</strong><br />{profile.student_id}</div>
              <div><strong>Full Name:</strong><br />{profile.name}</div>
              <div><strong>Department:</strong><br />{profile.department}</div>
              <div><strong>Year of Study:</strong><br />Year {profile.year}</div>
              <div>
                <strong>Biometric Consent:</strong><br />
                <Badge tone={profile.consent_given_at ? 'success' : 'warning'}>
                  {profile.consent_given_at ? `Granted (${profile.consent_version || 'v1.0'})` : 'Not Granted'}
                </Badge>
              </div>
              <div>
                <strong>Face Enrollment:</strong><br />
                <Badge tone={profile.face_registered ? 'success' : 'neutral'}>
                  {profile.face_registered ? `Active (${profile.sample_count} embeddings)` : 'Pending'}
                </Badge>
              </div>
            </div>
          ) : (
            <EmptyState title="Profile unavailable" />
          )}
        </div>

        <div className="card">
          <div className="card-title">
            <span>Attendance Status Breakdown</span>
            <Badge tone="info">{autoCount} Auto-Recognized</Badge>
          </div>
          {chartData.length === 0 ? (
            <EmptyState title="No attendance records yet" description="Your marked sessions will be charted here." />
          ) : (
            <>
              <div style={{ width: '100%', height: 190 }}>
                <ResponsiveContainer>
                  <PieChart>
                    <Pie data={chartData} dataKey="value" nameKey="name" cx="50%" cy="50%" innerRadius={46} outerRadius={78} paddingAngle={3}>
                      {chartData.map((d) => <Cell key={d.name} fill={d.color} />)}
                    </Pie>
                    <Tooltip />
                  </PieChart>
                </ResponsiveContainer>
              </div>
              <div style={{ display: 'flex', gap: 16, justifyContent: 'center', fontSize: 12.5 }}>
                {chartData.map((d) => (
                  <span key={d.name} style={{ display: 'inline-flex', alignItems: 'center', gap: 6 }}>
                    <span style={{ width: 10, height: 10, borderRadius: 99, background: d.color }} />
                    {d.name}: <strong>{d.value}</strong>
                  </span>
                ))}
              </div>
            </>
          )}
        </div>
      </div>

      <div className="card">
        <div className="card-title">
          <span>My Attendance History ({records.length})</span>
        </div>

        <div className="form-grid" style={{ alignItems: 'end', marginBottom: 14 }}>
          <div className="field" style={{ marginBottom: 0 }}>
            <label className="field-label">From Date</label>
            <input type="date" className="input" value={fromDate} onChange={(e) => setFromDate(e.target.value)} />
          </div>
          <div className="field" style={{ marginBottom: 0 }}>
            <label className="field-label">To Date</label>
            <input type="date" className="input" value={toDate} onChange={(e) => setToDate(e.target.value)} />
          </div>
          <div>
            <button
              type="button"
              className="btn btn-secondary"
              onClick={() => { setFromDate(''); setToDate('') }}
            >
              Clear Dates
            </button>
          </div>
        </div>

        {records.length === 0 ? (
          <EmptyState
            icon={ClipboardList}
            title="No attendance marks found"
            description="No attendance records match the selected date range."
          />
        ) : (
          <div className="table-wrap">
            <table className="table">
              <thead>
                <tr>
                  <th>Date</th>
                  <th>Session</th>
                  <th>Status</th>
                  <th>Method</th>
                  <th>Match Score</th>
                  <th>Marked At</th>
                </tr>
              </thead>
              <tbody>
                {records.map((r) => (
                  <tr key={r.id}>
                    <td><strong>{r.attendance_date}</strong></td>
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
    </div>
  )
}
