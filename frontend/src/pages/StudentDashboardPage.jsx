import React, { useCallback, useEffect, useState } from 'react'
import {
  AlertTriangle,
  BookOpen,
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
  const [summary, setSummary] = useState(null)
  const [subjectHistory, setSubjectHistory] = useState([])
  const [selectedSubjectId, setSelectedSubjectId] = useState('')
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
      const histParams = {}
      if (selectedSubjectId) histParams.subject_id = selectedSubjectId
      if (fromDate) histParams.from_date = fromDate
      if (toDate) histParams.to_date = toDate

      const [prof, att, sumRes, histRes] = await Promise.all([
        api.getMyStudentProfile(),
        api.getMyAttendance(params),
        api.getMyAttendanceSummary().catch(() => null),
        api.getMySubjectHistory(histParams).catch(() => []),
      ])
      setProfile(prof)
      setRecords(att || [])
      setSummary(sumRes)
      setSubjectHistory(histRes || [])
    } catch (err) {
      setError(err.message)
    } finally {
      setLoading(false)
    }
  }, [fromDate, toDate, selectedSubjectId])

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

      <div className="card" style={{ marginBottom: 20 }}>
        <div className="card-header">
          <div>
            <h3 className="card-title"><BookOpen size={17} style={{ marginRight: 6 }} />My Attendance — Subject-Wise Summary</h3>
            <span className="card-sub">
              Institutional requirement: {summary?.required_threshold ?? 75}% · Overall Attendance:{' '}
              <strong>{summary ? `${summary.overall_percentage.toFixed(1)}%` : '—'}</strong>{' '}
              ({summary?.total_attended ?? 0} / {summary?.total_eligible_lectures ?? 0} eligible lectures,{' '}
              {summary?.total_missed ?? 0} missed)
            </span>
          </div>
          {selectedSubjectId && (
            <button type="button" className="btn btn-secondary btn-sm" onClick={() => setSelectedSubjectId('')}>
              Show All Subjects
            </button>
          )}
        </div>

        {!summary || summary.subjects.length === 0 ? (
          <EmptyState
            icon={BookOpen}
            title="No enrolled subjects yet"
            description="Once you are enrolled in subjects and lectures are scheduled, your subject-wise attendance will appear here."
          />
        ) : (
          <div className="grid-kpi" style={{ marginTop: 8 }}>
            {summary.subjects.map((sub) => {
              const barColor =
                sub.status_indicator === 'GREEN'
                  ? '#16a34a'
                  : sub.status_indicator === 'AMBER'
                    ? '#f59e0b'
                    : '#dc2626'
              const badgeTone =
                sub.status_indicator === 'GREEN'
                  ? 'success'
                  : sub.status_indicator === 'AMBER'
                    ? 'warning'
                    : 'danger'
              const isSelected = selectedSubjectId === sub.subject_id

              return (
                <div
                  key={sub.subject_id}
                  onClick={() => setSelectedSubjectId(isSelected ? '' : sub.subject_id)}
                  style={{
                    padding: 14,
                    borderRadius: 10,
                    cursor: 'pointer',
                    border: isSelected ? '2px solid #1d4ed8' : '1px solid var(--border-color)',
                    background: 'var(--bg-subtle)',
                  }}
                >
                  <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', gap: 8 }}>
                    <div>
                      <div style={{ fontWeight: 700, fontSize: 14.5 }}>{sub.subject_name}</div>
                      <div style={{ fontSize: 12, color: 'var(--text-muted)' }}>
                        {sub.subject_code} · Faculty: {sub.faculty_name}
                      </div>
                    </div>
                    <Badge tone={badgeTone}>{sub.attendance_percentage.toFixed(1)}%</Badge>
                  </div>

                  <div style={{ marginTop: 10, height: 8, borderRadius: 99, background: 'var(--border-color)', overflow: 'hidden' }}>
                    <div
                      style={{
                        width: `${Math.min(100, Math.max(0, sub.attendance_percentage))}%`,
                        height: '100%',
                        background: barColor,
                      }}
                    />
                  </div>

                  <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: 12, color: 'var(--text-secondary)', marginTop: 8 }}>
                    <span>Attended: <strong>{sub.lectures_attended}</strong> / {sub.total_eligible_lectures}</span>
                    <span>Missed: <strong>{sub.lectures_missed}</strong></span>
                  </div>

                  {sub.status_indicator === 'RED' && (
                    <div style={{ marginTop: 8, padding: '6px 8px', borderRadius: 6, background: 'rgba(220,38,38,0.08)', fontSize: 11.5, color: '#b91c1c' }}>
                      <AlertTriangle size={12} style={{ marginRight: 4, verticalAlign: 'middle' }} />
                      Below {summary.required_threshold}% threshold. Projected: attend{' '}
                      <strong>{sub.classes_needed_for_threshold}</strong> consecutive future lecture(s) to reach{' '}
                      {sub.projected_percentage_if_attended.toFixed(1)}%.
                    </div>
                  )}
                </div>
              )
            })}
          </div>
        )}
      </div>

      <div className="card" style={{ marginBottom: 20 }}>
        <div className="card-title">
          <span>Subject-Wise Lecture History ({subjectHistory.length})</span>
        </div>

        <div className="form-grid" style={{ alignItems: 'end', marginBottom: 14 }}>
          <div className="field" style={{ marginBottom: 0 }}>
            <label className="field-label">Subject Filter</label>
            <select
              className="select"
              value={selectedSubjectId}
              onChange={(e) => setSelectedSubjectId(e.target.value)}
            >
              <option value="">All Enrolled Subjects</option>
              {(summary?.subjects || []).map((s) => (
                <option key={s.subject_id} value={s.subject_id}>
                  {s.subject_code} — {s.subject_name}
                </option>
              ))}
            </select>
          </div>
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
              onClick={() => { setSelectedSubjectId(''); setFromDate(''); setToDate('') }}
            >
              Clear Filters
            </button>
          </div>
        </div>

        {subjectHistory.length === 0 ? (
          <EmptyState
            icon={ClipboardList}
            title="No lecture history found"
            description="Past and active scheduled lectures for your enrolled subjects will appear here."
          />
        ) : (
          <div className="table-wrap">
            <table className="table">
              <thead>
                <tr>
                  <th>Date</th>
                  <th>Subject</th>
                  <th>Scheduled Time</th>
                  <th>Status</th>
                  <th>Recorded At</th>
                  <th>Conducting Faculty</th>
                </tr>
              </thead>
              <tbody>
                {subjectHistory.map((h) => (
                  <tr key={h.lecture_session_id}>
                    <td><strong>{h.lecture_date}</strong></td>
                    <td>
                      <strong>{h.subject_name}</strong>
                      <div style={{ fontSize: 11.5, color: 'var(--text-muted)' }}>{h.subject_code} · {h.classroom}</div>
                    </td>
                    <td>{String(h.start_time).slice(0, 5)} – {String(h.end_time).slice(0, 5)}</td>
                    <td>
                      <Badge tone={h.status === 'PRESENT' ? 'success' : h.status === 'LATE' ? 'warning' : 'danger'}>
                        {h.status}
                      </Badge>
                    </td>
                    <td>{h.marked_at ? formatDateTime(h.marked_at) : '—'}</td>
                    <td>
                      {h.conducting_faculty_name}
                      {h.was_substituted && (
                        <div style={{ fontSize: 11.5, color: 'var(--text-muted)' }}>
                          Substituted for {h.original_faculty_name}
                        </div>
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
          <span>Raw Attendance Log ({records.length})</span>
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
