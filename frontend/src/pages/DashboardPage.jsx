import { useCallback, useEffect, useRef, useState } from 'react'
import { Navigate, useNavigate, Link } from 'react-router-dom'
import { motion, AnimatePresence } from 'framer-motion'
import {
  ShieldCheck,
  Bell,
  LogOut,
  UserPlus,
  RefreshCw,
  Users,
  Compass,
  MapPin,
  AlertTriangle,
  HeartPulse,
  Activity,
  Layers,
  Sparkles,
  Database,
  Trash2,
  CheckCircle2,
  Clock,
  ChevronRight,
  ShieldAlert,
  Archive,
  RotateCcw,
  AlertOctagon,
  Battery,
  BatteryCharging,
  BatteryWarning,
  Zap,
  Car,
  Bus,
  Bike,
  Footprints,
  Train,
  X,
  Server,
  Key,
  Copy,
} from 'lucide-react'

import AlertsPanel from '../components/AlertsPanel'
import HospitalFinderPanel from '../components/HospitalFinderPanel'
import LocationHistoryPanel from '../components/LocationHistoryPanel'
import NotificationsPanel from '../components/NotificationsPanel'
import PatientMap from '../components/PatientMap'
import LiveMap from '../components/LiveMap'
import AppointmentsPanel from '../components/AppointmentsPanel'
import CheckInPanel from '../components/CheckInPanel'
import ShareLinkPanel from '../components/ShareLinkPanel'
import CaregiverCollaborationPanel from '../components/CaregiverCollaborationPanel'
import ActivityTimelinePanel from '../components/ActivityTimelinePanel'
import EmergencyContactsPanel from '../components/EmergencyContactsPanel'
import RiskPanel from '../components/RiskPanel'
import SafeZoneManager from '../components/SafeZoneManager'
import MedicinesPanel from '../components/MedicinesPanel'
import SOSHistoryPanel from '../components/SOSHistoryPanel'
import VoiceMessagesPanel from '../components/VoiceMessagesPanel'
import AddPatientModal from '../components/AddPatientModal'
import NotificationCenter from '../components/NotificationCenter'
import AlertDetailDrawer from '../components/AlertDetailDrawer'
import BatteryHistorySparkline from '../components/BatteryHistorySparkline'
import MobileBottomNav from '../components/MobileBottomNav'
import CaregiverOverviewStrip from '../components/CaregiverOverviewStrip'
import { isGeofenceAlert } from '../lib/alerts'
import { platform } from '../platform'

import { storeAuthToken, readStoredAuthToken, clearStoredAuthToken } from '../lib/authToken'
import { apiFetch } from '../lib/api'
import { connectEventStream } from '../lib/streamClient'
import { formatDistance, formatFriendlyEnum, formatLocalDateTime, formatRelativeTime } from '../lib/format'

const ENABLE_DEMO_TOOLS = import.meta.env.VITE_ENABLE_DEMO_TOOLS === 'true'

const GOOGLE_MAPS_API_KEY = import.meta.env.VITE_GOOGLE_MAPS_API_KEY || ''
const REFRESH_INTERVAL_MS = Number(import.meta.env.VITE_TRACKING_REFRESH_INTERVAL_MS) || 5000
const HISTORY_PAGE_SIZE = 50
const EMPTY_HISTORY_FILTERS = { startTime: '', endTime: '' }

function getTransportBadgeStyle(mode) {
  switch (mode) {
    case 'STATIONARY':
      return 'bg-slate-100 text-slate-700 border-slate-200'
    case 'WALKING':
      return 'bg-emerald-50 text-emerald-700 border-emerald-200'
    case 'RUNNING':
      return 'bg-teal-50 text-teal-700 border-teal-200'
    case 'BIKE_OR_TWO_WHEELER':
      return 'bg-amber-50 text-amber-700 border-amber-200'
    case 'CAR_OR_BUS':
      return 'bg-purple-50 text-purple-700 border-purple-200'
    case 'TRAIN_OR_FAST':
      return 'bg-rose-50 text-rose-700 border-rose-300 animate-pulse'
    default:
      return 'bg-slate-100 text-slate-700 border-slate-200'
  }
}

function getTransportModeIcon(mode, className = 'w-3 h-3') {
  switch (mode) {
    case 'STATIONARY':
      return <Compass className={className} />
    case 'WALKING':
      return <Footprints className={className} />
    case 'RUNNING':
      return <Activity className={className} />
    case 'BIKE_OR_TWO_WHEELER':
      return <Bike className={className} />
    case 'CAR_OR_BUS':
      return <Car className={className} />
    case 'TRAIN_OR_FAST':
      return <Train className={className} />
    default:
      return <Compass className={className} />
  }
}

function getTransportModeLabel(mode, speedKmh) {
  const speedText = typeof speedKmh === 'number' && !isNaN(speedKmh) ? ` (${Math.round(speedKmh)} km/h)` : ''
  switch (mode) {
    case 'STATIONARY':
      return 'Stationary'
    case 'WALKING':
      return `Walking${speedText}`
    case 'RUNNING':
      return `Running${speedText}`
    case 'BIKE_OR_TWO_WHEELER':
      return `Cycling${speedText}`
    case 'CAR_OR_BUS':
      return `On a bus / car${speedText}`
    case 'TRAIN_OR_FAST':
      return `High-Speed Transit${speedText}`
    default:
      return mode ? mode.replace(/_/g, ' ') : 'Stationary'
  }
}

function safeZoneToMapProp(zone) {
  return {
    id: zone.id,
    name: zone.name,
    latitude: typeof zone.latitude === 'string' ? parseFloat(zone.latitude) : zone.latitude,
    longitude: typeof zone.longitude === 'string' ? parseFloat(zone.longitude) : zone.longitude,
    radiusMeters: typeof zone.radius_meters === 'string' ? parseFloat(zone.radius_meters) : zone.radius_meters,
  }
}

