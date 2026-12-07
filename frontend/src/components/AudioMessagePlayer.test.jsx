import { render, screen, fireEvent, waitFor } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import AudioMessagePlayer, { clearAllCachedAudioUrls } from './AudioMessagePlayer'
import * as apiModule from '../lib/api'

describe('AudioMessagePlayer Component (B1-C)', () => {
  let blobFetchMock
  let createObjectURLMock
  let revokeObjectURLMock

  beforeEach(() => {
    clearAllCachedAudioUrls()
    blobFetchMock = vi.spyOn(apiModule, 'apiFetchBlob').mockResolvedValue(
      new Blob([new Uint8Array([1, 2, 3])], { type: 'audio/webm' })
    )
    createObjectURLMock = vi.fn().mockReturnValue('blob:mock-audio-url-1')
    revokeObjectURLMock = vi.fn()
    vi.stubGlobal('URL', {
      ...globalThis.URL,
      createObjectURL: createObjectURLMock,
      revokeObjectURL: revokeObjectURLMock,
    })

    vi.spyOn(window.HTMLMediaElement.prototype, 'play').mockImplementation(function () {
      this.dispatchEvent(new Event('play'))
      return Promise.resolve()
    })
    vi.spyOn(window.HTMLMediaElement.prototype, 'pause').mockImplementation(function () {
      this.dispatchEvent(new Event('pause'))
    })
  })

  afterEach(() => {
    clearAllCachedAudioUrls()
    vi.restoreAllMocks()
    vi.unstubAllGlobals()
  })

  it('fetches audio through apiFetchBlob with auth token and creates a cached Blob URL instead of direct audio src', async () => {
    render(
      <AudioMessagePlayer
        audioUrl="/api/patients/p1/voice-messages/m1/audio"
        messageId="m1"
        duration={12}
        isListened={false}
        token="secret-jwt"
      />
    )

    // Never put raw API URL directly in <audio src> (would fail 401 without Authorization header)
    const audioEl = document.querySelector('audio')
    expect(audioEl.getAttribute('src')).toBeNull()

    const playBtn = screen.getByTestId('audio-play-pause-btn')
    fireEvent.click(playBtn)

    await waitFor(() => {
      expect(blobFetchMock).toHaveBeenCalledWith(
        '/api/patients/p1/voice-messages/m1/audio',
        expect.objectContaining({ token: 'secret-jwt' })
      )
    })

    expect(createObjectURLMock).toHaveBeenCalled()
    expect(audioEl.getAttribute('src')).toBe('blob:mock-audio-url-1')
  })

  it('calls onListened once playback starts and revokes object URL on unmount', async () => {
    const onListened = vi.fn()
    const { unmount } = render(
      <AudioMessagePlayer
        audioUrl="/api/patients/p1/voice-messages/m2/audio"
        messageId="m2"
        duration={8}
        isListened={false}
        onListened={onListened}
        token="secret-jwt"
      />
    )

    fireEvent.click(screen.getByTestId('audio-play-pause-btn'))
    await waitFor(() => {
      expect(onListened).toHaveBeenCalledWith('m2')
    })

    unmount()
    expect(revokeObjectURLMock).toHaveBeenCalledWith('blob:mock-audio-url-1')
  })

  it('shows "Could not load audio" with a working Retry button when fetch fails (e.g. 401 or offline)', async () => {
    blobFetchMock.mockRejectedValueOnce(new Error('Unauthorized'))
    render(
      <AudioMessagePlayer
        audioUrl="/api/patients/p1/voice-messages/m3/audio"
        messageId="m3"
        duration={5}
        isListened={false}
        token="secret-jwt"
      />
    )

    fireEvent.click(screen.getByTestId('audio-play-pause-btn'))

    await waitFor(() => {
      expect(screen.getByText(/Could not load audio/i)).toBeInTheDocument()
    })
    const retryBtn = screen.getByRole('button', { name: /Retry/i })
    expect(retryBtn).toBeInTheDocument()

    blobFetchMock.mockResolvedValueOnce(new Blob([new Uint8Array([4, 5])], { type: 'audio/webm' }))
    fireEvent.click(retryBtn)

    await waitFor(() => {
      expect(screen.queryByText(/Could not load audio/i)).not.toBeInTheDocument()
    })
  })
})
