import axios from 'axios'

export const API_BASE_URL = (import.meta.env.VITE_API_BASE_URL || '/api/v1').replace(/\/+$/, '')

const TOKEN_KEY = 'sas_access_token'
const USER_KEY = 'sas_current_user'

export function getStoredToken() {
  return sessionStorage.getItem(TOKEN_KEY) || localStorage.getItem(TOKEN_KEY) || null
}

export function setStoredToken(token) {
  if (token) {
    sessionStorage.setItem(TOKEN_KEY, token)
    localStorage.setItem(TOKEN_KEY, token)
  } else {
    sessionStorage.removeItem(TOKEN_KEY)
    localStorage.removeItem(TOKEN_KEY)
  }
}

export function getStoredUser() {
  try {
    const raw = sessionStorage.getItem(USER_KEY) || localStorage.getItem(USER_KEY)
    return raw ? JSON.parse(raw) : null
  } catch {
    return null
  }
}

export function setStoredUser(user) {
  if (user) {
    const str = JSON.stringify(user)
    sessionStorage.setItem(USER_KEY, str)
    localStorage.setItem(USER_KEY, str)
  } else {
    sessionStorage.removeItem(USER_KEY)
    localStorage.removeItem(USER_KEY)
  }
}

export function extractErrorMessage(err) {
  if (err?.code === 'ECONNABORTED') {
    return 'Request timed out. The backend may still be loading AI models or is unreachable.'
  }
  if (!err?.response) {
    return 'Cannot connect to backend API. Ensure FastAPI is running on http://127.0.0.1:8000.'
  }
  const data = err.response.data
  if (data?.error?.message) return data.error.message
  if (typeof data?.detail === 'string') return data.detail
  if (Array.isArray(data?.detail) && data.detail[0]?.msg) return data.detail[0].msg
  return `HTTP ${err.response.status}: ${err.response.statusText || 'Request failed'}`
}

export const http = axios.create({
  baseURL: API_BASE_URL,
  timeout: 15000,
})

http.interceptors.request.use((config) => {
  const token = getStoredToken()
  if (token) {
    config.headers = config.headers || {}
    config.headers.Authorization = `Bearer ${token}`
  }
  return config
})

http.interceptors.response.use(
  (response) => response,
  (error) => {
    const status = error?.response?.status
    const url = error?.config?.url || ''
    if (status === 401 && !url.includes('/auth/login')) {
      setStoredToken(null)
      setStoredUser(null)
      window.dispatchEvent(new CustomEvent('sas:session-expired', {
        detail: extractErrorMessage(error),
      }))
    }
    return Promise.reject(new Error(extractErrorMessage(error)))
  },
)

export function getStreamUrl(cameraId, ticket) {
  return `${API_BASE_URL}/stream/${encodeURIComponent(cameraId)}?ticket=${encodeURIComponent(ticket)}`
}