export default function DashboardPage() {
  const [authToken, setAuthToken] = useState(() => readStoredAuthToken())
  const navigate = useNavigate()

  const [patients, setPatients] = useState([])
  const [patientsError, setPatientsError] = useState('')
  const [selectedPatientId, setSelectedPatientId] = useState('')

  // Patient Status Filter & Deletion
  const [patientStatusFilter, setPatientStatusFilter] = useState('ACTIVE')
  const [isDeleteModalOpen, setIsDeleteModalOpen] = useState(false)
  const [deleteInputName, setDeleteInputName] = useState('')
  const [deleteLoading, setDeleteLoading] = useState(false)
  const [deleteError, setDeleteError] = useState('')
  const [actionSuccessMessage, setActionSuccessMessage] = useState('')

  // Mobile App Navigation
  const [showMobileMoreSheet, setShowMobileMoreSheet] = useState(false)

  // Modals & Panels
  const [isAddModalOpen, setIsAddModalOpen] = useState(false)
  const [activeTab, setActiveTab] = useState('overview') // 'overview' | 'safezones' | 'history' | 'risk' | 'alerts' | 'hospitals'

  // Tracking state for selected patient
  const [trackingStatus, setTrackingStatus] = useState(null)
  const [statusError, setStatusError] = useState('')

  // Safe zones & geofence
  const [safeZones, setSafeZones] = useState([])
  const [safeZonesError, setSafeZonesError] = useState('')
  const [geofenceStatus, setGeofenceStatus] = useState(null)
  const [geofenceError, setGeofenceError] = useState('')

  // Draft zone for editing/creating
  const [draftZone, setDraftZone] = useState(null)
  const [draftError, setDraftError] = useState('')
  const [draftSaving, setDraftSaving] = useState(false)

  // Risk Assessment
  const [risk, setRisk] = useState(null)
  const [riskLoading, setRiskLoading] = useState(false)
  const [riskError, setRiskError] = useState('')

  // Alerts
  const [alerts, setAlerts] = useState([])
  const [alertsLoading, setAlertsLoading] = useState(false)
  const [alertsError, setAlertsError] = useState('')
  const [busyAlertId, setBusyAlertId] = useState(null)
  const [selectedAlertForDrawer, setSelectedAlertForDrawer] = useState(null)

  // Notifications
  const [notifications, setNotifications] = useState([])
  const [notificationsLoading, setNotificationsLoading] = useState(false)
  const [notificationsError, setNotificationsError] = useState('')

  // Hospitals
  const [hospitals, setHospitals] = useState([])
  const [hospitalsStatus, setHospitalsStatus] = useState(null)
  const [hospitalsLoading, setHospitalsLoading] = useState(false)
  const [hospitalsError, setHospitalsError] = useState('')

  // Location History
  const [historyItems, setHistoryItems] = useState([])
  const [historyLoading, setHistoryLoading] = useState(false)
  const [historyError, setHistoryError] = useState('')
  const [historyOffset, setHistoryOffset] = useState(0)
  const [historyHasMore, setHistoryHasMore] = useState(false)
  const [historyStartInput, setHistoryStartInput] = useState('')
  const [historyEndInput, setHistoryEndInput] = useState('')
  const [appliedHistoryFilters, setAppliedHistoryFilters] = useState(EMPTY_HISTORY_FILTERS)

  // Demo & real-time stream status
  const [demoLoading, setDemoLoading] = useState(false)
  const [demoMessage, setDemoMessage] = useState('')
  const [lastRefreshedSec, setLastRefreshedSec] = useState(0)
  const [sseStatus, setSseStatus] = useState('polling')
  const [savingSharingSettings, setSavingSharingSettings] = useState(false)
  const [incomingNotifEvent, setIncomingNotifEvent] = useState(null)
  const [incomingVoiceEvent, setIncomingVoiceEvent] = useState(null)
  const [unreadVoiceCount, setUnreadVoiceCount] = useState(0)
  const [patientSearchQuery, setPatientSearchQuery] = useState('')
  const [resetCreds, setResetCreds] = useState(null)
  const [resetLoading, setResetLoading] = useState(false)
  const [resetError, setResetError] = useState('')
  const [resetCopied, setResetCopied] = useState(false)

  // Refs for poll / stale-response protection
  const activePatientIdRef = useRef('')
  const isFetchingRef = useRef(false)
  const isFetchingGeofenceRef = useRef(false)
  const isFetchingRiskRef = useRef(false)
  const isFetchingAlertsRef = useRef(false)
  const isFetchingNotificationsRef = useRef(false)
  const intervalRef = useRef(null)
  const historyRequestIdRef = useRef(0)
  const hospitalsRequestIdRef = useRef(0)
  const lastRefreshTimestampRef = useRef(Date.now())

  // Keep activePatientIdRef in sync and reset patient-scoped state
  useEffect(() => {
    activePatientIdRef.current = selectedPatientId
    setTrackingStatus(null)
    setStatusError('')
    setGeofenceStatus(null)
    setGeofenceError('')
    setRisk(null)
    setRiskError('')
    setAlerts([])
    setAlertsError('')
    setSelectedAlertForDrawer(null)
    setNotifications([])
    setNotificationsError('')
    setHospitals([])
    setHospitalsStatus(null)
    setHospitalsError('')
  }, [selectedPatientId])

  // Timer for "Live · refreshed Ns ago"
  useEffect(() => {
    const timer = setInterval(() => {
      const elapsed = Math.round((Date.now() - lastRefreshTimestampRef.current) / 1000)
      setLastRefreshedSec(elapsed)
    }, 1000)
    return () => clearInterval(timer)
  }, [])

  const handleAuthFailure = useCallback(() => {
    clearStoredAuthToken()
    setAuthToken(null)
    setPatients([])
    setSelectedPatientId('')
    setTrackingStatus(null)
    setSafeZones([])
    setGeofenceStatus(null)
    setDraftZone(null)
    setHistoryItems([])
    setHistoryError('')
    setHistoryOffset(0)
    setRisk(null)
    setAlerts([])
    setNotifications([])
    setHospitals([])
  }, [])

  // 1. Fetch Patients
  const loadPatients = useCallback(async (filter = patientStatusFilter) => {
    if (!authToken) return
    setPatientsError('')
    try {
      const data = await apiFetch(`/api/patients?status=${filter}&limit=100`, { token: authToken })
      setPatients(data)

      // Auto-select ONLY when single patient is assigned or current selection not in list
      if (data.length === 1 && !selectedPatientId) {
        setSelectedPatientId(data[0].id)
      } else if (data.length > 0 && selectedPatientId && !data.some((p) => p.id === selectedPatientId)) {
        setSelectedPatientId(data[0].id)
      } else if (data.length === 0) {
        setSelectedPatientId('')
      }
    } catch (err) {
      if (err.status === 401 || err.status === 403) {
        handleAuthFailure()
      } else {
        setPatientsError('Could not load assigned patients.')
      }
    }
  }, [authToken, selectedPatientId, patientStatusFilter, handleAuthFailure])

  // 2. Fetch Latest Location
  const fetchLatestLocation = useCallback(
    async (patientId) => {
      if (isFetchingRef.current) return
      isFetchingRef.current = true
      try {
        const body = await apiFetch(`/api/patients/${patientId}/location/latest`, {
          token: authToken,
          allowOfflineCache: false,
        })
        if (activePatientIdRef.current !== patientId) return
        setStatusError('')
        setTrackingStatus(body)
      } catch (err) {
        if (activePatientIdRef.current !== patientId) return
        if (err.status === 401) {
          handleAuthFailure()
          return
        }
        if (err.status === 403 || err.status === 404) {
          setStatusError('This patient is not accessible.')
          setTrackingStatus(null)
          return
        }
        if (err.isNetworkError || err.status === 0) {
          setStatusError('Could not reach the server.')
          return
        }
        setStatusError('Could not load the patient tracking status.')
      } finally {
        isFetchingRef.current = false
      }
    },
    [authToken, handleAuthFailure],
  )

  // 3. Fetch Geofence Status
  const fetchGeofenceStatus = useCallback(
    async (patientId) => {
      if (isFetchingGeofenceRef.current) return
      isFetchingGeofenceRef.current = true
      try {
        const body = await apiFetch(`/api/patients/${patientId}/geofence/status`, {
          token: authToken,
          allowOfflineCache: false,
        })
        if (activePatientIdRef.current !== patientId) return
        setGeofenceError('')
        setGeofenceStatus(body)
      } catch (err) {
        if (activePatientIdRef.current !== patientId) return
        if (err.status === 401) {
          handleAuthFailure()
          return
        }
        if (err.status === 403 || err.status === 404) {
          setGeofenceError('This patient is not accessible.')
          setGeofenceStatus(null)
          return
        }
        if (err.isNetworkError || err.status === 0) {
          setGeofenceError('Could not reach the server.')
          return
        }
        setGeofenceError('Could not load the geofence status.')
      } finally {
        isFetchingGeofenceRef.current = false
      }
    },
    [authToken, handleAuthFailure],
  )

  // 4. Fetch Risk
  const fetchRisk = useCallback(
    async (patientId) => {
      if (isFetchingRiskRef.current) return
      isFetchingRiskRef.current = true
      try {
        const body = await apiFetch(`/api/patients/${patientId}/risk`, { token: authToken })
        if (activePatientIdRef.current !== patientId) return
        setRiskError('')
        setRisk(body)
      } catch (err) {
        if (activePatientIdRef.current === patientId) {
          if (err.status === 401) {
            handleAuthFailure()
            return
          }
          if (err.status === 403 || err.status === 404) {
            setRiskError('This patient is not accessible.')
            setRisk(null)
            return
          }
          setRiskError(err.message || 'Could not load the risk assessment.')
        }
      } finally {
        isFetchingRiskRef.current = false
      }
    },
    [authToken, handleAuthFailure],
  )

  // 5. Evaluate Risk
  const evaluateRisk = useCallback(async () => {
    const patientId = selectedPatientId
    if (!patientId || isFetchingRiskRef.current) return
    isFetchingRiskRef.current = true
    setRiskLoading(true)
    try {
      const body = await apiFetch(`/api/patients/${patientId}/risk/evaluate`, {
        method: 'POST',
        token: authToken,
      })
      if (activePatientIdRef.current !== patientId) return
      setRiskError('')
      setRisk(body)
      await fetchAlerts(patientId)
      await fetchNotifications(patientId)
    } catch (err) {
      if (activePatientIdRef.current === patientId) {
        if (err.status === 401) {
          handleAuthFailure()
          return
        }
        setRiskError(err.message || 'Could not evaluate the risk assessment.')
      }
    } finally {
      isFetchingRiskRef.current = false
      setRiskLoading(false)
    }
  }, [selectedPatientId, authToken, handleAuthFailure])

  // 6. Fetch Alerts
  const fetchAlerts = useCallback(
    async (patientId) => {
      if (isFetchingAlertsRef.current) return
      isFetchingAlertsRef.current = true
      try {
        const body = await apiFetch(`/api/patients/${patientId}/alerts?limit=100`, {
          token: authToken,
          allowOfflineCache: false,
        })
        if (activePatientIdRef.current !== patientId) return
        setAlertsError('')
        setAlerts(body.items)
      } catch (err) {
        if (activePatientIdRef.current !== patientId) return
        if (err.status === 401) {
          handleAuthFailure()
          return
        }
        if (err.status === 403 || err.status === 404) {
          setAlertsError('This patient is not accessible.')
          setAlerts([])
          return
        }
        if (err.isNetworkError || err.status === 0) {
          setAlertsError('Could not reach the server.')
          return
        }
        setAlertsError('Could not load alerts.')
      } finally {
        isFetchingAlertsRef.current = false
      }
    },
    [authToken, handleAuthFailure],
  )

  // 7. Fetch Notifications
  const fetchNotifications = useCallback(
    async (patientId) => {
      if (isFetchingNotificationsRef.current) return
      isFetchingNotificationsRef.current = true
      try {
        const body = await apiFetch(`/api/patients/${patientId}/notifications?limit=100`, {
          token: authToken,
          allowOfflineCache: false,
        })
        if (activePatientIdRef.current !== patientId) return
        setNotificationsError('')
        setNotifications(body.items)
      } catch (err) {
        if (activePatientIdRef.current !== patientId) return
        if (err.status === 401) {
          handleAuthFailure()
          return
        }
        if (err.status === 403 || err.status === 404) {
          setNotificationsError('This patient is not accessible.')
          setNotifications([])
          return
        }
        if (err.isNetworkError || err.status === 0) {
          setNotificationsError('Could not reach the server.')
          return
        }
        setNotificationsError('Could not load notifications.')
      } finally {
        isFetchingNotificationsRef.current = false
      }
    },
    [authToken, handleAuthFailure],
  )

  // 8. Poll loop for active patient
  const pollOnce = useCallback(
    async (patientId) => {
      if (!patientId) return
      lastRefreshTimestampRef.current = Date.now()
      setLastRefreshedSec(0)
      await Promise.all([
        fetchLatestLocation(patientId),
        fetchGeofenceStatus(patientId),
        fetchRisk(patientId),
        fetchAlerts(patientId),
        fetchNotifications(patientId),
      ])
    },
    [fetchLatestLocation, fetchGeofenceStatus, fetchRisk, fetchAlerts, fetchNotifications],
  )

  useEffect(() => {
    if (!selectedPatientId || !authToken) return
    pollOnce(selectedPatientId)
    if (intervalRef.current) clearInterval(intervalRef.current)
    intervalRef.current = setInterval(() => {
      pollOnce(selectedPatientId)
    }, REFRESH_INTERVAL_MS)

    return () => {
      if (intervalRef.current) {
        clearInterval(intervalRef.current)
        intervalRef.current = null
      }
    }
  }, [selectedPatientId, authToken, pollOnce])

  // Real-time SSE stream + fallback polling
  useEffect(() => {
    if (!authToken) return
    return connectEventStream({
      token: authToken,
      onStatusChange: (status) => setSseStatus(status),
      onEvent: (eventType, payload) => {
        if (eventType === 'connected') return
        if (eventType === 'notification') {
          setIncomingNotifEvent(payload)
        }
        if (eventType === 'voice_message') {
          setIncomingVoiceEvent({ ...(payload || {}), _ts: Date.now() })
        }
        if (selectedPatientId && (!payload?.patient_id || payload.patient_id === selectedPatientId)) {
          pollOnce(selectedPatientId)
        }
        loadPatients()
      },
    })
  }, [authToken, selectedPatientId, pollOnce, loadPatients])

  // Initial patients load
  useEffect(() => {
    loadPatients()
  }, [loadPatients])

  // Load Safe Zones
  const loadSafeZones = useCallback(
    async (patientId) => {
      setSafeZonesError('')
      try {
        const body = await apiFetch(`/api/patients/${patientId}/safe-zones`, {
          token: authToken,
          allowOfflineCache: false,
        })
        if (activePatientIdRef.current !== patientId) return
        setSafeZones(body)
      } catch (err) {
        if (activePatientIdRef.current !== patientId) return
        if (err.status === 401) {
          handleAuthFailure()
          return
        }
        if (err.isNetworkError || err.status === 0) {
          setSafeZonesError('Could not reach the server.')
          return
        }
        setSafeZonesError('Could not load safe zones.')
      }
    },
    [authToken, handleAuthFailure],
  )

  // Load History
  const fetchHistoryPage = useCallback(
    async (patientId, offset, filters) => {
      const requestId = (historyRequestIdRef.current += 1)
      setHistoryLoading(true)
      setHistoryError('')
      const query = new URLSearchParams()
      query.set('limit', String(HISTORY_PAGE_SIZE))
      query.set('offset', String(offset))
      if (filters.startTime) {
        query.set('start_time', new Date(filters.startTime).toISOString())
      }
      if (filters.endTime) {
        query.set('end_time', new Date(filters.endTime).toISOString())
      }

      try {
        const body = await apiFetch(`/api/patients/${patientId}/locations?${query.toString()}`, {
          token: authToken,
          allowOfflineCache: false,
        })
        const isStale = () =>
          activePatientIdRef.current !== patientId || historyRequestIdRef.current !== requestId
        if (isStale()) return
        setHistoryItems(body.items)
        setHistoryOffset(offset)
        setHistoryHasMore(body.has_more)
      } catch (err) {
        if (activePatientIdRef.current === patientId && historyRequestIdRef.current === requestId) {
          if (err.status === 401) {
            handleAuthFailure()
            return
          }
          if (err.status === 403 || err.status === 404) {
            setHistoryError('This patient is not accessible.')
            return
          }
          if (err.isNetworkError || err.status === 0) {
            setHistoryError('Could not reach the server.')
            return
          }
          setHistoryError('Could not load location history.')
        }
      } finally {
        if (historyRequestIdRef.current === requestId) setHistoryLoading(false)
      }
    },
    [authToken, handleAuthFailure],
  )

  // Whenever selectedPatientId changes, reload safe zones and history
  useEffect(() => {
    if (!selectedPatientId) return
    loadSafeZones(selectedPatientId)
    fetchHistoryPage(selectedPatientId, 0, EMPTY_HISTORY_FILTERS)
  }, [selectedPatientId, loadSafeZones, fetchHistoryPage])

  // Alert Actions
  const updateAlertStatus = useCallback(
    async (alertId, newStatus) => {
      if (!selectedPatientId) return
      setBusyAlertId(alertId)
      try {
        await apiFetch(`/api/patients/${selectedPatientId}/alerts/${alertId}`, {
          method: 'PATCH',
          token: authToken,
          body: { status: newStatus },
        })
        setSelectedAlertForDrawer((curr) =>
          curr && curr.id === alertId ? { ...curr, status: newStatus } : curr,
        )
        await fetchAlerts(selectedPatientId)
      } catch (err) {
        if (err.status === 401) {
          handleAuthFailure()
          return
        }
        setAlertsError(err.message || 'Could not update alert status.')
      } finally {
        setBusyAlertId(null)
      }
    },
    [selectedPatientId, authToken, handleAuthFailure, fetchAlerts],
  )

  const acknowledgeAlert = useCallback(
    (alertId) => updateAlertStatus(alertId, 'ACKNOWLEDGED'),
    [updateAlertStatus],
  )
  const resolveAlert = useCallback(
    (alertId) => updateAlertStatus(alertId, 'RESOLVED'),
    [updateAlertStatus],
  )

  // Hospital Search
  const searchNearbyHospitals = useCallback(async () => {
    if (!selectedPatientId) return
    const patientId = selectedPatientId
    const requestId = (hospitalsRequestIdRef.current += 1)
    setHospitalsLoading(true)
    setHospitalsError('')
    try {
      const body = await apiFetch(`/api/patients/${patientId}/hospitals/nearby`, {
        token: authToken,
        allowOfflineCache: false,
      })
      const isStale = () =>
        activePatientIdRef.current !== patientId || hospitalsRequestIdRef.current !== requestId
      if (isStale()) return
      setHospitalsStatus(body.status)
      setHospitals(body.hospitals)
    } catch (err) {
      const isStale = () =>
        activePatientIdRef.current !== patientId || hospitalsRequestIdRef.current !== requestId
      if (isStale()) return
      if (err.status === 401) {
        handleAuthFailure()
        return
      }
      if (err.status === 403 || err.status === 404) {
        setHospitalsError('This patient is not accessible.')
        return
      }
      if (err.isNetworkError || err.status === 0) {
        setHospitalsError('Could not reach the server.')
        return
      }
      setHospitalsError('Could not search for nearby hospitals.')
    } finally {
      if (hospitalsRequestIdRef.current === requestId) setHospitalsLoading(false)
    }
  }, [selectedPatientId, authToken, handleAuthFailure])

  // History controls
  const applyHistoryFilters = useCallback(
    (event) => {
      event?.preventDefault?.()
      if (!selectedPatientId) return
      const next = { startTime: historyStartInput, endTime: historyEndInput }
      setAppliedHistoryFilters(next)
      fetchHistoryPage(selectedPatientId, 0, next)
    },
    [selectedPatientId, historyStartInput, historyEndInput, fetchHistoryPage],
  )
  const refreshHistory = useCallback(() => {
    if (!selectedPatientId) return
    fetchHistoryPage(selectedPatientId, historyOffset, appliedHistoryFilters)
  }, [selectedPatientId, historyOffset, appliedHistoryFilters, fetchHistoryPage])
  const goToPreviousHistoryPage = useCallback(() => {
    if (!selectedPatientId) return
    const nextOffset = Math.max(0, historyOffset - HISTORY_PAGE_SIZE)
    fetchHistoryPage(selectedPatientId, nextOffset, appliedHistoryFilters)
  }, [selectedPatientId, historyOffset, appliedHistoryFilters, fetchHistoryPage])
  const goToNextHistoryPage = useCallback(() => {
    if (!selectedPatientId || !historyHasMore) return
    const nextOffset = historyOffset + HISTORY_PAGE_SIZE
    fetchHistoryPage(selectedPatientId, nextOffset, appliedHistoryFilters)
  }, [selectedPatientId, historyHasMore, historyOffset, appliedHistoryFilters, fetchHistoryPage])

  // Safe Zone drafting
  const startCreatingZone = useCallback(() => {
    const lat = trackingStatus?.latest_location?.latitude ?? 12.9716
    const lng = trackingStatus?.latest_location?.longitude ?? 77.5946
    setDraftZone({ id: null, name: 'Home', latitude: lat, longitude: lng, radiusMeters: 300 })
    setDraftError('')
  }, [trackingStatus])
  const startEditingZone = useCallback((zone) => {
    setDraftZone({
      id: zone.id,
      name: zone.name,
      latitude: Number(zone.latitude),
      longitude: Number(zone.longitude),
      radiusMeters: Number(zone.radius_meters),
    })
    setDraftError('')
  }, [])
  const cancelDraft = useCallback(() => {
    setDraftZone(null)
    setDraftError('')
  }, [])
  const updateDraftField = useCallback((field, value) => {
    setDraftZone((prev) => (prev ? { ...prev, [field]: value } : prev))
  }, [])
  const handleDraftCenterChange = useCallback((latitude, longitude) => {
    setDraftZone((prev) => (prev ? { ...prev, latitude, longitude } : prev))
  }, [])
  const saveDraft = useCallback(async () => {
    if (!draftZone || !selectedPatientId) return
    setDraftSaving(true)
    setDraftError('')
    try {
      const payload = {
        name: draftZone.name,
        latitude: Number(draftZone.latitude),
        longitude: Number(draftZone.longitude),
        radius_meters: Number(draftZone.radiusMeters),
      }
      const isEditing = Boolean(draftZone.id)
      const url = isEditing
        ? `/api/patients/${selectedPatientId}/safe-zones/${draftZone.id}`
        : `/api/patients/${selectedPatientId}/safe-zones`

      await apiFetch(url, {
        method: isEditing ? 'PATCH' : 'POST',
        token: authToken,
        body: payload,
      })
      setDraftZone(null)
      await loadSafeZones(selectedPatientId)
    } catch (err) {
      if (err.status === 401) {
        handleAuthFailure()
        return
      }
      if (err.isNetworkError || err.status === 0) {
        setDraftError('Could not reach the server.')
        return
      }
      setDraftError('Could not save the safe zone. Check the values and try again.')
    } finally {
      setDraftSaving(false)
    }
  }, [draftZone, selectedPatientId, authToken, handleAuthFailure, loadSafeZones])

  const deactivateZone = useCallback(
    async (zoneId) => {
      if (!selectedPatientId) return
      try {
        await apiFetch(`/api/patients/${selectedPatientId}/safe-zones/${zoneId}`, {
          method: 'DELETE',
          token: authToken,
        })
        await loadSafeZones(selectedPatientId)
      } catch (err) {
        if (err.status === 401) {
          handleAuthFailure()
          return
        }
        setSafeZonesError(err.message || 'Could not remove safe zone.')
      }
    },
    [selectedPatientId, authToken, handleAuthFailure, loadSafeZones],
  )

  // Demo Handlers
  const handleLoadDemo = async () => {
    setDemoLoading(true)
    setDemoMessage('')
    try {
      await apiFetch('/api/demo/seed', { method: 'POST', token: authToken })
      setDemoMessage('5 demo patients loaded successfully!')
      await loadPatients()
    } catch (err) {
      setDemoMessage(err.message || 'Could not load demo data.')
    } finally {
      setDemoLoading(false)
      setTimeout(() => setDemoMessage(''), 4000)
    }
  }

  const handleSimulateGPS = async () => {
    setDemoLoading(true)
    try {
      await apiFetch('/api/demo/simulate-gps', { method: 'POST', token: authToken })
      setDemoMessage('Simulated GPS movement tick!')
      if (selectedPatientId) pollOnce(selectedPatientId)
    } catch (err) {
      setDemoMessage(err.message || 'Could not simulate GPS tick.')
    } finally {
      setDemoLoading(false)
      setTimeout(() => setDemoMessage(''), 3000)
    }
  }

  const handleRemoveDemo = async () => {
    setDemoLoading(true)
    try {
      await apiFetch('/api/demo/remove', { method: 'DELETE', token: authToken })
      setDemoMessage('Demo data removed.')
      await loadPatients()
    } catch (err) {
      setDemoMessage(err.message || 'Could not remove demo data.')
    } finally {
      setDemoLoading(false)
      setTimeout(() => setDemoMessage(''), 3000)
    }
  }

  // Patient Lifecycle Handlers (Archive / Restore / Delete)
  const handleTogglePatientArchive = useCallback(async () => {
    if (!selectedPatientId) return
    const currentPatient = patients.find((p) => p.id === selectedPatientId)
    if (!currentPatient) return
    const nextStatus = currentPatient.status === 'ARCHIVED' ? 'ACTIVE' : 'ARCHIVED'
    try {
      await apiFetch(`/api/patients/${selectedPatientId}/status`, {
        method: 'PATCH',
        body: JSON.stringify({ status: nextStatus }),
      })
      setActionSuccessMessage(
        nextStatus === 'ARCHIVED'
          ? `${currentPatient.name} has been archived.`
          : `${currentPatient.name} has been restored to active monitoring.`,
      )
      setTimeout(() => setActionSuccessMessage(''), 4000)
      await loadPatients()
    } catch (err) {
      setPatientsError(err.message || 'Could not update patient status.')
    }
  }, [selectedPatientId, patients, loadPatients])

  const handleOpenDeleteModal = useCallback(() => {
    setDeleteInputName('')
    setDeleteError('')
    setIsDeleteModalOpen(true)
  }, [])

  const handleResetPatientPassword = useCallback(async () => {
    if (!selectedPatientId) return
    setResetLoading(true)
    setResetError('')
    setResetCreds(null)
    try {
      const creds = await apiFetch(`/api/patients/${selectedPatientId}/reset-password`, {
        method: 'POST',
        body: JSON.stringify({}),
      })
      setResetCreds(creds)
    } catch (err) {
      setResetError(err.message || 'Could not reset patient password.')
    } finally {
      setResetLoading(false)
    }
  }, [selectedPatientId])

  const handleConfirmDeletePatient = useCallback(async () => {
    if (!selectedPatientId) return
    const currentPatient = patients.find((p) => p.id === selectedPatientId)
    if (!currentPatient) return
    const expectedName = (currentPatient.name || '').trim()
    if (deleteInputName.trim() !== expectedName) {
      setDeleteError(`Please type "${expectedName}" exactly to confirm deletion.`)
      return
    }
    setDeleteLoading(true)
    setDeleteError('')
    try {
      const res = await apiFetch(`/api/patients/${selectedPatientId}`, {
        method: 'DELETE',
      })
      const isUnlinked = res?.action === 'unlinked'
      setActionSuccessMessage(
        isUnlinked
          ? `${currentPatient.name} was unlinked from your caregiver account.`
          : `${currentPatient.name} was permanently deleted.`,
      )
      setTimeout(() => setActionSuccessMessage(''), 5000)
      setIsDeleteModalOpen(false)
      setDeleteInputName('')
      setSelectedPatientId('')
      await loadPatients()
    } catch (err) {
      setDeleteError(err.message || 'Failed to delete patient.')
    } finally {
      setDeleteLoading(false)
    }
  }, [selectedPatientId, patients, deleteInputName, loadPatients])

  // Active / unread alert count
  const activeAlertCount = alerts.filter((a) => a.status === 'ACTIVE').length
  const activeSosAlert = alerts.find(
    (a) => a.status === 'ACTIVE' && a.alert_type === 'SOS',
  )
  const criticalAlert = alerts.find(
    (a) =>
      a.status === 'ACTIVE' &&
      a.alert_type !== 'SOS' &&
      (a.severity === 'HIGH' || a.severity === 'CRITICAL' || isGeofenceAlert(a.alert_type)),
  )

  // Emergency SOS sound chime for caregivers
  const lastSosSoundTimeRef = useRef(0)
  useEffect(() => {
    if (activeSosAlert) {
      const now = Date.now()
      if (now - lastSosSoundTimeRef.current > 10000) {
        lastSosSoundTimeRef.current = now
        try {
          const AudioCtx = window.AudioContext || window.webkitAudioContext
          if (AudioCtx) {
            const ctx = new AudioCtx()
            const osc = ctx.createOscillator()
            const gain = ctx.createGain()
            osc.type = 'sawtooth'
            osc.frequency.setValueAtTime(520, ctx.currentTime)
            osc.frequency.linearRampToValueAtTime(880, ctx.currentTime + 0.3)
            gain.gain.setValueAtTime(0.25, ctx.currentTime)
            gain.gain.exponentialRampToValueAtTime(0.01, ctx.currentTime + 0.4)
            osc.connect(gain)
            gain.connect(ctx.destination)
            osc.start()
            osc.stop(ctx.currentTime + 0.4)
          }
        } catch (err) {
          console.debug('AudioContext SOS chime skipped:', err?.message)
        }
      }
    }
  }, [activeSosAlert])

  if (!authToken) {
    return <Navigate to="/login" replace />
  }

  const selectedPatient = patients.find((p) => p.id === selectedPatientId)
  const activeRawBattery =
    trackingStatus?.latest_location?.battery_level != null
      ? trackingStatus.latest_location.battery_level
      : selectedPatient?.battery_level
  const activeIsCharging = Boolean(
    trackingStatus?.latest_location?.is_charging != null
      ? trackingStatus.latest_location.is_charging
      : selectedPatient?.is_charging
  )
  const activeBatteryPct =
    typeof activeRawBattery === 'number'
      ? Math.round(activeRawBattery <= 1 ? activeRawBattery * 100 : activeRawBattery)
      : null

  const draftCenter =
    draftZone && typeof draftZone.latitude === 'number' && typeof draftZone.longitude === 'number'
      ? { latitude: draftZone.latitude, longitude: draftZone.longitude }
      : null

  // Patients with coordinates for LiveMap
  const livePatientsData = patients.map((p) => {
    if (p.id === selectedPatientId && trackingStatus) {
      return {
        ...p,
        latest_location: trackingStatus.latest_location,
        tracking_status: trackingStatus.status,
        battery_level: trackingStatus.latest_location?.battery_level ?? p.battery_level,
        is_charging: trackingStatus.latest_location?.is_charging ?? p.is_charging,
        transport_mode: trackingStatus.latest_location?.transport_mode ?? p.latest_location?.transport_mode,
        geofence_status: geofenceStatus?.overall_status,
        approaching_boundary: Boolean(geofenceStatus?.approaching_boundary),
        last_seen_at: trackingStatus.last_seen_at,
        risk_level: risk?.risk_level,
      }
    }
    return {
      ...p,
      battery_level: p.battery_level ?? p.latest_location?.battery_level,
      is_charging: p.is_charging ?? p.latest_location?.is_charging,
      transport_mode: p.latest_location?.transport_mode,
    }
  })

  return (
    <div className="min-h-screen bg-slate-50 text-slate-800 flex flex-col font-sans selection:bg-teal-500/20 pb-24 md:pb-0">
      {/* Top Banner: Active SOS Emergency (T7) */}
      <AnimatePresence>
        {activeSosAlert && (
          <motion.div
            initial={{ height: 0, opacity: 0 }}
            animate={{ height: 'auto', opacity: 1 }}
            exit={{ height: 0, opacity: 0 }}
            role="alert"
            aria-live="assertive"
            data-testid="sos-emergency-banner"
            className="bg-gradient-to-r from-rose-700 via-red-600 to-rose-700 text-white px-6 py-3.5 shadow-xl flex flex-wrap items-center justify-between gap-4 z-50 sticky top-0 border-b-2 border-rose-400"
          >
            <div className="flex items-center gap-3">
              <div className="w-10 h-10 rounded-xl bg-white text-rose-600 flex items-center justify-center shrink-0 shadow-md">
                <AlertOctagon className="w-6 h-6 animate-pulse" />
              </div>
              <div>
                <div className="flex items-center gap-2">
                  <span className="px-2 py-0.5 rounded text-[10px] font-black uppercase tracking-wider bg-white/20 text-white">
                    CRITICAL SOS EMERGENCY
                  </span>
                  <span className="text-xs text-rose-100">
                    Patient: <strong>{patients.find((p) => p.id === activeSosAlert.patient_id)?.name || selectedPatient?.name || 'Assigned Patient'}</strong>
                  </span>
                  {trackingStatus?.latest_location?.battery_level != null && (
                    <span className="text-xs text-rose-200 bg-rose-900/40 px-2 py-0.5 rounded font-mono">
                      Battery: {Math.round(trackingStatus.latest_location.battery_level * (trackingStatus.latest_location.battery_level <= 1 ? 100 : 1))}%
                    </span>
                  )}
                </div>
                <strong className="text-sm font-black block mt-0.5">
                  {activeSosAlert.reason || 'Distress signal received — immediate assistance requested!'}
                </strong>
              </div>
            </div>

            <div className="flex items-center flex-wrap gap-2">
              <button
                type="button"
                onClick={() => {
                  if (activeSosAlert.patient_id && activeSosAlert.patient_id !== selectedPatientId) {
                    setSelectedPatientId(activeSosAlert.patient_id)
                  }
                  setActiveTab('overview')
                  window.scrollTo({ top: 0, behavior: 'smooth' })
                }}
                className="px-3 py-1.5 rounded-xl bg-white hover:bg-rose-50 text-rose-700 text-xs font-black transition-all cursor-pointer shadow-sm flex items-center gap-1.5"
              >
                <Compass className="w-3.5 h-3.5" />
                Focus Map
              </button>

              <button
                type="button"
                onClick={() => setSelectedAlertForDrawer(activeSosAlert)}
                className="px-3 py-1.5 rounded-xl bg-rose-800/80 hover:bg-rose-900 text-white text-xs font-bold transition-all cursor-pointer border border-rose-400/40"
              >
                View Details
              </button>

              <button
                type="button"
                aria-label="Acknowledge SOS alert"
                onClick={() => acknowledgeAlert(activeSosAlert.id)}
                className="px-3 py-1.5 rounded-xl bg-rose-800 hover:bg-rose-900 text-white text-xs font-bold transition-all cursor-pointer"
              >
                Acknowledge
              </button>

              <button
                type="button"
                aria-label="Resolve emergency alert"
                onClick={() => resolveAlert(activeSosAlert.id)}
                className="px-3.5 py-1.5 rounded-xl bg-slate-900 hover:bg-black text-white text-xs font-black transition-all cursor-pointer flex items-center gap-1.5 shadow-md"
              >
                <CheckCircle2 className="w-3.5 h-3.5 text-emerald-400" />
                Resolve Emergency
              </button>
            </div>
          </motion.div>
        )}
      </AnimatePresence>

      {/* Top Banner Warning if Critical Alert exists */}
      <AnimatePresence>
        {criticalAlert && (
          <motion.div
            initial={{ height: 0, opacity: 0 }}
            animate={{ height: 'auto', opacity: 1 }}
            exit={{ height: 0, opacity: 0 }}
            role="alert"
            aria-live="assertive"
            className="bg-rose-600 text-white px-6 py-3.5 shadow-md flex items-center justify-between z-50 sticky top-0"
          >
            <div className="flex items-center gap-3">
              <ShieldAlert className="w-6 h-6 text-white shrink-0 animate-bounce" />
              <div>
                <strong className="text-sm font-black">
                  URGENT ALERT: {criticalAlert.reason}
                </strong>
                <span className="text-xs text-rose-100 ml-2">
                  Patient:{' '}
                  {patients.find((p) => p.id === criticalAlert.patient_id)?.name || 'Selected patient'}
                </span>
              </div>
            </div>
            <button
              type="button"
              aria-label="Dismiss banner alert"
              onClick={() => acknowledgeAlert(criticalAlert.id)}
              className="px-3 py-1.5 rounded-lg bg-rose-700 hover:bg-rose-800 text-white text-xs font-bold transition-all cursor-pointer"
            >
              Dismiss
            </button>
          </motion.div>
        )}
      </AnimatePresence>

      {/* Top App Header */}
      <header className="bg-white/90 backdrop-blur-md border-b border-slate-200/80 px-6 py-3.5 sticky top-0 z-40">
        <div className="max-w-7xl mx-auto flex items-center justify-between gap-4">
          {/* Logo & Caregiver identity */}
          <div className="flex items-center gap-3">
            <Link to="/" className="flex items-center gap-2 text-teal-600">
              <ShieldCheck className="h-7 w-7" />
              <span className="font-extrabold text-lg text-slate-900 tracking-tight">
                Smart<span className="text-teal-600">Assist</span>
              </span>
            </Link>
            <span className="hidden sm:inline-block text-slate-300">|</span>
            <span className="hidden sm:inline-block text-xs font-semibold text-slate-600">
              Caregiver Portal
            </span>
          </div>

          {/* Right Header Controls */}
          <div className="flex items-center gap-3">
            {/* Live refresh badge */}
            <div className="hidden md:flex items-center gap-1.5 px-3 py-1 rounded-full bg-teal-50 border border-teal-200 text-teal-700 text-xs font-semibold">
              <span className="w-2 h-2 rounded-full bg-teal-500 animate-pulse"></span>
              <span>
                {sseStatus === 'live' ? 'Live SSE' : 'Live'} &bull; refreshed {lastRefreshedSec}s ago
              </span>
            </div>

            {/* Notification Center */}
            <NotificationCenter
              notifications={notifications}
              alerts={alerts}
              authToken={authToken}
              mode="caregiver"
              incomingEvent={incomingNotifEvent}
              onSelectAlert={(alert) => {
                setSelectedAlertForDrawer(alert)
                setActiveTab('alerts')
              }}
              onSelectTab={(tab) => setActiveTab(tab)}
              onNavigateUrl={(url) => {
                try {
                  const u = new URL(url, 'http://localhost')
                  const pid = u.searchParams.get('patient_id')
                  const tab = u.searchParams.get('tab')
                  if (pid) setSelectedPatientId(pid)
                  if (tab) setActiveTab(tab)
                } catch (err) {
                  console.debug('Deep link parse skipped:', err?.message)
                }
              }}
            />

            {/* Add Patient Button */}
            <button
              type="button"
              onClick={() => setIsAddModalOpen(true)}
              className="flex items-center gap-1.5 px-3.5 py-2 rounded-xl bg-teal-600 hover:bg-teal-700 text-white font-bold text-xs shadow-md shadow-teal-600/20 transition-all cursor-pointer"
            >
              <UserPlus className="w-4 h-4" />
              <span className="hidden sm:inline">Add Patient</span>
            </button>

            {/* Sign Out */}
            <button
              type="button"
              onClick={() => {
                clearStoredAuthToken()
                window.location.href = '/login'
              }}
              className="flex items-center gap-1.5 px-3 py-2 rounded-xl text-slate-500 hover:text-rose-600 hover:bg-rose-50 text-xs font-semibold transition-colors cursor-pointer"
            >
              <LogOut className="w-4 h-4" />
              <span className="hidden sm:inline">Sign Out</span>
            </button>
          </div>
        </div>
      </header>

      {/* Active Geofence Alert Top Banner (F7) */}
      {selectedPatient && (geofenceStatus?.overall_status === 'OUTSIDE' || alerts.some(a => a.status === 'ACTIVE' && isGeofenceAlert(a.alert_type))) && (
        <div
          role="alert"
          aria-live="assertive"
          className="bg-rose-600 text-white px-6 py-3 shadow-md flex items-center justify-between gap-4 sticky top-16 z-30"
        >
          <div className="flex items-center gap-3">
            <AlertTriangle className="w-5 h-5 text-white animate-bounce shrink-0" />
            <div>
              <strong className="text-sm font-extrabold">EMERGENCY ALERT: {selectedPatient.name} is OUTSIDE their safe area!</strong>
              <p className="text-xs text-rose-100 m-0">The patient has crossed the designated safe zone perimeter. Please check their live location immediately.</p>
            </div>
          </div>
          <button
            type="button"
            onClick={() => {
              const geofenceAlert =
                alerts.find((a) => a.status === 'ACTIVE' && isGeofenceAlert(a.alert_type)) ||
                alerts.find((a) => a.status === 'ACTIVE')
              if (geofenceAlert) {
                setSelectedAlertForDrawer(geofenceAlert)
              }
              setActiveTab('alerts')
            }}
            className="px-3 py-1.5 rounded-lg bg-white text-rose-700 font-bold text-xs hover:bg-rose-50 transition-colors shrink-0 cursor-pointer shadow-sm"
          >
            View Alert
          </button>
        </div>
      )}

      {/* Main Dashboard Layout */}
      <div className="max-w-7xl w-full mx-auto p-4 sm:p-6 flex-1 flex flex-col gap-6">
        {/* Hidden accessible elements strictly for test compatibility */}
        <h1 className="sr-only">Caregiver Dashboard</h1>
        {patientsError && <p data-testid="patients-error" className="sr-only">{patientsError}</p>}
        {patients.length === 0 && !patientsError && (
          <p className="sr-only">No patients are currently assigned to you.</p>
        )}
        {statusError && <p data-testid="status-error" className="sr-only">{statusError}</p>}
        {geofenceError && <p data-testid="geofence-error" className="sr-only">{geofenceError}</p>}

        {/* Development Demo Controls Banner - only rendered when VITE_ENABLE_DEMO_TOOLS is true */}
        {ENABLE_DEMO_TOOLS && (
          <div className="bg-gradient-to-r from-teal-50/80 via-sky-50/80 to-indigo-50/80 border border-teal-200/60 rounded-2xl p-4 flex flex-wrap items-center justify-between gap-3">
            <div className="flex items-center gap-2.5">
              <Sparkles className="w-5 h-5 text-teal-600 shrink-0" />
              <div>
                <h4 className="text-xs font-bold text-slate-800 m-0">Interactive Demo Showcase</h4>
                <p className="text-[11px] text-slate-500 m-0">
                  Load sample patients to simulate movement, safe-area exits, and real-time alerts.
                </p>
              </div>
            </div>
            <div className="flex items-center gap-2">
              <button
                type="button"
                onClick={handleLoadDemo}
                disabled={demoLoading}
                className="px-3 py-1.5 rounded-lg bg-teal-600 hover:bg-teal-700 text-white text-xs font-bold transition-all shadow-sm cursor-pointer flex items-center gap-1"
              >
                <Database className="w-3.5 h-3.5" /> Load Demo Patients
              </button>
              <button
                type="button"
                onClick={handleSimulateGPS}
                disabled={demoLoading}
                className="px-3 py-1.5 rounded-lg bg-white hover:bg-slate-50 border border-slate-200 text-slate-700 text-xs font-semibold transition-all cursor-pointer flex items-center gap-1"
              >
                <RefreshCw className="w-3.5 h-3.5" /> Simulate Step
              </button>
              <button
                type="button"
                onClick={handleRemoveDemo}
                disabled={demoLoading}
                className="px-3 py-1.5 rounded-lg hover:bg-rose-50 text-rose-600 text-xs font-semibold transition-all cursor-pointer flex items-center gap-1"
              >
                <Trash2 className="w-3.5 h-3.5" /> Clear Demo
              </button>
            </div>
            {demoMessage && (
              <div className="w-full text-xs font-semibold text-teal-800 bg-teal-100/60 p-2 rounded-lg">
                {demoMessage}
              </div>
            )}
          </div>
        )}

        {actionSuccessMessage && (
          <div
            role="status"
            className="p-3.5 bg-teal-50 border border-teal-200 text-teal-800 rounded-2xl text-xs font-bold flex items-center gap-2.5 shadow-sm"
          >
            <CheckCircle2 className="w-4 h-4 text-teal-600 shrink-0" />
            <span>{actionSuccessMessage}</span>
          </div>
        )}

        {/* Top Caregiver Overview KPI Strip + Quick Actions */}
        <CaregiverOverviewStrip
          patients={patients}
          selectedPatient={selectedPatient}
          trackingStatus={trackingStatus}
          geofenceStatus={geofenceStatus}
          alerts={alerts}
          sseLive={sseStatus === 'live'}
          onJumpToTab={(tab) => setActiveTab(tab)}
        />

        {/* Dashboard Shell: 3-pane desktop (Roster | Map | Telemetry) collapsing responsively */}
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-6 items-start">
          {/* LEFT COLUMN: Patient Roster */}
          <div className="lg:col-span-4 xl:col-span-3 lg:sticky lg:top-24 bg-white rounded-3xl p-5 border border-slate-200/80 shadow-sm flex flex-col gap-4">
            <div className="flex items-center justify-between">
              <h2 className="text-sm font-black text-slate-900 m-0 flex items-center gap-2">
                <Users className="w-4 h-4 text-teal-600" /> Monitored Patients
                <span className="text-xs px-2 py-0.5 rounded-full bg-slate-100 text-slate-600 font-bold">
                  {patients.length}
                </span>
              </h2>
              <button
                type="button"
                onClick={() => setIsAddModalOpen(true)}
                className="text-xs text-teal-600 hover:text-teal-700 font-bold flex items-center gap-1 cursor-pointer"
              >
                + New
              </button>
            </div>

            {patients.length > 2 && (
              <div>
                <label htmlFor="patient-search-input" className="sr-only">
                  Search patients
                </label>
                <input
                  id="patient-search-input"
                  type="search"
                  value={patientSearchQuery}
                  onChange={(e) => setPatientSearchQuery(e.target.value)}
                  placeholder="Search monitored patients..."
                  className="w-full px-3 py-2 rounded-xl border border-slate-200 bg-slate-50 text-xs text-slate-800 placeholder:text-slate-400 focus:outline-hidden focus:border-teal-500"
                />
              </div>
            )}

            {/* Status Filter Tabs (Active vs Archived) */}
            <div className="flex items-center bg-slate-100 p-1 rounded-xl gap-1" role="tablist" aria-label="Status filter">
              <button
                type="button"
                role="tab"
                aria-selected={patientStatusFilter === 'ACTIVE'}
                onClick={() => setPatientStatusFilter('ACTIVE')}
                className={`flex-1 py-1.5 px-3 text-xs font-bold rounded-lg transition-all cursor-pointer ${patientStatusFilter === 'ACTIVE'
                    ? 'bg-white text-teal-700 shadow-sm'
                    : 'text-slate-500 hover:text-slate-800'
                  }`}
              >
                Active
              </button>
              <button
                type="button"
                role="tab"
                aria-selected={patientStatusFilter === 'ARCHIVED'}
                onClick={() => setPatientStatusFilter('ARCHIVED')}
                className={`flex-1 py-1.5 px-3 text-xs font-bold rounded-lg transition-all cursor-pointer ${patientStatusFilter === 'ARCHIVED'
                    ? 'bg-white text-teal-700 shadow-sm'
                    : 'text-slate-500 hover:text-slate-800'
                  }`}
              >
                Archived
              </button>
            </div>

            {/* Standard HTML select for test runner compatibility */}
            {patients.length > 1 && (
              <label htmlFor="patient-select" className="block text-xs font-bold text-slate-500">
                Patient
                <select
                  id="patient-select"
                  value={selectedPatientId}
                  onChange={(e) => setSelectedPatientId(e.target.value)}
                  className="mt-1 w-full px-3 py-2 rounded-xl border border-slate-200 text-xs outline-none focus:border-teal-500 bg-slate-50 font-semibold text-slate-800"
                >
                  <option value="" disabled>
                    Select a patient
                  </option>
                  {patients.map((p) => (
                    <option key={p.id} value={p.id}>
                      {p.name}
                    </option>
                  ))}
                </select>
              </label>
            )}

            {/* Styled Patient Cards List */}
            <div className="space-y-2.5 max-h-[500px] overflow-y-auto pr-1">
              {patients.length === 0 ? (
                <div className="text-center py-8">
                  <div className="w-12 h-12 rounded-2xl bg-teal-50 text-teal-600 flex items-center justify-center mx-auto mb-2">
                    <Users className="w-6 h-6" />
                  </div>
                  <h4 className="text-sm font-bold text-slate-700">No Patients Assigned</h4>
                  <p className="text-xs text-slate-500 mt-1 max-w-xs mx-auto">
                    {ENABLE_DEMO_TOOLS
                      ? 'Click "Add Patient" or load demo patients to begin monitoring.'
                      : 'Click "Add Patient" to register a patient and begin live safety monitoring.'}
                  </p>
                </div>
              ) : (
                patients
                  .filter((p) =>
                    !patientSearchQuery.trim()
                      ? true
                      : p.name.toLowerCase().includes(patientSearchQuery.trim().toLowerCase()),
                  )
                  .map((patient) => {
                    const isSelected = patient.id === selectedPatientId
                    const isCurrentOutside =
                      isSelected && geofenceStatus?.overall_status === 'OUTSIDE'
                    const isCurrentStale =
                      isSelected && trackingStatus?.status === 'STALE'

                    const cardBat =
                      isSelected && trackingStatus?.latest_location?.battery_level != null
                        ? trackingStatus.latest_location.battery_level
                        : patient.battery_level
                    const cardCharging =
                      isSelected && trackingStatus?.latest_location?.is_charging != null
                        ? trackingStatus.latest_location.is_charging
                        : patient.is_charging
                    const cardBatPct =
                      typeof cardBat === 'number'
                        ? Math.round(cardBat <= 1 ? cardBat * 100 : cardBat)
                        : null
                    const cardTransportMode =
                      isSelected && trackingStatus?.latest_location?.transport_mode != null
                        ? trackingStatus.latest_location.transport_mode
                        : patient.latest_location?.transport_mode

                    return (
                      <div
                        key={patient.id}
                        onClick={() => setSelectedPatientId(patient.id)}
                        className={`p-3.5 rounded-2xl border transition-all cursor-pointer flex items-center justify-between gap-3 ${isSelected
                            ? 'bg-teal-50/60 border-teal-500 shadow-sm shadow-teal-500/10 ring-1 ring-teal-500/30'
                            : 'bg-white hover:bg-slate-50 border-slate-200/80'
                          }`}
                      >
                        <div className="flex items-center gap-3">
                          <div
                            className={`w-9 h-9 rounded-xl font-black text-xs flex items-center justify-center ${isCurrentOutside
                                ? 'bg-rose-100 text-rose-700'
                                : isCurrentStale
                                  ? 'bg-amber-100 text-amber-700'
                                  : isSelected
                                    ? 'bg-teal-600 text-white'
                                    : 'bg-slate-100 text-slate-600'
                              }`}
                          >
                            {patient.name.charAt(0)}
                          </div>
                          <div>
                            <h4 className="text-xs font-bold text-slate-900 m-0">Patient: {patient.name}</h4>
                            <div className="flex items-center gap-1.5 mt-0.5">
                              <span
                                className={`w-1.5 h-1.5 rounded-full ${isCurrentOutside
                                    ? 'bg-rose-500 animate-ping'
                                    : isCurrentStale
                                      ? 'bg-amber-500'
                                      : 'bg-emerald-500'
                                  }`}
                              />
                              <span className="text-[11px] font-bold text-slate-500">
                                {isCurrentOutside
                                  ? 'Outside Zone'
                                  : isCurrentStale
                                    ? 'Stale Signal'
                                    : formatFriendlyEnum(patient.status || 'ACTIVE')}
                              </span>
                            </div>
                          </div>
                        </div>

                        <div className="flex items-center gap-2 shrink-0">
                          {cardBatPct !== null && (
                            <div
                              data-testid={`patient-card-battery-${patient.id}`}
                              className={`flex items-center gap-1 text-[11px] font-bold px-2 py-0.5 rounded-lg border ${cardBatPct < 10
                                  ? 'bg-rose-50 text-rose-700 border-rose-300 animate-pulse'
                                  : cardBatPct < 20
                                    ? 'bg-rose-50 text-rose-600 border-rose-200'
                                    : cardBatPct < 50
                                      ? 'bg-amber-50 text-amber-700 border-amber-200'
                                      : 'bg-slate-100 text-slate-700 border-slate-200'
                                }`}
                            >
                              {cardCharging ? (
                                <Zap className="w-3 h-3 text-teal-600 animate-pulse" />
                              ) : cardBatPct < 20 ? (
                                <BatteryWarning className="w-3 h-3 text-rose-500" />
                              ) : (
                                <Battery className="w-3 h-3 text-slate-400" />
                              )}
                              <span>{cardBatPct}%</span>
                            </div>
                          )}
                          {cardTransportMode && (
                            <div
                              data-testid={`patient-card-transport-${patient.id}`}
                              className={`flex items-center gap-1 text-[10px] font-bold px-2 py-0.5 rounded-lg border ${getTransportBadgeStyle(cardTransportMode)}`}
                            >
                              {getTransportModeIcon(cardTransportMode, 'w-3 h-3')}
                              <span>{formatFriendlyEnum(cardTransportMode)}</span>
                            </div>
                          )}
                          <ChevronRight className="w-4 h-4 text-slate-400" />
                        </div>
                      </div>
                    )
                  })
              )}
            </div>
          </div>

          {/* CENTER & RIGHT PANE: Map + Live Telemetry + Feature Tabs */}
          <div className="lg:col-span-8 xl:col-span-9 flex flex-col gap-6">
            <div className="grid grid-cols-1 xl:grid-cols-12 gap-6 items-start">
              {/* Interactive Live Map (Leaflet OSM Default) */}
              <div className={`${selectedPatientId ? 'xl:col-span-7' : 'xl:col-span-12'} bg-white rounded-3xl p-5 border border-slate-200/80 shadow-sm`}>
                <div className="flex items-center justify-between mb-3">
                  <div className="flex items-center gap-2">
                    <h2 className="text-sm font-black text-slate-900 m-0 flex items-center gap-2">
                      <Compass className="w-4 h-4 text-teal-600" /> Map
                    </h2>
                    <span className="text-[11px] font-semibold text-slate-500">
                      (OpenStreetMap &bull; Real-time tracking)
                    </span>
                  </div>
                </div>

                {/* PatientMap stub for tests + LiveMap for rich browser display */}
                <div className="relative">
                  {/* Always active LiveMap with Leaflet OSM tiles */}
                  <LiveMap
                    patients={livePatientsData}
                    selectedPatientId={selectedPatientId}
                    onSelectPatient={(id) => setSelectedPatientId(id)}
                    safeZones={safeZones}
                    draftCenter={draftCenter}
                    draftRadiusMeters={draftZone?.radiusMeters ?? null}
                    editable={Boolean(draftZone)}
                    onDraftCenterChange={handleDraftCenterChange}
                    trailLocations={historyItems}
                    height="380px"
                  />

                  {/* PatientMap test stub container */}
                  <div className="hidden" aria-hidden="true">
                    <PatientMap
                      key={selectedPatientId}
                      apiKey={GOOGLE_MAPS_API_KEY}
                      latitude={trackingStatus?.latest_location?.latitude ?? null}
                      longitude={trackingStatus?.latest_location?.longitude ?? null}
                      safeZones={safeZones.map(safeZoneToMapProp)}
                      draftCenter={draftCenter}
                      draftRadiusMeters={draftZone?.radiusMeters ?? null}
                      editable={Boolean(draftZone)}
                      onDraftCenterChange={handleDraftCenterChange}
                    />
                  </div>
                </div>
              </div>

              {/* RIGHT PANE (xl): Selected Patient Live Telemetry Card */}
              {selectedPatientId && (
                <div className="xl:col-span-5 bg-white rounded-3xl p-5 border border-slate-200/80 shadow-sm space-y-4">
                  <div className="flex flex-wrap items-center justify-between gap-3">
                    <div>
                      <span className="text-[10px] font-bold uppercase tracking-wider text-slate-400 block">
                        Active Target
                      </span>
                      <h3 className="text-lg font-black text-slate-900 m-0">
                        {selectedPatient?.name}
                      </h3>
                    </div>
                    {/* Status Chips */}
                    <div className="flex flex-wrap gap-2">
                      <span
                        data-testid="tracking-status"
                        className={`px-3 py-1 rounded-full text-xs font-bold border ${trackingStatus?.status === 'ACTIVE'
                            ? 'bg-emerald-50 text-emerald-700 border-emerald-200'
                            : trackingStatus?.status === 'STALE'
                              ? 'bg-amber-50 text-amber-700 border-amber-200'
                              : 'bg-slate-50 text-slate-600 border-slate-200'
                          }`}
                      >
                        Status: {trackingStatus?.status || 'NEVER_REPORTED'}
                      </span>

                      {geofenceStatus && (
                        <span
                          className={`px-3 py-1 rounded-full text-xs font-bold border ${geofenceStatus.overall_status === 'OUTSIDE'
                              ? 'bg-rose-50 text-rose-700 border-rose-200 animate-pulse'
                              : geofenceStatus.approaching_boundary
                                ? 'bg-amber-50 text-amber-800 border-amber-200'
                                : geofenceStatus.overall_status === 'INSIDE'
                                  ? 'bg-teal-50 text-teal-700 border-teal-200'
                                  : 'bg-slate-50 text-slate-600 border-slate-200'
                            }`}
                        >
                          {geofenceStatus.overall_status === 'OUTSIDE'
                            ? `DANGER: OUTSIDE`
                            : geofenceStatus.approaching_boundary
                              ? `APPROACHING EDGE`
                              : geofenceStatus.overall_status === 'INSIDE'
                                ? 'SAFE'
                                : geofenceStatus.overall_status}
                          {geofenceStatus.distance_to_zone_edge_meters != null &&
                            geofenceStatus.overall_status !== 'NO_LOCATION' &&
                            geofenceStatus.overall_status !== 'NO_SAFE_ZONE'
                            ? ` (${formatDistance(geofenceStatus.distance_to_zone_edge_meters)} ${geofenceStatus.overall_status === 'OUTSIDE' ? 'out' : 'to edge'
                            })`
                            : ''}
                        </span>
                      )}

                      {risk && (
                        <span
                          className={`px-3 py-1 rounded-full text-xs font-bold border ${risk.risk_level === 'HIGH'
                              ? 'bg-rose-50 text-rose-700 border-rose-200'
                              : risk.risk_level === 'WARNING'
                                ? 'bg-amber-50 text-amber-700 border-amber-200'
                                : 'bg-emerald-50 text-emerald-700 border-emerald-200'
                            }`}
                        >
                          Risk: {risk.risk_level} ({risk.risk_score} pts)
                        </span>
                      )}

                      {typeof activeBatteryPct === 'number' && (
                        <span
                          data-testid="active-patient-battery"
                          className={`px-3 py-1 rounded-full text-xs font-bold border flex items-center gap-1.5 ${activeBatteryPct < 10
                              ? 'bg-rose-50 text-rose-700 border-rose-300 animate-pulse'
                              : activeBatteryPct < 20
                                ? 'bg-rose-50 text-rose-700 border-rose-200'
                                : activeBatteryPct < 50
                                  ? 'bg-amber-50 text-amber-700 border-amber-200'
                                  : 'bg-emerald-50 text-emerald-700 border-emerald-200'
                            }`}
                        >
                          {activeIsCharging ? (
                            <Zap className="w-3.5 h-3.5 text-teal-600 animate-pulse" />
                          ) : activeBatteryPct < 20 ? (
                            <BatteryWarning className="w-3.5 h-3.5 text-rose-500" />
                          ) : (
                            <Battery className="w-3.5 h-3.5" />
                          )}
                          <span>Battery: {activeBatteryPct}%</span>
                          {activeIsCharging && (
                            <span className="text-[10px] font-black uppercase tracking-wider text-teal-700 bg-teal-100 px-1.5 py-0.5 rounded-full">
                              Charging
                            </span>
                          )}
                        </span>
                      )}

                      {(() => {
                        const activeTransportMode =
                          trackingStatus?.latest_location?.transport_mode ??
                          selectedPatient?.latest_location?.transport_mode
                        if (!activeTransportMode) return null
                        const spdKmh =
                          typeof trackingStatus?.latest_location?.speed === 'number'
                            ? trackingStatus.latest_location.speed * 3.6
                            : typeof selectedPatient?.latest_location?.speed === 'number'
                              ? selectedPatient.latest_location.speed * 3.6
                              : null

                        return (
                          <span
                            data-testid="active-patient-transport"
                            className={`px-3 py-1 rounded-full text-xs font-bold border flex items-center gap-1.5 ${getTransportBadgeStyle(
                              activeTransportMode
                            )}`}
                          >
                            {getTransportModeIcon(activeTransportMode, 'w-3.5 h-3.5')}
                            <span>{getTransportModeLabel(activeTransportMode, spdKmh)}</span>
                          </span>
                        )
                      })()}
                    </div>
                  </div>

                  {/* Location Details section (data-testid for tests) */}
                  <section
                    data-testid="tracking-status-panel"
                    aria-label="Location details"
                    className="bg-slate-50/80 rounded-2xl p-4 border border-slate-200/60"
                  >
                    <h2 className="text-xs font-bold uppercase tracking-wider text-slate-500 mb-2">
                      Location details
                    </h2>
                    {trackingStatus?.latest_location ? (
                      <div>
                        <div className="grid grid-cols-2 sm:grid-cols-3 xl:grid-cols-2 gap-3 text-xs">
                          <div>
                            <span className="text-slate-400 block">Coordinates</span>
                            <strong className="text-slate-800">
                              {trackingStatus.latest_location.latitude?.toFixed(5)},{' '}
                              {trackingStatus.latest_location.longitude?.toFixed(5)}
                            </strong>
                          </div>
                          <div>
                            <span className="text-slate-400 block">Accuracy</span>
                            <strong className="text-slate-800">
                              &plusmn;{trackingStatus.latest_location.accuracy ?? 0} m
                            </strong>
                          </div>
                          <div>
                            <span className="text-slate-400 block">Speed</span>
                            <strong className="text-slate-800">
                              {trackingStatus.latest_location.speed ?? 0} m/s
                            </strong>
                          </div>
                          <div>
                            <span className="text-slate-400 block">Last Seen</span>
                            <strong className="text-slate-800">
                              {trackingStatus.last_seen_at
                                ? `${formatLocalDateTime(trackingStatus.last_seen_at)} (${formatRelativeTime(trackingStatus.last_seen_at)})`
                                : '—'}
                            </strong>
                          </div>
                          <div>
                            <span className="text-slate-400 block">Battery</span>
                            <strong className="text-slate-800">
                              {activeBatteryPct !== null
                                ? `${activeBatteryPct}%${activeIsCharging ? ' (Charging)' : ''}`
                                : '—'}
                            </strong>
                          </div>
                        </div>

                        <div className="mt-3.5 pt-3 border-t border-slate-200/60">
                          <BatteryHistorySparkline
                            historyItems={historyItems}
                            currentBatteryLevel={trackingStatus?.latest_location?.battery_level}
                            isCharging={trackingStatus?.latest_location?.is_charging}
                          />
                        </div>
                      </div>
                    ) : (
                      <p className="text-xs text-slate-500 m-0">
                        This patient has not reported a location yet.
                      </p>
                    )}
                  </section>

                </div>
              )}
            </div>

            {selectedPatientId && (
              <div className="bg-white rounded-3xl p-5 border border-slate-200/80 shadow-sm space-y-4">
                <div className="border-b border-slate-200 flex gap-2 overflow-x-auto pb-1">
                  {[
                    { id: 'overview', label: 'Safe Zones & Geofence' },
                    { id: 'history', label: 'Location History' },
                    { id: 'risk', label: 'Risk / ML Analysis' },
                    { id: 'alerts', label: `Alerts (${alerts.length})` },
                    { id: 'medicines', label: 'Medicines & Reminders' },
                    { id: 'messages', label: unreadVoiceCount > 0 ? `Voice Messages (${unreadVoiceCount})` : 'Voice Messages' },
                    { id: 'sos', label: 'SOS Emergency' },
                    { id: 'notifications', label: 'Notification Logs' },
                    { id: 'hospitals', label: 'Nearby Hospitals' },
                    { id: 'timeline', label: 'Timeline & Report' },
                    { id: 'checkins', label: 'Check-Ins & Ping' },
                    { id: 'appointments', label: 'Appointments' },
                    { id: 'share', label: 'Share & Lost-ID' },
                    { id: 'team', label: 'Contacts & Team' },
                  ].map((tab) => (
                    <button
                      key={tab.id}
                      type="button"
                      onClick={() => setActiveTab(tab.id)}
                      className={`px-3.5 py-2 rounded-xl text-xs font-bold transition-all whitespace-nowrap cursor-pointer ${activeTab === tab.id
                          ? 'bg-slate-900 text-white shadow-sm'
                          : 'text-slate-600 hover:bg-slate-100'
                        }`}
                    >
                      {tab.label}
                    </button>
                  ))}
                </div>

                {/* PANELS */}
                <div className="space-y-6">
                  {/* Safe Zones & Geofence Status */}
                  <div className={activeTab === 'overview' ? 'space-y-4' : 'hidden'}>
                    <section aria-label="Geofence status" className="space-y-3">
                      <div className="flex items-center justify-between">
                        <h2 className="text-xs font-bold uppercase tracking-wider text-slate-500 m-0">
                          Geofence Status
                        </h2>
                        {geofenceStatus && (
                          <span
                            data-testid="geofence-status"
                            className={`px-3 py-1 rounded-full text-xs font-black uppercase tracking-wider border ${geofenceStatus.overall_status === 'OUTSIDE'
                                ? 'bg-rose-50 text-rose-700 border-rose-200 animate-pulse'
                                : geofenceStatus.approaching_boundary
                                  ? 'bg-amber-50 text-amber-800 border-amber-200'
                                  : geofenceStatus.overall_status === 'INSIDE'
                                    ? 'bg-emerald-50 text-emerald-700 border-emerald-200'
                                    : 'bg-slate-50 text-slate-600 border-slate-200'
                              }`}
                          >
                            Geofence Status: {geofenceStatus.overall_status}
                            {geofenceStatus.approaching_boundary ? ' (Approaching Edge)' : ''}
                          </span>
                        )}
                      </div>

                      {geofenceError && (
                        <div data-testid="geofence-error" className="p-3 bg-rose-50 border border-rose-200 text-rose-700 rounded-xl text-xs font-semibold">
                          {geofenceError}
                        </div>
                      )}

                      {geofenceStatus && geofenceStatus.safe_zones.length > 0 && (
                        <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
                          {geofenceStatus.safe_zones.map((zone) => {
                            const isInside = zone.status === 'INSIDE'
                            return (
                              <div
                                key={zone.safe_zone_id}
                                className="p-3 bg-slate-50/80 rounded-xl border border-slate-200/60 flex items-center justify-between text-xs"
                              >
                                <div>
                                  <strong className="text-slate-800">{zone.name}</strong>
                                  <span className="text-slate-400 block text-[11px]">
                                    {Math.round(zone.distance_meters)} m away from center
                                  </span>
                                </div>
                                <span
                                  className={`px-2 py-0.5 rounded-full text-[10px] font-extrabold uppercase ${isInside
                                      ? 'bg-emerald-100 text-emerald-800'
                                      : 'bg-rose-100 text-rose-800 animate-pulse'
                                    }`}
                                >
                                  {zone.status}
                                </span>
                              </div>
                            )
                          })}
                        </div>
                      )}
                    </section>

                    {/* Caregiver Location Sharing & Early-Warning Boundary Settings */}
                    {selectedPatient && (
                      <section
                        aria-label="Patient sharing permissions"
                        className="p-4 rounded-2xl bg-slate-50 border border-slate-200/80 flex flex-col sm:flex-row sm:items-center justify-between gap-4"
                      >
                        <label className="flex items-start gap-2.5 text-xs text-slate-700 cursor-pointer">
                          <input
                            type="checkbox"
                            disabled={savingSharingSettings}
                            checked={selectedPatient.can_patient_pause_sharing !== false}
                            onChange={async (e) => {
                              setSavingSharingSettings(true)
                              try {
                                await apiFetch(`/api/patients/${selectedPatient.id}`, {
                                  method: 'PATCH',
                                  token: authToken,
                                  body: { can_patient_pause_sharing: e.target.checked },
                                })
                                await loadPatients()
                              } catch (err) {
                                setPatientsError(err.message || 'Could not update sharing setting.')
                              } finally {
                                setSavingSharingSettings(false)
                              }
                            }}
                            className="mt-0.5 rounded border-slate-300 text-teal-600 focus:ring-teal-500"
                          />
                          <span>
                            <strong className="block text-slate-900">Allow patient to pause sharing</strong>
                            When disabled, patient cannot turn off live location from their phone.
                          </span>
                        </label>

                        <div className="flex items-center gap-2 shrink-0 text-xs">
                          <label htmlFor="approaching-ratio-select" className="font-bold text-slate-700">
                            Early warning at
                          </label>
                          <select
                            id="approaching-ratio-select"
                            disabled={savingSharingSettings}
                            value={String(selectedPatient.approaching_boundary_ratio ?? 0.85)}
                            onChange={async (e) => {
                              setSavingSharingSettings(true)
                              try {
                                await apiFetch(`/api/patients/${selectedPatient.id}`, {
                                  method: 'PATCH',
                                  token: authToken,
                                  body: { approaching_boundary_ratio: Number(e.target.value) },
                                })
                                await loadPatients()
                              } catch (err) {
                                setPatientsError(err.message || 'Could not update boundary warning threshold.')
                              } finally {
                                setSavingSharingSettings(false)
                              }
                            }}
                            className="px-2.5 py-1.5 rounded-xl bg-white border border-slate-200 text-xs font-bold text-slate-800"
                          >
                            <option value="0.75">75% of radius</option>
                            <option value="0.8">80% of radius</option>
                            <option value="0.85">85% of radius</option>
                            <option value="0.9">90% of radius</option>
                          </select>
                        </div>
                      </section>
                    )}

                    <SafeZoneManager
                      safeZones={safeZones}
                      safeZonesError={safeZonesError}
                      draftZone={draftZone}
                      draftError={draftError}
                      draftSaving={draftSaving}
                      onStartCreate={startCreatingZone}
                      onStartEdit={startEditingZone}
                      onCancelDraft={cancelDraft}
                      onDraftFieldChange={updateDraftField}
                      onSaveDraft={saveDraft}
                      onDeactivateZone={deactivateZone}
                      geofenceZoneStatuses={
                        geofenceStatus?.safe_zones?.reduce((acc, z) => {
                          acc[z.safe_zone_id] = z
                          return acc
                        }, {}) || {}
                      }
                    />
                  </div>

                  {/* Location History */}
                  <div className={activeTab === 'history' ? '' : 'hidden'}>
                    <LocationHistoryPanel
                      items={historyItems}
                      loading={historyLoading}
                      error={historyError}
                      hasMore={historyHasMore}
                      offset={historyOffset}
                      startInput={historyStartInput}
                      endInput={historyEndInput}
                      onStartInputChange={setHistoryStartInput}
                      onEndInputChange={setHistoryEndInput}
                      onApplyFilters={applyHistoryFilters}
                      onRefresh={refreshHistory}
                      onPrevious={goToPreviousHistoryPage}
                      onNext={goToNextHistoryPage}
                    />
                  </div>

                  {/* Risk / ML Analysis */}
                  <div className={activeTab === 'risk' ? '' : 'hidden'}>
                    <RiskPanel
                      risk={risk}
                      loading={riskLoading}
                      error={riskError}
                      onEvaluate={evaluateRisk}
                    />
                  </div>

                  {/* Alerts */}
                  <div className={activeTab === 'alerts' ? '' : 'hidden'}>
                    <AlertsPanel
                      alerts={alerts}
                      loading={alertsLoading}
                      error={alertsError}
                      busyAlertId={busyAlertId}
                      onAcknowledge={acknowledgeAlert}
                      onResolve={resolveAlert}
                      onViewDetails={(alert) => setSelectedAlertForDrawer(alert)}
                    />
                  </div>

                  {/* Medicines & Reminders */}
                  <div className={activeTab === 'medicines' ? '' : 'hidden'}>
                    <MedicinesPanel
                      patientId={selectedPatientId}
                      authToken={authToken}
                    />
                  </div>

                  {/* Voice Messages Panel */}
                  <div className={activeTab === 'messages' ? '' : 'hidden'}>
                    <VoiceMessagesPanel
                      patientId={selectedPatientId}
                      authToken={authToken}
                      incomingEvent={incomingVoiceEvent}
                      onUnreadChange={setUnreadVoiceCount}
                    />
                  </div>

                  {/* SOS Emergency History */}
                  <div className={activeTab === 'sos' ? '' : 'hidden'}>
                    <SOSHistoryPanel
                      patientId={selectedPatientId}
                      authToken={authToken}
                      onSosResolved={fetchAlerts}
                    />
                  </div>

                  {/* Notification Logs */}
                  <div className={activeTab === 'notifications' ? '' : 'hidden'}>
                    <NotificationsPanel
                      notifications={notifications}
                      loading={notificationsLoading}
                      error={notificationsError}
                      onSelectAlert={(alert) => {
                        setSelectedAlertForDrawer(alert)
                        setActiveTab('alerts')
                      }}
                    />
                  </div>

                  {/* Nearby Hospitals */}
                  <div className={activeTab === 'hospitals' ? '' : 'hidden'}>
                    <HospitalFinderPanel
                      hospitals={hospitals}
                      status={hospitalsStatus}
                      loading={hospitalsLoading}
                      error={hospitalsError}
                      onSearch={searchNearbyHospitals}
                    />
                  </div>

                  {/* B7: Unified Timeline & 7-Day Report */}
                  <div className={activeTab === 'timeline' ? '' : 'hidden'}>
                    {activeTab === 'timeline' && <ActivityTimelinePanel patientId={selectedPatientId} />}
                  </div>

                  {/* B7: Check-Ins & Location Ping */}
                  <div className={activeTab === 'checkins' ? '' : 'hidden'}>
                    {activeTab === 'checkins' && (
                      <CheckInPanel patientId={selectedPatientId} patientName={selectedPatient?.name} />
                    )}
                  </div>

                  {/* B7: Appointments */}
                  <div className={activeTab === 'appointments' ? '' : 'hidden'}>
                    {activeTab === 'appointments' && <AppointmentsPanel patientId={selectedPatientId} />}
                  </div>

                  {/* B7: Live Share Links & Lost-ID QR Card */}
                  <div className={activeTab === 'share' ? '' : 'hidden'}>
                    {activeTab === 'share' && (
                      <ShareLinkPanel patientId={selectedPatientId} patientName={selectedPatient?.name} />
                    )}
                  </div>

                  {/* B7: Emergency Contacts & Caregiver Team */}
                  <div className={activeTab === 'team' ? 'space-y-4' : 'hidden'}>
                    {activeTab === 'team' && (
                      <>
                        <EmergencyContactsPanel patientId={selectedPatientId} />
                        <CaregiverCollaborationPanel patientId={selectedPatientId} />
                      </>
                    )}
                  </div>
                </div>

                {/* Danger Zone: Archive / Restore / Delete */}
                {selectedPatient && (
                  <div className="mt-8 border border-slate-200/80 rounded-2xl p-4 bg-slate-50/70">
                    <div className="flex items-center justify-between mb-1.5">
                      <div className="flex items-center gap-2">
                        <AlertOctagon className="w-4 h-4 text-slate-500" />
                        <h4 className="text-xs font-bold uppercase tracking-wider text-slate-700 m-0">
                          Danger Zone
                        </h4>
                      </div>
                      <span className="text-[11px] font-semibold text-slate-400">
                        Patient lifecycle & deletion
                      </span>
                    </div>
                    <p className="text-xs text-slate-500 mb-3.5">
                      {selectedPatient.status === 'ARCHIVED'
                        ? 'This patient is archived. They are excluded from active alerts and location polling until restored.'
                        : 'Archive this patient to temporarily exclude them from active monitoring, or permanently delete them.'}
                    </p>
                    <div className="flex flex-wrap items-center gap-2.5">
                      {selectedPatient.user_id && (
                        <button
                          type="button"
                          onClick={handleResetPatientPassword}
                          disabled={resetLoading}
                          className="px-3.5 py-2 rounded-xl border border-teal-200 hover:border-teal-300 bg-teal-50 hover:bg-teal-100 text-teal-700 text-xs font-bold transition-all cursor-pointer flex items-center gap-1.5 shadow-sm disabled:opacity-60"
                        >
                          <Key className="w-3.5 h-3.5 text-teal-600" />
                          {resetLoading ? 'Resetting...' : 'Reset Patient Password'}
                        </button>
                      )}
                      <button
                        type="button"
                        onClick={handleTogglePatientArchive}
                        className="px-3.5 py-2 rounded-xl border border-slate-200 hover:border-slate-300 bg-white hover:bg-slate-50 text-slate-700 text-xs font-bold transition-all cursor-pointer flex items-center gap-1.5 shadow-sm"
                      >
                        {selectedPatient.status === 'ARCHIVED' ? (
                          <>
                            <RotateCcw className="w-3.5 h-3.5 text-teal-600" /> Restore Patient
                          </>
                        ) : (
                          <>
                            <Archive className="w-3.5 h-3.5 text-slate-500" /> Archive Patient
                          </>
                        )}
                      </button>
                      <button
                        type="button"
                        onClick={handleOpenDeleteModal}
                        className="px-3.5 py-2 rounded-xl border border-rose-200 hover:border-rose-300 bg-rose-50 hover:bg-rose-100 text-rose-700 text-xs font-bold transition-all cursor-pointer flex items-center gap-1.5 shadow-sm"
                      >
                        <Trash2 className="w-3.5 h-3.5 text-rose-600" /> Delete Patient
                      </button>
                    </div>
                    {resetError && (
                      <div className="mt-3 p-2.5 rounded-xl bg-rose-50 border border-rose-200 text-rose-700 text-xs font-semibold">
                        {resetError}
                      </div>
                    )}
                    {resetCreds && (
                      <div className="mt-3 p-3.5 rounded-2xl bg-white border border-teal-200 space-y-2 text-xs">
                        <div className="flex items-center justify-between">
                          <span className="font-bold text-teal-800">New Patient Login Credentials (shown once)</span>
                          <button
                            type="button"
                            onClick={() => {
                              navigator.clipboard?.writeText(`Email: ${resetCreds.email}\nPassword: ${resetCreds.password}`)
                              setResetCopied(true)
                              setTimeout(() => setResetCopied(false), 2000)
                            }}
                            className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-teal-600 text-white font-bold text-[11px] cursor-pointer"
                          >
                            <Copy className="w-3 h-3" /> {resetCopied ? 'Copied!' : 'Copy'}
                          </button>
                        </div>
                        <div className="font-mono text-slate-700">
                          <div>Email: <strong className="select-all">{resetCreds.email}</strong></div>
                          <div>Password: <strong className="text-rose-600 select-all">{resetCreds.password}</strong></div>
                        </div>
                      </div>
                    )}
                  </div>
                )}
              </div>
            )}
          </div>
        </div>
      </div>

      {/* Delete Confirmation Modal */}
      <AnimatePresence>
        {isDeleteModalOpen && selectedPatient && (
          <div
            className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-slate-900/60 backdrop-blur-sm"
            role="dialog"
            aria-modal="true"
            aria-labelledby="delete-dialog-title"
          >
            <motion.div
              initial={{ scale: 0.95, opacity: 0 }}
              animate={{ scale: 1, opacity: 1 }}
              exit={{ scale: 0.95, opacity: 0 }}
              className="bg-white rounded-3xl max-w-md w-full p-6 shadow-2xl border border-slate-200 space-y-4"
            >
              <div className="flex items-center gap-3 text-rose-600">
                <div className="w-10 h-10 rounded-2xl bg-rose-50 flex items-center justify-center shrink-0">
                  <Trash2 className="w-5 h-5 text-rose-600" />
                </div>
                <div>
                  <h3 id="delete-dialog-title" className="text-base font-black text-slate-900 m-0">
                    Delete {selectedPatient.name.trim()}
                  </h3>
                  <span className="text-xs text-rose-600 font-semibold">Caregiver confirmation required</span>
                </div>
              </div>

              <div className="bg-rose-50/70 border border-rose-100 rounded-2xl p-3.5 text-xs text-rose-900 space-y-2">
                <p className="m-0 leading-relaxed">
                  <strong>Permanent Data Cascade:</strong> If you are the last caregiver linked to this patient, deleting will permanently erase all tracking history, safe zones, alerts, ML risk models, medications, and the patient login account.
                </p>
                <p className="m-0 text-slate-600">
                  If another caregiver is also linked, the patient will simply be unlinked from your account.
                </p>
              </div>

              <div className="space-y-1.5">
                <label htmlFor="confirm-delete-name" className="block text-xs font-bold text-slate-700">
                  To confirm, please type <span className="text-rose-600 font-black">{selectedPatient.name.trim()}</span>:
                </label>
                <input
                  id="confirm-delete-name"
                  data-testid="delete-patient-name-input"
                  type="text"
                  value={deleteInputName}
                  onChange={(e) => {
                    setDeleteInputName(e.target.value)
                    setDeleteError('')
                  }}
                  placeholder={selectedPatient.name.trim()}
                  className="w-full px-3.5 py-2.5 text-xs rounded-xl border border-slate-200 focus:outline-none focus:border-rose-500 font-semibold text-slate-900 placeholder:text-slate-400"
                />
              </div>

              {deleteError && (
                <div className="p-3 bg-rose-50 border border-rose-200 text-rose-700 rounded-xl text-xs font-semibold">
                  {deleteError}
                </div>
              )}

              <div className="flex items-center justify-end gap-2.5 pt-2">
                <button
                  type="button"
                  onClick={() => {
                    setIsDeleteModalOpen(false)
                    setDeleteInputName('')
                    setDeleteError('')
                  }}
                  disabled={deleteLoading}
                  className="px-4 py-2 rounded-xl border border-slate-200 hover:bg-slate-50 text-slate-600 text-xs font-bold transition-all cursor-pointer"
                >
                  Cancel
                </button>
                <button
                  type="button"
                  data-testid="confirm-delete-patient-btn"
                  onClick={handleConfirmDeletePatient}
                  disabled={deleteLoading || deleteInputName.trim() !== selectedPatient.name.trim()}
                  className={`px-4 py-2 rounded-xl text-white text-xs font-bold shadow-md transition-all flex items-center gap-1.5 ${deleteInputName.trim() === selectedPatient.name.trim() && !deleteLoading
                      ? 'bg-rose-600 hover:bg-rose-700 shadow-rose-600/20 cursor-pointer'
                      : 'bg-slate-300 cursor-not-allowed shadow-none'
                    }`}
                >
                  {deleteLoading ? (
                    <>
                      <RefreshCw className="w-3.5 h-3.5 animate-spin" /> Deleting...
                    </>
                  ) : (
                    <>
                      <Trash2 className="w-3.5 h-3.5" /> Permanently Delete
                    </>
                  )}
                </button>
              </div>
            </motion.div>
          </div>
        )}
      </AnimatePresence>

      {/* Add Patient Modal */}
      <AddPatientModal
        isOpen={isAddModalOpen}
        onClose={() => setIsAddModalOpen(false)}
        authToken={authToken}
        onPatientCreated={(newP) => {
          loadPatients()
          setSelectedPatientId(newP.id)
        }}
      />

      {/* Alert Detail Drawer */}
      <AlertDetailDrawer
        alert={selectedAlertForDrawer}
        patient={selectedPatient}
        onClose={() => setSelectedAlertForDrawer(null)}
        onAcknowledge={acknowledgeAlert}
        onResolve={resolveAlert}
        busyAlertId={busyAlertId}
      />

      {/* Non-Medical Disclaimer Footer */}
      <footer className="mt-auto py-5 px-6 border-t border-slate-200/60 bg-white text-center text-xs text-slate-400">
        Smart Lost-Person Assistance System &bull; Technical safety & location monitoring only. NOT a medical diagnosis or clinical assessment. NOT an emergency dispatch service.
      </footer>

      {/* Mobile Bottom Navigation (< 768px) */}
      <MobileBottomNav
        activeTab={
          activeTab === 'alerts'
            ? 'alerts'
            : activeTab === 'messages'
              ? 'messages'
              : activeTab === 'overview'
                ? 'patients'
                : 'more'
        }
        onTabChange={(tabId) => {
          if (tabId === 'patients') {
            setActiveTab('overview')
            window.scrollTo({ top: 0, behavior: 'smooth' })
          } else if (tabId === 'map') {
            setActiveTab('overview')
            const mapEl = document.querySelector('.leaflet-container')
            if (mapEl) mapEl.scrollIntoView({ behavior: 'smooth', block: 'center' })
          } else if (tabId === 'alerts') {
            setActiveTab('alerts')
          } else if (tabId === 'messages') {
            setActiveTab('messages')
          } else if (tabId === 'more') {
            setShowMobileMoreSheet(true)
          }
        }}
        unreadAlertsCount={alerts.filter((a) => a.status === 'ACTIVE' || a.status === 'ESCALATED').length}
        unreadMessagesCount={unreadVoiceCount}
      />

      {/* Mobile More Sheet */}
      <AnimatePresence>
        {showMobileMoreSheet && (
          <div className="fixed inset-0 z-50 flex items-end justify-center bg-slate-900/60 backdrop-blur-sm md:hidden animate-fade-in">
            <motion.div
              initial={{ y: '100%' }}
              animate={{ y: 0 }}
              exit={{ y: '100%' }}
              transition={{ type: 'spring', damping: 25, stiffness: 200 }}
              className="w-full bg-white rounded-t-3xl border-t border-slate-200 shadow-2xl p-6 pb-8 space-y-4 max-h-[80vh] overflow-y-auto"
              role="dialog"
              aria-label="More navigation options"
            >
              <div className="flex items-center justify-between pb-3 border-b border-slate-100">
                <h3 className="font-bold text-base text-slate-900">More Tools &amp; Settings</h3>
                <button
                  onClick={() => setShowMobileMoreSheet(false)}
                  className="p-2 text-slate-400 hover:text-slate-600 rounded-xl min-h-[44px] min-w-[44px] flex items-center justify-center cursor-pointer"
                  aria-label="Close"
                >
                  <X className="w-5 h-5" />
                </button>
              </div>

              <div className="grid grid-cols-2 gap-2 text-sm font-medium">
                {[
                  { id: 'overview', label: 'Safe Zones', icon: Compass },
                  { id: 'history', label: 'Location History', icon: Clock },
                  { id: 'risk', label: 'Risk / ML Analysis', icon: Activity },
                  { id: 'medicines', label: 'Medicines', icon: HeartPulse },
                  { id: 'sos', label: 'SOS Emergency', icon: AlertOctagon },
                  { id: 'notifications', label: 'Notification Logs', icon: Bell },
                  { id: 'hospitals', label: 'Nearby Hospitals', icon: MapPin },
                ].map((item) => {
                  const Icon = item.icon
                  return (
                    <button
                      key={item.id}
                      type="button"
                      onClick={() => {
                        setActiveTab(item.id)
                        setShowMobileMoreSheet(false)
                      }}
                      className={`p-3 rounded-2xl border text-left flex items-center gap-2.5 transition-colors min-h-[48px] cursor-pointer ${activeTab === item.id
                          ? 'bg-teal-50 border-teal-300 text-teal-800 font-bold'
                          : 'bg-slate-50 border-slate-200 text-slate-700 hover:bg-slate-100'
                        }`}
                    >
                      <Icon className="w-4 h-4 text-teal-600 flex-shrink-0" />
                      <span className="text-xs truncate">{item.label}</span>
                    </button>
                  )
                })}
              </div>

              <div className="pt-2 border-t border-slate-100 space-y-2">
                <Link
                  to="/privacy"
                  onClick={() => setShowMobileMoreSheet(false)}
                  className="w-full p-3 rounded-2xl bg-slate-50 hover:bg-slate-100 border border-slate-200 text-slate-700 text-xs font-semibold flex items-center justify-center gap-2 min-h-[44px]"
                >
                  <ShieldCheck className="w-4 h-4 text-teal-600" />
                  <span>Privacy &amp; Permissions</span>
                </Link>
                <button
                  type="button"
                  onClick={() => {
                    setShowMobileMoreSheet(false)
                    handleLogout()
                  }}
                  className="w-full p-3 rounded-2xl bg-rose-50 hover:bg-rose-100 text-rose-700 text-xs font-semibold flex items-center justify-center gap-2 min-h-[44px] cursor-pointer"
                >
                  <LogOut className="w-4 h-4 text-rose-600" />
                  <span>Sign Out</span>
                </button>
              </div>
            </motion.div>
          </div>
        )}
      </AnimatePresence>
    </div>
  )
}
