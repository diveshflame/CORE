import { type FormEvent, useState } from 'react'
import { QUICK_PROMPTS } from '../mockData'
import type { ChatMessage, ToolCallRecord } from '../types'
import { MarkdownMessage } from './MarkdownMessage'

interface VoicePanelProps {
  messages: ChatMessage[]
  toolCalls: ToolCallRecord[]
  isSending: boolean
  elapsedMs: number | null
  errorMessage: string | null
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
  onRetryLastMessage,
  onSendMessage,
}: VoicePanelProps) {
  const [draft, setDraft] = useState('')
  const [showTools, setShowTools] = useState(true)
  const [micHint, setMicHint] = useState(false)

  async function handleSubmit(e: FormEvent) {
    e.preventDefault()
    const trimmed = draft.trim()
    if (!trimmed || isSending) {
      return
    }
    setDraft('')
    await onSendMessage(trimmed)
  }

  return (
    <section className="panel voice-panel" aria-label="Voice and incident conversation">
      <div className="panel-header">
        <div>
          <h2 className="panel-title">Voice Conversation</h2>
          <p className="panel-caption">Hands-free incident reporting · typed fallback active</p>
        </div>
        <button
          type="button"
          className="mic-button"
          onClick={() => setMicHint((prev) => !prev)}
          title="Live audio arrives in M8 (Gemini Live API)"
        >
          <span className="mic-dot" aria-hidden="true" />
          Hold Space or tap to talk
        </button>
      </div>

      {micHint && (
        <div className="inline-notice">
          Gemini Live API microphone streaming is scheduled for M8. Use typed input or a quick
          scenario below to run the live ADK agent right now.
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
