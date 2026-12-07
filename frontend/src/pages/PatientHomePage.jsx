import React, { useEffect, useRef, useState, useCallback } from 'react'
import { useNavigate } from 'react-router-dom'
import { motion, AnimatePresence } from 'framer-motion'
import {
  ShieldCheck,
  AlertTriangle,
  MapPin,
  Phone,
  LogOut,
  Radio,
  CheckCircle2,
  Volume2,
  VolumeX,
  Compass,
  Pill,
  Clock,
  Battery,
  BatteryCharging,
  BatteryLow,
  BatteryWarning,
  AlertCircle,
  Mic,
  Square,
  Play,
  Pause,
  MessageSquare,
  X,
  Send,
  Heart,
  Home,
  HelpCircle,
  Check,
  CheckCheck,
  ChevronUp,
  RefreshCw,
  Navigation,
  Settings,
  Lock,
} from 'lucide-react'
import { readStoredPatientToken, clearStoredPatientToken } from '../lib/authToken'
import { apiFetch } from '../lib/api'
import { connectEventStream } from '../lib/streamClient'
import { formatDistance, formatLocalTime, formatRelativeTime } from '../lib/format'
import LiveMap from '../components/LiveMap'
import SOSButton from '../components/SOSButton'
import VoiceChatThread from '../components/VoiceChatThread'
import NotificationCenter from '../components/NotificationCenter'
import LocationPermissionModal from '../components/LocationPermissionModal'
import PatientBottomNav from '../components/PatientBottomNav'
import { enqueueLocationPoint } from '../lib/offlineQueue'
import { getAudioExtension, pickSupportedAudioMimeType } from '../lib/voiceRecorder'
import {
  discardQueuedVoiceNote,
  enqueueOfflineVoiceNote,
  flushOfflineVoiceQueue,
  initVoiceOfflineQueue,
  subscribeVoiceOfflineQueue,
} from '../lib/voiceOfflineQueue'
import { syncAndScheduleMedicationAlarms, registerAlarmActionListeners } from '../lib/alarmScheduler'
import { platform } from '../platform'

function extractCoords(pos) {
  const src = pos?.coords || pos
  if (!src || src.latitude == null || src.longitude == null) return null
  const latitude = Number(src.latitude)
  const longitude = Number(src.longitude)
  if (!Number.isFinite(latitude) || !Number.isFinite(longitude)) return null
  return {
    latitude,
    longitude,
    accuracy: src.accuracy ?? null,
    speed: src.speed ?? null,
    heading: src.heading ?? null,
    altitude: src.altitude ?? null,
  }
}

function getGreetingPrefix() {
  const hour = new Date().getHours()
  if (hour < 12) return 'Good morning'
  if (hour < 17) return 'Good afternoon'
  return 'Good evening'
}

