import { type FormEvent, useEffect, useState } from 'react'
import { QUICK_PROMPTS } from '../mockData'
import type { ChatMessage, ToolCallRecord } from '../types'
import type { VoiceStatus } from '../voiceClient'
import { MarkdownMessage } from './MarkdownMessage'

interface VoicePanelProps {
  messages: ChatMessage[]
  toolCalls: ToolCallRecord[]
  isSending: boolean
  elapsedMs: number | null
  errorMessage: string | null
  voiceStatus: VoiceStatus
  liveTranscript: string | null
  readbackWarning: string | null
  voiceError: string | null
  onVoiceStart: () => void
  onVoiceStop: () => void
  onVoiceInterrupt: () => void
  onDismissVoiceError: () => void
  onRetryLastMessage?: () => void
  onSendMessage: (
    message: string,
    options?: { resetSession?: boolean; machineIdOverride?: string },
  ) => Promise<void>
}

export function VoicePanel({
  messages,
  toolCalls,
  isSending,
  elapsedMs,
  errorMessage,
  voiceStatus,
  liveTranscript,
  readbackWarning,
  voiceError,
  onVoiceStart,
  onVoiceStop,
  onVoiceInterrupt,
  onDismissVoiceError,
  onRetryLastMessage,
  onSendMessage,
}: VoicePanelProps) {
  const [draft, setDraft] = useState('')
  const [showTools, setShowTools] = useState(true)

  // Hold Space for push-to-talk when focus is not inside a text input/control
  useEffect(() => {
    function isTypingTarget(target: EventTarget | null): boolean {
      if (!(target instanceof HTMLElement)) {
        return false
      }
      const tag = target.tagName
      return tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT' || target.isContentEditable
    }

    function handleKeyDown(e: KeyboardEvent) {
      if (e.code !== 'Space' || e.repeat || isTypingTarget(e.target)) {
        return
      }
      e.preventDefault()
      onVoiceStart()
    }

    function handleKeyUp(e: KeyboardEvent) {
      if (e.code !== 'Space' || isTypingTarget(e.target)) {
        return
      }
      e.preventDefault()
      onVoiceStop()
    }

    window.addEventListener('keydown', handleKeyDown)
    window.addEventListener('keyup', handleKeyUp)
    return () => {
      window.removeEventListener('keydown', handleKeyDown)
      window.removeEventListener('keyup', handleKeyUp)
    }
  }, [onVoiceStart, onVoiceStop])

  async function handleSubmit(e: FormEvent) {
    e.preventDefault()
    const trimmed = draft.trim()
    if (!trimmed || isSending) {
      return
    }
    setDraft('')
    await onSendMessage(trimmed)
  }

  const micLabel =
    voiceStatus === 'listening'
      ? 'Listening — tap to send'
      : voiceStatus === 'connecting'
        ? 'Connecting voice...'
        : voiceStatus === 'processing'
          ? 'Processing speech...'
          : voiceStatus === 'speaking'
            ? 'Speaking — tap to interrupt'
            : 'Tap to talk (or Hold Space)'

  function handleMicButtonClick() {
    if (voiceStatus === 'listening') {
      onVoiceStop()
    } else if (voiceStatus === 'speaking') {
      onVoiceInterrupt()
    } else if (voiceStatus === 'idle') {
      onVoiceStart()
    }
  }

  return (
    <section className="panel voice-panel" aria-label="Voice and incident conversation">
      <div className="panel-header">
        <div>
          <h2 className="panel-title">Voice Conversation</h2>
          <p className="panel-caption">Tap to talk or Hold Space · typed fallback always active</p>
        </div>
        <div className="voice-controls">
          {voiceStatus === 'speaking' && (
            <button
              type="button"
              className="btn-secondary btn-compact"
              onClick={onVoiceInterrupt}
            >
              Stop audio
            </button>
          )}
          <button
            type="button"
            className={`mic-button ${voiceStatus === 'listening' ? 'mic-button-active' : ''}`}
            disabled={voiceStatus === 'connecting' || voiceStatus === 'processing'}
            onClick={handleMicButtonClick}
            title="Click to start/stop recording, or hold Space hands-free (16 kHz PCM)"
          >
            <span className="mic-dot" aria-hidden="true" />
            {micLabel}
          </button>
        </div>
      </div>

      {liveTranscript && (
        <div className="voice-live-transcript" aria-live="polite">
          <span className="voice-live-tag">LIVE TRANSCRIPT</span>
          <span>{liveTranscript}</span>
        </div>
      )}

      {readbackWarning && (
        <div className="voice-warn-banner" role="alert">
          {readbackWarning}
        </div>
      )}

      {voiceError && (
        <div className="error-banner" role="alert">
          <span>{voiceError}</span>
          <button
            type="button"
            className="btn-secondary btn-compact"
            onClick={onDismissVoiceError}
          >
            Dismiss
          </button>
        </div>
      )}

      <div className="quick-prompts" aria-label="Demo scenario presets">
        {QUICK_PROMPTS.map((item) => (
          <button
            key={item.label}
            type="button"
            className="chip-button"
            disabled={isSending}
            onClick={() =>
              void onSendMessage(item.prompt, {
                resetSession: true,
                machineIdOverride: item.machineId,
              })
            }
          >
            {item.label}
          </button>
        ))}
      </div>

      <div className="transcript-list">
        {messages.length === 0 && !isSending && (
          <div className="transcript-empty">
            No live conversation yet. Tap to talk (or hold <strong>Space</strong>), pick a K-402
            scenario chip above, or type a fault report below.
          </div>
        )}
        {messages.map((msg, idx) => (
          <article
            key={`${msg.timestamp}-${idx}`}
            className={`transcript-bubble ${msg.role === 'user' ? 'bubble-user' : 'bubble-agent'}`}
          >
            <div className="bubble-meta">
              <span className="bubble-sender">{msg.sender}</span>
              <span className="bubble-role">{msg.role === 'user' ? 'Shop floor' : 'ADK Agent'}</span>
            </div>
            <MarkdownMessage text={msg.text} />
          </article>
        ))}

        {isSending && (
          <div className="thinking-row">
            <span className="spinner" aria-hidden="true" />
            <span>C.O.R.E. is querying manuals, maintenance history, and inventory...</span>
          </div>
        )}
      </div>

      {toolCalls.length > 0 && (
        <div className="tool-trace">
          <button
            type="button"
            className="tool-trace-toggle"
            onClick={() => setShowTools((prev) => !prev)}
          >
            <span>
              ADK Tool Calls ({toolCalls.length})
              {elapsedMs !== null ? ` · ${(elapsedMs / 1000).toFixed(1)}s` : ''}
            </span>
            <span>{showTools ? 'Hide' : 'Show'}</span>
          </button>
          {showTools && (
            <ul className="tool-trace-list">
              {toolCalls.map((tc, i) => (
                <li key={`${tc.name}-${i}`} className="tool-trace-item">
                  <code className="tool-name">{tc.name}</code>
                  <span className="tool-args">
                    {Object.entries(tc.args)
                      .map(([k, v]) => `${k}=${JSON.stringify(v)}`)
                      .join(', ')}
                  </span>
                </li>
              ))}
            </ul>
          )}
        </div>
      )}

      {errorMessage && (
        <div className="error-banner" role="alert">
          <span>{errorMessage}</span>
          {onRetryLastMessage && (
            <button
              type="button"
              className="btn-secondary btn-compact"
              disabled={isSending}
              onClick={onRetryLastMessage}
            >
              Retry
            </button>
          )}
        </div>
      )}

      <form className="chat-form" onSubmit={(e) => void handleSubmit(e)}>
        <input
          type="text"
          className="chat-input"
          value={draft}
          onChange={(e) => setDraft(e.target.value)}
          placeholder="Report a breakdown (e.g. CNC K-402 Alarm E-914, bearings locked)..."
          disabled={isSending}
        />
        <button type="submit" className="btn-primary" disabled={isSending || !draft.trim()}>
          {isSending ? 'Analyzing...' : 'Send'}
        </button>
      </form>
    </section>
  )
}