export const api = {
  // Health
  health: () => http.get('/health').then((r) => r.data),
  healthDb: () => http.get('/health/db').then((r) => r.data),

  // Auth
  login: async (username, password) => {
    const { data } = await http.post('/auth/login', { username, password })
    setStoredToken(data.access_token)
    const me = await http.get('/auth/me').then((r) => r.data)
    setStoredUser(me)
    return me
  },
  signup: async (payload) => {
    const { data } = await http.post('/auth/signup', payload)
    setStoredToken(data.access_token)
    const me = await http.get('/auth/me').then((r) => r.data)
    setStoredUser(me)
    return me
  },
  registerOnly: async (payload) => {
    const { data } = await http.post('/auth/signup', payload)
    return data
  },
  logout: async () => {
    try {
      await http.post('/auth/logout')
    } catch {
      // Clear local session even if backend token already expired
    } finally {
      setStoredToken(null)
      setStoredUser(null)
    }
  },
  getMe: () => http.get('/auth/me').then((r) => r.data),
  changePassword: (current_password, new_password) =>
    http.post('/auth/change-password', { current_password, new_password }).then((r) => r.data),
  forgotPassword: (email) => http.post('/auth/forgot-password', { email }).then((r) => r.data),
  verifyResetOtp: (email, otp) => http.post('/auth/verify-reset-otp', { email, otp }).then((r) => r.data),
  resetPassword: (email, reset_token, new_password) =>
    http.post('/auth/reset-password', { email, reset_token, new_password }).then((r) => r.data),

  // Dashboard
  getDashboardSummary: () => http.get('/dashboard/summary').then((r) => r.data),

  // Students
  listStudents: (params = {}) => http.get('/students', { params }).then((r) => r.data),
  getMyStudentProfile: () => http.get('/students/me').then((r) => r.data),
  getStudent: (id) => http.get(`/students/${id}`).then((r) => r.data),
  createStudent: (payload) => http.post('/students', payload).then((r) => r.data),
  updateStudent: (id, payload) => http.patch(`/students/${id}`, payload).then((r) => r.data),
  deactivateStudent: (id) => http.delete(`/students/${id}`).then((r) => r.data),

  // Face registration
  getFaceStatus: (studentUuid) => http.get(`/students/${studentUuid}/face/status`).then((r) => r.data),
  createFaceSession: (studentUuid, targetSamples = 10, cameraId = '0') =>
    http.post(`/students/${studentUuid}/face/session`, { target_samples: targetSamples }, { params: { camera_id: cameraId } }).then((r) => r.data),
  captureFaceSample: (studentUuid, sessionId) =>
    http.post(`/students/${studentUuid}/face/session/${sessionId}/capture`).then((r) => r.data),
  commitFaceSession: (studentUuid, sessionId) =>
    http.post(`/students/${studentUuid}/face/commit`, { session_id: sessionId }, { timeout: 45000 }).then((r) => r.data),
  cancelFaceSession: (studentUuid, sessionId) =>
    http.delete(`/students/${studentUuid}/face/session/${sessionId}`).then((r) => r.data),
  uploadFacePhoto: (studentUuid, file) => {
    const form = new FormData()
    form.append('photo', file)
    return http.post(`/students/${studentUuid}/face/upload`, form, { timeout: 45000 }).then((r) => r.data)
  },
  deleteFaceBiometrics: (studentUuid) => http.delete(`/students/${studentUuid}/face`).then((r) => r.data),

  // Cameras & Streams & Workers
  listCameras: () => http.get('/cameras').then((r) => r.data),
  getStreamTicket: (cameraId = '0') => http.post('/stream/ticket', { camera_id: String(cameraId) }).then((r) => r.data.ticket),
  listWorkers: () => http.get('/recognition/workers').then((r) => r.data),
  startWorker: (cameraId, { sessionLabel, mode = 'attendance', requireTimetable = false } = {}) => {
    const params = {}
    if (sessionLabel) params.session_label = sessionLabel
    if (mode && mode !== 'attendance') params.mode = mode
    if (requireTimetable) params.require_timetable = true
    return http.post(`/recognition/workers/${cameraId}/start`, null, { params, timeout: 30000 }).then((r) => r.data)
  },
  stopWorker: (cameraId) => http.post(`/recognition/workers/${cameraId}/stop`).then((r) => r.data),
  identifyAttendanceImage: (file) => {
    const form = new FormData()
    form.append('file', file)
    return http.post('/recognition/identify', form, { timeout: 45000 }).then((r) => r.data)
  },

  // Timetable, Faculty, Subjects & Schedule Changes
  getActiveLecture: (cameraId) =>
    http.get('/timetable/active-lecture', { params: cameraId ? { camera_id: cameraId } : {} }).then((r) => r.data),
  listFaculty: () => http.get('/timetable/faculty').then((r) => r.data),
  createFaculty: (payload) => http.post('/timetable/faculty', payload).then((r) => r.data),
  listSubjects: (params = {}) => http.get('/timetable/subjects', { params }).then((r) => r.data),
  createSubject: (payload) => http.post('/timetable/subjects', payload).then((r) => r.data),
  enrollCohort: (payload) => http.post('/timetable/enrollments/cohort', payload).then((r) => r.data),
  listTimetable: (params = {}) => http.get('/timetable/entries', { params }).then((r) => r.data),
  createTimetableEntry: (payload) => http.post('/timetable/entries', payload).then((r) => r.data),
  requestSwap: (payload) => http.post('/timetable/changes/swap', payload).then((r) => r.data),
  requestSubstitution: (payload) => http.post('/timetable/changes/substitution', payload).then((r) => r.data),
  requestCancellation: (payload) => http.post('/timetable/changes/cancel', payload).then((r) => r.data),
  requestReschedule: (payload) => http.post('/timetable/changes/reschedule', payload).then((r) => r.data),
  peerRespondChange: (id, payload) => http.post(`/timetable/changes/${id}/peer-respond`, payload).then((r) => r.data),
  adminDecideChange: (id, payload) => http.post(`/timetable/changes/${id}/admin-decide`, payload).then((r) => r.data),
  listScheduleChanges: () => http.get('/timetable/changes').then((r) => r.data),
  listScheduleNotifications: () => http.get('/timetable/notifications').then((r) => r.data),
  markNotificationRead: (id) => http.post(`/timetable/notifications/${id}/read`).then((r) => r.data),
  getAttendanceThreshold: () => http.get('/timetable/settings/threshold').then((r) => r.data),
  updateAttendanceThreshold: (payload) => http.put('/timetable/settings/threshold', payload).then((r) => r.data),
  getMyAttendanceSummary: () => http.get('/attendance/me/summary').then((r) => r.data),
  getMySubjectHistory: (params = {}) => http.get('/attendance/me/history', { params }).then((r) => r.data),

  // Attendance
  listAttendance: (params = {}) => http.get('/attendance', { params }).then((r) => r.data),
  getMyAttendance: (params = {}) => http.get('/attendance/me', { params }).then((r) => r.data),
  recentAttendance: (limit = 20) => http.get('/attendance/recent', { params: { limit } }).then((r) => r.data),
  manualAttendance: (payload) => http.post('/attendance/manual', payload).then((r) => r.data),

  // Security
  getSecuritySummary: () => http.get('/security/summary').then((r) => r.data),
  listAlerts: (params = {}) => http.get('/alerts', { params }).then((r) => r.data),
  acknowledgeAlert: (alertId) => http.post(`/alerts/${alertId}/acknowledge`).then((r) => r.data),
  resolveAlert: (alertId, resolutionNote) =>
    http.post(`/alerts/${alertId}/resolve`, { resolution_note: resolutionNote }).then((r) => r.data),
  listBlacklist: (status) =>
    http.get('/blacklist', { params: status ? { status } : {} }).then((r) => r.data),
  enrollBlacklist: ({ fullName, reason, severity = 'CRITICAL', category, notes, photo }) => {
    const form = new FormData()
    form.append('full_name', fullName)
    form.append('reason', reason)
    form.append('severity', severity)
    if (category) form.append('category', category)
    if (notes) form.append('notes', notes)
    form.append('photo', photo)
    return http.post('/blacklist', form, { timeout: 45000 }).then((r) => r.data)
  },
  deactivateBlacklist: (entryId) => http.post(`/blacklist/${entryId}/deactivate`).then((r) => r.data),
  listSecurityEvents: (params = {}) => http.get('/security/events', { params }).then((r) => r.data),
  getTrackingHistory: (query) => http.get('/security/tracking', { params: { q: query } }).then((r) => r.data),
  securityIdentifyImage: (file, cameraId) => {
    const form = new FormData()
    form.append('photo', file)
    if (cameraId) form.append('camera_id', cameraId)
    return http.post('/security/identify', form, { timeout: 45000 }).then((r) => r.data)
  },
}
