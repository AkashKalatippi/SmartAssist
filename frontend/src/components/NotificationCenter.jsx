import { useState, useEffect, useRef, useCallback } from 'react'
import { motion, AnimatePresence } from 'framer-motion'
import {
  Bell,
  Volume2,
  VolumeX,
  CheckCheck,
  AlertTriangle,
  ShieldAlert,
  Activity,
  HeartPulse,
  AlertOctagon,
  Battery,
  Moon,
  X,
} from 'lucide-react'

import { apiFetch } from '../lib/api'
import { formatRelativeTime } from '../lib/format'
import { getAlertTitle } from '../lib/alerts'
import { platform } from '../platform'

function getChannelIcon(channel = '', message = '') {
  const upper = `${channel} ${message}`.toUpperCase()
  if (upper.includes('SOS')) return AlertOctagon
  if (upper.includes('SAFE ZONE') || upper.includes('GEOFENCE') || upper.includes('SHARING')) return ShieldAlert
  if (upper.includes('MEDICATION')) return HeartPulse
  if (upper.includes('BATTERY')) return Battery
  if (upper.includes('MOVEMENT')) return Activity
  return Bell
}

function getChannelIdForSeverity(severity, category) {
  const sev = String(severity || '').toUpperCase()
  if (sev === 'CRITICAL') return 'smartassist_critical'
  if (category === 'voice_message') return 'smartassist_messages'
  if (category === 'medication') return 'smartassist_medications'
  return 'smartassist_alerts'
}

