import React from 'react'
import { Shield, UserCheck } from 'lucide-react'
import { useAuth } from '../context/AuthContext'
import { Badge, Banner, PageHeader, formatDateTime, statusTone } from '../components/UI'

const PERMISSIONS = [
  { capability: 'Admin Campus Overview, Students, Attendance Records', admin: true, security: false, student: false, operator: true },
  { capability: 'Create / Update / Deactivate Students & Enroll Student Faces', admin: true, security: false, student: false, operator: false },
  { capability: 'Start / Stop Attendance Camera Workers & Manual Attendance', admin: true, security: false, student: false, operator: false },
  { capability: 'Security Dashboard, Alerts (Ack/Resolve), Events & Tracking', admin: true, security: true, student: false, operator: true },
  { capability: 'Start / Stop Security Camera Workers & Enroll/Deactivate Blacklist', admin: true, security: true, student: false, operator: false },
  { capability: 'Personal Student Profile, Face Status & Own Attendance History', admin: false, security: false, student: true, operator: false },
]

export default function UsersPage() {
  const { user, role } = useAuth()

  return (
    <div>
      <PageHeader
        title="Users & Role Permissions"
        subtitle="Authenticated account details from /api/v1/auth/me and system RBAC matrix."
      />

      <Banner
        type="info"
        message="Backend note: Accounts can be created via /auth/signup (Admin, Security, Student) or scripts/create_admin.py. No user-management CRUD list endpoint is exposed in the backend."
      />

      <div className="grid-2">
        <div className="card">
          <div className="card-title">
            <span style={{ display: 'inline-flex', alignItems: 'center', gap: 8 }}>
              <UserCheck size={17} /> Current User Profile
            </span>
            <Badge tone={role === 'ADMIN' ? 'info' : role === 'SECURITY' ? 'danger' : 'success'}>{role}</Badge>
          </div>
          <div className="form-grid" style={{ fontSize: 13.5 }}>
            <div><strong>Username:</strong><br />{user?.username || '—'}</div>
            <div><strong>Email:</strong><br />{user?.email || '—'}</div>
            <div><strong>Account Status:</strong><br /><Badge tone={statusTone(user?.is_active ? 'ACTIVE' : 'INACTIVE')}>{user?.is_active ? 'ACTIVE' : 'INACTIVE'}</Badge></div>
            <div><strong>User ID:</strong><br /><code>{user?.id || '—'}</code></div>
            {user?.student_id && (
              <div><strong>Linked Student UUID:</strong><br /><code>{user.student_id}</code></div>
            )}
            <div><strong>Last Login:</strong><br />{formatDateTime(user?.last_login_at)}</div>
            <div><strong>Created At:</strong><br />{formatDateTime(user?.created_at)}</div>
          </div>
        </div>

        <div className="card">
          <div className="card-title">
            <span style={{ display: 'inline-flex', alignItems: 'center', gap: 8 }}>
              <Shield size={17} /> Role Access Matrix
            </span>
          </div>
          <div className="table-wrap">
            <table className="table">
              <thead>
                <tr>
                  <th>Capability</th>
                  <th>ADMIN</th>
                  <th>SECURITY</th>
                  <th>STUDENT</th>
                  <th>OPERATOR</th>
                </tr>
              </thead>
              <tbody>
                {PERMISSIONS.map((p) => (
                  <tr key={p.capability}>
                    <td>{p.capability}</td>
                    <td><Badge tone={p.admin ? 'success' : 'neutral'}>{p.admin ? 'Yes' : 'No'}</Badge></td>
                    <td><Badge tone={p.security ? 'success' : 'neutral'}>{p.security ? 'Yes' : 'No'}</Badge></td>
                    <td><Badge tone={p.student ? 'success' : 'neutral'}>{p.student ? 'Yes' : 'No'}</Badge></td>
                    <td><Badge tone={p.operator ? 'success' : 'neutral'}>{p.operator ? 'Yes' : 'No'}</Badge></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      </div>
    </div>
  )
}
