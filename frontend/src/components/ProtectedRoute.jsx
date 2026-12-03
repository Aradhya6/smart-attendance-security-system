import React from 'react'
import { Navigate, useLocation } from 'react-router-dom'
import { ShieldAlert } from 'lucide-react'
import { useAuth } from '../context/AuthContext'
import { EmptyState, LoadingBlock } from './UI'

export default function ProtectedRoute({ children, roles, allowMustChange = false }) {
  const { isAuthenticated, loading, role, mustChangePassword } = useAuth()
  const location = useLocation()

  if (loading) {
    return <LoadingBlock label="Verifying authentication..." />
  }

  if (!isAuthenticated) {
    return <Navigate to="/login" replace state={{ from: location.pathname }} />
  }

  if (mustChangePassword && !allowMustChange) {
    return <Navigate to="/change-password" replace />
  }

  if (roles && !roles.includes(role)) {
    return (
      <div className="card">
        <EmptyState
          icon={ShieldAlert}
          title="Insufficient Permissions"
          description={`Your current role (${role}) does not have access to this page.`}
        />
      </div>
    )
  }

  return children
}