export default function NotificationCenter({
  notifications = [],
  alerts = [],
  authToken = null,
  mode = 'caregiver',
  incomingEvent = null,
  onSelectAlert,
  onSelectTab,
  onNavigateUrl,
}) {
  const [isOpen, setIsOpen] = useState(false)
  const [soundEnabled, setSoundEnabled] = useState(() => {
    try {
      return localStorage.getItem('smartassist_sound_alerts') !== 'false'
    } catch {
      return true
    }
  })
  const [quietHoursEnabled, setQuietHoursEnabled] = useState(false)
  const [quietHoursStart, setQuietHoursStart] = useState('22:00')
  const [quietHoursEnd, setQuietHoursEnd] = useState('07:00')
  const [readIds, setReadIds] = useState(() => {
    try {
      const stored = localStorage.getItem('smartassist_read_notifs')
      return stored ? JSON.parse(stored) : []
    } catch {
      return []
    }
  })
  const [serverItems, setServerItems] = useState([])
  const [serverUnreadCount, setServerUnreadCount] = useState(null)
  const [toasts, setToasts] = useState([])

  const prevAlertsRef = useRef([])
  const dropdownRef = useRef(null)
  const lastIncomingIdRef = useRef(null)

  const playChime = useCallback(() => {
    if (!soundEnabled) return
    try {
      const AudioCtx = window.AudioContext || window.webkitAudioContext
      if (!AudioCtx) return
      const ctx = new AudioCtx()
      const osc = ctx.createOscillator()
      const gain = ctx.createGain()
      osc.type = 'sine'
      osc.frequency.setValueAtTime(587.33, ctx.currentTime)
      osc.frequency.setValueAtTime(880, ctx.currentTime + 0.12)
      gain.gain.setValueAtTime(0.2, ctx.currentTime)
      gain.gain.exponentialRampToValueAtTime(0.001, ctx.currentTime + 0.5)
      osc.connect(gain)
      gain.connect(ctx.destination)
      osc.start()
      osc.stop(ctx.currentTime + 0.5)
    } catch (err) {
      console.debug('Notification chime skipped:', err?.message)
    }
  }, [soundEnabled])

  const dispatchSystemNotification = useCallback(
    async ({ id, title, body, severity, category, actionUrl, quietSuppressed }) => {
      const isCritical = String(severity || '').toUpperCase() === 'CRITICAL'
      if (quietSuppressed && !isCritical) return

      if (platform.isNative) {
        await platform.notifications.scheduleLocal({
          id: id || Date.now(),
          title,
          body,
          channelId: getChannelIdForSeverity(severity, category),
          actionTypeId: category === 'medication' ? 'MEDICATION_ALARM' : 'ALERT_ACTION',
          extra: { action_url: actionUrl, category },
        })
        return
      }

      if (
        typeof document !== 'undefined' &&
        document.hidden &&
        typeof Notification !== 'undefined' &&
        Notification.permission === 'granted'
      ) {
        try {
          new Notification(title, { body, tag: String(id || event_type_tag()) })
        } catch (err) {
          console.debug('Web Notification dispatch skipped:', err?.message)
        }
      }
    },
    []
  )

  const pushToast = useCallback(
    ({ id, title, message, severity = 'HIGH', alert = null, actionUrl = null, category = 'alert', quietSuppressed = false }) => {
      const isCritical = String(severity).toUpperCase() === 'CRITICAL'
      const toastId = `${id || 'toast'}-${Date.now()}`
      setToasts((curr) => [
        ...curr.slice(-4),
        {
          id: toastId,
          title,
          message,
          severity: String(severity).toUpperCase(),
          sticky: isCritical,
          alert,
          actionUrl,
        },
      ])

      if (!quietSuppressed || isCritical) {
        playChime()
      }
      dispatchSystemNotification({ id, title, body: message, severity, category, actionUrl, quietSuppressed })

      if (!isCritical) {
        setTimeout(() => {
          setToasts((curr) => curr.filter((t) => t.id !== toastId))
        }, 6000)
      }
    },
    [playChime, dispatchSystemNotification]
  )

  const fetchServerInbox = useCallback(async () => {
    if (!authToken) return
    try {
      const data = await apiFetch('/api/user-notifications?limit=30', {
        token: authToken,
        allowOfflineCache: false,
      })
      if (data && Array.isArray(data.items) && typeof data.unread_count === 'number') {
        setServerItems(data.items)
        setServerUnreadCount(data.unread_count)
      }
    } catch (err) {
      console.debug('Unified inbox fetch skipped:', err?.message)
    }
  }, [authToken])

  const fetchPreferences = useCallback(async () => {
    if (!authToken) return
    try {
      const prefs = await apiFetch('/api/user-notifications/preferences', {
        token: authToken,
        allowOfflineCache: false,
      })
      if (prefs && typeof prefs.sound_enabled === 'boolean') {
        setSoundEnabled(prefs.sound_enabled)
        setQuietHoursEnabled(Boolean(prefs.quiet_hours_enabled))
        if (prefs.quiet_hours_start) setQuietHoursStart(prefs.quiet_hours_start)
        if (prefs.quiet_hours_end) setQuietHoursEnd(prefs.quiet_hours_end)
      }
    } catch (err) {
      console.debug('Notification preferences fetch skipped:', err?.message)
    }
  }, [authToken])

  useEffect(() => {
    fetchServerInbox()
    fetchPreferences()
  }, [fetchServerInbox, fetchPreferences])

  // Refresh inbox & raise toast when live SSE notification arrives
  useEffect(() => {
    if (!incomingEvent || !incomingEvent.id) return
    if (lastIncomingIdRef.current === incomingEvent.id) return
    lastIncomingIdRef.current = incomingEvent.id
    fetchServerInbox()
    pushToast({
      id: incomingEvent.id,
      title: incomingEvent.title || 'Safety Update',
      message: incomingEvent.body || 'New activity reported.',
      severity: incomingEvent.severity || 'MEDIUM',
      category: incomingEvent.category || 'alert',
      actionUrl: incomingEvent.action_url || null,
      quietSuppressed: Boolean(incomingEvent.quiet_suppressed),
    })
  }, [incomingEvent, fetchServerInbox, pushToast])

  // Detect newly arrived HIGH or CRITICAL alerts from polling props
  useEffect(() => {
    if (prevAlertsRef.current.length > 0 && alerts.length > 0) {
      const prevIds = new Set(prevAlertsRef.current.map((a) => a.id))
      const newHighAlerts = alerts.filter(
        (a) => !prevIds.has(a.id) && (a.severity === 'HIGH' || a.severity === 'CRITICAL')
      )

      if (newHighAlerts.length > 0) {
        const newest = newHighAlerts[0]
        pushToast({
          id: newest.id,
          title: newest.severity === 'CRITICAL' ? 'Critical SOS Alert' : 'Important Safety Alert',
          message: `${getAlertTitle(newest.alert_type)}: ${newest.reason || 'Attention required'}`,
          severity: newest.severity,
          alert: newest,
        })
      }
    }
    prevAlertsRef.current = alerts
  }, [alerts, pushToast])

  useEffect(() => {
    try {
      localStorage.setItem('smartassist_read_notifs', JSON.stringify(readIds))
    } catch (err) {
      console.debug('Could not save read notifications:', err?.message)
    }
  }, [readIds])

  useEffect(() => {
    function handleClickOutside(event) {
      if (dropdownRef.current && !dropdownRef.current.contains(event.target)) {
        setIsOpen(false)
      }
    }
    if (isOpen) {
      document.addEventListener('mousedown', handleClickOutside)
      return () => document.removeEventListener('mousedown', handleClickOutside)
    }
  }, [isOpen])

  const useServerInbox = Boolean(authToken && serverUnreadCount !== null)
  const displayItems = useServerInbox ? serverItems : notifications

  const unreadNotifs = useServerInbox
    ? serverItems.filter((n) => !n.read_at)
    : notifications.filter((n) => !readIds.includes(n.id))
  const activeAlerts = alerts.filter((a) => a.status === 'ACTIVE')
  const totalUnreadCount = useServerInbox
    ? Math.max(serverUnreadCount || 0, mode === 'caregiver' ? activeAlerts.length : 0)
    : unreadNotifs.length + activeAlerts.length

  const urgentItems = displayItems.filter(
    (item) => String(item.severity || '').toUpperCase() === 'CRITICAL' || String(item.severity || '').toUpperCase() === 'HIGH'
  )
  const regularItems = displayItems.filter(
    (item) => String(item.severity || '').toUpperCase() !== 'CRITICAL' && String(item.severity || '').toUpperCase() !== 'HIGH'
  )

  const toggleSound = async () => {
    const next = !soundEnabled
    setSoundEnabled(next)
    try {
      localStorage.setItem('smartassist_sound_alerts', String(next))
    } catch (err) {
      console.debug('Could not store sound preference:', err?.message)
    }
    if (authToken) {
      try {
        await apiFetch('/api/user-notifications/preferences', {
          method: 'PATCH',
          token: authToken,
          body: { sound_enabled: next },
        })
      } catch (err) {
        console.debug('Could not sync sound preference:', err?.message)
      }
    }
  }

  const toggleQuietHours = async () => {
    const next = !quietHoursEnabled
    setQuietHoursEnabled(next)
    if (authToken) {
      try {
        await apiFetch('/api/user-notifications/preferences', {
          method: 'PATCH',
          token: authToken,
          body: {
            quiet_hours_enabled: next,
            quiet_hours_start: quietHoursStart,
            quiet_hours_end: quietHoursEnd,
          },
        })
      } catch (err) {
        console.debug('Could not sync quiet hours:', err?.message)
      }
    }
  }

  const markAllRead = async () => {
    if (useServerInbox) {
      try {
        await apiFetch('/api/user-notifications/read', {
          method: 'POST',
          token: authToken,
          body: { mark_all: true },
        })
        setServerItems((prev) => {
          prev.forEach((x) => {
            if (x.id) platform.notifications.cancelLocal(x.id).catch(() => {})
          })
          return prev.map((x) => ({ ...x, read_at: x.read_at || new Date().toISOString() }))
        })
        setServerUnreadCount(0)
      } catch (err) {
        console.debug('Could not mark all notifications read:', err?.message)
      }
    } else {
      setReadIds(notifications.map((n) => n.id))
    }
  }

  const handleNotificationClick = async (item) => {
    if (useServerInbox && !item.read_at) {
      if (item.id) platform.notifications.cancelLocal(item.id).catch(() => {})
      try {
        await apiFetch('/api/user-notifications/read', {
          method: 'POST',
          token: authToken,
          body: { notification_ids: [item.id] },
        })
        setServerItems((prev) =>
          prev.map((x) => (x.id === item.id ? { ...x, read_at: new Date().toISOString() } : x))
        )
        setServerUnreadCount((c) => Math.max(0, (c || 0) - 1))
      } catch (err) {
        console.debug('Could not mark notification read; queueing for sync:', err?.message)
        setReadIds((curr) => (curr.includes(item.id) ? curr : [...curr, item.id]))
      }
    } else if (!readIds.includes(item.id)) {
      setReadIds((curr) => [...curr, item.id])
    }

    setIsOpen(false)

    const alertId = item.alert_id || item.metadata?.alert_id
    if (alertId && onSelectAlert) {
      const match = alerts.find((a) => a.id === alertId)
      if (match) {
        onSelectAlert(match)
        return
      }
    }

    if (item.action_url && onNavigateUrl) {
      onNavigateUrl(item.action_url)
      return
    }

    const msgText = item.body || item.message || ''
    if ((item.category === 'sos' || msgText.includes('SOS')) && onSelectTab) {
      onSelectTab('sos')
    } else if ((item.category === 'voice_message' || msgText.includes('voice')) && onSelectTab) {
      onSelectTab('messages')
    } else if ((item.category === 'medication' || msgText.includes('Medication')) && onSelectTab) {
      onSelectTab('medicines')
    } else if (onSelectTab) {
      onSelectTab(mode === 'caregiver' ? 'alerts' : 'home')
    }
  }

  const renderItemRow = (item) => {
    const isRead = useServerInbox ? Boolean(item.read_at) : readIds.includes(item.id)
    const msgTitle = item.title || `${item.channel || 'System'} Notification`
    const msgBody = item.body || item.message
    const Icon = getChannelIcon(item.category || item.channel, msgBody)
    const isCrit = String(item.severity || '').toUpperCase() === 'CRITICAL'

    return (
      <button
        key={item.id}
        type="button"
        onClick={() => handleNotificationClick(item)}
        className={`w-full text-left p-3 hover:bg-slate-50 transition-colors flex items-start gap-3 cursor-pointer ${
          !isRead ? (isCrit ? 'bg-rose-50/50' : 'bg-sky-50/35') : ''
        }`}
      >
        <div
          className={`w-8 h-8 rounded-xl flex items-center justify-center shrink-0 mt-0.5 ${
            isCrit
              ? 'bg-rose-600 text-white'
              : !isRead
              ? 'bg-teal-100 text-teal-700'
              : 'bg-slate-100 text-slate-500'
          }`}
        >
          <Icon className="w-4 h-4" />
        </div>
        <div className="flex-1 min-w-0">
          <div className="flex items-center justify-between gap-1 mb-0.5">
            <span className="text-[11px] font-bold text-slate-800 truncate">{msgTitle}</span>
            <span className="text-[10px] text-slate-400 shrink-0">
              {formatRelativeTime(item.created_at)}
            </span>
          </div>
          <p className="text-xs text-slate-600 line-clamp-2 m-0 leading-snug">{msgBody}</p>
          {item.recipient && (
            <span className="text-[10px] text-slate-400 mt-1 block">
              Recipient: {item.recipient} &bull; {item.status}
            </span>
          )}
        </div>
        {!isRead && <span className="w-2 h-2 rounded-full bg-rose-500 mt-2 shrink-0" />}
      </button>
    )
  }

  return (
    <div className="relative" ref={dropdownRef}>
      <button
        type="button"
        onClick={() => setIsOpen((prev) => !prev)}
        className="relative p-2 min-w-[44px] min-h-[44px] rounded-xl hover:bg-slate-100 text-slate-600 transition-colors cursor-pointer flex items-center justify-center"
        title={`${totalUnreadCount} unread notifications and alerts`}
        aria-label="Open notifications"
        aria-expanded={isOpen}
      >
        <Bell className="w-5 h-5" />
        {totalUnreadCount > 0 && (
          <span className="absolute top-1.5 right-1.5 min-w-4 h-4 px-1 rounded-full bg-rose-500 text-white text-[10px] font-black flex items-center justify-center">
            {totalUnreadCount > 99 ? '99+' : totalUnreadCount}
          </span>
        )}
      </button>

      <AnimatePresence>
        {isOpen && (
          <motion.div
            initial={{ opacity: 0, y: 8, scale: 0.98 }}
            animate={{ opacity: 1, y: 0, scale: 1 }}
            exit={{ opacity: 0, y: 8, scale: 0.98 }}
            transition={{ duration: 0.15 }}
            className="absolute right-0 mt-2 w-80 sm:w-96 bg-white rounded-2xl shadow-2xl border border-slate-200 z-50 overflow-hidden flex flex-col max-h-[30rem]"
          >
            <div className="p-3.5 border-b border-slate-100 bg-slate-50/80 flex items-center justify-between gap-2">
              <div className="flex items-center gap-2">
                <span className="text-xs font-bold text-slate-800">Notifications</span>
                {totalUnreadCount > 0 && (
                  <span className="px-1.5 py-0.5 rounded-full bg-rose-100 text-rose-700 text-[10px] font-bold">
                    {totalUnreadCount} new
                  </span>
                )}
              </div>
              <div className="flex items-center gap-1">
                {authToken && (
                  <button
                    type="button"
                    onClick={toggleQuietHours}
                    className={`p-1.5 rounded-lg transition-colors cursor-pointer flex items-center gap-1 text-[10px] font-bold ${
                      quietHoursEnabled
                        ? 'bg-indigo-100 text-indigo-700'
                        : 'text-slate-400 hover:text-slate-600 hover:bg-slate-200/60'
                    }`}
                    title={`Quiet hours (${quietHoursStart}–${quietHoursEnd}; CRITICAL bypasses)`}
                    aria-label="Toggle quiet hours"
                  >
                    <Moon className="w-3.5 h-3.5" />
                  </button>
                )}
                <button
                  type="button"
                  onClick={toggleSound}
                  className="p-1.5 rounded-lg text-slate-400 hover:text-slate-600 hover:bg-slate-200/60 transition-colors cursor-pointer"
                  title={soundEnabled ? 'Mute alert sounds' : 'Enable alert sounds'}
                  aria-label="Toggle notification sounds"
                >
                  {soundEnabled ? <Volume2 className="w-4 h-4" /> : <VolumeX className="w-4 h-4" />}
                </button>
                <button
                  type="button"
                  onClick={markAllRead}
                  className="flex items-center gap-1 text-[11px] font-semibold text-teal-600 hover:text-teal-700 px-2 py-1 rounded-lg hover:bg-teal-50 transition-colors cursor-pointer"
                >
                  <CheckCheck className="w-3.5 h-3.5" />
                  Mark all read
                </button>
              </div>
            </div>

            <div className="overflow-y-auto divide-y divide-slate-100 flex-1">
              {displayItems.length === 0 && alerts.length === 0 ? (
                <div className="p-8 text-center text-slate-400 text-xs">
                  <Bell className="w-8 h-8 mx-auto mb-2 opacity-30" />
                  No notifications or alerts
                </div>
              ) : (
                <>
                  {urgentItems.length > 0 && (
                    <div>
                      <div className="px-3 py-1.5 bg-rose-50/70 text-[10px] font-black uppercase tracking-wider text-rose-700">
                        Urgent &amp; Critical
                      </div>
                      {urgentItems.slice(0, 15).map(renderItemRow)}
                    </div>
                  )}
                  {regularItems.length > 0 && (
                    <div>
                      {urgentItems.length > 0 && (
                        <div className="px-3 py-1.5 bg-slate-50 text-[10px] font-black uppercase tracking-wider text-slate-500">
                          Recent Updates
                        </div>
                      )}
                      {regularItems.slice(0, 25).map(renderItemRow)}
                    </div>
                  )}
                </>
              )}
            </div>

            {onSelectTab && mode === 'caregiver' && (
              <div className="p-2 border-t border-slate-100 bg-slate-50 text-center">
                <button
                  type="button"
                  onClick={() => {
                    setIsOpen(false)
                    onSelectTab('notifications')
                  }}
                  className="text-xs font-bold text-teal-600 hover:text-teal-700 transition-colors cursor-pointer"
                >
                  View all notification logs &rarr;
                </button>
              </div>
            )}
          </motion.div>
        )}
      </AnimatePresence>

      {/* Stackable Animated In-App Toasts (CRITICAL stays sticky until dismissed) */}
      <div
        className="fixed bottom-4 right-4 z-50 flex flex-col gap-2 max-w-sm pointer-events-none"
        aria-live="polite"
      >
        <AnimatePresence>
          {toasts.map((t) => (
            <motion.div
              key={t.id}
              initial={{ opacity: 0, y: 20, scale: 0.95 }}
              animate={{ opacity: 1, y: 0, scale: 1 }}
              exit={{ opacity: 0, scale: 0.9 }}
              role={t.sticky ? 'alert' : 'status'}
              className={`p-3.5 rounded-2xl shadow-xl border flex items-start gap-3 pointer-events-auto ${
                t.sticky
                  ? 'bg-rose-950 text-white border-rose-500 ring-2 ring-rose-500/40'
                  : 'bg-slate-900 text-white border-slate-800'
              }`}
            >
              <div className="w-8 h-8 rounded-xl bg-rose-500/20 text-rose-400 flex items-center justify-center shrink-0">
                <AlertTriangle className="w-4 h-4" />
              </div>
              <div className="flex-1 min-w-0">
                <span className="text-xs font-bold text-rose-300 block">{t.title}</span>
                <p className="text-xs text-slate-200 m-0 line-clamp-2">{t.message}</p>
                {(t.alert || t.actionUrl) && (
                  <button
                    type="button"
                    onClick={() => {
                      setToasts((curr) => curr.filter((x) => x.id !== t.id))
                      if (t.alert && onSelectAlert) onSelectAlert(t.alert)
                      else if (t.actionUrl && onNavigateUrl) onNavigateUrl(t.actionUrl)
                    }}
                    className="mt-1.5 text-[11px] font-bold text-teal-300 hover:text-teal-200 cursor-pointer inline-flex items-center gap-1"
                  >
                    View details &rarr;
                  </button>
                )}
              </div>
              <button
                type="button"
                aria-label="Dismiss toast"
                onClick={() => setToasts((curr) => curr.filter((x) => x.id !== t.id))}
                className="p-1 text-slate-400 hover:text-white rounded-lg cursor-pointer shrink-0"
              >
                <X className="w-4 h-4" />
              </button>
            </motion.div>
          ))}
        </AnimatePresence>
      </div>
    </div>
  )
}

function event_type_tag() {
  return `sa-notif-${Date.now()}`
}
