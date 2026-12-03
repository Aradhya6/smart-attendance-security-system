import React, { useState } from 'react'
import { MapPin, Search } from 'lucide-react'
import { api } from '../services/api'
import {
  Badge,
  Banner,
  EmptyState,
  LoadingBlock,
  PageHeader,
  formatDateTime,
  statusTone,
} from '../components/UI'

export default function MovementTrackingPage() {
  const [query, setQuery] = useState('')
  const [results, setResults] = useState([])
  const [searched, setSearched] = useState(false)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')

  const handleSearch = async (e) => {
    e.preventDefault()
    if (!query.trim()) {
      setError('Enter a person name, student ID, or track ID to search.')
      return
    }
    setLoading(true)
    setError('')
    setSearched(true)
    try {
      const data = await api.getTrackingHistory(query.trim())
      setResults(data || [])
    } catch (err) {
      setError(err.message)
    } finally {
      setLoading(false)
    }
  }

  return (
    <div>
      <PageHeader
        title="Movement Tracking"
        subtitle="Query cross-camera sighting history by person name, student code, or track ID."
      />

      <Banner type="error" message={error} onClose={() => setError('')} />

      <div className="card" style={{ marginBottom: 18 }}>
        <form onSubmit={handleSearch} style={{ display: 'flex', flexWrap: 'wrap', gap: 10, alignItems: 'center' }}>
          <div style={{ position: 'relative', flex: '1 1 280px' }}>
            <Search size={15} style={{ position: 'absolute', left: 10, top: 10, color: 'var(--text-muted)' }} />
            <input
              className="input"
              style={{ paddingLeft: 32 }}
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="Search person name, student ID, or track ID (e.g. Rohan, 001, trk-1)..."
            />
          </div>
          <button type="submit" className="btn btn-primary" disabled={loading}>
            {loading ? 'Searching...' : 'Search Sightings'}
          </button>
        </form>
      </div>

      <div className="card">
        {loading ? (
          <LoadingBlock label="Querying camera sightings..." />
        ) : !searched ? (
          <EmptyState
            icon={MapPin}
            title="Search movement history"
            description="Enter a person name, student code, or track ID above to view camera-wise first seen, last seen, and sighting counts."
          />
        ) : results.length === 0 ? (
          <EmptyState
            icon={MapPin}
            title={`No sightings found for "${query}"`}
            description="Try a partial name, student ID, or track ID."
          />
        ) : (
          <div className="table-wrap">
            <table className="table">
              <thead>
                <tr>
                  <th>Person</th>
                  <th>Student Code</th>
                  <th>Event Type</th>
                  <th>Camera</th>
                  <th>Location</th>
                  <th>Track ID</th>
                  <th>First Seen</th>
                  <th>Last Seen</th>
                  <th>Sightings</th>
                </tr>
              </thead>
              <tbody>
                {results.map((r, idx) => (
                  <tr key={`${r.camera_id}-${r.track_id}-${idx}`}>
                    <td><strong>{r.person_name || 'Unknown Person'}</strong></td>
                    <td>{r.student_code || '—'}</td>
                    <td><Badge tone={statusTone(r.event_type)}>{r.event_type}</Badge></td>
                    <td>{r.camera_name || r.camera_id?.slice(0, 8)}</td>
                    <td>{r.camera_location || '—'}</td>
                    <td>{r.track_id || '—'}</td>
                    <td>{formatDateTime(r.first_seen)}</td>
                    <td>{formatDateTime(r.last_seen)}</td>
                    <td><strong>{r.sighting_count}</strong></td>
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
