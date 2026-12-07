import React, { useState, useEffect, useRef, useCallback } from 'react'
import {
  Mic,
  Square,
  Send,
  Volume2,
  Trash2,
  Type,
  RefreshCw,
} from 'lucide-react'
import { apiFetch } from '../lib/api'
import { platform } from '../platform'
import { formatRecordingDuration, getAudioExtension } from '../lib/voiceRecorder'
import {
  discardQueuedVoiceNote,
  enqueueOfflineVoiceNote,
  flushOfflineVoiceQueue,
  initVoiceOfflineQueue,
  subscribeVoiceOfflineQueue,
} from '../lib/voiceOfflineQueue'
import VoiceChatThread from './VoiceChatThread'

export default function VoiceMessagesPanel({ patientId, authToken, incomingEvent = null, onUnreadChange = null }) {
  const [messages, setMessages] = useState([])
  const [unreadCount, setUnreadCount] = useState(0)
  const [hasMore, setHasMore] = useState(false)
  const [nextBeforeId, setNextBeforeId] = useState(null)
  const [loadingOlder, setLoadingOlder] = useState(false)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')
  const [queuedNotes, setQueuedNotes] = useState([])

  // Input mode: 'voice' or 'text'
  const [replyMode, setReplyMode] = useState('voice')
  const [textContent, setTextContent] = useState('')
  const [sendingText, setSendingText] = useState(false)

  // Voice recording state
  const [isRecording, setIsRecording] = useState(false)
  const [recordingSeconds, setRecordingSeconds] = useState(0)
  const [audioBlob, setAudioBlob] = useState(null)
  const [audioPreviewUrl, setAudioPreviewUrl] = useState(null)
  const [recordedMimeType, setRecordedMimeType] = useState('audio/webm')
  const [sendingVoice, setSendingVoice] = useState(false)
  const [micPermission, setMicPermission] = useState({ state: 'granted', reason: '' })

  const timerRef = useRef(null)
  const nextBeforeIdRef = useRef(null)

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

  const sortChronological = (list) => {
    return [...list].sort((a, b) => {
      const timeDiff = new Date(a.created_at) - new Date(b.created_at)
      if (timeDiff !== 0) return timeDiff
      return String(a.id).localeCompare(String(b.id))
    })
  }

  useEffect(() => {
    if (!authToken) return
    initVoiceOfflineQueue()
    const targetPrefix = `/api/patients/${patientId}/voice-messages`
    const unsub = subscribeVoiceOfflineQueue((items) => {
      setQueuedNotes(items.filter((i) => i.endpoint === targetPrefix))
    })
    return unsub
  }, [authToken, patientId])

  const fetchMessages = useCallback(async () => {
    if (!patientId || !authToken) return
    setLoading(true)
    setError('')
    try {
      const data = await apiFetch(`/api/patients/${patientId}/voice-messages?limit=30`, {
        token: authToken,
        allowOfflineCache: false,
      })
      const rawItems = Array.isArray(data) ? data : Array.isArray(data?.items) ? data.items : []
      const chronological = sortChronological(rawItems)
      setMessages((prev) => {
        const latestIds = new Set(chronological.map((m) => m.id))
        const preservedOlder = prev.filter((m) => !latestIds.has(m.id))
        return sortChronological([...preservedOlder, ...chronological])
      })
      if (!Array.isArray(data)) {
        const nextUnread = Number(data?.unread_count || 0)
        setUnreadCount(nextUnread)
        if (typeof onUnreadChange === 'function') onUnreadChange(nextUnread)
        if (nextBeforeIdRef.current === null) {
          setHasMore(Boolean(data?.has_more))
          const cursor = data?.next_before_id || null
          nextBeforeIdRef.current = cursor
          setNextBeforeId(cursor)
        }
      }
      // N1-B: Server-driven read receipt for visible incoming messages
      const unreadIncomingIds = chronological
        .filter((m) => m.sender_role === 'PATIENT' && !m.read_at)
        .map((m) => m.id)
      if (unreadIncomingIds.length > 0) {
        apiFetch(`/api/patients/${patientId}/voice-messages/read`, {
          method: 'POST',
          token: authToken,
          body: { message_ids: unreadIncomingIds },
        })
          .then((readRes) => {
            const nowIso = new Date().toISOString()
            setMessages((prev) =>
              prev.map((m) => (unreadIncomingIds.includes(m.id) ? { ...m, read_at: m.read_at || nowIso } : m)),
            )
            const rem = Number(readRes?.unread_count ?? 0)
            setUnreadCount(rem)
            if (typeof onUnreadChange === 'function') onUnreadChange(rem)
          })
          .catch((err) => {
            console.warn('Could not sync voice read state:', err?.message)
          })
      }
    } catch (err) {
      setError(err.message || 'Could not load voice messages.')
    } finally {
      setLoading(false)
    }
  }, [patientId, authToken, onUnreadChange])

  const loadOlderMessages = async () => {
    if (!patientId || !authToken || !hasMore || !nextBeforeId || loadingOlder) return
    setLoadingOlder(true)
    setError('')
    try {
      const data = await apiFetch(
        `/api/patients/${patientId}/voice-messages?limit=30&before_id=${encodeURIComponent(nextBeforeId)}`,
        { token: authToken, allowOfflineCache: false },
      )
      const olderItems = Array.isArray(data) ? data : Array.isArray(data?.items) ? data.items : []
      setMessages((prev) => {
        const existingIds = new Set(prev.map((m) => m.id))
        const uniqueOlder = olderItems.filter((m) => !existingIds.has(m.id))
        return sortChronological([...uniqueOlder, ...prev])
      })
      setHasMore(Boolean(data?.has_more))
      const cursor = data?.next_before_id || null
      nextBeforeIdRef.current = cursor
      setNextBeforeId(cursor)
    } catch (err) {
      setError(err.message || 'Could not load older voice messages.')
    } finally {
      setLoadingOlder(false)
    }
  }

  useEffect(() => {
    setMessages([])
    setHasMore(false)
    setNextBeforeId(null)
    nextBeforeIdRef.current = null
  }, [patientId])

  useEffect(() => {
    fetchMessages()
    const interval = setInterval(fetchMessages, 10000)
    return () => clearInterval(interval)
  }, [fetchMessages])

  useEffect(() => {
    if (!incomingEvent) return
    if (incomingEvent.action === 'deleted' && incomingEvent.message_id) {
      setMessages((prev) => prev.filter((m) => m.id !== incomingEvent.message_id))
      fetchMessages()
    } else if (incomingEvent.action === 'listened' && incomingEvent.message_id) {
      setMessages((prev) =>
        prev.map((m) =>
          m.id === incomingEvent.message_id ? { ...m, status: 'LISTENED', listened_at: new Date().toISOString() } : m,
        ),
      )
    } else {
      fetchMessages()
    }
  }, [incomingEvent, fetchMessages])

  const stopRecording = useCallback(async () => {
    if (timerRef.current) {
      clearInterval(timerRef.current)
      timerRef.current = null
    }
    setIsRecording(false)
    try {
      const result = await platform.voiceRecorder.stopRecording()
      if (result?.blob) {
        const mimeType = result.mimeType || 'audio/aac'
        setRecordedMimeType(mimeType)
        setAudioBlob(result.blob)
        setAudioPreviewUrl(URL.createObjectURL(result.blob))
      }
    } catch (err) {
      setError(err?.message || 'Could not stop microphone recording.')
    }
  }, [])

  const startRecording = async () => {
    setError('')
    setAudioBlob(null)
    if (audioPreviewUrl) {
      URL.revokeObjectURL(audioPreviewUrl)
    }
    setAudioPreviewUrl(null)

    try {
      await platform.voiceRecorder.startRecording()
      setMicPermission({ state: 'granted', reason: '' })
      setIsRecording(true)
      setRecordingSeconds(0)

      timerRef.current = setInterval(() => {
        setRecordingSeconds((prev) => {
          if (prev >= 59) {
            stopRecording()
            return 60
          }
          return prev + 1
        })
      }, 1000)
    } catch (err) {
      console.warn('Voice recording failed to start:', err?.message || err)
      await refreshMicPermission()
      const msg = String(err?.message || '')
      const isRawJsError =
        err instanceof TypeError ||
        err instanceof ReferenceError ||
        err instanceof SyntaxError ||
        err instanceof RangeError ||
        /Cannot read properties of|is not a function|is not defined|undefined is not/i.test(msg)
      setError(!isRawJsError && msg ? msg : 'Could not start voice recording. Please try again.')
    }
  }

  const discardRecording = async () => {
    if (isRecording) {
      await stopRecording()
    }
    if (audioPreviewUrl) {
      URL.revokeObjectURL(audioPreviewUrl)
    }
    setAudioBlob(null)
    setAudioPreviewUrl(null)
    setRecordingSeconds(0)
  }

  const handleSendVoiceReply = async () => {
    if (!audioBlob || sendingVoice) return
    setSendingVoice(true)
    setError('')
    const endpoint = `/api/patients/${patientId}/voice-messages`
    try {
      const formData = new FormData()
      const ext = getAudioExtension(recordedMimeType)
      formData.append('audio_file', audioBlob, `reply.${ext}`)
      formData.append('duration_seconds', String(recordingSeconds || 1.0))

      await apiFetch(endpoint, {
        method: 'POST',
        token: authToken,
        body: formData,
      })

      discardRecording()
      await fetchMessages()
    } catch (err) {
      if (!err?.status || err.status >= 500) {
        await enqueueOfflineVoiceNote({
          endpoint,
          token: authToken,
          audioBlob,
          durationSeconds: recordingSeconds || 1.0,
          mimeType: recordedMimeType,
        })
        discardRecording()
        setError('Offline: voice note queued and will send automatically once reconnected.')
      } else {
        setError(err.message || 'Could not send voice note.')
      }
    } finally {
      setSendingVoice(false)
    }
  }

  const handleSendTextNote = async (e) => {
    e.preventDefault()
    if (!textContent.trim() || sendingText) return
    setSendingText(true)
    setError('')
    try {
      const formData = new FormData()
      formData.append('text_content', textContent.trim())

      await apiFetch(`/api/patients/${patientId}/voice-messages`, {
        method: 'POST',
        token: authToken,
        body: formData,
      })

      setTextContent('')
      await fetchMessages()
    } catch (err) {
      setError(err.message || 'Could not send text message.')
    } finally {
      setSendingText(false)
    }
  }

  const handleTestVoiceSpeech = () => {
    if (!textContent.trim()) return
    if ('speechSynthesis' in window && typeof SpeechSynthesisUtterance !== 'undefined') {
      window.speechSynthesis.cancel()
      const utterance = new SpeechSynthesisUtterance(textContent.trim())
      utterance.rate = 0.9
      window.speechSynthesis.speak(utterance)
    }
  }

  const handleMarkListened = async (messageId) => {
    try {
      await apiFetch(`/api/patients/${patientId}/voice-messages/${messageId}/listened`, {
        method: 'POST',
        token: authToken,
      })
      setMessages((prev) =>
        prev.map((m) =>
          m.id === messageId ? { ...m, status: 'LISTENED', listened_at: new Date().toISOString() } : m,
        ),
      )
      setUnreadCount((c) => {
        const next = Math.max(0, c - 1)
        if (typeof onUnreadChange === 'function') onUnreadChange(next)
        return next
      })
    } catch (err) {
      console.error('Failed marking message listened:', err)
    }
  }

  const handleDeleteMessage = async (messageId) => {
    setError('')
    try {
      await apiFetch(`/api/patients/${patientId}/voice-messages/${messageId}`, {
        method: 'DELETE',
        token: authToken,
      })
      setMessages((prev) => prev.filter((m) => m.id !== messageId))
    } catch (err) {
      setError(err.message || 'Could not delete message.')
    }
  }

  return (
    <div className="space-y-5" data-testid="voice-messages-panel">
      {/* Header */}
      <div className="flex items-center justify-between gap-2">
        <div>
          <h2 className="text-base font-extrabold text-slate-900 m-0 flex items-center gap-2">
            <Volume2 className="w-5 h-5 text-teal-600" />
            <span>Reassuring Voice Messages</span>
            {unreadCount > 0 && (
              <span className="px-2 py-0.5 rounded-full bg-teal-600 text-white text-[11px] font-bold">
                {unreadCount} New
              </span>
            )}
          </h2>
          <p className="text-xs text-slate-500 mt-0.5 m-0">
            Listen to notes recorded by the patient or send a comforting voice / speech reply.
          </p>
        </div>
        <button
          type="button"
          onClick={fetchMessages}
          className="p-2 min-h-[40px] min-w-[40px] rounded-xl text-slate-500 hover:text-slate-900 hover:bg-slate-100 transition-colors cursor-pointer flex items-center justify-center"
          title="Refresh messages"
          aria-label="Refresh voice messages"
        >
          <RefreshCw className={`w-4 h-4 ${loading ? 'animate-spin' : ''}`} />
        </button>
      </div>

      {/* Conversation Thread */}
      <div className="bg-slate-50/70 rounded-3xl p-4 md:p-5 border border-slate-200/80">
        <VoiceChatThread
          messages={messages}
          ownRole="CAREGIVER"
          authToken={authToken}
          loading={loading}
          error={error}
          hasMore={hasMore}
          loadingMore={loadingOlder}
          queuedNotes={queuedNotes}
          emptyTitle="No voice messages yet"
          emptySubtitle="You can record a short reassuring note below, or wait for the patient to tap Talk to Caretaker."
          onLoadOlder={loadOlderMessages}
          onRetry={fetchMessages}
          onMarkListened={handleMarkListened}
          onDeleteMessage={handleDeleteMessage}
          onFlushQueue={async () => {
            await flushOfflineVoiceQueue(authToken, () => fetchMessages())
          }}
          onDiscardQueued={(id) => discardQueuedVoiceNote(id)}
        />
      </div>

      {/* Composer Section */}
      <div className="bg-white rounded-3xl p-5 border border-slate-200 shadow-xs space-y-4">
        {/* Toggle Voice vs Text */}
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-100 pb-3">
          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={() => setReplyMode('voice')}
              data-testid="mode-voice-btn"
              className={`px-3.5 py-2 min-h-[40px] rounded-xl text-xs font-bold flex items-center gap-1.5 transition-all cursor-pointer ${
                replyMode === 'voice'
                  ? 'bg-teal-600 text-white shadow-xs'
                  : 'bg-slate-100 text-slate-600 hover:bg-slate-200'
              }`}
            >
              <Mic className="w-3.5 h-3.5" /> Voice Note
            </button>
            <button
              type="button"
              onClick={() => setReplyMode('text')}
              data-testid="mode-text-btn"
              className={`px-3.5 py-2 min-h-[40px] rounded-xl text-xs font-bold flex items-center gap-1.5 transition-all cursor-pointer ${
                replyMode === 'text'
                  ? 'bg-teal-600 text-white shadow-xs'
                  : 'bg-slate-100 text-slate-600 hover:bg-slate-200'
              }`}
            >
              <Type className="w-3.5 h-3.5" /> Text-to-Speech Note
            </button>
          </div>
          <span className="text-[11px] text-slate-400">Max 60 seconds &bull; &le; 2MB</span>
        </div>

        {/* Voice Mode */}
        {replyMode === 'voice' ? (
          <div className="space-y-4">
            {micPermission.state !== 'granted' && !audioBlob && !isRecording && (
              <div
                data-testid="mic-permission-banner"
                className="p-3.5 rounded-2xl bg-amber-50 border border-amber-200 flex flex-col sm:flex-row sm:items-center justify-between gap-2.5 text-xs"
              >
                <span className="font-semibold text-amber-900">
                  {micPermission.reason || 'Microphone permission is needed to record voice notes.'}
                </span>
                {micPermission.state === 'permanently-denied' ? (
                  <button
                    type="button"
                    onClick={() => platform.voiceRecorder.openSettings()}
                    data-testid="mic-open-settings-btn"
                    className="px-3.5 py-2 min-h-[40px] rounded-xl bg-amber-600 hover:bg-amber-700 text-white font-bold cursor-pointer shrink-0"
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
                    data-testid="mic-allow-btn"
                    className="px-3.5 py-2 min-h-[40px] rounded-xl bg-teal-600 hover:bg-teal-700 text-white font-bold cursor-pointer shrink-0"
                  >
                    Allow Microphone
                  </button>
                ) : null}
              </div>
            )}
            {!audioBlob && !isRecording && (
              <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 p-4 bg-slate-50 rounded-2xl border border-slate-200">
                <div className="space-y-0.5">
                  <h4 className="text-xs font-bold text-slate-800 m-0">Record a warm voice reply</h4>
                  <p className="text-[11px] text-slate-500 m-0">
                    The patient will see a clear Listen button on their phone screen.
                  </p>
                </div>
                <button
                  type="button"
                  onClick={startRecording}
                  data-testid="start-record-btn"
                  className="px-5 py-2.5 min-h-[44px] rounded-2xl bg-teal-600 hover:bg-teal-700 text-white text-xs font-extrabold shadow-xs flex items-center justify-center gap-2 transition-all cursor-pointer"
                >
                  <Mic className="w-4 h-4" /> Start Recording
                </button>
              </div>
            )}

            {isRecording && (
              <div className="p-4 bg-teal-50 rounded-2xl border border-teal-200 flex items-center justify-between gap-3">
                <div className="flex items-center gap-3">
                  <span className="w-3.5 h-3.5 rounded-full bg-rose-500 animate-ping shrink-0" />
                  <div>
                    <div className="text-xs font-bold text-teal-900 flex items-center gap-1.5">
                      <span>Recording...</span>
                      <span className="font-mono text-rose-600 font-extrabold">
                        {formatRecordingDuration(recordingSeconds)}
                      </span>
                    </div>
                    <p className="text-[11px] text-teal-700 m-0">Speak in a calm and reassuring tone</p>
                  </div>
                </div>
                <button
                  type="button"
                  onClick={stopRecording}
                  data-testid="stop-record-btn"
                  className="px-4 py-2 min-h-[44px] rounded-xl bg-rose-600 hover:bg-rose-700 text-white text-xs font-bold flex items-center gap-1.5 shadow-xs transition-all cursor-pointer"
                >
                  <Square className="w-3.5 h-3.5 fill-current" /> Stop
                </button>
              </div>
            )}

            {audioPreviewUrl && !isRecording && (
              <div className="p-4 bg-slate-50 rounded-2xl border border-slate-200 space-y-3">
                <div className="flex items-center justify-between">
                  <span className="text-xs font-bold text-slate-700">Preview Voice Note</span>
                  <span className="text-xs font-mono text-slate-500">
                    {formatRecordingDuration(recordingSeconds)}
                  </span>
                </div>
                <audio controls src={audioPreviewUrl} className="w-full h-10" />
                <div className="flex items-center justify-end gap-2 pt-2">
                  <button
                    type="button"
                    onClick={discardRecording}
                    className="px-4 py-2 min-h-[40px] rounded-xl text-xs font-bold text-slate-600 hover:bg-slate-200 transition-colors flex items-center gap-1 cursor-pointer"
                  >
                    <Trash2 className="w-3.5 h-3.5" /> Discard
                  </button>
                  <button
                    type="button"
                    onClick={handleSendVoiceReply}
                    disabled={sendingVoice}
                    data-testid="send-voice-note-btn"
                    className="px-5 py-2 min-h-[40px] rounded-xl bg-teal-600 hover:bg-teal-700 text-white text-xs font-bold shadow-xs flex items-center gap-1.5 transition-colors cursor-pointer disabled:opacity-50"
                  >
                    <Send className="w-3.5 h-3.5" /> {sendingVoice ? 'Sending...' : 'Send to Patient'}
                  </button>
                </div>
              </div>
            )}
          </div>
        ) : (
          /* Text-to-Speech Mode */
          <form onSubmit={handleSendTextNote} className="space-y-3">
            <textarea
              value={textContent}
              onChange={(e) => setTextContent(e.target.value)}
              placeholder="Write a comforting message that the patient's phone will speak aloud clearly (e.g., Hi Mom, I'm coming over in 10 minutes, please stay on the sofa)."
              rows={3}
              maxLength={400}
              data-testid="speech-note-input"
              className="w-full p-3.5 rounded-2xl bg-slate-50 border border-slate-200 text-xs text-slate-800 placeholder:text-slate-400 focus:outline-hidden focus:border-teal-500 transition-colors"
            />
            <div className="flex flex-wrap items-center justify-between gap-2">
              <p className="text-[11px] text-slate-500 m-0">
                Patient&apos;s app will show a large &ldquo;Listen to Message&rdquo; button.
              </p>
              <div className="flex items-center gap-2">
                <button
                  type="button"
                  onClick={handleTestVoiceSpeech}
                  disabled={!textContent.trim()}
                  className="px-3 py-2 min-h-[40px] rounded-xl bg-slate-100 hover:bg-slate-200 text-slate-700 text-xs font-bold transition-colors flex items-center gap-1.5 cursor-pointer disabled:opacity-40"
                >
                  <Volume2 className="w-3.5 h-3.5" /> Test Voice
                </button>
                <button
                  type="submit"
                  disabled={!textContent.trim() || sendingText}
                  data-testid="send-speech-note-btn"
                  className="px-5 py-2 min-h-[40px] rounded-xl bg-teal-600 hover:bg-teal-700 text-white text-xs font-bold shadow-xs flex items-center gap-1.5 transition-colors cursor-pointer disabled:opacity-50"
                >
                  <Send className="w-3.5 h-3.5" /> {sendingText ? 'Sending...' : 'Send Note'}
                </button>
              </div>
            </div>
          </form>
        )}
      </div>
    </div>
  )
}
