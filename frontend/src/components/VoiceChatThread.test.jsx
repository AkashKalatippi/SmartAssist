import { render, screen, fireEvent, waitFor } from '@testing-library/react';
import { describe, it, expect, vi, beforeEach } from 'vitest';
import VoiceChatThread from './VoiceChatThread';
import { getAudioExtension, pickSupportedAudioMimeType } from '../lib/voiceRecorder';

vi.mock('../lib/api', () => ({
  apiFetch: vi.fn(),
  apiFetchBlob: vi.fn(() => Promise.resolve({ blob: new Blob(['abc'], { type: 'audio/webm' }), contentType: 'audio/webm' })),
}));

describe('VoiceRecorder & VoiceChatThread (B4)', () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it('picks a supported cross-platform MIME type and extension cleanly', () => {
    const safariLikeRecorder = {
      isTypeSupported: (mime) => mime === 'audio/mp4',
    };
    const chosen = pickSupportedAudioMimeType(safariLikeRecorder);
    expect(chosen).toBe('audio/mp4');
    expect(getAudioExtension(chosen)).toBe('m4a');
    expect(getAudioExtension('audio/ogg;codecs=opus')).toBe('ogg');
    expect(getAudioExtension('audio/webm')).toBe('webm');
  });

  it('renders day dividers, unread separator, listened ticks, and own-only delete confirmation', async () => {
    const onDelete = vi.fn().mockResolvedValue(undefined);
    const now = new Date();
    const yesterday = new Date(now.getTime() - 24 * 60 * 60 * 1000);

    const messages = [
      {
        id: 'm1',
        patient_id: 'p1',
        sender_role: 'CAREGIVER',
        sender_name: 'Alice',
        text_content: 'Good night yesterday',
        status: 'LISTENED',
        created_at: yesterday.toISOString(),
      },
      {
        id: 'm2',
        patient_id: 'p1',
        sender_role: 'PATIENT',
        sender_name: 'Bob',
        audio_url: '/api/patients/p1/voice-messages/m2/audio',
        duration_seconds: 5,
        status: 'SENT',
        created_at: now.toISOString(),
      },
    ];

    render(
      <VoiceChatThread
        messages={messages}
        ownRole="CAREGIVER"
        authToken="jwt-token"
        onDeleteMessage={onDelete}
      />,
    );

    expect(screen.getByLabelText('Messages from Yesterday')).toBeInTheDocument();
    expect(screen.getByLabelText('Messages from Today')).toBeInTheDocument();
    expect(screen.getByTestId('voice-unread-divider')).toBeInTheDocument();
    expect(screen.getByText('Listened')).toBeInTheDocument();

    // Only own CAREGIVER message shows delete button, NOT patient's incoming message
    expect(screen.getByTestId('delete-voice-msg-m1')).toBeInTheDocument();
    expect(screen.queryByTestId('delete-voice-msg-m2')).toBeNull();

    fireEvent.click(screen.getByTestId('delete-voice-msg-m1'));
    fireEvent.click(screen.getByTestId('confirm-delete-voice-msg-m1'));

    await waitFor(() => {
      expect(onDelete).toHaveBeenCalledWith('m1');
    });
  });

  it('displays offline queued voice notes with retry and discard buttons', () => {
    const onFlushQueue = vi.fn();
    const onDiscardQueued = vi.fn();

    render(
      <VoiceChatThread
        messages={[]}
        ownRole="PATIENT"
        queuedNotes={[{ id: 'q1', duration_seconds: 12 }]}
        onFlushQueue={onFlushQueue}
        onDiscardQueued={onDiscardQueued}
      />,
    );

    expect(screen.getByText(/Queued offline \(0:12\)/i)).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: /Retry/i }));
    expect(onFlushQueue).toHaveBeenCalledTimes(1);
    fireEvent.click(screen.getByRole('button', { name: /Discard queued message/i }));
    expect(onDiscardQueued).toHaveBeenCalledWith('q1');
  });
});
