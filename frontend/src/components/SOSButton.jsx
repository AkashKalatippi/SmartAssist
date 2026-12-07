import React, { useState, useEffect, useRef, useCallback } from 'react'
import { motion, AnimatePresence } from 'framer-motion'
import { AlertOctagon, X, Check, ShieldAlert, HeartHandshake, CheckCircle2, RefreshCw, Loader2, Phone, MessageSquare } from 'lucide-react'
import { apiFetch } from '../lib/api'
import { platform } from '../platform'

const PENDING_SOS_STORAGE_KEY = 'smartassist_pending_sos'

export default function SOSButton({ token, currentCoords, patientName = 'Patient', emergencyPhone = '', onStatusChange }) {
  const [sosStatus, setSosStatus] = useState('idle') // 'idle' | 'countdown' | 'sending' | 'retrying' | 'active'
  const [activeEvent, setActiveEvent] = useState(null)
  const [countdown, setCountdown] = useState(10)
  const [submitting, setSubmitting] = useState(false)
  const [errorMsg, setErrorMsg] = useState('')
  const [cancelSuccessMsg, setCancelSuccessMsg] = useState('')
  const [pressProgress, setPressProgress] = useState(0)

  const countdownTimerRef = useRef(null)
  const holdTimerRef = useRef(null)
  const holdIntervalRef = useRef(null)
  const retryTimerRef = useRef(null)
  const dispatchInFlightRef = useRef(false)

  // Web Audio alert tone generator
  const playAlertTone = useCallback((type = 'beep') => {
    try {
      const AudioCtx = window.AudioContext || window.webkitAudioContext
      if (!AudioCtx) return
      const ctx = new AudioCtx()
      const osc = ctx.createOscillator()
      const gain = ctx.createGain()
      if (type === 'beep') {
        osc.type = 'sawtooth'
        osc.frequency.setValueAtTime(440, ctx.currentTime)
        gain.gain.setValueAtTime(0.2, ctx.currentTime)
        gain.gain.exponentialRampToValueAtTime(0.01, ctx.currentTime + 0.25)
        osc.connect(gain)
        gain.connect(ctx.destination)
        osc.start()
        osc.stop(ctx.currentTime + 0.25)
      } else if (type === 'siren') {
        osc.type = 'triangle'
        osc.frequency.setValueAtTime(600, ctx.currentTime)
        osc.frequency.linearRampToValueAtTime(900, ctx.currentTime + 0.25)
        osc.frequency.linearRampToValueAtTime(600, ctx.currentTime + 0.5)
        gain.gain.setValueAtTime(0.3, ctx.currentTime)
        gain.gain.exponentialRampToValueAtTime(0.01, ctx.currentTime + 0.5)
        osc.connect(gain)
        gain.connect(ctx.destination)
        osc.start()
        osc.stop(ctx.currentTime + 0.5)
      }
    } catch (err) {
      console.debug('AudioContext tone skipped:', err?.message)
    }
  }, [])

  // Check on mount if an SOS is already active for this patient
  const checkActiveSOS = useCallback(async () => {
    if (!token) return
    try {
      const data = await apiFetch('/api/patient-portal/sos/active', { token, allowOfflineCache: false })
      if (data && data.status === 'active') {
        setActiveEvent(data)
        setSosStatus('active')
        if (onStatusChange) onStatusChange('active')
      } else {
        setActiveEvent(null)
        setSosStatus((prev) => (prev === 'active' ? 'idle' : prev))
        if (onStatusChange) onStatusChange('idle')
      }
    } catch (err) {
      console.debug('Active SOS status poll error:', err?.message)
    }
  }, [token, onStatusChange])

  useEffect(() => {
    checkActiveSOS()
    const interval = setInterval(checkActiveSOS, 15000)
    return () => clearInterval(interval)
  }, [checkActiveSOS])

  const buildSosPayload = useCallback(() => {
    const body = {}
    if (currentCoords && currentCoords.latitude != null && currentCoords.longitude != null) {
      body.latitude = Number(currentCoords.latitude)
      body.longitude = Number(currentCoords.longitude)
    }
    return body
  }, [currentCoords])

  const sendSosPayload = useCallback(
    async (payload) => {
      if (!token || dispatchInFlightRef.current) return
      dispatchInFlightRef.current = true
      setSubmitting(true)
      setSosStatus('sending')
      setErrorMsg('')
      setCancelSuccessMsg('')
      if (retryTimerRef.current) {
        clearTimeout(retryTimerRef.current)
        retryTimerRef.current = null
      }

      try {
        const data = await apiFetch('/api/patient-portal/sos', {
          method: 'POST',
          token,
          body: payload,
        })
        try {
          localStorage.removeItem(PENDING_SOS_STORAGE_KEY)
        } catch (err) {
          console.debug('Could not clear pending SOS:', err?.message)
        }
        setActiveEvent(data)
        setSosStatus('active')
        playAlertTone('siren')
        platform.haptics.notification('ERROR')
        if (onStatusChange) onStatusChange('active')
      } catch (err) {
        const isTransient = err.status === 0 || err.isNetworkError || (err.status && err.status >= 500)
        if (isTransient) {
          try {
            localStorage.setItem(PENDING_SOS_STORAGE_KEY, JSON.stringify(payload))
          } catch (storageErr) {
            console.debug('Could not queue offline SOS:', storageErr?.message)
          }
          setSosStatus('retrying')
          setErrorMsg('Connection interrupted — automatically retrying your SOS alert...')
          retryTimerRef.current = setTimeout(() => {
            sendSosPayload(payload)
          }, 4000)
        } else {
          setErrorMsg('Could not send SOS alert. Please tap Retry or call your caregiver.')
          setSosStatus('idle')
        }
      } finally {
        dispatchInFlightRef.current = false
        setSubmitting(false)
      }
    },
    [token, onStatusChange, playAlertTone]
  )

  // Trigger SOS on backend
  const triggerBackendSOS = useCallback(() => {
    return sendSosPayload(buildSosPayload())
  }, [sendSosPayload, buildSosPayload])

  // Flush queued SOS when connection restores
  useEffect(() => {
    const flushPending = () => {
      if (!token) return
      try {
        const raw = localStorage.getItem(PENDING_SOS_STORAGE_KEY)
        if (raw) {
          sendSosPayload(JSON.parse(raw))
        }
      } catch (err) {
        console.debug('Pending SOS flush check error:', err?.message)
      }
    }
    flushPending()
    window.addEventListener('online', flushPending)
    return () => {
      window.removeEventListener('online', flushPending)
      if (retryTimerRef.current) clearTimeout(retryTimerRef.current)
    }
  }, [token, sendSosPayload])

  // Countdown timer effect (Single source of truth for false-alarm grace window)
  useEffect(() => {
    if (sosStatus === 'countdown') {
      playAlertTone('beep')
      platform.haptics.impact('LIGHT')
      countdownTimerRef.current = setInterval(() => {
        setCountdown((prev) => {
          if (prev <= 1) {
            clearInterval(countdownTimerRef.current)
            triggerBackendSOS()
            return 0
          }
          playAlertTone('beep')
          platform.haptics.impact('MEDIUM')
          return prev - 1
        })
      }, 1000)
    } else {
      if (countdownTimerRef.current) clearInterval(countdownTimerRef.current)
    }
    return () => {
      if (countdownTimerRef.current) clearInterval(countdownTimerRef.current)
    }
  }, [sosStatus, triggerBackendSOS, playAlertTone])

  // Start countdown trigger
  const startCountdown = () => {
    setErrorMsg('')
    setCancelSuccessMsg('')
    setCountdown(10)
    setSosStatus('countdown')
  }

  // Cancel SOS handler (covers both false-alarm countdown and post-dispatch "I'm OK")
  const handleCancel = async () => {
    if (sosStatus === 'countdown') {
      // Client-side cancellation before network dispatch
      if (countdownTimerRef.current) clearInterval(countdownTimerRef.current)
      setSosStatus('idle')
      setCountdown(10)
      setCancelSuccessMsg('SOS cancelled before sending. No alert was sent.')
      return
    }

    // Post-dispatch cancellation ("I'm OK - cancel SOS")
    setSubmitting(true)
    setErrorMsg('')
    try {
      await apiFetch('/api/patient-portal/sos/cancel', {
        method: 'POST',
        token,
      })
      setActiveEvent(null)
      setSosStatus('idle')
      setCountdown(10)
      setCancelSuccessMsg('SOS cancelled. Caregivers have been notified that you are OK.')
      if (onStatusChange) onStatusChange('idle')
    } catch (err) {
      setErrorMsg(err.message || 'Could not cancel SOS. Please call your caregiver directly.')
    } finally {
      setSubmitting(false)
    }
  }

  // Press-and-hold helpers for accessibility and tactile feel
  const handleHoldStart = () => {
    setPressProgress(0)
    const startTime = Date.now()
    const HOLD_DURATION_MS = 600

    holdIntervalRef.current = setInterval(() => {
      const elapsed = Date.now() - startTime
      const progress = Math.min(100, Math.round((elapsed / HOLD_DURATION_MS) * 100))
      setPressProgress(progress)
    }, 40)

    holdTimerRef.current = setTimeout(() => {
      clearInterval(holdIntervalRef.current)
      setPressProgress(0)
      startCountdown()
    }, HOLD_DURATION_MS)
  }

  const handleHoldEnd = () => {
    if (holdTimerRef.current) clearTimeout(holdTimerRef.current)
    if (holdIntervalRef.current) clearInterval(holdIntervalRef.current)
    setPressProgress(0)
  }

  return (
    <div className="w-full">
      {/* Feedback Messages */}
      {cancelSuccessMsg && (
        <div className="mb-4 p-3 bg-emerald-50 border border-emerald-200 text-emerald-800 text-xs font-bold rounded-2xl flex items-center gap-2">
          <CheckCircle2 className="w-4 h-4 text-emerald-600 shrink-0" />
          <span>{cancelSuccessMsg}</span>
        </div>
      )}

      {/* Idle State: Big Emergency Button */}
      {sosStatus === 'idle' && (
        <div className="bg-white rounded-3xl p-6 border-2 border-rose-200/80 shadow-md">
          <div className="flex flex-col sm:flex-row items-center justify-between gap-4">
            <div className="flex items-center gap-4 text-center sm:text-left">
              <div className="w-16 h-16 rounded-2xl bg-rose-50 text-rose-600 flex items-center justify-center shrink-0 border border-rose-200 shadow-sm">
                <AlertOctagon className="w-9 h-9" />
              </div>
              <div>
                <span className="text-xs font-black uppercase tracking-wider text-rose-600 block">
                  Emergency Assistance
                </span>
                <h3 className="text-xl font-extrabold text-slate-900 m-0">Need Urgent Help?</h3>
                <p className="text-xs text-slate-500 mt-1 max-w-md">
                  Pressing the SOS button alerts your assigned caregivers with your live location.
                </p>
              </div>
            </div>

            <button
              type="button"
              aria-label="Trigger SOS emergency alert"
              onClick={startCountdown}
              onMouseDown={handleHoldStart}
              onMouseUp={handleHoldEnd}
              onTouchStart={handleHoldStart}
              onTouchEnd={handleHoldEnd}
              className="relative overflow-hidden w-full sm:w-auto min-h-[72px] px-8 py-4 rounded-2xl bg-gradient-to-r from-rose-600 to-red-600 hover:from-rose-700 hover:to-red-700 active:scale-[0.98] text-white font-black text-lg shadow-lg shadow-rose-600/30 ring-4 ring-rose-500/20 transition-all flex items-center justify-center gap-3 cursor-pointer"
            >
              {pressProgress > 0 && (
                <span
                  className="absolute inset-0 bg-rose-900/40 pointer-events-none transition-all"
                  style={{ width: `${pressProgress}%` }}
                />
              )}
              <AlertOctagon className="w-6 h-6 animate-pulse" />
              <span className="relative z-10">TRIGGER SOS</span>
            </button>
          </div>

          {errorMsg && (
            <p className="text-xs font-bold text-rose-600 mt-3 text-center sm:text-left">
              {errorMsg}
            </p>
          )}

          {/* Non-medical Disclaimer */}
          <div className="mt-4 pt-3 border-t border-rose-100/70 text-[11px] text-slate-400 text-center sm:text-left flex items-center gap-1.5">
            <ShieldAlert className="w-3.5 h-3.5 text-slate-400 shrink-0" />
            <span>
              <strong>Notice:</strong> This is a technical notification tool. It does <strong>not</strong> contact emergency services (112/911). Call 112/911 in life-threatening emergencies.
            </span>
          </div>
        </div>
      )}

      {/* Countdown State (Cancel Window / False Alarm Prevention) */}
      <AnimatePresence>
        {sosStatus === 'countdown' && (
          <motion.div
            initial={{ opacity: 0, scale: 0.95 }}
            animate={{ opacity: 1, scale: 1 }}
            exit={{ opacity: 0, scale: 0.95 }}
            className="bg-rose-600 text-white rounded-3xl p-6 sm:p-8 shadow-2xl ring-4 ring-rose-400/50 space-y-5 text-center"
          >
            <div className="w-16 h-16 rounded-full bg-white/20 text-white flex items-center justify-center mx-auto text-2xl font-black animate-ping">
              {countdown}
            </div>

            <div>
              <span className="text-xs font-black uppercase tracking-widest text-rose-200 block">
                SOS Alert Initiated
              </span>
              <h2 className="text-2xl sm:text-3xl font-black text-white m-0 tracking-tight mt-1">
                Dispatching Alert in {countdown}s
              </h2>
              <p className="text-xs text-rose-100 mt-2 max-w-sm mx-auto">
                Caregivers will receive a critical alert with your location when the countdown reaches zero.
              </p>
            </div>

            <div className="flex flex-col sm:flex-row gap-3 justify-center pt-2">
              <button
                type="button"
                onClick={handleCancel}
                className="w-full sm:w-auto min-h-[50px] px-8 py-3.5 rounded-2xl bg-white hover:bg-rose-50 text-rose-700 font-black text-base shadow-lg transition-all flex items-center justify-center gap-2 cursor-pointer"
              >
                <X className="w-5 h-5" />
                CANCEL (False Alarm)
              </button>

              <button
                type="button"
                disabled={submitting}
                onClick={() => {
                  if (countdownTimerRef.current) clearInterval(countdownTimerRef.current)
                  triggerBackendSOS()
                }}
                className="w-full sm:w-auto min-h-[50px] px-6 py-3 rounded-2xl bg-rose-800 hover:bg-rose-900 text-white font-bold text-sm transition-all flex items-center justify-center gap-2 cursor-pointer"
              >
                <Check className="w-4 h-4" />
                Send Immediately
              </button>
            </div>

            <p className="text-[11px] text-rose-200/80 m-0">
              Not medical or emergency dispatch. Call 112/911 for life safety.
            </p>
          </motion.div>
        )}
      </AnimatePresence>

      {/* Sending / Retrying State */}
      <AnimatePresence>
        {(sosStatus === 'sending' || sosStatus === 'retrying') && (
          <motion.div
            initial={{ opacity: 0, scale: 0.96 }}
            animate={{ opacity: 1, scale: 1 }}
            exit={{ opacity: 0, scale: 0.96 }}
            className="bg-amber-50 border-2 border-amber-300 rounded-3xl p-6 shadow-lg space-y-4 text-center"
            role="status"
            aria-live="assertive"
          >
            <div className="flex items-center justify-center gap-3">
              <Loader2 className="w-7 h-7 text-rose-600 animate-spin" />
              <h3 className="text-xl font-black text-slate-900 m-0">
                {sosStatus === 'sending' ? 'Sending SOS Alert...' : 'Waiting to Reconnect & Send SOS'}
              </h3>
            </div>
            <p className="text-xs font-semibold text-slate-600 m-0">
              {errorMsg || 'Sending your emergency signal and live location to caregivers now.'}
            </p>
            <div className="flex flex-col sm:flex-row flex-wrap justify-center gap-3">
              {sosStatus === 'retrying' && (
                <>
                  <button
                    type="button"
                    onClick={triggerBackendSOS}
                    disabled={submitting}
                    className="min-h-[48px] px-6 py-3 rounded-2xl bg-rose-600 hover:bg-rose-700 text-white font-bold text-sm flex items-center justify-center gap-2 cursor-pointer"
                  >
                    <RefreshCw className="w-4 h-4" />
                    Retry Sending Now
                  </button>
                  <button
                    type="button"
                    data-testid="sos-sms-fallback-btn"
                    onClick={() => {
                      const coordsText =
                        currentCoords?.latitude != null && currentCoords?.longitude != null
                          ? `https://maps.google.com/?q=${currentCoords.latitude},${currentCoords.longitude}`
                          : 'Location unavailable'
                      const smsBody = `SOS ALERT from ${patientName} (SmartAssist offline fallback). Last location: ${coordsText}`
                      const target = emergencyPhone ? encodeURIComponent(emergencyPhone) : ''
                      window.location.href = `sms:${target}?body=${encodeURIComponent(smsBody)}`
                    }}
                    className="min-h-[48px] px-5 py-3 rounded-2xl bg-amber-600 hover:bg-amber-700 text-white font-bold text-sm flex items-center justify-center gap-2 cursor-pointer"
                  >
                    <MessageSquare className="w-4 h-4" />
                    Alert by SMS
                  </button>
                  {emergencyPhone && (
                    <button
                      type="button"
                      data-testid="sos-call-fallback-btn"
                      onClick={() => platform.openExternal.callNumber(emergencyPhone)}
                      className="min-h-[48px] px-5 py-3 rounded-2xl bg-teal-600 hover:bg-teal-700 text-white font-bold text-sm flex items-center justify-center gap-2 cursor-pointer"
                    >
                      <Phone className="w-4 h-4" />
                      Call Contact
                    </button>
                  )}
                </>
              )}
              <button
                type="button"
                onClick={() => {
                  if (retryTimerRef.current) clearTimeout(retryTimerRef.current)
                  try { localStorage.removeItem(PENDING_SOS_STORAGE_KEY) } catch (err) { console.debug(err) }
                  setSosStatus('idle')
                  setErrorMsg('')
                  setCancelSuccessMsg('Queued SOS cancelled.')
                }}
                className="min-h-[48px] px-6 py-3 rounded-2xl bg-white border border-slate-300 text-slate-700 font-bold text-sm cursor-pointer"
              >
                Cancel
              </button>
            </div>
          </motion.div>
        )}
      </AnimatePresence>

      {/* Active SOS State: Dispatched & Alerting Caregivers */}
      <AnimatePresence>
        {sosStatus === 'active' && (
          <motion.div
            initial={{ opacity: 0, y: 10 }}
            animate={{ opacity: 1, y: 0 }}
            exit={{ opacity: 0, y: 10 }}
            className="bg-rose-50 border-2 border-rose-300 rounded-3xl p-6 shadow-xl space-y-4"
          >
            <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
              <div className="flex items-center gap-4">
                <div className="w-14 h-14 rounded-2xl bg-rose-600 text-white flex items-center justify-center shrink-0 shadow-lg shadow-rose-600/30">
                  <AlertOctagon className="w-8 h-8 animate-pulse" />
                </div>
                <div>
                  <div className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full text-xs font-black bg-rose-600 text-white tracking-wide uppercase">
                    <span className="w-2 h-2 rounded-full bg-white animate-ping"></span>
                    ACTIVE SOS DISPATCHED
                  </div>
                  <h3 className="text-xl font-black text-slate-900 m-0 mt-1">
                    Caregivers Have Been Alerted
                  </h3>
                  <p className="text-xs text-slate-600 mt-1 max-w-md">
                    Stay where you are if safe. Your caregivers received a high-priority distress signal with your live location.
                  </p>
                </div>
              </div>

              {/* T7: 'I'm OK - cancel SOS' after dispatch works */}
              <div className="flex flex-col sm:items-end gap-2 shrink-0">
                <button
                  type="button"
                  disabled={submitting}
                  onClick={handleCancel}
                  className="w-full sm:w-auto px-6 py-3.5 rounded-2xl bg-slate-900 hover:bg-slate-800 text-white text-sm font-black shadow-md transition-all flex items-center justify-center gap-2 cursor-pointer hover:ring-2 hover:ring-slate-700"
                >
                  <HeartHandshake className="w-5 h-5 text-emerald-400" />
                  <span>I'm OK — Cancel SOS</span>
                </button>
              </div>
            </div>

            {errorMsg && (
              <p className="text-xs font-bold text-rose-600 m-0">{errorMsg}</p>
            )}

            <div className="pt-3 border-t border-rose-200/80 text-[11px] text-slate-500 flex items-center gap-1.5">
              <ShieldAlert className="w-4 h-4 text-rose-600 shrink-0" />
              <span>
                SmartAssist does not connect to 112/911. If this is a medical emergency, call 112/911 immediately.
              </span>
            </div>
          </motion.div>
        )}
      </AnimatePresence>
    </div>
  )
}
