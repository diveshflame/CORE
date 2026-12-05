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
  onVoiceStart: () => void
  onVoiceStop: () => void
  onVoiceInterrupt: () => void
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
  onVoiceStart,
  onVoiceStop,
  onVoiceInterrupt,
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
  const [isFadingOut, setIsFadingOut] = useState(false)
  const transcriptEndRef = useRef<HTMLDivElement | null>(null)
  const smallOrbBtnRef = useRef<HTMLButtonElement | null>(null)
  const chatInputRef = useRef<HTMLInputElement | null>(null)
  const smallOrbPressRef = useRef<number | null>(null)
  const spacePressRef = useRef<number | null>(null)
  const prevVoiceStatusRef = useRef<VoiceStatus>(voiceStatus)
  const autoCloseFadeTimerRef = useRef<number | null>(null)
  const autoCloseHideTimerRef = useRef<number | null>(null)

  const clearAutoCloseTimers = useCallback(() => {
    if (autoCloseFadeTimerRef.current !== null) {
      window.clearTimeout(autoCloseFadeTimerRef.current)
      autoCloseFadeTimerRef.current = null
    }
    if (autoCloseHideTimerRef.current !== null) {
      window.clearTimeout(autoCloseHideTimerRef.current)
      autoCloseHideTimerRef.current = null
    }
    setIsFadingOut(false)
  }, [])

  const handleCloseVoiceOverlay = useCallback(
    (target: VoiceOverlayCloseTarget) => {
      clearAutoCloseTimers()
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
      clearAutoCloseTimers,
      onVoiceHoldChange,
      voiceStatus,
      onVoiceInterrupt,
      onVoiceStop,
      onVoiceDisconnect,
      onClearRefusalCaption,
    ],
  )

  // Item 3: Auto-close overlay ~1.5s after spoken reply finishes (keep open on error)
  useEffect(() => {
    const prev = prevVoiceStatusRef.current
    prevVoiceStatusRef.current = voiceStatus
    if (voiceOverlayOpen && prev === 'speaking' && voiceStatus === 'idle' && !voiceError) {
      clearAutoCloseTimers()
      autoCloseFadeTimerRef.current = window.setTimeout(() => {
        setIsFadingOut(true)
      }, 1250)
      autoCloseHideTimerRef.current = window.setTimeout(() => {
        autoCloseFadeTimerRef.current = null
        autoCloseHideTimerRef.current = null
        setIsFadingOut(false)
        setVoiceOverlayOpen(false)
        onVoiceDisconnect()
        onClearRefusalCaption?.()
        window.requestAnimationFrame(() => {
          smallOrbBtnRef.current?.focus()
        })
      }, 1500)
    }
  }, [
    voiceOverlayOpen,
    voiceStatus,
    voiceError,
    clearAutoCloseTimers,
    onVoiceDisconnect,
    onClearRefusalCaption,
  ])

  useEffect(() => clearAutoCloseTimers, [clearAutoCloseTimers])

  // Item 1 & 2: Space opens overlay AND starts listening immediately (hold = talk, release = send; tap = toggle)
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
        clearAutoCloseTimers()
        spacePressRef.current = Date.now()
        onVoiceHoldChange(true)
        setVoiceOverlayOpen(true)
        onVoiceStart()
        return
      }
      e.preventDefault()
      clearAutoCloseTimers()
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
    clearAutoCloseTimers,
    onVoiceHoldChange,
    onVoiceStart,
    onVoiceStop,
  ])

  function handleSmallOrbPointerDown() {
    clearAutoCloseTimers()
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
      clearAutoCloseTimers()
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

      <div className="conversation-scroll">
        {!hasConversation && !isSending ? (
          <div className="empty-demo-stage" aria-label="Try the demo">
            <div className="empty-demo-header">
              <span className="try-demo-title">Try the demo</span>
              <p className="try-demo-hint">
                Tap the voice button beside the input or press <strong>Space</strong> to open voice
                mode, or choose a simulated scenario below. Typed input always works.
              </p>
            </div>
            <div className="demo-cards-grid">
              {QUICK_PROMPTS.map((item) => (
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
                  <span className="bubble-sender">{msg.sender}</span>
                  <span className="bubble-role">
                    {msg.role === 'user' ? 'Shop floor' : 'ADK agent'}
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

      <div className="conversation-composer">
        {hasConversation && (
          <div className="quick-prompts quick-prompts-compact" aria-label="Demo scenario presets">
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
        )}

        <form className="chat-form" onSubmit={(e) => void handleSubmit(e)}>
          <button
            ref={smallOrbBtnRef}
            type="button"
            className="small-orb-trigger"
            aria-label="Start voice conversation"
            aria-haspopup="dialog"
            aria-expanded={voiceOverlayOpen}
            onPointerDown={handleSmallOrbPointerDown}
            onPointerUp={handleSmallOrbPointerUp}
            onClick={handleSmallOrbClick}
          >
            <span className="small-orb-outer" aria-hidden="true" />
            <span className="small-orb-mid" aria-hidden="true" />
            <span className="small-orb-core" aria-hidden="true" />
          </button>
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
          <button type="submit" className="btn-primary" disabled={isSending || !draft.trim()}>
            {isSending ? 'Analyzing…' : 'Send'}
          </button>
        </form>
      </div>

      {voiceOverlayOpen && (
        <VoiceOverlay
          orbState={orbState}
          isFadingOut={isFadingOut}
          getInputLevel={getInputLevel}
          getOutputLevel={getOutputLevel}
          activeToolName={isSending ? activeToolName : null}
          groupedToolChips={groupedToolChips}
          liveTranscript={liveTranscript}
          spokenCaption={spokenCaption}
          refusalCaption={refusalCaption}
          readbackWarning={readbackWarning}
          voiceError={voiceError}
          onVoiceStart={onVoiceStart}
          onVoiceStop={onVoiceStop}
          onVoiceHoldChange={onVoiceHoldChange}
          onStopAudio={onVoiceInterrupt}
          onCancelAutoClose={clearAutoCloseTimers}
          onDismissVoiceError={onDismissVoiceError}
          onClose={handleCloseVoiceOverlay}
        />
      )}
    </section>
  )
}
