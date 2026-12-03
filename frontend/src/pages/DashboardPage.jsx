import React, { useCallback, useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import {
  AlertTriangle,
  Camera,
  CheckCircle2,
  RefreshCw,
  ShieldBan,
  UserCheck,
  Users,
  UserX,
} from 'lucide-react'
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Pie,
  PieChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts'
import { api } from '../services/api'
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

export default function DashboardPage() {
  const [summary, setSummary] = useState(null)
  const [secSummary, setSecSummary] = useState(null)
  const [recentAtt, setRecentAtt] = useState([])
  const [openAlerts, setOpenAlerts] = useState([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')

  const loadData = useCallback(async () => {
    setError('')
    try {
      const [sumRes, secRes, attRes, alertRes] = await Promise.all([
        api.getDashboardSummary(),
        api.getSecuritySummary(),
        api.recentAttendance(12),
        api.listAlerts({ status: 'NEW' }),
      ])
      setSummary(sumRes)
      setSecSummary(secRes)
      setRecentAtt(attRes || [])
      setOpenAlerts((alertRes || []).slice(0, 8))
    } catch (err) {
      setError(err.message)
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    loadData()
  }, [loadData])

  if (loading) return <LoadingBlock label="Loading campus overview..." />

  const totalStudents = summary?.total_students || 0
  const presentToday = summary?.present_today || 0
  const withFaces = summary?.students_with_faces || 0
  const absentEnrolled = Math.max(0, withFaces - presentToday)
  const unenrolled = Math.max(0, totalStudents - withFaces)

  const attendanceChartData = [
    { name: 'Present Today', value: presentToday, color: '#16a34a' },
    { name: 'Absent (Enrolled)', value: absentEnrolled, color: '#f59e0b' },
    { name: 'No Face Enrolled', value: unenrolled, color: '#94a3b8' },
  ].filter((d) => d.value > 0)

  const securityChartData = [
    { name: 'New Alerts', count: secSummary?.active_alerts || 0 },
    { name: 'Acknowledged', count: secSummary?.acknowledged_alerts || 0 },
    { name: 'Blacklist', count: secSummary?.active_blacklist || 0 },
    { name: 'Unknown Today', count: secSummary?.unknown_today || 0 },
    { name: 'Blacklisted Today', count: secSummary?.blacklisted_today || 0 },
    { name: 'Events (1h)', count: secSummary?.events_last_hour || 0 },
  ]

  return (
    <div>
      <PageHeader
        title="Campus Overview"
        subtitle={`Live metrics for ${summary?.date || 'today'} · ${withFaces} of ${totalStudents} active students have enrolled faces`}
        actions={
          <button type="button" className="btn btn-secondary" onClick={loadData}>
            <RefreshCw size={15} />
            <span>Refresh</span>
          </button>
        }
      />

      <Banner type="error" message={error} onClose={() => setError('')} />

      <div className="grid-kpi">
        <StatCard label="Total Students" value={totalStudents} icon={Users} tone="info" />
        <StatCard
          label="Present Today"
          value={presentToday}
          hint={`${(summary?.attendance_percent || 0).toFixed(1)}% of enrolled`}
          icon={CheckCircle2}
          tone="success"
        />
        <StatCard label="Faces Enrolled" value={withFaces} icon={UserCheck} tone="info" />
        <StatCard label="Active Cameras" value={summary?.active_cameras || 0} icon={Camera} tone="info" />
        <StatCard label="Open Alerts" value={summary?.active_alerts || 0} icon={AlertTriangle} tone="warning" />
        <StatCard label="Unknown Today" value={summary?.unknown_today || 0} icon={UserX} tone="danger" />
        <StatCard label="Blacklisted Today" value={summary?.blacklisted_today || 0} icon={ShieldBan} tone="critical" />
      </div>

      <div className="grid-2">
        <div className="card">
          <div className="card-title">
            <span>Attendance Coverage Today</span>
            <Badge tone="info">{(summary?.attendance_percent || 0).toFixed(1)}%</Badge>
          </div>
          {attendanceChartData.length === 0 ? (
            <EmptyState title="No student records yet" description="Register students to view attendance breakdown." />
          ) : (
            <div style={{ width: '100%', height: 240 }}>
              <ResponsiveContainer>
                <PieChart>
                  <Pie
                    data={attendanceChartData}
                    dataKey="value"
                    nameKey="name"
                    cx="50%"
                    cy="50%"
                    innerRadius={52}
                    outerRadius={88}
                    paddingAngle={3}
                  >
                    {attendanceChartData.map((entry) => (
                      <Cell key={entry.name} fill={entry.color} />
                    ))}
                  </Pie>
                  <Tooltip />
                </PieChart>
              </ResponsiveContainer>
            </div>
          )}
          <div style={{ display: 'flex', flexWrap: 'wrap', gap: 14, justifyContent: 'center', fontSize: 12.5 }}>
            {attendanceChartData.map((item) => (
              <span key={item.name} style={{ display: 'inline-flex', alignItems: 'center', gap: 6 }}>
                <span style={{ width: 10, height: 10, borderRadius: 99, background: item.color }} />
                {item.name}: <strong>{item.value}</strong>
              </span>
            ))}
          </div>
        </div>

        <div className="card">
          <div className="card-title">
            <span>Security Telemetry Summary</span>
            <Link to="/security/monitoring" style={{ fontSize: 12.5, color: 'var(--accent)' }}>
              Open Monitoring →
            </Link>
          </div>
          <div style={{ width: '100%', height: 260 }}>
            <ResponsiveContainer>
              <BarChart data={securityChartData} margin={{ top: 10, right: 12, left: -16, bottom: 5 }}>
                <CartesianGrid strokeDasharray="3 3" stroke="var(--border-color)" />
                <XAxis dataKey="name" tick={{ fontSize: 11 }} />
                <YAxis allowDecimals={false} tick={{ fontSize: 11 }} />
                <Tooltip />
                <Bar dataKey="count" fill="#2563eb" radius={[6, 6, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </div>
      </div>

      <div className="grid-2">
        <div className="card">
          <div className="card-title">
            <span>Recent Attendance Marks</span>
            <Link to="/attendance/records" style={{ fontSize: 12.5, color: 'var(--accent)' }}>
              View All →
            </Link>
          </div>
          {recentAtt.length === 0 ? (
            <EmptyState title="No attendance marks yet" description="Marks recorded today will appear here." />
          ) : (
            <div className="table-wrap">
              <table className="table">
                <thead>
                  <tr>
                    <th>Student ID</th>
                    <th>Name</th>
                    <th>Status</th>
                    <th>Method</th>
                    <th>Score</th>
                    <th>Marked At</th>
                  </tr>
                </thead>
                <tbody>
                  {recentAtt.map((r) => (
                    <tr key={r.id}>
                      <td><strong>{r.student_id}</strong></td>
                      <td>{r.full_name}</td>
                      <td><Badge tone={statusTone(r.status)}>{r.status}</Badge></td>
                      <td>{r.method}</td>
                      <td>{Number(r.similarity).toFixed(2)}</td>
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
            <span>Active Security Alerts (NEW)</span>
            <Link to="/security/alerts" style={{ fontSize: 12.5, color: 'var(--accent)' }}>
              Manage Alerts →
            </Link>
          </div>
          {openAlerts.length === 0 ? (
            <EmptyState title="No unresolved NEW alerts" description="All recent security alerts are handled or none triggered." />
          ) : (
            <div className="table-wrap">
              <table className="table">
                <thead>
                  <tr>
                    <th>Severity</th>
                    <th>Type</th>
                    <th>Person</th>
                    <th>Location</th>
                    <th>Count</th>
                  </tr>
                </thead>
                <tbody>
                  {openAlerts.map((a) => (
                    <tr key={a.id}>
                      <td><Badge tone={severityTone(a.severity)}>{a.severity}</Badge></td>
                      <td>{a.alert_type}</td>
                      <td>{a.person_name || 'Unknown'}</td>
                      <td>{a.camera_location || a.camera_id?.slice(0, 8)}</td>
                      <td>{a.occurrence_count}</td>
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
