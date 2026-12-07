import { useState, useMemo } from 'react';
import {
  Check,
  CheckCheck,
  ChevronUp,
  Clock,
  RefreshCw,
  Trash2,
  Volume2,
  XCircle,
} from 'lucide-react';
import AudioMessagePlayer from './AudioMessagePlayer';
import { formatDayLabel, formatLocalTime, formatRelativeTime } from '../lib/format';
import { formatRecordingDuration } from '../lib/voiceRecorder';

/**
 * Shared chronological conversation thread for Caregiver <-> Patient voice and text notes.
 * Displays day dividers, unread separators, listened receipts, cross-platform AudioMessagePlayer,
 * optional TTS playback for patient view, offline queued notes, and own-message soft-delete.
 */
export default function VoiceChatThread({
  messages = [],
  ownRole = 'CAREGIVER',
  authToken = null,
  loading = false,
  error = '',
  hasMore = false,
  loadingMore = false,
  queuedNotes = [],
  speakingMessageId = null,
  maxHeightClass = 'max-h-[420px]',
  emptyTitle = 'No voice messages yet.',
  emptySubtitle = 'Send a voice or text message to start the conversation.',
  onLoadOlder,
  onRetry,
  onMarkListened,
  onSpeakText,
  onDeleteMessage,
  onFlushQueue,
  onDiscardQueued,
}) {
  const [confirmDeleteId, setConfirmDeleteId] = useState(null);
  const [deletingId, setDeletingId] = useState(null);

  const sortedMessages = useMemo(() => {
    return [...messages].sort((a, b) => {
      const diff = new Date(a.created_at) - new Date(b.created_at);
      return diff !== 0 ? diff : String(a.id).localeCompare(String(b.id));
    });
  }, [messages]);

  const firstUnreadIncomingId = useMemo(() => {
    const incomingRole = ownRole === 'PATIENT' ? 'CAREGIVER' : 'PATIENT';
    const match = sortedMessages.find(
      (m) => m.sender_role === incomingRole && !m.read_at && m.status !== 'LISTENED',
    );
    return match ? match.id : null;
  }, [sortedMessages, ownRole]);

  const handleConfirmDelete = async (messageId) => {
    if (!onDeleteMessage || deletingId) return;
    setDeletingId(messageId);
    try {
      await onDeleteMessage(messageId);
      setConfirmDeleteId(null);
    } finally {
      setDeletingId(null);
    }
  };

  if (loading && sortedMessages.length === 0) {
    return (
      <div className="p-8 text-center text-slate-400 text-xs bg-slate-50 rounded-2xl border border-slate-200">
        Loading voice messages...
      </div>
    );
  }

  return (
    <div className="space-y-3">
      {error && (
        <div
          role="alert"
          className="p-3 rounded-2xl bg-rose-50 border border-rose-200 text-rose-700 text-xs font-semibold flex items-center justify-between gap-2"
        >
          <span>{error}</span>
          {onRetry && (
            <button
              type="button"
              onClick={onRetry}
              className="px-3 py-1.5 rounded-lg bg-rose-600 hover:bg-rose-700 text-white font-bold cursor-pointer inline-flex items-center gap-1 shrink-0"
            >
              <RefreshCw className="w-3 h-3" />
              Retry
            </button>
          )}
        </div>
      )}

      {hasMore && onLoadOlder && (
        <div className="flex justify-center">
          <button
            type="button"
            onClick={onLoadOlder}
            disabled={loadingMore}
            className="inline-flex items-center gap-1.5 px-4 py-2 min-h-[40px] rounded-xl bg-white hover:bg-slate-50 border border-slate-200 text-xs font-bold text-slate-700 shadow-xs cursor-pointer disabled:opacity-50"
          >
            <ChevronUp className="w-3.5 h-3.5" />
            <span>{loadingMore ? 'Loading older...' : 'Load older messages'}</span>
          </button>
        </div>
      )}

      {sortedMessages.length === 0 && queuedNotes.length === 0 ? (
        <div className="p-8 text-center text-slate-500 text-xs bg-slate-50 rounded-2xl border border-slate-200 space-y-1">
          <p className="font-bold text-slate-700 m-0">{emptyTitle}</p>
          <p className="text-slate-400 m-0">{emptySubtitle}</p>
        </div>
      ) : (
        <div className={`space-y-3 ${maxHeightClass} overflow-y-auto pr-1`}>
          {sortedMessages.map((msg, idx) => {
            const isOwn = msg.sender_role === ownRole;
            const isIncomingPatientNote = msg.sender_role === 'PATIENT' && ownRole === 'CAREGIVER';
            const isIncomingCaregiverNote = msg.sender_role === 'CAREGIVER' && ownRole === 'PATIENT';
            const isListened = msg.status === 'LISTENED';
            const isRead = Boolean(msg.read_at) || isListened;
            const dayLabel = formatDayLabel(msg.created_at);
            const prevDayLabel = idx > 0 ? formatDayLabel(sortedMessages[idx - 1].created_at) : null;
            const showDayDivider = Boolean(dayLabel && dayLabel !== prevDayLabel);
            const showUnreadDivider = firstUnreadIncomingId && msg.id === firstUnreadIncomingId;
            const senderHeading = isIncomingPatientNote
              ? 'Patient Voice Note'
              : isOwn
                ? ownRole === 'PATIENT'
                  ? 'Your Voice Note'
                  : `${msg.sender_name || 'Caregiver'} (You)`
                : msg.sender_name || (msg.sender_role === 'PATIENT' ? 'Patient' : 'Caretaker');

            return (
              <div key={msg.id} className="space-y-2">
                {showDayDivider && (
                  <div className="flex items-center gap-2 py-1" aria-label={`Messages from ${dayLabel}`}>
                    <div className="flex-1 h-px bg-slate-200" />
                    <span className="px-2.5 py-0.5 rounded-full bg-slate-100 text-[11px] font-bold text-slate-500 border border-slate-200">
                      {dayLabel}
                    </span>
                    <div className="flex-1 h-px bg-slate-200" />
                  </div>
                )}

                {showUnreadDivider && (
                  <div className="flex items-center gap-2 py-0.5" data-testid="voice-unread-divider">
                    <div className="flex-1 h-px bg-teal-300" />
                    <span className="px-2.5 py-0.5 rounded-full bg-teal-50 text-[10px] font-black uppercase tracking-wider text-teal-700 border border-teal-200">
                      New messages
                    </span>
                    <div className="flex-1 h-px bg-teal-300" />
                  </div>
                )}

                <div
                  data-testid={ownRole === 'PATIENT' ? `patient-thread-msg-${msg.id}` : `voice-msg-${msg.id}`}
                  className={`flex flex-col ${isOwn ? 'items-end' : 'items-start'}`}
                >
                  <div
                    className={`w-full max-w-[92%] sm:max-w-[85%] rounded-2xl p-3.5 border shadow-xs space-y-2.5 ${
                      isOwn
                        ? 'bg-teal-600 border-teal-700 text-white'
                        : 'bg-white border-slate-200 text-slate-900'
                    }`}
                  >
                    <div className="flex items-center justify-between gap-2 text-xs">
                      <span className={`font-extrabold ${isOwn ? 'text-teal-50' : 'text-teal-800'}`}>
                        {senderHeading}
                      </span>
                      <div className="flex items-center gap-2">
                        <span
                          title={formatLocalTime(msg.created_at)}
                          className={`text-[11px] font-medium ${isOwn ? 'text-teal-100' : 'text-slate-500'}`}
                        >
                          {formatRelativeTime(msg.created_at)}
                        </span>
                        {isOwn && onDeleteMessage && confirmDeleteId !== msg.id && (
                          <button
                            type="button"
                            onClick={() => setConfirmDeleteId(msg.id)}
                            aria-label="Delete message"
                            data-testid={`delete-voice-msg-${msg.id}`}
                            className={`p-1.5 rounded-lg transition-colors cursor-pointer ${
                              isOwn
                                ? 'text-teal-100 hover:text-white hover:bg-teal-700'
                                : 'text-slate-400 hover:text-rose-600 hover:bg-rose-50'
                            }`}
                          >
                            <Trash2 className="w-3.5 h-3.5" />
                          </button>
                        )}
                      </div>
                    </div>

                    {confirmDeleteId === msg.id && (
                      <div className="p-2.5 rounded-xl bg-white/95 text-slate-800 border border-rose-200 flex items-center justify-between gap-2 text-xs">
                        <span className="font-semibold">Delete this message?</span>
                        <div className="flex items-center gap-1.5 shrink-0">
                          <button
                            type="button"
                            onClick={() => setConfirmDeleteId(null)}
                            className="px-2.5 py-1 rounded-lg bg-slate-100 hover:bg-slate-200 text-slate-700 font-bold cursor-pointer"
                          >
                            Cancel
                          </button>
                          <button
                            type="button"
                            disabled={deletingId === msg.id}
                            onClick={() => handleConfirmDelete(msg.id)}
                            data-testid={`confirm-delete-voice-msg-${msg.id}`}
                            className="px-2.5 py-1 rounded-lg bg-rose-600 hover:bg-rose-700 text-white font-bold cursor-pointer disabled:opacity-50"
                          >
                            {deletingId === msg.id ? 'Deleting...' : 'Delete'}
                          </button>
                        </div>
                      </div>
                    )}

                    {msg.audio_url && (
                      <AudioMessagePlayer
                        audioUrl={msg.audio_url}
                        messageId={msg.id}
                        duration={msg.duration_seconds}
                        isListened={isListened}
                        onListened={!isOwn ? onMarkListened : undefined}
                        token={authToken}
                        variant={isOwn ? 'dark' : 'light'}
                      />
                    )}

                    {msg.text_content && (
                      <div className="space-y-2">
                        <p className={`text-sm sm:text-base font-semibold leading-snug m-0 ${isOwn ? 'text-white' : 'text-slate-800'}`}>
                          &ldquo;{msg.text_content}&rdquo;
                        </p>
                        {isIncomingCaregiverNote && onSpeakText && (
                          <button
                            type="button"
                            onClick={() => onSpeakText(msg)}
                            data-testid="speak-caretaker-btn"
                            className="w-full min-h-[48px] py-2.5 px-4 rounded-2xl bg-teal-600 hover:bg-teal-700 text-white font-extrabold text-sm shadow-sm flex items-center justify-center gap-2 transition-all cursor-pointer"
                          >
                            <Volume2 className="w-5 h-5" />
                            <span>{speakingMessageId === msg.id ? 'Speaking...' : 'Listen to Message'}</span>
                          </button>
                        )}
                      </div>
                    )}

                    <div
                      className={`flex items-center justify-between text-[11px] pt-1 border-t ${
                        isOwn ? 'border-white/20 text-teal-50' : 'border-slate-100 text-slate-500'
                      }`}
                    >
                      <span>{formatLocalTime(msg.created_at)}</span>
                      <span
                        aria-label={isListened ? 'Message listened' : isRead ? 'Message read' : 'Message delivered'}
                        className="inline-flex items-center gap-1 font-bold"
                      >
                        {isListened ? (
                          <>
                            <CheckCheck className="w-3.5 h-3.5" />
                            <span>Listened</span>
                          </>
                        ) : isRead ? (
                          <>
                            <CheckCheck className="w-3.5 h-3.5 opacity-80" />
                            <span>Read</span>
                          </>
                        ) : (
                          <>
                            <Check className="w-3.5 h-3.5" />
                            <span>{isOwn ? 'Sent' : 'Unread'}</span>
                          </>
                        )}
                      </span>
                    </div>
                  </div>
                </div>
              </div>
            );
          })}

          {queuedNotes.map((item) => (
            <div key={item.id} className="flex flex-col items-end" data-testid={`queued-voice-${item.id}`}>
              <div className="w-full max-w-[90%] rounded-2xl p-3 bg-amber-50 border border-amber-200 text-amber-900 space-y-2">
                <div className="flex items-center justify-between gap-2 text-xs">
                  <span className="inline-flex items-center gap-1.5 font-extrabold">
                    <Clock className="w-3.5 h-3.5 text-amber-600" />
                    Queued offline ({formatRecordingDuration(item.duration_seconds)})
                  </span>
                  <div className="flex items-center gap-1.5">
                    {onFlushQueue && (
                      <button
                        type="button"
                        onClick={onFlushQueue}
                        className="px-2 py-1 rounded-lg bg-amber-600 hover:bg-amber-700 text-white font-bold text-[11px] cursor-pointer"
                      >
                        Retry
                      </button>
                    )}
                    {onDiscardQueued && (
                      <button
                        type="button"
                        onClick={() => onDiscardQueued(item.id)}
                        aria-label="Discard queued message"
                        className="p-1 text-amber-700 hover:text-rose-700 cursor-pointer"
                      >
                        <XCircle className="w-4 h-4" />
                      </button>
                    )}
                  </div>
                </div>
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
