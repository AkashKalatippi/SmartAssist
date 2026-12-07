import React, { useCallback, useEffect, useState } from 'react'
import { Navigate, useNavigate } from 'react-router-dom'
import {
  Activity,
  AlertTriangle,
  Bell,
  CheckCircle2,
  Download,
  FileText,
  HeartPulse,
  LayoutDashboard,
  LogOut,
  Map as MapIcon,
  MessageSquare,
  Plus,
  RefreshCw,
  Search,
  Settings,
  Shield,
  Trash2,
  UserCheck,
  Users,
} from 'lucide-react'
import { apiFetch, getActiveApiBaseUrl } from '../lib/api'
import { clearStoredAdminToken, readStoredAdminToken } from '../lib/authToken'
import AudioMessagePlayer from '../components/AudioMessagePlayer'

const NAV_ITEMS = [
  { id: 'dashboard', label: 'Dashboard', icon: LayoutDashboard },
  { id: 'users', label: 'Users', icon: Users },
  { id: 'patients', label: 'Patients', icon: UserCheck },
  { id: 'live-map', label: 'Live Map', icon: MapIcon },
  { id: 'alerts', label: 'Alerts & SOS', icon: AlertTriangle },
  { id: 'medicines', label: 'Medicines', icon: HeartPulse },
  { id: 'messages', label: 'Messages', icon: MessageSquare },
  { id: 'notifications', label: 'Notifications', icon: Bell },
  { id: 'audit-logs', label: 'Audit Log', icon: FileText },
  { id: 'settings', label: 'Settings', icon: Settings },
  { id: 'health', label: 'System Health', icon: Activity },
]

