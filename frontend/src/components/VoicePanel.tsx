import { type FormEvent, useCallback, useEffect, useRef, useState } from 'react'
import { QUICK_PROMPTS } from '../mockData'
import { deriveOrbState } from '../orbState'
import { getToolDisplayLabel, summarizeToolCalls } from '../toolLabels'
import type { ChatMessage, ToolCallRecord } from '../types'
import type { VoiceStatus } from '../voiceClient'
import { getOverlayCloseEffects, type VoiceOverlayCloseTarget } from '../voiceOverlayState'
import { MarkdownMessage } from './MarkdownMessage'
import { OverlayDialog } from './OverlayDialog'
import { VoiceOverlay } from './VoiceOverlay'

interface VoicePanelProps {
  messages: ChatMessage[]
  toolCalls: ToolCallRecord[]
  isSending: boolean
  elapsedMs: number | null
  errorMessage: string | null
  voiceStatus: VoiceStatus
  getInputLevel: () => number
  getOutputLevel: () => number
  liveTranscript: string | null
  spokenCaption: string | null
  refusalCaption: string | null
  readbackWarning: string | null
  voiceError: string | null
  canRepeatAudio: boolean
  onVoiceStart: () => void
  onVoiceStop: () => void
  onVoiceInterrupt: () => void
  onVoiceRepeat: () => void
  onVoiceHoldChange: (held: boolean) => void
  onVoiceDisconnect: () => void
  onDismissVoiceError: () => void
  onClearRefusalCaption?: () => void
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
  getInputLevel,
  getOutputLevel,
  liveTranscript,
  spokenCaption,
  refusalCaption,
  readbackWarning,
  voiceError,
  canRepeatAudio,
  onVoiceStart,
  onVoiceStop,
  onVoiceInterrupt,
  onVoiceRepeat,
  onVoiceHoldChange,
  onVoiceDisconnect,
  onDismissVoiceError,
  onClearRefusalCaption,
  onRetryLastMessage,
  onSendMessage,
}: VoicePanelProps) {
  const [draft, setDraft] = useState('')
  const [showToolDetails, setShowToolDetails] = useState(false)
  const [voiceOverlayOpen, setVoiceOverlayOpen] = useState(false)
  const transcriptEndRef = useRef<HTMLDivElement | null>(null)
  const smallOrbBtnRef = useRef<HTMLButtonElement | null>(null)
  const chatInputRef = useRef<HTMLInputElement | null>(null)
  const smallOrbPressRef = useRef<number | null>(null)
  const spacePressRef = useRef<number | null>(null)

  const handleCloseVoiceOverlay = useCallback(
    (target: VoiceOverlayCloseTarget) => {
      onVoiceHoldChange(false)
      const effects = getOverlayCloseEffects(voiceStatus, target)
      if (effects.stopAudio) {
        onVoiceInterrupt()
      }
      if (effects.stopListening) {
        onVoiceStop()
      }
      onVoiceDisconnect()
      onClearRefusalCaption?.()
      setVoiceOverlayOpen(false)
      window.requestAnimationFrame(() => {
        if (effects.focusTarget === 'input') {
          chatInputRef.current?.focus()
        } else {
          smallOrbBtnRef.current?.focus()
        }
      })
    },
    [
      onVoiceHoldChange,
      voiceStatus,
      onVoiceInterrupt,
      onVoiceStop,
      onVoiceDisconnect,
      onClearRefusalCaption,
    ],
  )

  // Space opens overlay AND starts listening immediately (hold = talk, release = send; tap = toggle)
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
      if (!voiceOverlayOpen) {
        if (e.target instanceof HTMLButtonElement) {
          return
        }
        e.preventDefault()
        spacePressRef.current = Date.now()
        onVoiceHoldChange(true)
        setVoiceOverlayOpen(true)
        onVoiceStart()
        return
      }
      e.preventDefault()
      if (voiceStatus === 'listening' || voiceStatus === 'connecting') {
        spacePressRef.current = null
        onVoiceHoldChange(false)
        onVoiceStop()
      } else if (voiceStatus === 'idle') {
        spacePressRef.current = Date.now()
        onVoiceHoldChange(true)
        onVoiceStart()
      }
    }

    function handleKeyUp(e: KeyboardEvent) {
      if (e.code !== 'Space' || isTypingTarget(e.target)) {
        return
      }
      onVoiceHoldChange(false)
      if (spacePressRef.current !== null) {
        const heldMs = Date.now() - spacePressRef.current
        spacePressRef.current = null
        if (heldMs >= 260 && voiceStatus === 'listening') {
          e.preventDefault()
          onVoiceStop()
        }
      }
    }

    window.addEventListener('keydown', handleKeyDown)
    window.addEventListener('keyup', handleKeyUp)
    return () => {
      window.removeEventListener('keydown', handleKeyDown)
      window.removeEventListener('keyup', handleKeyUp)
    }
  }, [
    voiceOverlayOpen,
    voiceStatus,
    onVoiceHoldChange,
    onVoiceStart,
    onVoiceStop,
  ])

  function handleSmallOrbPointerDown() {
    const startedAt = Date.now()
    smallOrbPressRef.current = startedAt
    onVoiceHoldChange(true)
    setVoiceOverlayOpen(true)
    onVoiceStart()

    // Listen on window because the overlay immediately covers the small orb before pointerup fires
    function handleWindowRelease() {
      window.removeEventListener('pointerup', handleWindowRelease)
      window.removeEventListener('pointercancel', handleWindowRelease)
      onVoiceHoldChange(false)
      if (smallOrbPressRef.current !== null) {
        const heldMs = Date.now() - smallOrbPressRef.current
        smallOrbPressRef.current = null
        if (heldMs >= 260) {
          onVoiceStop()
        }
      }
    }

    window.addEventListener('pointerup', handleWindowRelease)
    window.addEventListener('pointercancel', handleWindowRelease)
  }

  function handleSmallOrbPointerUp() {
    // Handled by the window pointerup listener above
  }

  function handleSmallOrbClick() {
    // Keyboard Enter/Space activation (pointerDown already handled mouse/touch)
    if (!voiceOverlayOpen) {
      onVoiceHoldChange(false)
      setVoiceOverlayOpen(true)
      onVoiceStart()
    }
  }

  useEffect(() => {
    if (messages.length > 0 && transcriptEndRef.current) {
      transcriptEndRef.current.scrollIntoView({ behavior: 'auto', block: 'end' })
    }
  }, [messages.length, isSending])

  async function handleSubmit(e: FormEvent) {
    e.preventDefault()
    const trimmed = draft.trim()
    if (!trimmed || isSending) {
      return
    }
    setDraft('')
    await onSendMessage(trimmed)
  }

  const orbState = deriveOrbState({
    voiceStatus,
    isSending,
    hasError: Boolean(voiceError),
  })

  const hasConversation = messages.length > 0
  const groupedToolChips = summarizeToolCalls(toolCalls)
  const activeToolName =
    toolCalls.length > 0 ? getToolDisplayLabel(toolCalls[toolCalls.length - 1].name) : null

  return (
    <section className="panel cockpit-conversation" aria-label="Voice and incident conversation">
      {toolCalls.length > 0 && (
        <div className="tool-chips-bar" aria-label="ADK tool calls">
          <div className="tool-chips-row">
            {groupedToolChips.map((chip) => (
              <span key={chip.key} className="tool-chip">
                {chip.label}
              </span>
            ))}
            <button
              type="button"
              className="tool-detail-toggle"
              aria-expanded={showToolDetails}
              aria-haspopup="dialog"
              onClick={() => setShowToolDetails((prev) => !prev)}
            >
              ADK tool calls ({toolCalls.length})
              {elapsedMs !== null ? ` · ${(elapsedMs / 1000).toFixed(1)}s` : ''} · Details
            </button>
          </div>

          <OverlayDialog
            open={showToolDetails}
            variant="popover"
            titleId="tool-details-overlay-title"
            onRequestClose={() => setShowToolDetails(false)}
          >
            <div className="overlay-header">
              <h2 id="tool-details-overlay-title" className="overlay-title">
                ADK tool calls ({toolCalls.length})
                {elapsedMs !== null ? ` · ${(elapsedMs / 1000).toFixed(1)}s` : ''}
              </h2>
              <button
                type="button"
                className="btn-secondary btn-compact"
                onClick={() => setShowToolDetails(false)}
              >
                Close
              </button>
            </div>
            <ul className="tool-trace-list">
              {toolCalls.map((tc, i) => (
                <li key={`${tc.name}-detail-${i}`} className="tool-trace-item">
                  <code className="tool-name">{tc.name}</code>
                  <span className="tool-args">
                    {Object.entries(tc.args)
                      .map(([k, v]) => `${k}=${JSON.stringify(v)}`)
                      .join(', ')}
                  </span>
                </li>
              ))}
            </ul>
          </OverlayDialog>
        </div>
      )}

      <div className={`conversation-scroll ${!hasConversation && !isSending ? 'conversation-scroll-landing' : ''}`}>
        {!hasConversation && !isSending ? (
          <div className="empty-demo-stage" aria-label="Try the demo">
            <div className="empty-demo-header">
              <h1 className="try-demo-title">Try the demo</h1>
              <p className="try-demo-hint">
                Tap the voice button{' '}
                <svg
                  className="inline-mic-icon"
                  width="14"
                  height="14"
                  viewBox="0 0 24 24"
                  fill="none"
                  stroke="currentColor"
                  strokeWidth="2"
                  strokeLinecap="round"
                  strokeLinejoin="round"
                  aria-hidden="true"
                >
                  <path d="M12 2a3 3 0 0 0-3 3v7a3 3 0 0 0 6 0V5a3 3 0 0 0-3-3Z" />
                  <path d="M19 10v2a7 7 0 0 1-14 0v-2" />
                  <line x1="12" y1="19" x2="12" y2="22" />
                </svg>{' '}
                beside the input or press <strong>Space</strong> to open voice mode, or choose a
                simulated scenario below.
                <br />
                Typed input always works.
              </p>
            </div>
            <div className="demo-cards-grid">
              {QUICK_PROMPTS.map((item, idx) => (
                <button
                  key={item.label}
                  type="button"
                  className="demo-card-btn"
                  disabled={isSending}
                  onClick={() =>
                    void onSendMessage(item.prompt, {
                      resetSession: true,
                      machineIdOverride: item.machineId,
                    })
                  }
                >
                  <span className="demo-card-eyebrow">DEMO - {idx + 1}</span>
                  <span className="demo-card-label">{item.label}</span>
                  <span className="demo-card-prompt">{item.prompt}</span>
                </button>
              ))}
            </div>
          </div>
        ) : (
          <div className="transcript-list">
            {messages.map((msg, idx) => (
              <article
                key={`${msg.timestamp}-${idx}`}
                className={`transcript-bubble ${msg.role === 'user' ? 'bubble-user' : 'bubble-agent'}`}
              >
                <div className="bubble-meta">
                  {msg.role !== 'user' && <span className="agent-orb-dot" aria-hidden="true" />}
                  <span className="bubble-sender">
                    {msg.role === 'user' ? msg.sender : 'C.O.R.E'}
                  </span>
                </div>
                <MarkdownMessage text={msg.text} />
              </article>
            ))}

            {isSending && (
              <div className="thinking-row">
                <span className="spinner" aria-hidden="true" />
                <span>Checking history, manuals and stock…</span>
              </div>
            )}
            <div ref={transcriptEndRef} />
          </div>
        )}
      </div>

      {errorMessage && (
        <div className="error-banner" role="alert">
          {errorMessage.includes('\n') ? (
            <div>
              <strong>{errorMessage.split('\n')[0]}</strong>
              <div>{errorMessage.split('\n').slice(1).join('\n')}</div>
            </div>
          ) : (
            <span>{errorMessage}</span>
          )}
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

      <div className={`conversation-composer ${!hasConversation && !isSending ? 'composer-landing' : ''}`}>
        <form className="chat-form" onSubmit={(e) => void handleSubmit(e)}>
          <input
            ref={chatInputRef}
            type="text"
            className="chat-input"
            aria-label="Report a breakdown"
            value={draft}
            onChange={(e) => setDraft(e.target.value)}
            placeholder="Report a breakdown (e.g. CNC K-402 Alarm E-914, bearings locked)…"
            disabled={isSending}
          />
          <div className="chat-form-actions">
            <button
              ref={smallOrbBtnRef}
              type="button"
              className={`voice-mic-trigger ${voiceStatus !== 'idle' ? 'voice-mic-active' : ''}`}
              aria-label="Start voice conversation"
              aria-haspopup="dialog"
              aria-expanded={voiceOverlayOpen}
              title="Tap or hold to speak (or press Space)"
              onPointerDown={handleSmallOrbPointerDown}
              onPointerUp={handleSmallOrbPointerUp}
              onClick={handleSmallOrbClick}
            >
              <svg
                width="18"
                height="18"
                viewBox="0 0 24 24"
                fill="none"
                stroke="currentColor"
                strokeWidth="1.9"
                strokeLinecap="round"
                strokeLinejoin="round"
                aria-hidden="true"
              >
                <path d="M12 2a3 3 0 0 0-3 3v7a3 3 0 0 0 6 0V5a3 3 0 0 0-3-3Z" />
                <path d="M19 10v2a7 7 0 0 1-14 0v-2" />
                <line x1="12" y1="19" x2="12" y2="22" />
              </svg>
            </button>
            <button
              type="submit"
              className="btn-send-circle"
              aria-label={isSending ? 'Analyzing' : 'Send message'}
              disabled={isSending || !draft.trim()}
            >
              <svg
                width="16"
                height="16"
                viewBox="0 0 24 24"
                fill="none"
                stroke="currentColor"
                strokeWidth="2.4"
                strokeLinecap="round"
                strokeLinejoin="round"
                aria-hidden="true"
              >
                <line x1="12" y1="19" x2="12" y2="5" />
                <polyline points="5 12 12 5 19 12" />
              </svg>
            </button>
          </div>
        </form>
        <p className="composer-disclaimer">
          Nothing is booked or reserved until C.O.R.E. stages a DRAFT work order and an authorized
          person clicks Approve on screen.
        </p>
      </div>

      {voiceOverlayOpen && (
        <VoiceOverlay
          orbState={orbState}
          getInputLevel={getInputLevel}
          getOutputLevel={getOutputLevel}
          activeToolName={isSending ? activeToolName : null}
          groupedToolChips={groupedToolChips}
          liveTranscript={liveTranscript}
          spokenCaption={spokenCaption}
          refusalCaption={refusalCaption}
          readbackWarning={readbackWarning}
          voiceError={voiceError}
          canRepeatAudio={canRepeatAudio}
          onVoiceStart={onVoiceStart}
          onVoiceStop={onVoiceStop}
          onVoiceHoldChange={onVoiceHoldChange}
          onStopAudio={onVoiceInterrupt}
          onRepeat={onVoiceRepeat}
          onDismissVoiceError={onDismissVoiceError}
          onClose={handleCloseVoiceOverlay}
        />
      )}
    </section>
  )
}