export default function PatientHomePage() {
  const [token, setToken] = useState(() => readStoredPatientToken())
  const navigate = useNavigate()

  // Mobile App Navigation & Accessibility Preferences
  const [activePatientTab, setActivePatientTab] = useState('home') // 'home' | 'medicines' | 'messages' | 'help'
  const [textSize, setTextSize] = useState('normal') // 'normal' | 'large' | 'xl'
  const [highContrast, setHighContrast] = useState(false)
  const [showLocationDisclosure, setShowLocationDisclosure] = useState(false)
  const [showStopSharingConfirm, setShowStopSharingConfirm] = useState(false)
  const [locationPermissionDenied, setLocationPermissionDenied] = useState(false)
  const [sseLive, setSseLive] = useState(false)
  const [incomingNotifEvent, setIncomingNotifEvent] = useState(null)
  const [pendingCheckin, setPendingCheckin] = useState(null)
  const [respondingCheckin, setRespondingCheckin] = useState(false)
  const autoStartedSharingRef = useRef(false)

  const [profile, setProfile] = useState(null)
  const [statusData, setStatusData] = useState(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')

  // Geolocation sharing state
  const [isSharing, setIsSharing] = useState(false)
  const [geoError, setGeoError] = useState('')
  const [locationSyncError, setLocationSyncError] = useState('')
  const [isRetryingLocation, setIsRetryingLocation] = useState(false)
  const [currentCoords, setCurrentCoords] = useState(null)
  const [soundEnabled, setSoundEnabled] = useState(true)

  // Medication reminders state
  const [dueDoses, setDueDoses] = useState([])
  const [allTodayDoses, setAllTodayDoses] = useState([])
  const [processingDoseId, setProcessingDoseId] = useState(null)
  const [doseActionError, setDoseActionError] = useState('')
  const [isAlarmMuted, setIsAlarmMuted] = useState(false)
  const [audioUnlocked, setAudioUnlocked] = useState(() => {
    try {
      return localStorage.getItem('smartassist_audio_unlocked') === 'true'
    } catch {
      return false
    }
  })

  const watchIdRef = useRef(null)
  const lastPostTimeRef = useRef(0)
  const lastPostedCoordsRef = useRef(null)
  const isFetchingRef = useRef(false)
  const heartbeatTimerRef = useRef(null)
  const locationRetryTimerRef = useRef(null)
  const consecutiveLocationFailuresRef = useRef(0)
  const batteryRef = useRef(null)
  const audioContextRef = useRef(null)
  const alarmLoopTimerRef = useRef(null)

  // Battery state
  const [batteryLevel, setBatteryLevel] = useState(null)   // 0-1 fraction or null
  const [isCharging, setIsCharging] = useState(null)
  const [batteryAvailable, setBatteryAvailable] = useState(false)

  // Voice messages state
  const [voiceMessages, setVoiceMessages] = useState([])
  const [voiceHasMore, setVoiceHasMore] = useState(false)
  const [voiceNextBeforeId, setVoiceNextBeforeId] = useState(null)
  const [voiceUnreadCount, setVoiceUnreadCount] = useState(0)
  const [loadingOlderVoice, setLoadingOlderVoice] = useState(false)
  const [voiceLoadError, setVoiceLoadError] = useState('')
  const [isVoiceModalOpen, setIsVoiceModalOpen] = useState(false)
  const [isRecordingVoice, setIsRecordingVoice] = useState(false)
  const [voiceRecordingSeconds, setVoiceRecordingSeconds] = useState(0)
  const [voiceAudioBlob, setVoiceAudioBlob] = useState(null)
  const [voiceAudioUrl, setVoiceAudioUrl] = useState(null)
  const [voiceMimeType, setVoiceMimeType] = useState('audio/webm')
  const [micPermission, setMicPermission] = useState({ state: 'granted', reason: '' })
  const [geofenceSnoozing, setGeofenceSnoozing] = useState(false)
  const [queuedVoiceNotes, setQueuedVoiceNotes] = useState([])
  const [voiceError, setVoiceError] = useState('')
  const [voiceSuccess, setVoiceSuccess] = useState('')
  const [isSubmittingVoice, setIsSubmittingVoice] = useState(false)

  // Caretaker speech playing state
  const [playingMessageId, setPlayingMessageId] = useState(null)
  const voiceNextBeforeIdRef = useRef(null)
  const voiceTimerRef = useRef(null)
  const lastNotifiedGeofenceRef = useRef(null)

  const refreshMicPermission = useCallback(async () => {
    if (typeof platform.voiceRecorder?.getPermissionState === 'function') {
      try {
        const res = await platform.voiceRecorder.getPermissionState()
        setMicPermission({ state: res?.state || 'granted', reason: res?.reason || '' })
      } catch (err) {
        console.warn('Could not check microphone permission:', err?.message || err)
      }
    }
  }, [])

  useEffect(() => {
    refreshMicPermission()
    const unsubResume = platform.appLifecycle?.onResume?.(() => {
      refreshMicPermission()
    })
    return () => {
      if (typeof unsubResume === 'function') unsubResume()
    }
  }, [refreshMicPermission])

  useEffect(() => {
    let mounted = true
    Promise.all([
      platform.preferences.get('smartassist_patient_text_size').catch(() => null),
      platform.preferences.get('smartassist_patient_contrast').catch(() => null),
    ]).then(([savedSize, savedContrast]) => {
      if (!mounted) return
      if (savedSize === 'large' || savedSize === 'xl' || savedSize === 'normal') {
        setTextSize(savedSize)
      }
      if (savedContrast === 'true') {
        setHighContrast(true)
      }
    })
    return () => {
      mounted = false
    }
  }, [])

  const updateTextSize = useCallback((nextSize) => {
    setTextSize(nextSize)
    platform.preferences.set('smartassist_patient_text_size', nextSize).catch(() => {})
  }, [])

  const toggleHighContrast = useCallback(() => {
    setHighContrast((prev) => {
      const next = !prev
      platform.preferences.set('smartassist_patient_contrast', next ? 'true' : 'false').catch(() => {})
      return next
    })
  }, [])

  // Redirect if not authenticated as patient
  useEffect(() => {
    if (!token) {
      navigate('/patient/login')
    }
  }, [token, navigate])

  const handleLogout = async () => {
    if (watchIdRef.current !== null) {
      platform.geolocation.clearWatch(watchIdRef.current)
      watchIdRef.current = null
    }
    if (heartbeatTimerRef.current) {
      clearInterval(heartbeatTimerRef.current)
      heartbeatTimerRef.current = null
    }
    await platform.geolocation.stopBackgroundTracking().catch((err) => {
      console.debug('stopBackgroundTracking on logout skipped:', err?.message)
    })
    clearStoredPatientToken()
    setToken(null)
    navigate(platform.isNative ? '/role-chooser' : '/patient/login')
  }

  // 1. Fetch patient profile (/api/patient-portal/me)
  const fetchProfile = useCallback(async () => {
    if (!token) return
    try {
      const data = await apiFetch('/api/patient-portal/me', { token })
      setProfile(data)
    } catch (err) {
      if (err.status === 401 || err.status === 403) {
        handleLogout()
        return
      }
      setError('Could not connect to service.')
    } finally {
      setLoading(false)
    }
  }, [token])

  // 2. Fetch status (/api/patient-portal/status) with transition-based geofence notification (N1-C)
  const handleGeofenceTransition = useCallback(
    async (data) => {
      const nextState = data?.geofence_status
      if (!nextState || nextState === 'NO_LOCATION' || nextState === 'NO_SAFE_ZONE') return
      const patientKey = profile?.id ? `last_geofence_notified_${profile.id}` : 'last_geofence_notified'
      if (lastNotifiedGeofenceRef.current === null) {
        try {
          const saved = await platform.preferences.get(patientKey, null)
          if (saved) lastNotifiedGeofenceRef.current = saved
        } catch {
          // ignore
        }
      }
      const prevState = lastNotifiedGeofenceRef.current
      if (prevState === nextState) return

      lastNotifiedGeofenceRef.current = nextState
      try {
        await platform.preferences.set(patientKey, nextState)
      } catch {
        // ignore
      }

      if (nextState === 'OUTSIDE' && prevState === 'INSIDE') {
        platform.haptics.notification('WARNING')
        if (platform.isNative) {
          await platform.notifications.scheduleLocal({
            id: 910001,
            title: 'Outside Safe Area',
            body: `You left ${data.primary_zone_name || 'your safe area'}. Please head back home.`,
            channelId: 'smartassist_alerts',
          })
        }
      } else if (nextState === 'INSIDE' && prevState === 'OUTSIDE') {
        platform.haptics.notification('SUCCESS')
        if (platform.isNative) {
          await platform.notifications.cancelLocal(910001)
          await platform.notifications.scheduleLocal({
            id: 910002,
            title: 'Back in Safe Area',
            body: `You are safely inside ${data.primary_zone_name || 'your safe area'}.`,
            channelId: 'smartassist_alerts',
          })
        }
      }
    },
    [profile?.id],
  )

  const handleSnoozeGeofenceReminders = useCallback(async () => {
    if (!token || geofenceSnoozing) return
    setGeofenceSnoozing(true)
    try {
      const res = await apiFetch('/api/patient-portal/geofence/snooze', {
        method: 'POST',
        token,
      })
      setStatusData((prev) =>
        prev ? { ...prev, geofence_snoozed_until: res?.snoozed_until || new Date(Date.now() + 1800000).toISOString() } : prev,
      )
    } catch (err) {
      console.warn('Could not snooze geofence reminder:', err?.message)
    } finally {
      setGeofenceSnoozing(false)
    }
  }, [token, geofenceSnoozing])

  const fetchStatus = useCallback(async () => {
    if (!token || isFetchingRef.current) return
    isFetchingRef.current = true
    try {
      const data = await apiFetch('/api/patient-portal/status', { token })
      if (data) {
        setStatusData(data)
        await handleGeofenceTransition(data)
      }
    } catch (err) {
      if (err.status === 401 || err.status === 403) {
        handleLogout()
      }
    } finally {
      isFetchingRef.current = false
    }
  }, [token, handleGeofenceTransition])

  // 2b. Medication Doses Polling & Looping Alarm Sound
  const handleUnlockAudio = useCallback(() => {
    try {
      const AudioCtx = window.AudioContext || window.webkitAudioContext
      if (AudioCtx) {
        if (!audioContextRef.current) audioContextRef.current = new AudioCtx()
        if (audioContextRef.current.state === 'suspended') {
          audioContextRef.current.resume()
        }
        // Brief confirmation chime
        const ctx = audioContextRef.current
        const now = ctx.currentTime
        const osc = ctx.createOscillator()
        const gain = ctx.createGain()
        osc.frequency.setValueAtTime(659.25, now)
        gain.gain.setValueAtTime(0.15, now)
        gain.gain.exponentialRampToValueAtTime(0.001, now + 0.25)
        osc.connect(gain)
        gain.connect(ctx.destination)
        osc.start(now)
        osc.stop(now + 0.25)
      }
      setAudioUnlocked(true)
      localStorage.setItem('smartassist_audio_unlocked', 'true')
    } catch (err) {
      console.debug('AudioContext unlock skipped:', err?.message)
    }
  }, [])

  // Looping alarm sound effect when a dose is due
  useEffect(() => {
    if (dueDoses.length > 0 && !isAlarmMuted && soundEnabled && audioUnlocked) {
      const playBeep = () => {
        try {
          const AudioCtx = window.AudioContext || window.webkitAudioContext
          if (!AudioCtx) return
          if (!audioContextRef.current) audioContextRef.current = new AudioCtx()
          const ctx = audioContextRef.current
          if (ctx.state === 'suspended') ctx.resume()

          const now = ctx.currentTime
          const osc = ctx.createOscillator()
          const gain = ctx.createGain()
          osc.type = 'triangle'
          osc.frequency.setValueAtTime(659.25, now) // E5
          osc.frequency.setValueAtTime(880.0, now + 0.15) // A5
          gain.gain.setValueAtTime(0.35, now)
          gain.gain.exponentialRampToValueAtTime(0.01, now + 0.45)
          osc.connect(gain)
          gain.connect(ctx.destination)
          osc.start(now)
          osc.stop(now + 0.45)

          if (navigator.vibrate) {
            navigator.vibrate([400, 200, 400])
          }
        } catch (err) {
          console.debug('Medication alarm tone skipped:', err?.message)
        }
      }

      playBeep()
      alarmLoopTimerRef.current = setInterval(playBeep, 2000)
      return () => {
        if (alarmLoopTimerRef.current) {
          clearInterval(alarmLoopTimerRef.current)
          alarmLoopTimerRef.current = null
        }
      }
    } else {
      if (alarmLoopTimerRef.current) {
        clearInterval(alarmLoopTimerRef.current)
        alarmLoopTimerRef.current = null
      }
    }
  }, [dueDoses.length, isAlarmMuted, soundEnabled, audioUnlocked])

  const fetchDoses = useCallback(async () => {
    if (!token) return
    try {
      const doses = await apiFetch('/api/patient-portal/doses/today', { token, allowOfflineCache: false })
      if (Array.isArray(doses)) {
        setAllTodayDoses(doses)
        const now = new Date()
        const due = doses.filter((d) => {
          if (d.status === 'taken' || d.status === 'missed' || d.status === 'skipped') return false
          const dueTime = d.snoozed_until ? new Date(d.snoozed_until) : new Date(d.due_at)
          return dueTime <= now
        })
        setDueDoses(due)
      }
      setDoseActionError('')
    } catch (err) {
      console.debug('Medication doses poll skipped:', err?.message)
    }
  }, [token])

  const handleTakeDose = async (doseId) => {
    setProcessingDoseId(doseId)
    setDoseActionError('')
    try {
      await apiFetch(`/api/patient-portal/doses/${doseId}/take`, {
        method: 'POST',
        token,
        body: { taken_at: new Date().toISOString() },
      })
      fetchDoses()
      platform.haptics.notification('SUCCESS')
    } catch (err) {
      setDoseActionError(err.message || 'Could not record dose. Please try again.')
    } finally {
      setProcessingDoseId(null)
    }
  }

  const handleSnoozeDose = async (doseId) => {
    setProcessingDoseId(doseId)
    setDoseActionError('')
    try {
      await apiFetch(`/api/patient-portal/doses/${doseId}/snooze`, {
        method: 'POST',
        token,
      })
      fetchDoses()
      platform.haptics.impact('MEDIUM')
    } catch (err) {
      setDoseActionError(err.message || 'Could not snooze medication reminder.')
    } finally {
      setProcessingDoseId(null)
    }
  }

  // Synchronize upcoming doses for exact local mobile alarms
  useEffect(() => {
    if (token) {
      syncAndScheduleMedicationAlarms(token)
      const cleanup = registerAlarmActionListeners(token, () => {
        fetchDoses()
      })
      return () => {
        if (typeof cleanup === 'function') cleanup()
      }
    }
  }, [token, fetchDoses])

  // ── Voice Messages Helpers & Handlers ─────────────────────────────────────

  const checkPatientRateLimit = () => {
    try {
      const stored = JSON.parse(localStorage.getItem('smartassist_sent_voice_notes') || '[]')
      const oneHourAgo = Date.now() - 3600 * 1000
      const recent = stored.filter((ts) => ts > oneHourAgo)
      localStorage.setItem('smartassist_sent_voice_notes', JSON.stringify(recent))
      return recent.length >= 5
    } catch {
      return false
    }
  }

  const recordPatientSentNote = () => {
    try {
      const stored = JSON.parse(localStorage.getItem('smartassist_sent_voice_notes') || '[]')
      stored.push(Date.now())
      localStorage.setItem('smartassist_sent_voice_notes', JSON.stringify(stored))
    } catch (err) {
      console.debug('Could not persist local voice rate-limit cache:', err?.message)
    }
  }

  const sortVoiceMessagesChronological = useCallback((list) => {
    return [...list].sort((a, b) => {
      const diff = new Date(a.created_at) - new Date(b.created_at)
      return diff !== 0 ? diff : String(a.id).localeCompare(String(b.id))
    })
  }, [])

  const fetchVoiceMessages = useCallback(async () => {
    if (!token) return
    try {
      const data = await apiFetch('/api/patient-portal/voice-messages?limit=30', {
        token,
        allowOfflineCache: false,
      })
      const rawItems = Array.isArray(data) ? data : Array.isArray(data?.items) ? data.items : []
      const chronological = sortVoiceMessagesChronological(rawItems)
      setVoiceMessages((prev) => {
        const pageIds = new Set(chronological.map((m) => m.id))
        const olderLoaded = prev.filter((m) => !pageIds.has(m.id))
        return sortVoiceMessagesChronological([...olderLoaded, ...chronological])
      })
      if (!Array.isArray(data)) {
        setVoiceUnreadCount(Number(data?.unread_count || 0))
        if (voiceNextBeforeIdRef.current === null) {
          setVoiceHasMore(Boolean(data?.has_more))
          const cursor = data?.next_before_id || null
          voiceNextBeforeIdRef.current = cursor
          setVoiceNextBeforeId(cursor)
        }
      }
      // N1-B: Server-driven read receipt when viewing messages
      const unreadIncomingIds = chronological
        .filter((m) => m.sender_role === 'CAREGIVER' && !m.read_at)
        .map((m) => m.id)
      if (unreadIncomingIds.length > 0 && activeTab === 'messages') {
        apiFetch('/api/patient-portal/voice-messages/read', {
          method: 'POST',
          token,
          body: { message_ids: unreadIncomingIds },
        })
          .then((readRes) => {
            const nowIso = new Date().toISOString()
            setVoiceMessages((prev) =>
              prev.map((m) => (unreadIncomingIds.includes(m.id) ? { ...m, read_at: m.read_at || nowIso } : m)),
            )
            setVoiceUnreadCount(Number(readRes?.unread_count ?? 0))
          })
          .catch((err) => {
            console.warn('Could not mark caregiver messages read:', err?.message)
          })
      }
      setVoiceLoadError('')
    } catch (err) {
      setVoiceLoadError(err.message || 'Could not load messages from caretaker.')
    }
  }, [token, sortVoiceMessagesChronological])

  const loadOlderVoiceMessages = async () => {
    if (!token || !voiceHasMore || !voiceNextBeforeId || loadingOlderVoice) return
    setLoadingOlderVoice(true)
    try {
      const data = await apiFetch(
        `/api/patient-portal/voice-messages?limit=30&before_id=${encodeURIComponent(voiceNextBeforeId)}`,
        { token, allowOfflineCache: false }
      )
      const olderItems = Array.isArray(data) ? data : Array.isArray(data?.items) ? data.items : []
      setVoiceMessages((prev) => {
        const existingIds = new Set(prev.map((m) => m.id))
        const deduped = olderItems.filter((m) => !existingIds.has(m.id))
        return sortVoiceMessagesChronological([...deduped, ...prev])
      })
      setVoiceHasMore(Boolean(data?.has_more))
      const cursor = data?.next_before_id || null
      voiceNextBeforeIdRef.current = cursor
      setVoiceNextBeforeId(cursor)
      setVoiceLoadError('')
    } catch (err) {
      setVoiceLoadError(err.message || 'Could not load older messages.')
    } finally {
      setLoadingOlderVoice(false)
    }
  }

  const startPatientVoiceRecording = async () => {
    setVoiceError('')
    setVoiceSuccess('')
    setVoiceAudioBlob(null)
    setVoiceAudioUrl(null)

    if (checkPatientRateLimit()) {
      setVoiceError('Your message was sent! Your caretaker will listen soon.')
      return
    }

    try {
      await platform.voiceRecorder.startRecording()
      setMicPermission({ state: 'granted', reason: '' })
      setIsRecordingVoice(true)
      setVoiceRecordingSeconds(0)

      voiceTimerRef.current = setInterval(() => {
        setVoiceRecordingSeconds((prev) => {
          if (prev >= 59) {
            stopPatientVoiceRecording()
            return 60
          }
          return prev + 1
        })
      }, 1000)
    } catch (err) {
      console.warn('Patient voice recording failed to start:', err?.message || err)
      await refreshMicPermission()
      const msg = String(err?.message || '')
      const isRawJsError =
        err instanceof TypeError ||
        err instanceof ReferenceError ||
        err instanceof SyntaxError ||
        err instanceof RangeError ||
        /Cannot read properties of|is not a function|is not defined|undefined is not/i.test(msg)
      setVoiceError(!isRawJsError && msg ? msg : 'Could not start voice recording. Please try again.')
    }
  }

  const stopPatientVoiceRecording = async () => {
    if (voiceTimerRef.current) {
      clearInterval(voiceTimerRef.current)
      voiceTimerRef.current = null
    }
    setIsRecordingVoice(false)
    try {
      const result = await platform.voiceRecorder.stopRecording()
      if (result?.blob) {
        setVoiceMimeType(result.mimeType || 'audio/aac')
        setVoiceAudioBlob(result.blob)
        setVoiceAudioUrl(URL.createObjectURL(result.blob))
      }
    } catch (err) {
      setVoiceError(err?.message || 'Could not stop microphone recording.')
    }
  }

  const discardPatientVoiceRecording = async () => {
    if (isRecordingVoice) {
      await stopPatientVoiceRecording()
    }
    if (voiceAudioUrl) {
      URL.revokeObjectURL(voiceAudioUrl)
    }
    setVoiceAudioBlob(null)
    setVoiceAudioUrl(null)
    setVoiceRecordingSeconds(0)
    setVoiceError('')
  }

  const sendPatientVoiceNote = async () => {
    if (!voiceAudioBlob || isSubmittingVoice) return
    if (checkPatientRateLimit()) {
      setVoiceError('Your message was sent! Your caretaker will listen soon.')
      return
    }

    setIsSubmittingVoice(true)
    setVoiceError('')
    const endpoint = '/api/patient-portal/voice-messages'
    try {
      const formData = new FormData()
      const ext = getAudioExtension(voiceMimeType)
      formData.append('audio_file', voiceAudioBlob, `patient_note.${ext}`)
      formData.append('duration_seconds', String(voiceRecordingSeconds || 1.0))

      await apiFetch(endpoint, {
        method: 'POST',
        token,
        body: formData,
      })

      recordPatientSentNote()
      setVoiceSuccess('Your message has been sent to your caretaker!')
      platform.haptics.notification('SUCCESS')
      discardPatientVoiceRecording()
      fetchVoiceMessages()
      setTimeout(() => {
        setIsVoiceModalOpen(false)
        setVoiceSuccess('')
      }, 2000)
    } catch (err) {
      if (err.status === 429) {
        setVoiceError('Your message was sent! Your caretaker will listen soon.')
      } else if (!err?.status || err.status >= 500) {
        await enqueueOfflineVoiceNote({
          endpoint,
          token,
          audioBlob: voiceAudioBlob,
          durationSeconds: voiceRecordingSeconds || 1.0,
          mimeType: voiceMimeType,
        })
        recordPatientSentNote()
        setVoiceSuccess('Saved offline! Will send to your caretaker automatically when back online.')
        discardPatientVoiceRecording()
      } else {
        setVoiceError(err.message || 'Could not send voice message.')
      }
    } finally {
      setIsSubmittingVoice(false)
    }
  }

  const handleDeleteVoiceMessage = useCallback(
    async (messageId) => {
      if (!token || !messageId) return
      try {
        await apiFetch(`/api/patient-portal/voice-messages/${messageId}`, {
          method: 'DELETE',
          token,
        })
        setVoiceMessages((prev) => prev.filter((m) => m.id !== messageId))
        setVoiceLoadError('')
      } catch (err) {
        setVoiceLoadError(err.message || 'Could not delete voice message.')
      }
    },
    [token]
  )

  const handleMarkVoiceListened = useCallback(
    async (messageId) => {
      if (!token || !messageId) return
      try {
        await apiFetch(`/api/patient-portal/voice-messages/${messageId}/listened`, {
          method: 'POST',
          token,
        })
        setVoiceMessages((prev) =>
          prev.map((m) =>
            m.id === messageId
              ? { ...m, status: 'LISTENED', listened_at: new Date().toISOString() }
              : m
          )
        )
        setVoiceUnreadCount((c) => Math.max(0, c - 1))
      } catch (err) {
        setVoiceLoadError(err.message || 'Could not mark message as listened.')
      }
    },
    [token]
  )

  const handleSpeakCaretakerText = (msg) => {
    if (!msg?.text_content || !('speechSynthesis' in window) || typeof SpeechSynthesisUtterance === 'undefined') return
    window.speechSynthesis.cancel()
    const utterance = new SpeechSynthesisUtterance(msg.text_content)
    utterance.rate = 0.85
    utterance.pitch = 1.0

    const voices = window.speechSynthesis.getVoices()
    const warmVoice = voices.find((v) => v.lang.startsWith('en') && (v.name.includes('Natural') || v.name.includes('Neural') || v.name.includes('Samantha') || v.name.includes('Google')))
    if (warmVoice) utterance.voice = warmVoice

    utterance.onstart = () => setPlayingMessageId(msg.id)
    utterance.onend = () => setPlayingMessageId(null)
    utterance.onerror = () => setPlayingMessageId(null)

    window.speechSynthesis.speak(utterance)
    handleMarkVoiceListened(msg.id)
  }

  useEffect(() => {
    if (!token) return
    initVoiceOfflineQueue()
    const unsub = subscribeVoiceOfflineQueue((items) => {
      setQueuedVoiceNotes(items.filter((i) => i.endpoint === '/api/patient-portal/voice-messages'))
    })
    fetchProfile()
    fetchStatus()
    fetchDoses()
    fetchVoiceMessages()
    const fetchB7Pending = async () => {
      try {
        const chk = await apiFetch('/api/patient-portal/check-ins/pending', { token })
        setPendingCheckin(chk || null)
      } catch {
        // non-fatal
      }
      try {
        const ping = await apiFetch('/api/patient-portal/location-pings/pending', { token })
        if (ping?.id) {
          if (currentCoords && sendLocationRef.current) {
            await sendLocationRef.current(currentCoords.lat, currentCoords.lng, currentCoords.accuracy)
          }
          await apiFetch(`/api/patient-portal/location-pings/${ping.id}/fulfill`, {
            method: 'POST',
            token,
          })
        }
      } catch {
        // non-fatal
      }
    }
    fetchB7Pending()
    const timer = setInterval(() => {
      fetchStatus()
      fetchDoses()
      fetchVoiceMessages()
      fetchB7Pending()
    }, 10000) // Poll every 10s
    return () => {
      unsub()
      clearInterval(timer)
    }
  }, [token, fetchProfile, fetchStatus, fetchDoses, fetchVoiceMessages])

  // 3. Post location to backend with throttling (min 5s and meaningful distance) + exponential backoff retry
  const lastAttemptedCoordsRef = useRef(null)
  const sendLocationRef = useRef(null)

  const sendLocation = useCallback(
    async (coords, { force = false } = {}) => {
      if (!token || !coords) return
      const now = Date.now()
      if (!force && now - lastPostTimeRef.current < 5000) return // Throttling: max 1 per 5s

      // Check distance from last sent point (if < 3 meters, skip unless forced retry)
      if (!force && lastPostedCoordsRef.current) {
        const dLat = Math.abs(coords.latitude - lastPostedCoordsRef.current.latitude)
        const dLng = Math.abs(coords.longitude - lastPostedCoordsRef.current.longitude)
        if (dLat < 0.00003 && dLng < 0.00003 && now - lastPostTimeRef.current < 15000) {
          return
        }
      }

      lastPostTimeRef.current = now
      lastAttemptedCoordsRef.current = coords
      if (force) setIsRetryingLocation(true)

      try {
        const locResponse = await apiFetch('/api/patient-portal/location', {
          method: 'POST',
          token,
          body: {
            latitude: coords.latitude,
            longitude: coords.longitude,
            accuracy: coords.accuracy || null,
            altitude: coords.altitude || null,
            speed: coords.speed || null,
            heading: coords.heading || null,
            timestamp: new Date().toISOString(),
            battery_level: batteryAvailable && batteryLevel !== null ? batteryLevel : null,
            is_charging: batteryAvailable && isCharging !== null ? isCharging : null,
            is_heartbeat: false,
          },
        })
        lastPostedCoordsRef.current = coords
        consecutiveLocationFailuresRef.current = 0
        if (locationRetryTimerRef.current) {
          clearTimeout(locationRetryTimerRef.current)
          locationRetryTimerRef.current = null
        }
        setLocationSyncError('')
        if (locResponse && locResponse.geofence_status) {
          setStatusData((prev) => ({
            ...(prev || {}),
            geofence_status: locResponse.geofence_status,
            approaching_boundary: Boolean(locResponse.approaching_boundary),
            distance_to_zone_edge_meters:
              locResponse.distance_to_zone_edge_meters ?? prev?.distance_to_zone_edge_meters ?? null,
            distance_to_primary_zone_meters:
              locResponse.distance_to_primary_zone_meters ??
              prev?.distance_to_primary_zone_meters ??
              null,
            primary_zone_name: locResponse.primary_zone_name ?? prev?.primary_zone_name ?? null,
            primary_zone_latitude:
              locResponse.primary_zone_latitude ?? prev?.primary_zone_latitude ?? null,
            primary_zone_longitude:
              locResponse.primary_zone_longitude ?? prev?.primary_zone_longitude ?? null,
            primary_zone_radius_meters:
              locResponse.primary_zone_radius_meters ?? prev?.primary_zone_radius_meters ?? null,
            latitude: coords.latitude,
            longitude: coords.longitude,
            last_seen_at: new Date().toISOString(),
          }))
        } else {
          fetchStatus()
        }
      } catch (err) {
        consecutiveLocationFailuresRef.current += 1
        if (err.isNetworkError || err.status === 0) {
          enqueueLocationPoint(
            {
              latitude: coords.latitude,
              longitude: coords.longitude,
              accuracy: coords.accuracy || null,
              altitude: coords.altitude || null,
              speed: coords.speed || null,
              heading: coords.heading || null,
              timestamp: new Date().toISOString(),
              battery_level: batteryAvailable && batteryLevel !== null ? batteryLevel : null,
              is_charging: batteryAvailable && isCharging !== null ? isCharging : null,
              is_heartbeat: false,
            },
            token
          )
        }
        const failCount = consecutiveLocationFailuresRef.current
        const backoffMs = Math.min(60000, 5000 * 2 ** (failCount - 1))
        setLocationSyncError(
          `Location sync paused (${err.message || 'connection issue'}). Retrying automatically in ${Math.round(backoffMs / 1000)}s.`
        )
        if (locationRetryTimerRef.current) clearTimeout(locationRetryTimerRef.current)
        locationRetryTimerRef.current = setTimeout(() => {
          if (lastAttemptedCoordsRef.current && sendLocationRef.current) {
            sendLocationRef.current(lastAttemptedCoordsRef.current, { force: true })
          }
        }, backoffMs)
      } finally {
        if (force) setIsRetryingLocation(false)
      }
    },
    [token, fetchStatus, batteryAvailable, batteryLevel, isCharging]
  )

  useEffect(() => {
    sendLocationRef.current = sendLocation
  }, [sendLocation])

  // sendHeartbeat: sends last known coords with is_heartbeat: true
  const sendHeartbeat = useCallback(async () => {
    if (!token || !lastPostedCoordsRef.current) return
    try {
      await apiFetch('/api/patient-portal/location', {
        method: 'POST',
        token,
        body: {
          latitude: lastPostedCoordsRef.current.latitude,
          longitude: lastPostedCoordsRef.current.longitude,
          accuracy: lastPostedCoordsRef.current.accuracy || null,
          altitude: lastPostedCoordsRef.current.altitude || null,
          speed: null,
          heading: null,
          timestamp: new Date().toISOString(),
          battery_level: batteryAvailable && batteryLevel !== null ? batteryLevel : null,
          is_charging: batteryAvailable && isCharging !== null ? isCharging : null,
          is_heartbeat: true,
        },
      })
      setLocationSyncError('')
    } catch (err) {
      if (err.isNetworkError || err.status === 0) {
        enqueueLocationPoint(
          {
            latitude: lastPostedCoordsRef.current.latitude,
            longitude: lastPostedCoordsRef.current.longitude,
            accuracy: lastPostedCoordsRef.current.accuracy || null,
            altitude: lastPostedCoordsRef.current.altitude || null,
            speed: null,
            heading: null,
            timestamp: new Date().toISOString(),
            battery_level: batteryAvailable && batteryLevel !== null ? batteryLevel : null,
            is_charging: batteryAvailable && isCharging !== null ? isCharging : null,
            is_heartbeat: true,
          },
          token
        )
      } else {
        setLocationSyncError(err.message || 'Could not send location heartbeat.')
      }
    }
  }, [token, batteryAvailable, batteryLevel, isCharging])

  // 4. GPS Sharing with platform foreground tracking abstraction & confirm-to-pause
  const confirmStopSharing = async () => {
    setShowStopSharingConfirm(false)
    if (watchIdRef.current !== null) {
      platform.geolocation.clearWatch(watchIdRef.current)
      watchIdRef.current = null
    }
    if (heartbeatTimerRef.current) {
      clearInterval(heartbeatTimerRef.current)
      heartbeatTimerRef.current = null
    }
    if (locationRetryTimerRef.current) {
      clearTimeout(locationRetryTimerRef.current)
      locationRetryTimerRef.current = null
    }
    platform.geolocation.stopBackgroundTracking().catch((err) => {
      console.debug('stopBackgroundTracking skipped:', err?.message)
    })
    setIsSharing(false)
    setGeoError('')
    setLocationSyncError('')
    if (token) {
      try {
        await apiFetch('/api/patient-portal/location/sharing-stopped', {
          method: 'POST',
          token,
        })
      } catch (err) {
        if (err.status === 403) {
          setGeoError(err.message || 'Live safety sharing cannot be paused.')
          executeStartSharing()
        } else {
          console.debug('Could not log sharing stopped:', err?.message)
        }
      }
    }
  }

  const handleToggleSharing = () => {
    if (isSharing) {
      if (statusData?.can_patient_pause_sharing === false) {
        setGeoError('Safety sharing is kept always active by your caretaker.')
        return
      }
      setShowStopSharingConfirm(true)
      return
    }

    if (platform.isNative) {
      setShowLocationDisclosure(true)
    } else {
      executeStartSharing()
    }
  }

  const executeStartSharing = useCallback(async () => {
    setShowLocationDisclosure(false)
    setLocationPermissionDenied(false)
    setGeoError('')
    setLocationSyncError('')
    setIsSharing(true)
    if (heartbeatTimerRef.current) clearInterval(heartbeatTimerRef.current)
    heartbeatTimerRef.current = setInterval(sendHeartbeat, 60000)

    try {
      await platform.geolocation.startBackgroundTracking({
        title: 'SmartAssist Active',
        text: 'Sharing your location with your caretaker',
      })
      const id = await platform.geolocation.watchPosition(
        (pos) => {
          const coords = extractCoords(pos)
          if (!coords) {
            setGeoError('Waiting for a valid GPS coordinate fix...')
            return
          }
          setGeoError('')
          setLocationPermissionDenied(false)
          setCurrentCoords(coords)
          sendLocation(coords)
        },
        (err) => {
          if (err.code === 1) {
            setLocationPermissionDenied(true)
            setGeoError('Location permission denied. Please allow location access in settings.')
          } else if (err.code === 2) {
            setGeoError('GPS signal temporarily unavailable. Please move outdoors.')
          } else {
            setGeoError('GPS signal timed out. Retrying...')
          }
        },
        { enableHighAccuracy: true, timeout: 10000, maximumAge: 5000 }
      )
      watchIdRef.current = id
    } catch (err) {
      setGeoError(err.message || 'Could not start safety location tracking.')
      setIsSharing(false)
    }
  }, [sendHeartbeat, sendLocation])

  // Auto-start location sharing automatically after login when permission allows
  useEffect(() => {
    if (!token || loading || autoStartedSharingRef.current) return
    if (typeof navigator === 'undefined' || !('geolocation' in navigator)) return
    autoStartedSharingRef.current = true

    const checkAndStart = async () => {
      try {
        if (navigator.permissions && typeof navigator.permissions.query === 'function') {
          const perm = await navigator.permissions.query({ name: 'geolocation' })
          if (perm.state === 'denied') {
            setLocationPermissionDenied(true)
            setGeoError('Location access is blocked. Please enable it in browser/app settings.')
            return
          }
          if (perm.state === 'granted') {
            executeStartSharing()
            return
          }
        }
        // Prompt state: attempt start cleanly unless native needs disclosure
        if (!platform.isNative) {
          executeStartSharing()
        } else {
          setShowLocationDisclosure(true)
        }
      } catch (err) {
        console.debug('Permission check fallback:', err?.message)
        if (!platform.isNative) executeStartSharing()
      }
    }

    checkAndStart()
  }, [token, loading, executeStartSharing])

  // Real-time SSE updates from caretaker (SOS resolution, voice notes, geofence updates)
  useEffect(() => {
    if (!token) return
    return connectEventStream({
      token,
      onStatusChange: (st) => setSseLive(st === 'live'),
      onEvent: (eventType, payload) => {
        if (eventType === 'notification') {
          setIncomingNotifEvent(payload)
          if (payload?.category === 'voice_message') fetchVoiceMessages()
          else fetchStatus()
        } else if (eventType === 'voice_message') {
          if (payload?.action === 'deleted' && payload?.message_id) {
            setVoiceMessages((prev) => prev.filter((m) => m.id !== payload.message_id))
          } else if (payload?.action === 'listened' && payload?.message_id) {
            setVoiceMessages((prev) =>
              prev.map((m) =>
                m.id === payload.message_id
                  ? { ...m, status: 'LISTENED', listened_at: new Date().toISOString() }
                  : m
              )
            )
          }
          fetchVoiceMessages()
        } else if (
          eventType === 'location_update' ||
          eventType === 'geofence_status' ||
          eventType === 'sos' ||
          eventType === 'alert'
        ) {
          fetchStatus()
        } else if (eventType === 'checkin') {
          apiFetch('/api/patient-portal/check-ins/pending', { token })
            .then((chk) => setPendingCheckin(chk || null))
            .catch(() => {})
        }
      },
    })
  }, [token, fetchStatus, fetchVoiceMessages])

  // Cleanup on unmount
  useEffect(() => {
    return () => {
      if (watchIdRef.current !== null) {
        platform.geolocation.clearWatch(watchIdRef.current)
        watchIdRef.current = null
      }
      if (heartbeatTimerRef.current) {
        clearInterval(heartbeatTimerRef.current)
      }
      if (locationRetryTimerRef.current) {
        clearTimeout(locationRetryTimerRef.current)
      }
    }
  }, [])

  // Battery Status API init with robust feature detection and event listeners
  useEffect(() => {
    let mounted = true
    if (typeof navigator !== 'undefined' && 'getBattery' in navigator && typeof navigator.getBattery === 'function') {
      navigator
        .getBattery()
        .then((batt) => {
          if (!mounted) return
          batteryRef.current = batt
          setBatteryAvailable(true)
          setBatteryLevel(batt.level)
          setIsCharging(batt.charging)

          const onLevelChange = () => {
            if (mounted) setBatteryLevel(batt.level)
          }
          const onChargingChange = () => {
            if (mounted) setIsCharging(batt.charging)
          }

          batt.addEventListener('levelchange', onLevelChange)
          batt.addEventListener('chargingchange', onChargingChange)
          batt.onlevelchange = onLevelChange
          batt.onchargingchange = onChargingChange
        })
        .catch(() => {
          if (mounted) setBatteryAvailable(false)
        })
    } else {
      setBatteryAvailable(false)
    }
    return () => {
      mounted = false
      if (batteryRef.current) {
        try {
          batteryRef.current.onlevelchange = null
          batteryRef.current.onchargingchange = null
        } catch (err) {
          console.debug('Battery listener detach skipped:', err?.message)
        }
      }
    }
  }, [])

  if (loading) {
    return (
      <div className="min-h-screen bg-slate-50 flex items-center justify-center p-6">
        <div className="text-center">
          <div className="w-12 h-12 rounded-full border-4 border-teal-500 border-t-transparent animate-spin mx-auto mb-3"></div>
          <p className="text-slate-600 font-semibold text-sm">Loading your safe space...</p>
        </div>
      </div>
    )
  }

  const isOutside = statusData?.geofence_status === 'OUTSIDE'
  const isApproaching =
    statusData?.geofence_status === 'INSIDE' && Boolean(statusData?.approaching_boundary)
  const isSafe = statusData?.geofence_status === 'INSIDE' && !isApproaching
  const safeArea = profile?.safe_zones?.[0]
  const homeLat = statusData?.primary_zone_latitude ?? safeArea?.latitude
  const homeLng = statusData?.primary_zone_longitude ?? safeArea?.longitude
  const caretakerPhone = statusData?.caretaker_phone || profile?.emergency_contacts?.[0]?.phone
  const canPauseSharing = statusData?.can_patient_pause_sharing !== false
  const firstName = (profile?.name || 'Friend').trim().split(/\s+/)[0]
  const textScaleClass = textSize === 'xl' ? 'text-lg' : textSize === 'large' ? 'text-base' : 'text-sm'
  const surfaceContrastClass = highContrast ? 'bg-white text-slate-950 contrast-125' : 'bg-slate-50'

  return (
    <div className={`min-h-screen ${surfaceContrastClass} ${textScaleClass} flex flex-col font-sans pb-24`}>
      {/* Top Warning Banner if OUTSIDE or APPROACHING */}
      <AnimatePresence>
        {(isOutside || isApproaching) && (
          <motion.div
            initial={{ height: 0, opacity: 0 }}
            animate={{ height: 'auto', opacity: 1 }}
            exit={{ height: 0, opacity: 0 }}
            role="alert"
            aria-live="assertive"
            className={`${isOutside ? 'bg-rose-600' : 'bg-amber-600'} text-white px-6 py-4 shadow-lg sticky top-0 z-50 overflow-hidden`}
          >
            <div className="max-w-4xl mx-auto flex items-center justify-between gap-4">
              <div className="flex items-center gap-3">
                <AlertTriangle className="w-8 h-8 text-white shrink-0 animate-bounce" />
                <div>
                  <h2 className="text-lg font-black tracking-tight text-white m-0">
                    {isOutside
                      ? 'Warning: You are outside your safe area!'
                      : 'Notice: Approaching boundary of your safe area'}
                  </h2>
                  <p className="text-xs text-white/90 mt-0.5 font-medium">
                    Please head towards{' '}
                    <strong>{statusData?.primary_zone_name || safeArea?.name || 'home'}</strong>
                    {statusData?.distance_to_zone_edge_meters != null &&
                      ` (${formatDistance(statusData.distance_to_zone_edge_meters)} ${isOutside ? 'outside' : 'from edge'})`}
                    {isOutside && statusData?.outside_minutes > 0 && ` • Outside for ${statusData.outside_minutes} min`}
                    .
                  </p>
                </div>
              </div>
              <div className="flex items-center gap-2 shrink-0">
                {isOutside && !statusData?.geofence_snoozed_until && (
                  <button
                    type="button"
                    onClick={handleSnoozeGeofenceReminders}
                    disabled={geofenceSnoozing}
                    data-testid="snooze-geofence-btn"
                    className="px-3 py-2 min-h-[44px] rounded-xl bg-white text-rose-700 font-bold text-xs shadow-sm hover:bg-rose-50 cursor-pointer"
                  >
                    I know, going home
                  </button>
                )}
                <button
                  type="button"
                  onClick={() => setSoundEnabled(!soundEnabled)}
                  className="p-2 min-w-[44px] min-h-[44px] rounded-xl bg-black/20 hover:bg-black/30 text-white shrink-0 flex items-center justify-center"
                  title={soundEnabled ? 'Mute alert' : 'Unmute alert'}
                  aria-label={soundEnabled ? 'Mute alert' : 'Unmute alert'}
                >
                  {soundEnabled ? <Volume2 className="w-5 h-5" /> : <VolumeX className="w-5 h-5" />}
                </button>
              </div>
            </div>
          </motion.div>
        )}
      </AnimatePresence>

      {/* Medication Due Overlay Modal (Accessible, Large Buttons) */}
      <AnimatePresence>
        {dueDoses.length > 0 && (
          <motion.div
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            exit={{ opacity: 0 }}
            role="dialog"
            aria-modal="true"
            aria-label="Medication reminder"
            className="fixed inset-0 z-50 bg-slate-900/70 backdrop-blur-sm flex items-center justify-center p-4"
          >
            <motion.div
              initial={{ scale: 0.9, y: 20 }}
              animate={{ scale: 1, y: 0 }}
              exit={{ scale: 0.9, y: 20 }}
              className="bg-white w-full max-w-lg rounded-3xl p-6 sm:p-8 shadow-2xl border border-teal-100 space-y-6 text-center"
            >
              {/* Top Mute Alarm Control */}
              <div className="flex items-center justify-between pb-1">
                <span className="text-[11px] font-black uppercase tracking-wider text-rose-600 bg-rose-50 px-2.5 py-1 rounded-full border border-rose-200 animate-pulse">
                  ALARM RINGING
                </span>
                <button
                  type="button"
                  onClick={() => setIsAlarmMuted(!isAlarmMuted)}
                  className="px-3 py-1 rounded-xl bg-slate-100 hover:bg-slate-200 text-slate-700 text-xs font-bold flex items-center gap-1.5 transition-colors cursor-pointer"
                  title={isAlarmMuted ? 'Unmute alarm sound' : 'Mute alarm sound'}
                >
                  {isAlarmMuted ? <VolumeX className="w-3.5 h-3.5 text-rose-600" /> : <Volume2 className="w-3.5 h-3.5 text-teal-600" />}
                  <span>{isAlarmMuted ? 'Unmute Sound' : 'Mute Alarm'}</span>
                </button>
              </div>

              <div className="w-16 h-16 rounded-2xl bg-teal-100 text-teal-700 flex items-center justify-center mx-auto shadow-inner">
                <Pill className="w-9 h-9 animate-pulse" />
              </div>

              <div>
                <span className="text-xs font-black uppercase tracking-widest text-teal-600 block mb-1">
                  Medicine Reminder
                </span>
                <h2 className="text-2xl sm:text-3xl font-extrabold text-slate-900 tracking-tight m-0">
                  {dueDoses[0].medication_name}
                </h2>
                {dueDoses[0].dosage_notes && (
                  <p className="text-sm font-semibold text-slate-600 mt-2 bg-slate-50 py-2 px-4 rounded-xl inline-block border border-slate-200/60">
                    {dueDoses[0].dosage_notes}
                  </p>
                )}
                {dueDoses[0].instructions && (
                  <p className="text-xs text-slate-500 mt-1">
                    {dueDoses[0].instructions}
                  </p>
                )}
                {dueDoses.length > 1 && (
                  <p className="text-xs font-bold text-amber-600 mt-2">
                    +{dueDoses.length - 1} more medicine due today
                  </p>
                )}
              </div>

              {/* Large Touch Target Buttons for Patient */}
              <div className="space-y-3 pt-2">
                <button
                  type="button"
                  disabled={processingDoseId === dueDoses[0].id}
                  onClick={() => handleTakeDose(dueDoses[0].id)}
                  className="w-full min-h-[58px] py-4 px-6 rounded-2xl bg-emerald-600 hover:bg-emerald-700 active:scale-[0.98] text-white text-lg font-black shadow-lg shadow-emerald-600/30 transition-all flex items-center justify-center gap-3 cursor-pointer"
                >
                  <CheckCircle2 className="w-6 h-6" />
                  I TOOK MY MEDICINE
                </button>

                <button
                  type="button"
                  disabled={processingDoseId === dueDoses[0].id}
                  onClick={() => handleSnoozeDose(dueDoses[0].id)}
                  className="w-full min-h-[48px] py-3 px-6 rounded-2xl bg-slate-100 hover:bg-slate-200 active:scale-[0.98] text-slate-700 text-sm font-bold transition-all flex items-center justify-center gap-2 cursor-pointer"
                >
                  <Clock className="w-4 h-4 text-slate-500" />
                  Remind Me Later
                </button>
              </div>

              {/* Required Non-Medical Disclaimer */}
              <p className="text-[11px] text-slate-400 font-medium pt-2 border-t border-slate-100 m-0">
                Reminder tool only. Not medical or dosing advice. Consult a healthcare professional.
              </p>
            </motion.div>
          </motion.div>
        )}
      </AnimatePresence>

      {/* Navigation Header */}
      <header className="bg-white border-b border-slate-200/80 px-6 py-4 sticky top-0 z-40">
        <div className="max-w-4xl mx-auto flex items-center justify-between">
          <div className="flex items-center gap-3">
            <div className="w-10 h-10 rounded-2xl bg-teal-500/10 text-teal-600 flex items-center justify-center font-bold">
              <ShieldCheck className="w-6 h-6" />
            </div>
            <div>
              <h1 className="text-base font-extrabold text-slate-900 m-0 leading-tight">
                {getGreetingPrefix()}, <span className="text-teal-600">{firstName}</span>
              </h1>
              <p className="text-xs text-slate-500 font-medium m-0">{profile?.name} &bull; Patient Portal</p>
            </div>
          </div>

          <div className="flex items-center gap-2">
            {activePatientTab !== 'home' && (
              <button
                type="button"
                onClick={() => setActivePatientTab('home')}
                className="px-3 py-2 min-h-[44px] rounded-xl bg-rose-600 hover:bg-rose-700 text-white text-xs font-extrabold shadow-xs cursor-pointer"
              >
                SOS Home
              </button>
            )}
            <NotificationCenter
              authToken={token}
              mode="patient"
              incomingEvent={incomingNotifEvent}
              onSelectTab={(tab) => {
                setActivePatientTab(tab === 'medicines' ? 'medicines' : 'messages')
              }}
              onNavigateUrl={(url) => {
                setActivePatientTab(url && url.includes('medicines') ? 'medicines' : 'messages')
              }}
            />
            <button
              type="button"
              onClick={handleLogout}
              className="flex items-center gap-1.5 px-3 py-2 min-h-[44px] rounded-xl text-xs font-bold text-slate-600 hover:text-rose-600 hover:bg-rose-50 transition-colors cursor-pointer"
            >
              <LogOut className="w-4 h-4" /> Sign Out
            </button>
          </div>
        </div>
      </header>

      {/* Main Content */}
      <main className="flex-1 max-w-4xl w-full mx-auto p-6 space-y-6">
        {/* Audio Autoplay Gate Banner */}
        {!audioUnlocked && (
          <div className="bg-gradient-to-r from-teal-600 to-indigo-600 text-white p-4 sm:p-5 rounded-3xl shadow-lg flex flex-col sm:flex-row items-center justify-between gap-4">
            <div className="flex items-center gap-3 text-center sm:text-left">
              <div className="w-12 h-12 rounded-2xl bg-white/20 flex items-center justify-center shrink-0">
                <Volume2 className="w-6 h-6 text-white animate-pulse" />
              </div>
              <div>
                <h4 className="text-sm font-black m-0">Enable Alarms & Sound</h4>
                <p className="text-xs text-teal-100 m-0 mt-0.5">
                  Tap once so reminder chimes and emergency audio alerts can ring on your device.
                </p>
              </div>
            </div>
            <button
              type="button"
              onClick={handleUnlockAudio}
              className="px-5 py-2.5 rounded-2xl bg-white text-teal-800 font-extrabold text-xs shadow-md hover:bg-teal-50 transition-all shrink-0 cursor-pointer"
            >
              Enable Sound
            </button>
          </div>
        )}

        {/* Location / Dose Error Banners */}
        {(locationSyncError || doseActionError) && (
          <div
            role="alert"
            aria-live="polite"
            className="bg-amber-50 border border-amber-300 rounded-2xl px-4 py-3 flex flex-col sm:flex-row sm:items-center justify-between gap-3 text-amber-900 text-xs font-semibold shadow-xs"
          >
            <div className="flex items-center gap-2">
              <AlertCircle className="w-4 h-4 text-amber-600 shrink-0" />
              <span>{locationSyncError || doseActionError}</span>
            </div>
            {locationSyncError && lastAttemptedCoordsRef.current && (
              <button
                type="button"
                disabled={isRetryingLocation}
                onClick={() => sendLocation(lastAttemptedCoordsRef.current, { force: true })}
                className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl bg-amber-600 hover:bg-amber-700 text-white font-bold text-xs cursor-pointer shrink-0 disabled:opacity-50"
              >
                <RefreshCw className={`w-3.5 h-3.5 ${isRetryingLocation ? 'animate-spin' : ''}`} />
                Retry Now
              </button>
            )}
          </div>
        )}

        {/* Prominent Location Permission Onboarding Card if denied */}
        {locationPermissionDenied && (
          <div
            role="alert"
            className="bg-rose-50 border-2 border-rose-200 rounded-3xl p-5 shadow-sm flex flex-col sm:flex-row sm:items-center justify-between gap-4"
          >
            <div className="flex items-start gap-3">
              <div className="w-11 h-11 rounded-2xl bg-rose-600 text-white flex items-center justify-center shrink-0">
                <Settings className="w-6 h-6" />
              </div>
              <div>
                <h3 className="text-base font-extrabold text-rose-950 m-0">
                  Location Permission Needed
                </h3>
                <p className="text-xs text-rose-800 mt-1 m-0 leading-relaxed">
                  SmartAssist needs location access so your caretaker can help keep you safe. Please allow Location in your browser or Android App Settings, then tap Retry.
                </p>
              </div>
            </div>
            <button
              type="button"
              onClick={() => {
                if (platform.isNative && platform.openExternal?.openUrl) {
                  setShowLocationDisclosure(true)
                } else {
                  executeStartSharing()
                }
              }}
              className="min-h-[48px] px-5 py-3 rounded-2xl bg-rose-600 hover:bg-rose-700 text-white text-sm font-extrabold shrink-0 cursor-pointer"
            >
              Open Settings &amp; Retry
            </button>
          </div>
        )}

        {/* Tab Quick Strip on Top of Main Content */}
        <div
          className="flex items-center gap-2 overflow-x-auto pb-1"
          role="tablist"
          aria-label="Patient sections"
        >
          {[
            { id: 'home', label: 'Safety Home' },
            { id: 'medicines', label: dueDoses.length > 0 ? `Medicines (${dueDoses.length} due)` : 'Medicines' },
            { id: 'messages', label: voiceUnreadCount > 0 ? `Messages (${voiceUnreadCount})` : 'Messages' },
            { id: 'help', label: 'Help & Display' },
          ].map((item) => (
            <button
              key={item.id}
              type="button"
              role="tab"
              aria-selected={activePatientTab === item.id}
              onClick={() => setActivePatientTab(item.id)}
              className={`px-4 py-2.5 min-h-[44px] rounded-2xl text-xs font-extrabold whitespace-nowrap transition-all cursor-pointer ${
                activePatientTab === item.id
                  ? 'bg-teal-600 text-white shadow-sm'
                  : 'bg-white border border-slate-200 text-slate-700 hover:bg-slate-100'
              }`}
            >
              {item.label}
            </button>
          ))}
        </div>

        {activePatientTab === 'home' && (
          <div className="space-y-6">
            {pendingCheckin && (
              <section
                aria-label="Safety check-in prompt"
                className="rounded-3xl bg-sky-50 border-2 border-sky-300 p-5 space-y-4 shadow-sm"
              >
                <div className="space-y-1">
                  <span className="text-xs font-extrabold uppercase tracking-wider text-sky-700">
                    Check-In from Caretaker
                  </span>
                  <h2 className="text-lg font-extrabold text-slate-900">{pendingCheckin.prompt_message}</h2>
                </div>
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                  <button
                    type="button"
                    disabled={respondingCheckin}
                    onClick={async () => {
                      setRespondingCheckin(true)
                      try {
                        await apiFetch(`/api/patient-portal/check-ins/${pendingCheckin.id}/respond`, {
                          method: 'POST',
                          token,
                          body: { status: 'CONFIRMED' },
                        })
                        setPendingCheckin(null)
                      } finally {
                        setRespondingCheckin(false)
                      }
                    }}
                    className="min-h-[52px] rounded-2xl bg-teal-600 text-white font-bold text-base hover:bg-teal-700 disabled:opacity-50 cursor-pointer"
                  >
                    I&apos;m OK
                  </button>
                  <button
                    type="button"
                    disabled={respondingCheckin}
                    onClick={async () => {
                      setRespondingCheckin(true)
                      try {
                        await apiFetch(`/api/patient-portal/check-ins/${pendingCheckin.id}/respond`, {
                          method: 'POST',
                          token,
                          body: { status: 'NEED_HELP' },
                        })
                        setPendingCheckin(null)
                      } finally {
                        setRespondingCheckin(false)
                      }
                    }}
                    className="min-h-[52px] rounded-2xl bg-rose-600 text-white font-bold text-base hover:bg-rose-700 disabled:opacity-50 cursor-pointer"
                  >
                    I Need Help
                  </button>
                </div>
              </section>
            )}

            {/* Emergency SOS Button */}
            <SOSButton token={token} currentCoords={currentCoords} />

            {/* Quick Glance Summary Pills */}
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
              <button
                type="button"
                onClick={() => setActivePatientTab('medicines')}
                className="p-4 min-h-[60px] rounded-2xl bg-white border border-slate-200/80 hover:border-teal-300 shadow-xs text-left flex items-center justify-between gap-3 cursor-pointer"
              >
                <div className="flex items-center gap-3">
                  <div className="w-11 h-11 rounded-2xl bg-teal-50 text-teal-600 flex items-center justify-center shrink-0">
                    <Pill className="w-5 h-5" />
                  </div>
                  <div>
                    <strong className="block text-sm font-extrabold text-slate-900">Today&apos;s Medicines</strong>
                    <span className="text-xs text-slate-500">
                      {dueDoses.length > 0
                        ? `${dueDoses.length} medicine due now`
                        : `${allTodayDoses.length} scheduled today`}
                    </span>
                  </div>
                </div>
                <span className="text-xs font-extrabold text-teal-700">Open &rarr;</span>
              </button>

              <button
                type="button"
                onClick={() => setActivePatientTab('messages')}
                className="p-4 min-h-[60px] rounded-2xl bg-white border border-slate-200/80 hover:border-teal-300 shadow-xs text-left flex items-center justify-between gap-3 cursor-pointer"
              >
                <div className="flex items-center gap-3">
                  <div className="w-11 h-11 rounded-2xl bg-sky-50 text-sky-600 flex items-center justify-center shrink-0">
                    <Mic className="w-5 h-5" />
                  </div>
                  <div>
                    <strong className="block text-sm font-extrabold text-slate-900">Caretaker Messages</strong>
                    <span className="text-xs text-slate-500">
                      {voiceUnreadCount > 0
                        ? `${voiceUnreadCount} new voice/text note`
                        : `${voiceMessages.length} messages in thread`}
                    </span>
                  </div>
                </div>
                <span className="text-xs font-extrabold text-teal-700">Open &rarr;</span>
              </button>
            </div>
          </div>
        )}

        {/* Messages Tab Content */}
        {activePatientTab === 'messages' && (
          <div className="space-y-6">
            <div
              data-testid="caretaker-message-card"
              className="bg-gradient-to-br from-teal-50 to-emerald-50 rounded-3xl p-5 border border-teal-200/80 shadow-md space-y-4"
            >
              <div className="flex items-center justify-between gap-2">
                <div className="flex items-center gap-2.5">
                  <div className="w-9 h-9 rounded-full bg-teal-600 text-white flex items-center justify-center font-bold text-xs shadow-xs shrink-0">
                    <Heart className="w-4 h-4 fill-current" />
                  </div>
                  <div>
                    <h3 className="text-sm font-extrabold text-teal-950 m-0">
                      Messages &amp; Voice Notes
                    </h3>
                    <p className="text-[11px] text-teal-700 m-0">
                      All messages from your caretaker and your replies
                    </p>
                  </div>
                </div>
                {voiceUnreadCount > 0 && (
                  <span className="px-2.5 py-1 rounded-full bg-teal-600 text-white text-[11px] font-bold">
                    {voiceUnreadCount} New
                  </span>
                )}
              </div>

              <VoiceChatThread
                messages={voiceMessages}
                ownRole="PATIENT"
                authToken={token}
                error={voiceLoadError}
                hasMore={voiceHasMore}
                loadingMore={loadingOlderVoice}
                queuedNotes={queuedVoiceNotes}
                speakingMessageId={playingMessageId}
                maxHeightClass="max-h-[420px]"
                onLoadOlder={loadOlderVoiceMessages}
                onRetry={fetchVoiceMessages}
                onMarkListened={handleMarkVoiceListened}
                onSpeakText={handleSpeakCaretakerText}
                onDeleteMessage={handleDeleteVoiceMessage}
                onFlushQueue={async () => {
                  await flushOfflineVoiceQueue(token, () => fetchVoiceMessages())
                }}
                onDiscardQueued={(id) => discardQueuedVoiceNote(id)}
              />
            </div>

            {/* Talk to My Caretaker Large Friendly Action Card */}
            <div className="bg-white rounded-3xl p-5 border border-slate-200/80 shadow-md flex flex-col sm:flex-row items-center justify-between gap-4">
              <div className="flex items-center gap-3 text-center sm:text-left">
                <div className="w-12 h-12 rounded-2xl bg-teal-50 border border-teal-200 text-teal-600 flex items-center justify-center shrink-0">
                  <Mic className="w-6 h-6" />
                </div>
                <div>
                  <h3 className="text-base font-extrabold text-slate-900 m-0">Talk to Your Caretaker</h3>
                  <p className="text-xs text-slate-500 m-0 mt-0.5">
                    Leave a short voice message whenever you want to connect.
                  </p>
                </div>
              </div>

              <button
                type="button"
                onClick={() => {
                  setIsVoiceModalOpen(true)
                  discardPatientVoiceRecording()
                }}
                data-testid="talk-to-caretaker-btn"
                className="w-full sm:w-auto min-h-[52px] px-6 py-3.5 rounded-2xl bg-teal-600 hover:bg-teal-700 text-white font-extrabold text-sm shadow-md shadow-teal-600/20 flex items-center justify-center gap-2 transition-all cursor-pointer shrink-0"
              >
                <Mic className="w-4 h-4" />
                <span>Talk to Caretaker</span>
              </button>
            </div>
          </div>
        )}

        {/* Voice Note Recording Modal */}
        <AnimatePresence>
          {isVoiceModalOpen && (
            <div
              role="dialog"
              aria-modal="true"
              aria-label="Talk to your caretaker"
              className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-slate-900/60 backdrop-blur-xs"
            >
              <motion.div
                initial={{ opacity: 0, scale: 0.95 }}
                animate={{ opacity: 1, scale: 1 }}
                exit={{ opacity: 0, scale: 0.95 }}
                className="bg-white rounded-3xl max-w-md w-full p-6 shadow-2xl border border-slate-100 space-y-5"
              >
                {/* Modal Header */}
                <div className="flex items-center justify-between">
                  <div className="flex items-center gap-2.5">
                    <div className="w-9 h-9 rounded-xl bg-teal-50 border border-teal-200 text-teal-600 flex items-center justify-center">
                      <Mic className="w-5 h-5" />
                    </div>
                    <div>
                      <h3 className="text-base font-black text-slate-900 m-0">
                        Talk to Your Caretaker
                      </h3>
                      <p className="text-xs text-slate-500 m-0">Speak clearly into your phone</p>
                    </div>
                  </div>
                  <button
                    type="button"
                    onClick={() => {
                      discardPatientVoiceRecording()
                      setIsVoiceModalOpen(false)
                    }}
                    aria-label="Close"
                    className="p-2 rounded-xl text-slate-400 hover:text-slate-600 hover:bg-slate-100 transition-colors cursor-pointer"
                  >
                    <X className="w-5 h-5" />
                  </button>
                </div>

                {/* Error Banner */}
                {voiceError && (
                  <div className="p-3 bg-rose-50 border border-rose-200 rounded-2xl text-rose-700 text-xs font-semibold flex items-center gap-2">
                    <AlertCircle className="w-4 h-4 shrink-0" />
                    <span>{voiceError}</span>
                  </div>
                )}

                {micPermission.state !== 'granted' && !isRecordingVoice && !voiceAudioBlob && (
                  <div
                    data-testid="patient-mic-permission-banner"
                    className="p-3 bg-amber-50 border border-amber-200 rounded-2xl text-amber-900 text-xs flex flex-col gap-2"
                  >
                    <span className="font-semibold">
                      {micPermission.reason || 'Microphone permission is needed to record voice notes.'}
                    </span>
                    {micPermission.state === 'permanently-denied' ? (
                      <button
                        type="button"
                        onClick={() => platform.voiceRecorder.openSettings()}
                        data-testid="patient-mic-open-settings-btn"
                        className="px-3.5 py-2 min-h-[44px] rounded-xl bg-amber-600 hover:bg-amber-700 text-white font-bold cursor-pointer self-start"
                      >
                        Open Settings
                      </button>
                    ) : micPermission.state === 'denied' || micPermission.state === 'not-yet-asked' ? (
                      <button
                        type="button"
                        onClick={async () => {
                          const res = await platform.voiceRecorder.requestPermission()
                          setMicPermission({ state: res?.state || 'denied', reason: res?.reason || '' })
                        }}
                        data-testid="patient-mic-allow-btn"
                        className="px-3.5 py-2 min-h-[44px] rounded-xl bg-teal-600 hover:bg-teal-700 text-white font-bold cursor-pointer self-start"
                      >
                        Allow Microphone
                      </button>
                    ) : null}
                  </div>
                )}

                {/* Success Banner */}
                {voiceSuccess && (
                  <div className="p-3 bg-emerald-50 border border-emerald-200 rounded-2xl text-emerald-800 text-xs font-bold flex items-center gap-2">
                    <CheckCircle2 className="w-4 h-4 shrink-0 text-emerald-600" />
                    <span>{voiceSuccess}</span>
                  </div>
                )}

                {/* Recording Controls */}
                <div className="text-center py-4 space-y-4">
                  {!isRecordingVoice && !voiceAudioBlob && (
                    <div className="space-y-4">
                      <button
                        type="button"
                        onClick={startPatientVoiceRecording}
                        data-testid="patient-start-record-btn"
                        className="w-24 h-24 rounded-full bg-teal-600 hover:bg-teal-700 text-white flex items-center justify-center mx-auto shadow-xl shadow-teal-600/30 transition-transform hover:scale-105 active:scale-95 cursor-pointer"
                      >
                        <Mic className="w-10 h-10" />
                      </button>
                      <div>
                        <p className="text-sm font-bold text-slate-700 m-0">Tap to Start Recording</p>
                        <p className="text-xs text-slate-400 mt-1 m-0">
                          Max 60 seconds &bull; We will send it right to your caretaker
                        </p>
                      </div>
                    </div>
                  )}

                  {isRecordingVoice && (
                    <div className="space-y-4">
                      <div className="relative w-24 h-24 mx-auto flex items-center justify-center">
                        <span className="absolute inset-0 rounded-full bg-rose-400/30 animate-ping" />
                        <button
                          type="button"
                          onClick={stopPatientVoiceRecording}
                          data-testid="patient-stop-record-btn"
                          className="relative w-20 h-20 rounded-full bg-rose-600 hover:bg-rose-700 text-white flex items-center justify-center shadow-lg shadow-rose-600/30 cursor-pointer"
                        >
                          <Square className="w-8 h-8 fill-current" />
                        </button>
                      </div>

                      <div>
                        <div className="text-xl font-black text-rose-600 font-mono">
                          {voiceRecordingSeconds}s / 60s
                        </div>
                        <p className="text-xs font-bold text-slate-600 mt-1 m-0">
                          Recording... Tap red button to stop
                        </p>
                      </div>
                    </div>
                  )}

                  {voiceAudioBlob && voiceAudioUrl && (
                    <div className="space-y-4 text-left">
                      <div className="p-4 bg-slate-50 rounded-2xl border border-slate-200 space-y-2">
                        <span className="text-xs font-bold text-slate-700 block">Listen to your note:</span>
                        <audio src={voiceAudioUrl} controls className="w-full h-10" />
                      </div>

                      <div className="flex items-center gap-3 pt-2">
                        <button
                          type="button"
                          onClick={discardPatientVoiceRecording}
                          disabled={isSubmittingVoice}
                          className="flex-1 py-3 px-4 rounded-2xl border border-slate-200 text-xs font-bold text-slate-600 hover:bg-slate-100 transition-colors cursor-pointer"
                        >
                          Try Again
                        </button>
                        <button
                          type="button"
                          onClick={sendPatientVoiceNote}
                          disabled={isSubmittingVoice}
                          data-testid="patient-send-voice-btn"
                          className="flex-1 py-3 px-4 rounded-2xl bg-teal-600 hover:bg-teal-700 text-white text-xs font-bold shadow-md shadow-teal-600/20 flex items-center justify-center gap-2 transition-all cursor-pointer disabled:opacity-50"
                        >
                          <Send className="w-4 h-4" />
                          <span>{isSubmittingVoice ? 'Sending...' : 'Send to Caretaker'}</span>
                        </button>
                      </div>
                    </div>
                  )}
                </div>
              </motion.div>
            </div>
          )}
        </AnimatePresence>

        {/* Today's Medicines Card (Medicines Tab) */}
        {activePatientTab === 'medicines' && (
        <div id="patient-medicines-section" className="bg-white rounded-3xl p-6 border border-slate-200/80 shadow-md space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <h3 className="text-base font-extrabold text-slate-900 m-0 flex items-center gap-2">
                <Pill className="w-5 h-5 text-teal-600" /> Today&apos;s Medicines
              </h3>
              <p className="text-xs text-slate-500 mt-0.5 m-0">
                Scheduled doses for today &bull; Confirm when taken
              </p>
            </div>
            {(() => {
              const upcomingPending = allTodayDoses
                .filter((d) => d.status === 'pending' && new Date(d.due_at) > new Date())
                .sort((a, b) => new Date(a.due_at) - new Date(b.due_at))
              const nextDose = upcomingPending[0]
              if (!nextDose) return null
              const diffMs = new Date(nextDose.due_at) - new Date()
              const diffMins = Math.max(1, Math.round(diffMs / 60000))
              const timeLabel =
                diffMins < 60
                  ? `in ${diffMins} min${diffMins > 1 ? 's' : ''} (${nextDose.time_of_day})`
                  : `in ${Math.floor(diffMins / 60)}h ${diffMins % 60}m (${nextDose.time_of_day})`
              return (
                <div className="px-3 py-1.5 rounded-xl bg-teal-50 border border-teal-200 text-teal-800 text-xs font-bold flex items-center gap-1.5">
                  <Clock className="w-3.5 h-3.5 text-teal-600" />
                  <span>Next: {timeLabel}</span>
                </div>
              )
            })()}
          </div>

          {allTodayDoses.length === 0 ? (
            <div className="text-center py-6 bg-slate-50 rounded-2xl border border-dashed border-slate-200">
              <CheckCircle2 className="w-7 h-7 text-emerald-500 mx-auto mb-1" />
              <p className="text-xs font-bold text-slate-600 m-0">No medicines scheduled for today</p>
            </div>
          ) : (
            <div className="space-y-3">
              {allTodayDoses.map((dose) => {
                const isTaken = dose.status === 'taken'
                const isMissed = dose.status === 'missed'
                const isDue = dueDoses.some((d) => d.id === dose.id)

                return (
                  <div
                    key={dose.id}
                    className={`p-4 rounded-2xl border space-y-3 ${
                      isDue
                        ? 'bg-amber-50/70 border-amber-300 ring-2 ring-amber-400/30'
                        : isTaken
                        ? 'bg-emerald-50/30 border-emerald-200'
                        : 'bg-slate-50/70 border-slate-200'
                    }`}
                  >
                    <div className="flex items-center justify-between gap-3">
                      <div className="flex items-center gap-3">
                        <span className="px-2.5 py-1.5 rounded-xl bg-white font-extrabold text-xs text-slate-700 border border-slate-200">
                          {dose.time_of_day}
                        </span>
                        <div>
                          <h4 className="text-sm font-extrabold text-slate-900 m-0 flex items-center gap-1.5">
                            {dose.medication_name}
                            <span className="text-[10px] uppercase font-bold text-slate-400">({dose.form})</span>
                          </h4>
                          {dose.dosage_notes && (
                            <p className="text-xs text-slate-500 m-0">{dose.dosage_notes}</p>
                          )}
                        </div>
                      </div>

                      <span
                        className={`text-[10px] font-black uppercase px-2.5 py-1 rounded-full border shrink-0 ${
                          isTaken
                            ? 'bg-emerald-50 text-emerald-700 border-emerald-200'
                            : isMissed
                            ? 'bg-rose-50 text-rose-700 border-rose-200'
                            : isDue
                            ? 'bg-amber-100 text-amber-800 border-amber-300 animate-pulse'
                            : 'bg-white text-slate-600 border-slate-200'
                        }`}
                      >
                        {isTaken ? 'Taken' : isMissed ? 'Missed' : isDue ? 'DUE NOW' : dose.status}
                      </span>
                    </div>

                    {dose.status === 'pending' && (
                      <div className="flex flex-wrap gap-2">
                        <button
                          type="button"
                          disabled={processingDoseId === dose.id}
                          onClick={() => handleTakeDose(dose.id)}
                          className="flex-1 min-h-[48px] px-4 py-2.5 rounded-xl bg-emerald-600 hover:bg-emerald-700 text-white text-xs font-extrabold cursor-pointer disabled:opacity-50"
                        >
                          I Took This Medicine
                        </button>
                        <button
                          type="button"
                          disabled={processingDoseId === dose.id}
                          onClick={() => handleSnoozeDose(dose.id)}
                          className="min-h-[48px] px-4 py-2.5 rounded-xl bg-white hover:bg-slate-100 border border-slate-200 text-slate-700 text-xs font-bold cursor-pointer disabled:opacity-50"
                        >
                          Snooze
                        </button>
                      </div>
                    )}
                  </div>
                )
              })}
            </div>
          )}

          {/* Device Alarm Notes Card */}
          <div className="p-3 bg-slate-50 rounded-2xl border border-slate-200 text-[11px] text-slate-500 leading-relaxed space-y-1">
            <div className="font-bold text-slate-700 flex items-center gap-1">
              <AlertCircle className="w-3.5 h-3.5 text-teal-600" /> Device Alarm Notes:
            </div>
            <ul className="list-disc list-inside space-y-0.5 text-slate-600 pl-1">
              <li>Alarm sound plays while this page is open in your browser tab.</li>
              <li>Push notifications can reach locked Android phones when allowed.</li>
              <li>On iPhone / iPad, tap Share &rarr; <strong>Add to Home Screen</strong> for the most reliable alarm alerts.</li>
            </ul>
            <p className="text-[11px] text-slate-400 font-medium m-0 pt-1">
              Reminder tool only. Not medical or dosing advice. Consult a healthcare professional.
            </p>
          </div>
        </div>
        )}

        {/* Status Card (Home Tab) */}
        {activePatientTab === 'home' && (
        <div
          className={`rounded-3xl p-6 md:p-8 border shadow-lg transition-all ${
            isOutside
              ? 'bg-rose-50 border-rose-200 shadow-rose-200/30'
              : isApproaching
              ? 'bg-amber-50 border-amber-200 shadow-amber-200/30'
              : isSafe
              ? 'bg-emerald-50 border-emerald-200 shadow-emerald-200/30'
              : 'bg-white border-slate-200 shadow-slate-200/40'
          }`}
        >
          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-6">
            <div className="flex items-start gap-4">
              <div
                className={`w-16 h-16 rounded-2xl flex items-center justify-center shrink-0 ${
                  isOutside
                    ? 'bg-rose-600 text-white'
                    : isApproaching
                    ? 'bg-amber-500 text-white'
                    : isSafe
                    ? 'bg-emerald-600 text-white'
                    : 'bg-slate-100 text-slate-500'
                }`}
              >
                {isOutside ? (
                  <AlertTriangle className="w-9 h-9" />
                ) : isApproaching ? (
                  <AlertTriangle className="w-9 h-9" />
                ) : isSafe ? (
                  <CheckCircle2 className="w-9 h-9" />
                ) : (
                  <Compass className="w-9 h-9" />
                )}
              </div>

              <div>
                <div className="flex flex-wrap items-center gap-2">
                  <span className="text-xs font-bold uppercase tracking-wider text-slate-500">
                    Current Safety Status
                  </span>
                  {sseLive && (
                    <span className="px-2 py-0.5 rounded-full text-[10px] font-extrabold bg-teal-50 text-teal-700 border border-teal-200">
                      LIVE CONNECTED
                    </span>
                  )}
                </div>
                <h2 className="text-2xl sm:text-3xl font-black text-slate-900 m-0 mt-0.5 tracking-tight">
                  {isOutside
                    ? 'Outside Safe Area'
                    : isApproaching
                    ? 'Near Safe Area Edge'
                    : isSafe
                    ? 'Safe — Inside Area'
                    : 'Waiting for GPS Fix'}
                </h2>
                <p className="text-sm text-slate-600 mt-2 font-medium">
                  {isOutside
                    ? `You are ${statusData?.distance_to_zone_edge_meters != null ? formatDistance(statusData.distance_to_zone_edge_meters) + ' ' : ''}outside ${statusData?.primary_zone_name || safeArea?.name || 'home'}. Tap "Take Me Home" or call your caretaker.`
                    : isApproaching
                    ? `Getting close to the outer edge of ${statusData?.primary_zone_name || safeArea?.name || 'home'} (${statusData?.distance_to_zone_edge_meters != null ? formatDistance(statusData.distance_to_zone_edge_meters) : ''} remaining).`
                    : isSafe
                    ? `You are safely within ${statusData?.primary_zone_name || safeArea?.name || 'your assigned area'}. Everything looks good!`
                    : `Automatically starting safety GPS sharing so your caretaker can see your location.`}
                </p>
              </div>
            </div>

            {/* GPS Share Action Button */}
            <div className="shrink-0 flex flex-col items-stretch sm:items-end gap-2">
              <button
                type="button"
                onClick={handleToggleSharing}
                className={`min-h-[48px] px-6 py-3.5 rounded-2xl font-bold text-sm shadow-md flex items-center justify-center gap-2.5 transition-all cursor-pointer ${
                  isSharing
                    ? 'bg-teal-600 hover:bg-teal-700 text-white shadow-teal-600/30 ring-4 ring-teal-500/20'
                    : 'bg-slate-900 hover:bg-slate-800 text-white shadow-slate-900/20'
                }`}
              >
                {isSharing && !canPauseSharing ? (
                  <Lock className="w-4 h-4 text-teal-100" />
                ) : (
                  <Radio className={`w-5 h-5 ${isSharing ? 'animate-pulse text-teal-200' : ''}`} />
                )}
                {isSharing
                  ? currentCoords
                    ? canPauseSharing
                      ? 'Sharing Location'
                      : 'Safety Sharing Active'
                    : 'Connecting GPS...'
                  : 'Share My Location'}
              </button>
              {geoError && (
                <span className="text-xs text-rose-600 font-semibold text-center sm:text-right max-w-xs">
                  {geoError}
                </span>
              )}
            </div>
          </div>

          {/* Quick Safety Actions: Take Me Home & Call Caretaker */}
          {(homeLat != null && homeLng != null) || caretakerPhone ? (
            <div className="mt-5 pt-4 border-t border-slate-200/70 grid grid-cols-1 sm:grid-cols-2 gap-3">
              {homeLat != null && homeLng != null && (
                <button
                  type="button"
                  data-testid="take-me-home-btn"
                  onClick={() => platform.openExternal.openDirections(homeLat, homeLng)}
                  className="min-h-[52px] px-5 py-3 rounded-2xl bg-sky-600 hover:bg-sky-700 text-white font-extrabold text-sm shadow-sm flex items-center justify-center gap-2 cursor-pointer"
                >
                  <Navigation className="w-5 h-5" />
                  <span>Take Me Home</span>
                </button>
              )}
              {caretakerPhone && (
                <a
                  href={`tel:${caretakerPhone}`}
                  data-testid="call-caretaker-btn"
                  className="min-h-[52px] px-5 py-3 rounded-2xl bg-teal-600 hover:bg-teal-700 text-white font-extrabold text-sm shadow-sm flex items-center justify-center gap-2 no-underline"
                >
                  <Phone className="w-5 h-5" />
                  <span>Call Caretaker</span>
                </a>
              )}
            </div>
          ) : null}

          {/* Battery Status */}
          <div className="mt-4 pt-4 border-t border-slate-100">
            {batteryAvailable ? (
              <div className="flex items-center gap-2 text-sm font-semibold">
                {isCharging ? (
                  <BatteryCharging className="w-5 h-5 text-teal-600" />
                ) : batteryLevel !== null && batteryLevel < 0.10 ? (
                  <BatteryLow className="w-5 h-5 text-rose-500" />
                ) : batteryLevel !== null && batteryLevel < 0.25 ? (
                  <BatteryWarning className="w-5 h-5 text-amber-500" />
                ) : (
                  <Battery className="w-5 h-5 text-emerald-500" />
                )}
                <span className={
                  batteryLevel !== null && batteryLevel < 0.10 ? 'text-rose-600' :
                  batteryLevel !== null && batteryLevel < 0.25 ? 'text-amber-600' :
                  'text-slate-700'
                }>
                  {batteryLevel !== null ? `${Math.round(batteryLevel * 100)}%` : '—'}
                  {isCharging && ' · Charging'}
                </span>
              </div>
            ) : (
              <p className="text-xs text-slate-400">Battery info not available on this device.</p>
            )}
          </div>
        </div>
        )}

        {/* Live Safe-Area Map (Home Tab) */}
        {activePatientTab === 'home' && (
        <>
        <div className="bg-white rounded-3xl p-6 border border-slate-200/80 shadow-md">
          <div className="flex items-center justify-between mb-4">
            <div>
              <h3 className="text-base font-extrabold text-slate-900 m-0">Your Safe Area Map</h3>
              <p className="text-xs text-slate-500 mt-0.5">
                The circle shows your designated safe perimeter ({safeArea?.name || 'Home'}, {safeArea?.radius_meters || 300}m radius)
              </p>
            </div>
            {isSharing && (
              <span className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full text-xs font-bold bg-teal-50 text-teal-700 border border-teal-200">
                <span className="w-2 h-2 rounded-full bg-teal-500 animate-ping"></span>
                Live GPS Active
              </span>
            )}
          </div>

          <LiveMap
            height="360px"
            zoom={15}
            patients={[
              {
                id: profile?.id,
                name: profile?.name,
                tracking_status: isSharing ? 'ACTIVE' : 'STALE',
                geofence_status: statusData?.geofence_status,
                latest_location: currentCoords || (statusData?.latitude ? {
                  latitude: statusData.latitude,
                  longitude: statusData.longitude,
                } : null),
              },
            ]}
            selectedPatientId={profile?.id}
            safeZones={profile?.safe_zones || []}
          />
        </div>
        </>
        )}

        {/* Help & Accessibility Tab Content */}
        {activePatientTab === 'help' && (
        <div className="space-y-6">
          {/* Display Size & High Contrast Controls */}
          <div className="bg-white rounded-3xl p-6 border border-slate-200/80 shadow-sm space-y-4">
            <div>
              <h3 className="text-base font-extrabold text-slate-900 m-0">Display &amp; Reading Comfort</h3>
              <p className="text-xs text-slate-500 m-0 mt-0.5">
                Adjust text size and contrast for comfortable reading.
              </p>
            </div>
            <div className="flex flex-wrap items-center gap-2">
              {[
                { id: 'normal', label: 'Normal Text' },
                { id: 'large', label: 'Large Text' },
                { id: 'xl', label: 'Extra Large' },
              ].map((opt) => (
                <button
                  key={opt.id}
                  type="button"
                  onClick={() => updateTextSize(opt.id)}
                  data-testid={`text-size-${opt.id}`}
                  className={`min-h-[48px] px-4 py-2.5 rounded-2xl text-xs font-extrabold cursor-pointer transition-colors ${
                    textSize === opt.id
                      ? 'bg-teal-600 text-white shadow-xs'
                      : 'bg-slate-100 hover:bg-slate-200 text-slate-700'
                  }`}
                >
                  {opt.label}
                </button>
              ))}
              <button
                type="button"
                onClick={toggleHighContrast}
                aria-pressed={highContrast}
                data-testid="high-contrast-toggle"
                className={`min-h-[48px] px-4 py-2.5 rounded-2xl text-xs font-extrabold cursor-pointer transition-colors border ${
                  highContrast
                    ? 'bg-slate-900 text-white border-slate-900'
                    : 'bg-white text-slate-800 border-slate-300 hover:bg-slate-50'
                }`}
              >
                {highContrast ? 'High Contrast: On' : 'High Contrast: Off'}
              </button>
            </div>
          </div>

        {/* Caregiver & Emergency Contacts */}
        <div className="grid grid-cols-1 md:grid-cols-2 gap-6">
          {/* Emergency Contacts */}
          <div className="bg-white rounded-3xl p-6 border border-slate-200/80 shadow-sm">
            <h3 className="text-sm font-extrabold text-slate-900 mb-4 flex items-center gap-2">
              <Phone className="w-4 h-4 text-teal-600" /> Emergency Contacts
            </h3>
            {profile?.emergency_contacts?.length > 0 ? (
              <div className="space-y-3">
                {profile.emergency_contacts.map((c) => (
                  <div
                    key={c.id}
                    className="flex items-center justify-between p-3.5 rounded-2xl bg-slate-50 border border-slate-100"
                  >
                    <div>
                      <h4 className="text-sm font-bold text-slate-800 m-0">{c.contact_name}</h4>
                      <p className="text-xs text-slate-500 mt-0.5">{c.relationship_to_patient || 'Contact'}</p>
                    </div>
                    <a
                      href={`tel:${c.phone}`}
                      className="min-h-[48px] px-4 py-2 rounded-xl bg-teal-600 hover:bg-teal-700 text-white text-xs font-bold shadow-sm transition-colors flex items-center gap-1.5 cursor-pointer no-underline"
                    >
                      <Phone className="w-4 h-4" /> Call
                    </a>
                  </div>
                ))}
              </div>
            ) : (
              <p className="text-xs text-slate-500">No emergency contacts listed yet.</p>
            )}
          </div>

          {/* Assigned Caregivers */}
          <div className="bg-white rounded-3xl p-6 border border-slate-200/80 shadow-sm">
            <h3 className="text-sm font-extrabold text-slate-900 mb-4 flex items-center gap-2">
              <ShieldCheck className="w-4 h-4 text-teal-600" /> Assigned Caregivers
            </h3>
            {profile?.caregivers?.length > 0 ? (
              <div className="space-y-3">
                {profile.caregivers.map((name, i) => (
                  <div
                    key={i}
                    className="p-3.5 rounded-2xl bg-teal-50/50 border border-teal-100/80 flex items-center gap-3"
                  >
                    <div className="w-8 h-8 rounded-full bg-teal-600 text-white font-bold text-xs flex items-center justify-center">
                      {name.charAt(0)}
                    </div>
                    <div>
                      <h4 className="text-sm font-bold text-slate-800 m-0">{name}</h4>
                      <p className="text-xs text-teal-700 font-medium">Monitoring your safety</p>
                    </div>
                  </div>
                ))}
              </div>
            ) : (
              <p className="text-xs text-slate-500">No caregivers connected.</p>
            )}
          </div>
        </div>

        {/* Privacy & Safety Information Link */}
        <div className="pt-2 text-center">
          <button
            type="button"
            onClick={() => navigate('/privacy')}
            className="inline-flex items-center gap-1.5 text-xs font-semibold text-slate-500 hover:text-teal-700 transition-colors p-3 rounded-xl hover:bg-slate-100 min-h-[48px] cursor-pointer"
          >
            <ShieldCheck className="w-4 h-4 text-teal-600" />
            <span>View Privacy &amp; Safety Permissions</span>
          </button>
        </div>
        </div>
        )}
      </main>

      {/* Footer Non-Medical Disclaimer */}
      <footer className="p-6 text-center text-xs text-slate-400 border-t border-slate-200/60 bg-white">
        Smart Lost-Person Assistance System &bull; Technical safety & location assistance only. NOT a medical diagnosis, clinical treatment, or emergency dispatch service.
      </footer>

      {/* Patient Bottom Navigation */}
      <PatientBottomNav
        activeTab={activePatientTab}
        unreadMessagesCount={voiceUnreadCount}
        dueMedicinesCount={dueDoses.length}
        onTabChange={(tab) => {
          setActivePatientTab(tab)
          window.scrollTo({ top: 0, behavior: 'smooth' })
        }}
      />

      {/* Prominent Location Permission Disclosure Modal */}
      <LocationPermissionModal
        isOpen={showLocationDisclosure}
        onClose={() => setShowLocationDisclosure(false)}
        onAccept={executeStartSharing}
      />

      {/* Confirm-to-Stop Safety Sharing Dialog */}
      {showStopSharingConfirm && (
        <div
          role="dialog"
          aria-modal="true"
          aria-labelledby="stop-sharing-title"
          className="fixed inset-0 z-50 bg-slate-900/60 backdrop-blur-xs flex items-center justify-center p-4"
        >
          <div className="bg-white rounded-3xl max-w-md w-full p-6 border border-slate-200 shadow-2xl space-y-4">
            <h3 id="stop-sharing-title" className="text-lg font-extrabold text-slate-900 m-0">
              Pause Safety Location Sharing?
            </h3>
            <p className="text-sm text-slate-600 m-0 leading-relaxed">
              Your caretaker will be notified right away if you pause live location sharing. Do you want to keep sharing on?
            </p>
            <div className="flex flex-col sm:flex-row gap-3 pt-2">
              <button
                type="button"
                onClick={() => setShowStopSharingConfirm(false)}
                className="flex-1 min-h-[48px] px-4 py-3 rounded-2xl bg-teal-600 hover:bg-teal-700 text-white font-bold text-sm cursor-pointer"
              >
                Keep Sharing On
              </button>
              <button
                type="button"
                onClick={confirmStopSharing}
                className="flex-1 min-h-[48px] px-4 py-3 rounded-2xl bg-rose-50 hover:bg-rose-100 border border-rose-200 text-rose-700 font-bold text-sm cursor-pointer"
              >
                Pause Sharing
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  )
}