export default function AdminDashboardPage() {
  const token = readStoredAdminToken()
  const navigate = useNavigate()
  const [activeTab, setActiveTab] = useState('dashboard')
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')
  const [toast, setToast] = useState('')

  const [stats, setStats] = useState(null)
  const [users, setUsers] = useState([])
  const [userSearch, setUserSearch] = useState('')
  const [userRoleFilter, setUserRoleFilter] = useState('')
  const [patients, setPatients] = useState([])
  const [patientSearch, setPatientSearch] = useState('')
  const [selectedPatientDetail, setSelectedPatientDetail] = useState(null)
  const [liveMapPatients, setLiveMapPatients] = useState([])
  const [alerts, setAlerts] = useState([])
  const [sosList, setSosList] = useState([])
  const [meds, setMeds] = useState([])
  const [messages, setMessages] = useState([])
  const [notifLogs, setNotifLogs] = useState([])
  const [auditLogs, setAuditLogs] = useState([])
  const [auditFilter, setAuditFilter] = useState('')
  const [platformSettings, setPlatformSettings] = useState(null)

  const [createUserOpen, setCreateUserOpen] = useState(false)
  const [newUser, setNewUser] = useState({ name: '', email: '', password: '', role: 'CAREGIVER' })
  const [tempPasswordInfo, setTempPasswordInfo] = useState(null)
  const [deleteTarget, setDeleteTarget] = useState(null) // { type: 'user'|'patient', id, label }
  const [deleteConfirmInput, setDeleteConfirmInput] = useState('')

  const showToast = (msg) => {
    setToast(msg)
    setTimeout(() => setToast(''), 4000)
  }

  const handleAdminAuthError = useCallback(() => {
    clearStoredAdminToken()
    navigate('/admin/login', { replace: true })
  }, [navigate])

  const loadSection = useCallback(async () => {
    if (!token) return
    setLoading(true)
    setError('')
    try {
      if (activeTab === 'dashboard' || activeTab === 'health') {
        const s = await apiFetch('/api/admin/stats', { token, allowOfflineCache: false })
        setStats(s)
      } else if (activeTab === 'users') {
        const params = new URLSearchParams()
        if (userSearch.trim()) params.set('search', userSearch.trim())
        if (userRoleFilter) params.set('role', userRoleFilter)
        const res = await apiFetch(`/api/admin/users?${params.toString()}`, { token, allowOfflineCache: false })
        setUsers(res?.items || [])
      } else if (activeTab === 'patients') {
        const params = new URLSearchParams()
        if (patientSearch.trim()) params.set('search', patientSearch.trim())
        const res = await apiFetch(`/api/admin/patients?${params.toString()}`, { token, allowOfflineCache: false })
        setPatients(res?.items || [])
      } else if (activeTab === 'live-map') {
        const res = await apiFetch('/api/admin/live-map', { token, allowOfflineCache: false })
        setLiveMapPatients(Array.isArray(res) ? res : [])
      } else if (activeTab === 'alerts') {
        const [a, s] = await Promise.all([
          apiFetch('/api/admin/alerts', { token, allowOfflineCache: false }),
          apiFetch('/api/admin/sos', { token, allowOfflineCache: false }),
        ])
        setAlerts(Array.isArray(a) ? a : [])
        setSosList(Array.isArray(s) ? s : [])
      } else if (activeTab === 'medicines') {
        const m = await apiFetch('/api/admin/medications', { token, allowOfflineCache: false })
        setMeds(Array.isArray(m) ? m : [])
      } else if (activeTab === 'messages') {
        const m = await apiFetch('/api/admin/voice-messages', { token, allowOfflineCache: false })
        setMessages(Array.isArray(m) ? m : [])
      } else if (activeTab === 'notifications') {
        const n = await apiFetch('/api/admin/notifications', { token, allowOfflineCache: false })
        setNotifLogs(Array.isArray(n) ? n : [])
      } else if (activeTab === 'audit-logs') {
        const params = new URLSearchParams()
        if (auditFilter.trim()) params.set('action', auditFilter.trim())
        const res = await apiFetch(`/api/admin/audit-logs?${params.toString()}`, { token, allowOfflineCache: false })
        setAuditLogs(res?.items || [])
      } else if (activeTab === 'settings') {
        const cfg = await apiFetch('/api/admin/settings', { token, allowOfflineCache: false })
        setPlatformSettings(cfg)
      }
    } catch (err) {
      if (err?.status === 401 || err?.status === 403) {
        handleAdminAuthError()
        return
      }
      setError(err?.message || 'Failed to load admin data.')
    } finally {
      setLoading(false)
    }
  }, [activeTab, token, userSearch, userRoleFilter, patientSearch, auditFilter, handleAdminAuthError])

  useEffect(() => {
    loadSection()
  }, [loadSection])

  if (!token) {
    return <Navigate to="/admin/login" replace />
  }

  const handleLogout = async () => {
    try {
      await apiFetch('/api/auth/admin/logout', { method: 'POST', token })
    } catch {
      // clear local token regardless
    }
    clearStoredAdminToken()
    navigate('/signin', { replace: true })
  }

  const handleCreateUser = async (e) => {
    e.preventDefault()
    try {
      await apiFetch('/api/admin/users', { method: 'POST', token, body: newUser })
      setCreateUserOpen(false)
      setNewUser({ name: '', email: '', password: '', role: 'CAREGIVER' })
      showToast('User created.')
      loadSection()
    } catch (err) {
      setError(err?.message || 'Could not create user.')
    }
  }

  const handleToggleUserActive = async (u) => {
    try {
      await apiFetch(`/api/admin/users/${u.id}`, {
        method: 'PATCH',
        token,
        body: { is_active: !u.is_active },
      })
      showToast(`${u.email} ${u.is_active ? 'deactivated' : 'activated'}.`)
      loadSection()
    } catch (err) {
      setError(err?.message || 'Could not update user.')
    }
  }

  const handleResetUserPassword = async (u) => {
    try {
      const res = await apiFetch(`/api/admin/users/${u.id}/reset-password`, { method: 'POST', token })
      setTempPasswordInfo({ email: res.email, password: res.temporary_password })
    } catch (err) {
      setError(err?.message || 'Could not reset password.')
    }
  }

  const handleConfirmDelete = async () => {
    if (!deleteTarget || deleteConfirmInput.trim() !== deleteTarget.label.trim()) return
    try {
      const endpoint =
        deleteTarget.type === 'user'
          ? `/api/admin/users/${deleteTarget.id}`
          : `/api/admin/patients/${deleteTarget.id}`
      await apiFetch(endpoint, { method: 'DELETE', token })
      setDeleteTarget(null)
      setDeleteConfirmInput('')
      showToast(`${deleteTarget.label} deleted.`)
      loadSection()
    } catch (err) {
      setError(err?.message || 'Deletion failed.')
    }
  }

  const handleSaveSettings = async (e) => {
    e.preventDefault()
    if (!platformSettings) return
    try {
      const updated = await apiFetch('/api/admin/settings', {
        method: 'PATCH',
        token,
        body: platformSettings,
      })
      setPlatformSettings(updated)
      showToast('Platform settings saved.')
    } catch (err) {
      setError(err?.message || 'Could not save settings.')
    }
  }

  const handleExport = async (resource, format) => {
    const base = getActiveApiBaseUrl()
    const url = `${base}/api/admin/export?resource=${resource}&format=${format}`
    const resp = await fetch(url, { headers: { Authorization: `Bearer ${token}` } })
    if (!resp.ok) {
      setError('Export failed.')
      return
    }
    const blob = await resp.blob()
    const objUrl = URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = objUrl
    a.download = `smartassist-${resource}.${format}`
    a.click()
    URL.revokeObjectURL(objUrl)
  }

  return (
    <div className="min-h-screen bg-slate-50 flex flex-col md:flex-row font-sans">
      {/* Sidebar */}
      <aside className="w-full md:w-64 bg-white border-b md:border-b-0 md:border-r border-slate-200 p-4 flex flex-col justify-between shrink-0">
        <div className="space-y-4">
          <div className="flex items-center gap-2.5 px-2 py-1">
            <div className="w-9 h-9 rounded-xl bg-teal-600 text-white flex items-center justify-center">
              <Shield className="w-5 h-5" />
            </div>
            <div>
              <div className="font-extrabold text-base text-slate-900 leading-tight">
                Smart<span className="text-teal-600">Assist</span>
              </div>
              <div className="text-[11px] font-bold text-slate-500 uppercase tracking-wider">Admin Console</div>
            </div>
          </div>

          <nav className="flex md:flex-col gap-1 overflow-x-auto pb-1 md:pb-0">
            {NAV_ITEMS.map((item) => {
              const Icon = item.icon
              const active = activeTab === item.id
              return (
                <button
                  key={item.id}
                  type="button"
                  onClick={() => setActiveTab(item.id)}
                  className={`flex items-center gap-2.5 px-3 py-2.5 rounded-xl text-xs font-bold whitespace-nowrap cursor-pointer transition-colors ${
                    active ? 'bg-teal-50 text-teal-700 border border-teal-200' : 'text-slate-600 hover:bg-slate-100'
                  }`}
                >
                  <Icon className="w-4 h-4 shrink-0" />
                  <span>{item.label}</span>
                </button>
              )
            })}
          </nav>
        </div>

        <button
          type="button"
          onClick={handleLogout}
          className="mt-4 flex items-center justify-center gap-2 px-3 py-2.5 rounded-xl bg-rose-50 hover:bg-rose-100 text-rose-700 text-xs font-bold cursor-pointer"
        >
          <LogOut className="w-4 h-4" />
          Sign Out
        </button>
      </aside>

      {/* Main Content */}
      <main className="flex-1 p-5 md:p-8 space-y-6 overflow-y-auto">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <h1 className="text-xl font-black text-slate-900 m-0 capitalize">
            {NAV_ITEMS.find((i) => i.id === activeTab)?.label || 'Admin'}
          </h1>
          <button
            type="button"
            onClick={loadSection}
            className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-xl bg-white border border-slate-200 text-xs font-bold text-slate-700 hover:bg-slate-50 cursor-pointer"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${loading ? 'animate-spin' : ''}`} />
            Refresh
          </button>
        </div>

        {toast && (
          <div className="p-3 rounded-xl bg-emerald-50 border border-emerald-200 text-emerald-800 text-xs font-bold flex items-center gap-2">
            <CheckCircle2 className="w-4 h-4" />
            {toast}
          </div>
        )}

        {error && (
          <div role="alert" className="p-3 rounded-xl bg-rose-50 border border-rose-200 text-rose-700 text-xs font-semibold">
            {error}
          </div>
        )}

        {tempPasswordInfo && (
          <div className="p-4 rounded-2xl bg-amber-50 border border-amber-200 text-xs space-y-1">
            <div className="font-bold text-amber-900">Temporary Password (shown once):</div>
            <div className="font-mono">
              Email: <strong>{tempPasswordInfo.email}</strong> | Password:{' '}
              <strong className="text-rose-700 select-all">{tempPasswordInfo.password}</strong>
            </div>
            <button
              type="button"
              onClick={() => setTempPasswordInfo(null)}
              className="mt-1 text-[11px] font-bold text-amber-800 underline cursor-pointer"
            >
              Dismiss
            </button>
          </div>
        )}

        {activeTab === 'dashboard' && stats && (
          <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
            {[
              { label: 'Caregivers', val: stats.users_by_role?.CAREGIVER || 0 },
              { label: 'Active Patients', val: stats.active_patients },
              { label: 'Sharing Now (5m)', val: stats.active_sharing_now },
              { label: 'Open Alerts', val: stats.open_alerts },
              { label: 'Open SOS', val: stats.open_sos },
              { label: 'Missed Doses Today', val: stats.missed_doses_today },
              { label: 'Messages Today', val: stats.messages_today },
              { label: 'Database', val: stats.database_ok ? 'Connected' : 'Error' },
            ].map((c) => (
              <div key={c.label} className="bg-white rounded-2xl border border-slate-200 p-4 shadow-xs">
                <div className="text-xs font-semibold text-slate-500">{c.label}</div>
                <div className="text-2xl font-black text-slate-900 mt-1">{c.val}</div>
              </div>
            ))}
          </div>
        )}

        {activeTab === 'users' && (
          <div className="space-y-4">
            <div className="flex flex-wrap items-center gap-2 justify-between">
              <div className="flex flex-wrap items-center gap-2">
                <div className="relative">
                  <Search className="w-3.5 h-3.5 text-slate-400 absolute left-3 top-1/2 -translate-y-1/2" />
                  <input
                    value={userSearch}
                    onChange={(e) => setUserSearch(e.target.value)}
                    placeholder="Search name or email..."
                    className="pl-8 pr-3 py-2 text-xs rounded-xl border border-slate-200 bg-white"
                  />
                </div>
                <select
                  value={userRoleFilter}
                  onChange={(e) => setUserRoleFilter(e.target.value)}
                  className="px-3 py-2 text-xs rounded-xl border border-slate-200 bg-white"
                >
                  <option value="">All Roles</option>
                  <option value="CAREGIVER">Caregiver</option>
                  <option value="PATIENT">Patient</option>
                  <option value="ADMIN">Admin</option>
                </select>
              </div>
              <button
                type="button"
                onClick={() => setCreateUserOpen(true)}
                className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-xl bg-teal-600 text-white text-xs font-bold cursor-pointer"
              >
                <Plus className="w-3.5 h-3.5" /> Create User
              </button>
            </div>

            {createUserOpen && (
              <form onSubmit={handleCreateUser} className="bg-white rounded-2xl border border-slate-200 p-4 grid grid-cols-1 sm:grid-cols-4 gap-3">
                <input required placeholder="Name" value={newUser.name} onChange={(e) => setNewUser({ ...newUser, name: e.target.value })} className="px-3 py-2 text-xs border border-slate-200 rounded-xl" />
                <input required type="email" placeholder="Email" value={newUser.email} onChange={(e) => setNewUser({ ...newUser, email: e.target.value })} className="px-3 py-2 text-xs border border-slate-200 rounded-xl" />
                <input required type="password" minLength={8} placeholder="Password (8+)" value={newUser.password} onChange={(e) => setNewUser({ ...newUser, password: e.target.value })} className="px-3 py-2 text-xs border border-slate-200 rounded-xl" />
                <div className="flex gap-2">
                  <select value={newUser.role} onChange={(e) => setNewUser({ ...newUser, role: e.target.value })} className="px-2 py-2 text-xs border border-slate-200 rounded-xl">
                    <option value="CAREGIVER">Caregiver</option>
                    <option value="ADMIN">Admin</option>
                  </select>
                  <button type="submit" className="px-3 py-2 rounded-xl bg-teal-600 text-white text-xs font-bold cursor-pointer">Save</button>
                </div>
              </form>
            )}

            <div className="bg-white rounded-2xl border border-slate-200 overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead className="bg-slate-50 border-b border-slate-200 text-slate-600">
                  <tr>
                    <th className="p-3">Name</th>
                    <th className="p-3">Email</th>
                    <th className="p-3">Role</th>
                    <th className="p-3">Status</th>
                    <th className="p-3 text-right">Actions</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {users.map((u) => (
                    <tr key={u.id}>
                      <td className="p-3 font-bold text-slate-900">{u.name}</td>
                      <td className="p-3 text-slate-600">{u.email}</td>
                      <td className="p-3">{u.role}</td>
                      <td className="p-3">{u.is_active ? 'Active' : 'Inactive'}</td>
                      <td className="p-3 text-right space-x-2 whitespace-nowrap">
                        <button type="button" onClick={() => handleToggleUserActive(u)} className="px-2 py-1 rounded-lg bg-slate-100 font-semibold cursor-pointer">
                          {u.is_active ? 'Deactivate' : 'Activate'}
                        </button>
                        <button type="button" onClick={() => handleResetUserPassword(u)} className="px-2 py-1 rounded-lg bg-teal-50 text-teal-700 font-semibold cursor-pointer">
                          Reset Pwd
                        </button>
                        <button type="button" onClick={() => setDeleteTarget({ type: 'user', id: u.id, label: u.email })} className="px-2 py-1 rounded-lg bg-rose-50 text-rose-700 font-semibold cursor-pointer">
                          Delete
                        </button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        )}

        {activeTab === 'patients' && (
          <div className="space-y-4">
            <input
              value={patientSearch}
              onChange={(e) => setPatientSearch(e.target.value)}
              placeholder="Search patient name..."
              className="px-3 py-2 text-xs rounded-xl border border-slate-200 bg-white w-full max-w-xs"
            />
            <div className="bg-white rounded-2xl border border-slate-200 overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead className="bg-slate-50 border-b border-slate-200 text-slate-600">
                  <tr>
                    <th className="p-3">Name</th>
                    <th className="p-3">Status</th>
                    <th className="p-3">Geofence</th>
                    <th className="p-3 text-right">Actions</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {patients.map((p) => (
                    <tr key={p.id}>
                      <td className="p-3 font-bold text-slate-900">{p.name}</td>
                      <td className="p-3">{p.status}</td>
                      <td className="p-3">{p.last_geofence_state || 'UNKNOWN'}</td>
                      <td className="p-3 text-right space-x-2 whitespace-nowrap">
                        <button
                          type="button"
                          onClick={async () => {
                            const detail = await apiFetch(`/api/admin/patients/${p.id}`, { token, allowOfflineCache: false })
                            setSelectedPatientDetail(detail)
                          }}
                          className="px-2 py-1 rounded-lg bg-slate-100 font-semibold cursor-pointer"
                        >
                          Details
                        </button>
                        <button
                          type="button"
                          onClick={() => setDeleteTarget({ type: 'patient', id: p.id, label: p.name })}
                          className="px-2 py-1 rounded-lg bg-rose-50 text-rose-700 font-semibold cursor-pointer"
                        >
                          <Trash2 className="w-3 h-3 inline mr-1" />Delete
                        </button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>

            {selectedPatientDetail && (
              <div className="bg-white rounded-2xl border border-slate-200 p-4 space-y-2 text-xs">
                <div className="flex justify-between items-center">
                  <h3 className="font-black text-sm m-0">{selectedPatientDetail.patient.name}</h3>
                  <button type="button" onClick={() => setSelectedPatientDetail(null)} className="text-slate-500 font-bold cursor-pointer">Close</button>
                </div>
                <div>Caregivers: {selectedPatientDetail.caregivers.map((c) => c.email).join(', ') || 'None'}</div>
                <div>Safe Zones: {selectedPatientDetail.safe_zones.map((z) => `${z.name} (${z.radius_meters}m)`).join(', ') || 'None'}</div>
                <div>Latest Location: {selectedPatientDetail.latest_location ? `${selectedPatientDetail.latest_location.latitude}, ${selectedPatientDetail.latest_location.longitude}` : 'None'}</div>
              </div>
            )}
          </div>
        )}

        {activeTab === 'live-map' && (
          <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
            {liveMapPatients.map((p) => (
              <div key={p.id} className="bg-white rounded-2xl border border-slate-200 p-4 text-xs space-y-1">
                <div className="font-bold text-slate-900">{p.name}</div>
                <div className="text-slate-500">Geofence: {p.last_geofence_state || 'NO_LOCATION'}</div>
                <div className="text-slate-600 font-mono">
                  {p.latest_location ? `${p.latest_location.latitude.toFixed(5)}, ${p.latest_location.longitude.toFixed(5)}` : 'No GPS coordinates yet'}
                </div>
              </div>
            ))}
          </div>
        )}

        {activeTab === 'alerts' && (
          <div className="space-y-4">
            <div className="bg-white rounded-2xl border border-slate-200 p-4 space-y-2">
              <h3 className="font-bold text-sm m-0">Recent Alerts ({alerts.length})</h3>
              {alerts.map((a) => (
                <div key={a.id} className="p-2.5 rounded-xl bg-slate-50 border border-slate-100 text-xs flex justify-between">
                  <span><strong>[{a.severity}] {a.alert_type}</strong> — {a.reason}</span>
                  <span className="font-bold">{a.status}</span>
                </div>
              ))}
            </div>
            <div className="bg-white rounded-2xl border border-slate-200 p-4 space-y-2">
              <h3 className="font-bold text-sm m-0">SOS Events ({sosList.length})</h3>
              {sosList.map((s) => (
                <div key={s.id} className="p-2.5 rounded-xl bg-rose-50 border border-rose-100 text-xs flex justify-between">
                  <span>Patient {s.patient_id.slice(0, 8)}</span>
                  <span className="font-bold">{s.status}</span>
                </div>
              ))}
            </div>
          </div>
        )}

        {activeTab === 'medicines' && (
          <div className="bg-white rounded-2xl border border-slate-200 p-4 space-y-2 text-xs">
            {meds.map((m) => (
              <div key={m.id} className="p-2.5 rounded-xl bg-slate-50 flex justify-between">
                <span><strong>{m.name}</strong> ({m.dosage})</span>
                <span>{m.is_active ? 'Active' : 'Paused'}</span>
              </div>
            ))}
          </div>
        )}

        {activeTab === 'messages' && (
          <div className="space-y-3">
            {messages.map((m) => (
              <div key={m.id} className="bg-white rounded-2xl border border-slate-200 p-4 text-xs space-y-2">
                <div className="flex justify-between">
                  <strong>{m.sender_role} (Patient {m.patient_id.slice(0, 8)})</strong>
                  <span className="text-slate-500">{m.created_at}</span>
                </div>
                {m.text_content && <p className="m-0">{m.text_content}</p>}
                {m.has_audio && (
                  <AudioMessagePlayer
                    audioUrl={`/api/admin/voice-messages/${m.id}/audio`}
                    messageId={m.id}
                    duration={m.duration_seconds}
                    token={token}
                  />
                )}
              </div>
            ))}
          </div>
        )}

        {activeTab === 'notifications' && (
          <div className="bg-white rounded-2xl border border-slate-200 p-4 space-y-2 text-xs">
            {notifLogs.map((n) => (
              <div key={n.id} className="p-2.5 rounded-xl bg-slate-50 flex justify-between gap-2">
                <span><strong>{n.channel}</strong>: {n.message}</span>
                <span className="font-bold">{n.status}</span>
              </div>
            ))}
          </div>
        )}

        {activeTab === 'audit-logs' && (
          <div className="space-y-3">
            <input
              value={auditFilter}
              onChange={(e) => setAuditFilter(e.target.value)}
              placeholder="Filter by action (e.g. ADMIN_LOGIN)..."
              className="px-3 py-2 text-xs rounded-xl border border-slate-200 bg-white w-full max-w-xs"
            />
            <div className="bg-white rounded-2xl border border-slate-200 overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead className="bg-slate-50 border-b border-slate-200">
                  <tr>
                    <th className="p-3">Time</th>
                    <th className="p-3">Actor</th>
                    <th className="p-3">Action</th>
                    <th className="p-3">Target</th>
                    <th className="p-3">Result</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {auditLogs.map((log) => (
                    <tr key={log.id}>
                      <td className="p-3 text-slate-500 whitespace-nowrap">{log.created_at}</td>
                      <td className="p-3 font-semibold">{log.actor_email}</td>
                      <td className="p-3 font-mono">{log.action}</td>
                      <td className="p-3">{log.target_type} {log.target_id?.slice(0, 8)}</td>
                      <td className="p-3 font-bold">{log.result}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        )}

        {activeTab === 'settings' && platformSettings && (
          <form onSubmit={handleSaveSettings} className="bg-white rounded-2xl border border-slate-200 p-5 max-w-lg space-y-3 text-xs">
            {Object.entries(platformSettings).map(([key, val]) => (
              <div key={key} className="flex items-center justify-between gap-4">
                <label className="font-bold text-slate-700">{key}</label>
                <input
                  type="number"
                  value={val}
                  onChange={(e) => setPlatformSettings({ ...platformSettings, [key]: Number(e.target.value) })}
                  className="w-28 px-3 py-1.5 rounded-xl border border-slate-200 text-right font-mono"
                />
              </div>
            ))}
            <button type="submit" className="px-4 py-2 rounded-xl bg-teal-600 text-white font-bold cursor-pointer">
              Save Platform Settings
            </button>
          </form>
        )}

        {activeTab === 'health' && stats && (
          <div className="bg-white rounded-2xl border border-slate-200 p-5 space-y-4 text-xs max-w-xl">
            <div>Database: <strong>{stats.database_ok ? 'Healthy' : 'Degraded'}</strong></div>
            <div>Scheduler Heartbeat: <strong>{stats.scheduler_last_tick || 'Pending'}</strong></div>
            <div>API Version: <strong>{stats.version}</strong></div>
            <div className="pt-3 border-t border-slate-100 flex flex-wrap gap-2">
              <button type="button" onClick={() => handleExport('users', 'csv')} className="inline-flex items-center gap-1 px-3 py-2 rounded-xl bg-slate-100 font-bold cursor-pointer">
                <Download className="w-3.5 h-3.5" /> Export Users CSV
              </button>
              <button type="button" onClick={() => handleExport('patients', 'csv')} className="inline-flex items-center gap-1 px-3 py-2 rounded-xl bg-slate-100 font-bold cursor-pointer">
                <Download className="w-3.5 h-3.5" /> Export Patients CSV
              </button>
              <button type="button" onClick={() => handleExport('alerts', 'json')} className="inline-flex items-center gap-1 px-3 py-2 rounded-xl bg-slate-100 font-bold cursor-pointer">
                <Download className="w-3.5 h-3.5" /> Export Alerts JSON
              </button>
            </div>
          </div>
        )}
      </main>

      {/* Typed confirmation modal for destructive delete */}
      {deleteTarget && (
        <div role="dialog" aria-modal="true" className="fixed inset-0 z-50 bg-slate-900/60 flex items-center justify-center p-4">
          <div className="bg-white rounded-3xl max-w-md w-full p-6 space-y-4 border border-slate-200 shadow-2xl">
            <h3 className="font-black text-base text-rose-700 m-0">Confirm Permanent Deletion</h3>
            <p className="text-xs text-slate-600 m-0">
              Type <strong>{deleteTarget.label}</strong> to confirm deletion.
            </p>
            <input
              value={deleteConfirmInput}
              onChange={(e) => setDeleteConfirmInput(e.target.value)}
              placeholder={deleteTarget.label}
              className="w-full px-3 py-2 text-xs border border-slate-200 rounded-xl"
            />
            <div className="flex justify-end gap-2">
              <button
                type="button"
                onClick={() => {
                  setDeleteTarget(null)
                  setDeleteConfirmInput('')
                }}
                className="px-4 py-2 rounded-xl border border-slate-200 text-xs font-bold cursor-pointer"
              >
                Cancel
              </button>
              <button
                type="button"
                disabled={deleteConfirmInput.trim() !== deleteTarget.label.trim()}
                onClick={handleConfirmDelete}
                className="px-4 py-2 rounded-xl bg-rose-600 text-white text-xs font-bold disabled:opacity-40 cursor-pointer"
              >
                Permanently Delete
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  )
}
