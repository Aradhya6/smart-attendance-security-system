import React from 'react'
import { Navigate, Route, Routes } from 'react-router-dom'
import Layout from './components/Layout'
import ProtectedRoute from './components/ProtectedRoute'
import { useAuth } from './context/AuthContext'
import LoginPage from './pages/LoginPage'
import SignupPage from './pages/SignupPage'
import ForgotPasswordPage from './pages/ForgotPasswordPage'
import ChangePasswordPage from './pages/ChangePasswordPage'
import DashboardPage from './pages/DashboardPage'
import SecurityDashboardPage from './pages/SecurityDashboardPage'
import StudentDashboardPage from './pages/StudentDashboardPage'
import LiveAttendancePage from './pages/LiveAttendancePage'
import StudentsPage from './pages/StudentsPage'
import AttendanceRecordsPage from './pages/AttendanceRecordsPage'
import LiveMonitoringPage from './pages/LiveMonitoringPage'
import AlertsPage from './pages/AlertsPage'
import BlacklistPage from './pages/BlacklistPage'
import DetectionEventsPage from './pages/DetectionEventsPage'
import MovementTrackingPage from './pages/MovementTrackingPage'
import CamerasPage from './pages/CamerasPage'
import UsersPage from './pages/UsersPage'
import SettingsPage from './pages/SettingsPage'
import TimetablePage from './pages/TimetablePage'

function RoleHome() {
  const { role } = useAuth()
  if (role === 'SECURITY') return <Navigate to="/security" replace />
  if (role === 'STUDENT') return <Navigate to="/student" replace />
  if (role === 'FACULTY') return <Navigate to="/timetable" replace />
  return <DashboardPage />
}

export default function App() {
  return (
    <Routes>
      <Route path="/login" element={<LoginPage />} />
      <Route path="/signup" element={<SignupPage />} />
      <Route path="/forgot-password" element={<ForgotPasswordPage />} />
      <Route
        path="/change-password"
        element={
          <ProtectedRoute allowMustChange>
            <ChangePasswordPage />
          </ProtectedRoute>
        }
      />
      <Route
        path="/"
        element={
          <ProtectedRoute>
            <Layout />
          </ProtectedRoute>
        }
      >
        <Route index element={<RoleHome />} />
        <Route
          path="security"
          element={
            <ProtectedRoute roles={['ADMIN', 'SECURITY']}>
              <SecurityDashboardPage />
            </ProtectedRoute>
          }
        />
        <Route
          path="student"
          element={
            <ProtectedRoute roles={['STUDENT']}>
              <StudentDashboardPage />
            </ProtectedRoute>
          }
        />
        <Route
          path="timetable"
          element={
            <ProtectedRoute roles={['ADMIN', 'OPERATOR', 'FACULTY', 'STUDENT']}>
              <TimetablePage />
            </ProtectedRoute>
          }
        />
        <Route
          path="attendance/live"
          element={
            <ProtectedRoute roles={['ADMIN', 'OPERATOR']}>
              <LiveAttendancePage />
            </ProtectedRoute>
          }
        />
        <Route
          path="students"
          element={
            <ProtectedRoute roles={['ADMIN', 'OPERATOR']}>
              <StudentsPage />
            </ProtectedRoute>
          }
        />
        <Route
          path="attendance/records"
          element={
            <ProtectedRoute roles={['ADMIN', 'OPERATOR']}>
              <AttendanceRecordsPage />
            </ProtectedRoute>
          }
        />
        <Route
          path="security/monitoring"
          element={
            <ProtectedRoute roles={['ADMIN', 'OPERATOR', 'SECURITY']}>
              <LiveMonitoringPage />
            </ProtectedRoute>
          }
        />
        <Route
          path="security/alerts"
          element={
            <ProtectedRoute roles={['ADMIN', 'OPERATOR', 'SECURITY']}>
              <AlertsPage />
            </ProtectedRoute>
          }
        />
        <Route
          path="security/blacklist"
          element={
            <ProtectedRoute roles={['ADMIN', 'OPERATOR', 'SECURITY']}>
              <BlacklistPage />
            </ProtectedRoute>
          }
        />
        <Route
          path="security/events"
          element={
            <ProtectedRoute roles={['ADMIN', 'OPERATOR', 'SECURITY']}>
              <DetectionEventsPage />
            </ProtectedRoute>
          }
        />
        <Route
          path="security/tracking"
          element={
            <ProtectedRoute roles={['ADMIN', 'OPERATOR', 'SECURITY']}>
              <MovementTrackingPage />
            </ProtectedRoute>
          }
        />
        <Route
          path="cameras"
          element={
            <ProtectedRoute roles={['ADMIN', 'OPERATOR', 'SECURITY']}>
              <CamerasPage />
            </ProtectedRoute>
          }
        />
        <Route path="users" element={<UsersPage />} />
        <Route path="settings" element={<SettingsPage />} />
      </Route>
      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  )
}
