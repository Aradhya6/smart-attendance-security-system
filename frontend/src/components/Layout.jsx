import React, { useEffect, useState } from 'react'
import { NavLink, Outlet, useNavigate } from 'react-router-dom'
import {
  Activity,
  AlertTriangle,
  CalendarDays,
  Camera,
  ClipboardList,
  Eye,
  LayoutDashboard,
  LogOut,
  MapPin,
  Menu,
  Moon,
  Settings,
  Shield,
  ShieldBan,
  Sun,
  UserCheck,
  Users,
  Video,
  X,
} from 'lucide-react'
import { useAuth } from '../context/AuthContext'
import { useTheme } from '../context/ThemeContext'
import { api } from '../services/api'
import { Badge } from './UI'

const NAV_GROUPS = [
  {
    label: 'Overview',
    items: [
      { to: '/', label: 'Dashboard', icon: LayoutDashboard, end: true },
    ],
  },
  {
    label: 'Attendance',
    items: [
      { to: '/attendance/live', label: 'Live Attendance', icon: Video },
      { to: '/timetable', label: 'Timetable & Schedules', icon: CalendarDays },
      { to: '/students', label: 'Students', icon: Users },
      { to: '/attendance/records', label: 'Attendance Records', icon: ClipboardList },
    ],
  },
  {
    label: 'Campus Security',
    items: [
      { to: '/security/monitoring', label: 'Live Monitoring', icon: Shield },
      { to: '/security/alerts', label: 'Security Alerts', icon: AlertTriangle },
      { to: '/security/blacklist', label: 'Blacklist', icon: ShieldBan },
      { to: '/security/events', label: 'Detection Events', icon: Eye },
      { to: '/security/tracking', label: 'Movement Tracking', icon: MapPin },
    ],
  },
  {
    label: 'System',
    items: [
      { to: '/cameras', label: 'Cameras', icon: Camera },
      { to: '/users', label: 'Users & Roles', icon: UserCheck },
      { to: '/settings', label: 'Settings', icon: Settings },
    ],
  },
]

export default function Layout() {
  const { user, role, logout } = useAuth()
  const { theme, toggleTheme } = useTheme()
  const navigate = useNavigate()
  const [sidebarOpen, setSidebarOpen] = useState(false)
  const [backendOnline, setBackendOnline] = useState(null)

  useEffect(() => {
    let active = true
    api.health()
      .then(() => { if (active) setBackendOnline(true) })
      .catch(() => { if (active) setBackendOnline(false) })
    return () => { active = false }
  }, [])

  const handleLogout = async () => {
    await logout()
    navigate('/login', { replace: true })
  }

  const navGroups = React.useMemo(() => {
    if (role === 'STUDENT') {
      return [
        {
          label: 'Student Portal',
          items: [
            { to: '/student', label: 'My Dashboard', icon: LayoutDashboard, end: true },
            { to: '/timetable', label: 'My Timetable', icon: CalendarDays },
          ],
        },
        {
          label: 'Account',
          items: [
            { to: '/users', label: 'Profile & Roles', icon: UserCheck },
            { to: '/settings', label: 'System Status', icon: Settings },
          ],
        },
      ]
    }
    if (role === 'FACULTY') {
      return [
        {
          label: 'Faculty Portal',
          items: [
            { to: '/timetable', label: 'Timetable & Changes', icon: CalendarDays, end: true },
          ],
        },
        {
          label: 'Account',
          items: [
            { to: '/users', label: 'Profile & Roles', icon: UserCheck },
            { to: '/settings', label: 'Settings', icon: Settings },
          ],
        },
      ]
    }
    if (role === 'SECURITY') {
      return [
        {
          label: 'Security Command',
          items: [
            { to: '/security', label: 'Security Dashboard', icon: LayoutDashboard, end: true },
            { to: '/security/monitoring', label: 'Live Monitoring', icon: Shield },
            { to: '/security/alerts', label: 'Security Alerts', icon: AlertTriangle },
            { to: '/security/blacklist', label: 'Blacklist', icon: ShieldBan },
            { to: '/security/events', label: 'Detection Events', icon: Eye },
            { to: '/security/tracking', label: 'Movement Tracking', icon: MapPin },
          ],
        },
        {
          label: 'System',
          items: [
            { to: '/cameras', label: 'Cameras', icon: Camera },
            { to: '/users', label: 'Profile & Roles', icon: UserCheck },
            { to: '/settings', label: 'Settings', icon: Settings },
          ],
        },
      ]
    }
    return NAV_GROUPS
  }, [role])

  return (
    <div className="app-shell">
      <aside className={`sidebar ${sidebarOpen ? 'open' : ''}`}>
        <div className="sidebar-brand">
          <div className="sidebar-logo">
            <Shield size={20} />
          </div>
          <div style={{ flex: 1 }}>
            <div className="sidebar-brand-title">Smart Campus</div>
            <div className="sidebar-brand-sub">Attendance &amp; Security</div>
          </div>
          <button
            type="button"
            className="mobile-menu-btn"
            onClick={() => setSidebarOpen(false)}
            aria-label="Close navigation"
            style={{ borderColor: 'rgba(255,255,255,0.15)', color: '#fff' }}
          >
            <X size={16} />
          </button>
        </div>

        <nav className="sidebar-nav">
          {navGroups.map((group) => (
            <div key={group.label}>
              <div className="sidebar-section-label">{group.label}</div>
              {group.items.map((item) => {
                const Icon = item.icon
                return (
                  <NavLink
                    key={item.to}
                    to={item.to}
                    end={item.end}
                    onClick={() => setSidebarOpen(false)}
                    className={({ isActive }) => `sidebar-link ${isActive ? 'active' : ''}`}
                  >
                    <Icon size={17} />
                    <span>{item.label}</span>
                  </NavLink>
                )
              })}
            </div>
          ))}
        </nav>

        <div className="sidebar-footer">
          <div style={{ fontWeight: 600, color: '#e2e8f0', marginBottom: 2 }}>{user?.username}</div>
          <div>Role: {role}</div>
        </div>
      </aside>

      <div className="main-area">
        <header className="topbar">
          <div className="topbar-left">
            <button
              type="button"
              className="mobile-menu-btn"
              onClick={() => setSidebarOpen((v) => !v)}
              aria-label="Open navigation"
            >
              <Menu size={18} />
            </button>
            <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
              <Activity size={15} style={{ color: backendOnline ? 'var(--success)' : 'var(--danger)' }} />
              <span style={{ fontSize: 12.5, color: 'var(--text-muted)' }}>
                Backend: {backendOnline === null ? 'Checking...' : backendOnline ? 'Connected' : 'Unreachable'}
              </span>
            </div>
          </div>

          <div className="topbar-right">
            <button
              type="button"
              className="btn btn-secondary btn-sm"
              onClick={toggleTheme}
              title={`Switch to ${theme === 'light' ? 'dark' : 'light'} mode`}
            >
              {theme === 'light' ? <Moon size={15} /> : <Sun size={15} />}
              <span>{theme === 'light' ? 'Dark' : 'Light'}</span>
            </button>

            <Badge tone={role === 'ADMIN' ? 'info' : 'neutral'}>{role}</Badge>

            <button type="button" className="btn btn-secondary btn-sm" onClick={handleLogout}>
              <LogOut size={15} />
              <span>Logout</span>
            </button>
          </div>
        </header>

        <main className="page-content">
          <Outlet />
        </main>
      </div>
    </div>
  )
}
