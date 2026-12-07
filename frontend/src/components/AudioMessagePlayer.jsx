import React, { useCallback, useEffect, useRef, useState } from 'react'
import { AlertCircle, Loader2, Pause, Play, RefreshCw } from 'lucide-react'
import { apiFetchBlob } from '../lib/api'

const PLAYBACK_RATES = [1, 1.25, 1.5, 2]

// Cache Blob URLs by token+endpoint across renders with reference counting so mounted players reuse fetches
// while unmounted players cleanly revoke Object URLs without leaking memory.
const cachedAudioEntries = new Map()

export function clearAllCachedAudioUrls() {
  for (const entry of cachedAudioEntries.values()) {
    try {
      URL.revokeObjectURL(entry.url)
    } catch {
      // Ignore already-revoked object URLs during teardown
    }
  }
  cachedAudioEntries.clear()
}

function formatClockSeconds(seconds) {
  const safe = Number.isFinite(seconds) && seconds > 0 ? Math.floor(seconds) : 0
  const mins = Math.floor(safe / 60)
  const secs = safe % 60
  return `${mins}:${secs.toString().padStart(2, '0')}`
}

export default function AudioMessagePlayer({
  audioUrl,
  messageId,
  duration = 0,
  isListened = false,
  onListened,
  token,
  variant = 'light',
}) {
  const audioRef = useRef(null)
  const heldKeyRef = useRef(null)
  const hasReportedListenedRef = useRef(Boolean(isListened))
  const shouldAutoPlayRef = useRef(false)
  const playbackRateRef = useRef(1)

  const [blobUrl, setBlobUrl] = useState(null)
  const [loadingAudio, setLoadingAudio] = useState(false)
  const [loadError, setLoadError] = useState('')
  const [isPlaying, setIsPlaying] = useState(false)
  const [currentTime, setCurrentTime] = useState(0)
  const [totalDuration, setTotalDuration] = useState(Number(duration) || 0)
  const [rateIndex, setRateIndex] = useState(0)

  const playbackRate = PLAYBACK_RATES[rateIndex]
  playbackRateRef.current = playbackRate
  const cacheKey = audioUrl ? `${token || 'session'}::${audioUrl}` : null

  useEffect(() => {
    hasReportedListenedRef.current = Boolean(isListened)
  }, [isListened])

  useEffect(() => {
    setTotalDuration(Number(duration) || 0)
  }, [duration])

  const releaseHeldUrl = useCallback(() => {
    const key = heldKeyRef.current
    if (!key) return
    heldKeyRef.current = null
    const entry = cachedAudioEntries.get(key)
    if (!entry) return
    entry.refCount -= 1
    if (entry.refCount <= 0) {
      cachedAudioEntries.delete(key)
      try {
        URL.revokeObjectURL(entry.url)
      } catch {
        // Ignore already-revoked URL
      }
    }
  }, [])

  useEffect(() => {
    return () => {
      if (audioRef.current) {
        try {
          audioRef.current.pause()
        } catch {
          // Ignore pause errors on unmounted media element
        }
      }
      releaseHeldUrl()
    }
  }, [releaseHeldUrl, cacheKey])

  const notifyListenedOnce = useCallback(() => {
    if (!hasReportedListenedRef.current && onListened && messageId) {
      hasReportedListenedRef.current = true
      onListened(messageId)
    }
  }, [onListened, messageId])

  useEffect(() => {
    if (!blobUrl || !shouldAutoPlayRef.current || !audioRef.current) return
    shouldAutoPlayRef.current = false
    const el = audioRef.current
    el.playbackRate = playbackRateRef.current
    Promise.resolve(el.play())
      .then(() => {
        notifyListenedOnce()
      })
      .catch((err) => {
        if (err?.name !== 'AbortError') {
          setLoadError('Could not play audio')
          setIsPlaying(false)
        }
      })
  }, [blobUrl, notifyListenedOnce])

  const loadAndPlay = useCallback(async () => {
    if (!audioUrl) return
    setLoadingAudio(true)
    setLoadError('')

    let objectUrl = blobUrl
    try {
      if (!objectUrl) {
        const key = cacheKey
        let entry = key ? cachedAudioEntries.get(key) : null
        if (!entry) {
          const blob = await apiFetchBlob(audioUrl, { token })
          objectUrl = URL.createObjectURL(blob)
          entry = { url: objectUrl, refCount: 0 }
          if (key) {
            cachedAudioEntries.set(key, entry)
          }
        } else {
          objectUrl = entry.url
        }

        if (heldKeyRef.current !== key) {
          releaseHeldUrl()
          entry.refCount += 1
          heldKeyRef.current = key
        }
        shouldAutoPlayRef.current = true
        setBlobUrl(objectUrl)
      } else if (audioRef.current) {
        audioRef.current.playbackRate = playbackRateRef.current
        await audioRef.current.play()
        notifyListenedOnce()
      }
    } catch {
      setLoadError('Could not load audio')
      setIsPlaying(false)
    } finally {
      setLoadingAudio(false)
    }
  }, [audioUrl, blobUrl, cacheKey, notifyListenedOnce, releaseHeldUrl, token])

  const togglePlay = async () => {
    if (loadingAudio) return
    const el = audioRef.current
    if (!el) return

    if (isPlaying) {
      el.pause()
      return
    }

    if (blobUrl) {
      setLoadError('')
      el.playbackRate = playbackRate
      try {
        await el.play()
        notifyListenedOnce()
      } catch (err) {
        if (err?.name !== 'AbortError') {
          setLoadError('Could not play audio')
          setIsPlaying(false)
        }
      }
      return
    }

    await loadAndPlay()
  }

  const cycleRate = () => {
    const nextIdx = (rateIndex + 1) % PLAYBACK_RATES.length
    setRateIndex(nextIdx)
    if (audioRef.current) {
      audioRef.current.playbackRate = PLAYBACK_RATES[nextIdx]
    }
  }

  const handleSeek = (e) => {
    const target = Number(e.target.value)
    if (audioRef.current && Number.isFinite(target)) {
      audioRef.current.currentTime = target
      setCurrentTime(target)
    }
  }

  const maxDuration =
    Number.isFinite(audioRef.current?.duration) && audioRef.current.duration > 0
      ? audioRef.current.duration
      : totalDuration || 1

  const isDarkBubble = variant === 'dark'

  return (
    <div
      className={`flex flex-col gap-2 p-3 rounded-2xl border shadow-xs ${
        isDarkBubble
          ? 'bg-white/15 border-white/25 text-white'
          : 'bg-white/90 border-slate-200/80 text-slate-800'
      }`}
    >
      <audio
        ref={audioRef}
        src={blobUrl || undefined}
        onPlay={() => setIsPlaying(true)}
        onPause={() => setIsPlaying(false)}
        onLoadedMetadata={(e) => {
          if (Number.isFinite(e.currentTarget.duration) && e.currentTarget.duration > 0) {
            setTotalDuration(e.currentTarget.duration)
          }
        }}
        onTimeUpdate={(e) => setCurrentTime(e.currentTarget.currentTime)}
        onEnded={() => {
          setIsPlaying(false)
          setCurrentTime(0)
        }}
        preload="none"
      />

      <div className="flex items-center gap-3">
        <button
          type="button"
          onClick={togglePlay}
          disabled={loadingAudio}
          data-testid="audio-play-pause-btn"
          aria-label={isPlaying ? 'Pause voice message' : 'Play voice message'}
          className={`w-11 h-11 min-w-[44px] min-h-[44px] rounded-xl flex items-center justify-center shrink-0 shadow-sm transition-all cursor-pointer disabled:opacity-60 ${
            isDarkBubble
              ? 'bg-white text-teal-700 hover:bg-teal-50'
              : 'bg-teal-600 hover:bg-teal-700 text-white'
          }`}
        >
          {loadingAudio ? (
            <Loader2 className="w-5 h-5 animate-spin" />
          ) : isPlaying ? (
            <Pause className="w-5 h-5 fill-current" />
          ) : (
            <Play className="w-5 h-5 fill-current ml-0.5" />
          )}
        </button>

        <div className="flex-1 min-w-0 flex flex-col gap-1">
          <input
            type="range"
            min="0"
            max={maxDuration}
            step="0.1"
            value={Math.min(currentTime, maxDuration)}
            onChange={handleSeek}
            aria-label="Seek voice message"
            className={`w-full h-2 rounded-lg appearance-none cursor-pointer ${
              isDarkBubble ? 'accent-white bg-white/30' : 'accent-teal-600 bg-slate-200'
            }`}
          />
          <div
            className={`flex items-center justify-between text-[11px] font-semibold tabular-nums ${
              isDarkBubble ? 'text-teal-50' : 'text-slate-500'
            }`}
          >
            <span>{formatClockSeconds(currentTime)}</span>
            <span>{formatClockSeconds(totalDuration)}</span>
          </div>
        </div>

        <button
          type="button"
          onClick={cycleRate}
          data-testid="audio-speed-btn"
          aria-label={`Playback speed ${playbackRate}x`}
          className={`px-2.5 py-1.5 min-h-[36px] rounded-lg text-xs font-bold shrink-0 transition-colors cursor-pointer ${
            isDarkBubble
              ? 'bg-white/20 hover:bg-white/30 text-white'
              : 'bg-slate-100 hover:bg-slate-200 text-slate-700'
          }`}
        >
          {playbackRate}x
        </button>
      </div>

      {loadError && (
        <div
          role="alert"
          className="flex items-center justify-between gap-2 px-2.5 py-1.5 rounded-xl bg-rose-50 border border-rose-200 text-rose-700 text-xs font-semibold"
        >
          <span className="flex items-center gap-1.5">
            <AlertCircle className="w-3.5 h-3.5 shrink-0" />
            {loadError}
          </span>
          <button
            type="button"
            onClick={loadAndPlay}
            className="inline-flex items-center gap-1 px-2 py-1 rounded-lg bg-rose-600 hover:bg-rose-700 text-white font-bold cursor-pointer"
          >
            <RefreshCw className="w-3 h-3" />
            Retry
          </button>
        </div>
      )}
    </div>
  )
}
