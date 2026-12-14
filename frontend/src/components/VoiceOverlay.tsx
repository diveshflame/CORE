import { type MouseEvent, useEffect, useRef } from 'react'
import type { OrbState } from '../orbState'
import type { GroupedToolChip } from '../toolLabels'
import {
  getVoiceOverlayCaption,
  getVoiceOverlayStatusText,
  type VoiceOverlayCloseTarget,
} from '../voiceOverlayState'
import { VoiceOrb } from './VoiceOrb'

interface VoiceOverlayProps {
  orbState: OrbState
  getInputLevel: () => number
  getOutputLevel: () => number
  activeToolName: string | null
  groupedToolChips: GroupedToolChip[]
  liveTranscript: string | null
  spokenCaption: string | null
  refusalCaption: string | null
  readbackWarning: string | null
  voiceError: string | null
  canRepeatAudio: boolean
  onVoiceStart: () => void
  onVoiceStop: () => void
  onVoiceHoldChange: (held: boolean) => void
  onStopAudio: () => void
  onRepeat: () => void
  onDismissVoiceError: () => void
  onClose: (target: VoiceOverlayCloseTarget) => void
}

const FOCUSABLE_SELECTOR =
  'a[href], button:not([disabled]), textarea:not([disabled]), input:not([disabled]), select:not([disabled]), [tabindex]:not([tabindex="-1"])'

function isUnclearSpeechError(message: string | null): boolean {
  if (!message) {
    return false
  }
  const lower = message.toLowerCase()
  return (
    lower.includes("didn't catch") ||
    lower.includes('background noise') ||
    lower.includes('no finalized speech') ||
    lower.includes('no transcript')
  )
}

export function VoiceOverlay({
  orbState,
  getInputLevel,
  getOutputLevel,
  activeToolName,
  groupedToolChips,
  liveTranscript,
  spokenCaption,
  refusalCaption,
  readbackWarning,
  voiceError,
  canRepeatAudio,
  onVoiceStart,
  onVoiceStop,
  onVoiceHoldChange,
  onStopAudio,
  onRepeat,
  onDismissVoiceError,
  onClose,
}: VoiceOverlayProps) {
  const overlayRef = useRef<HTMLDivElement | null>(null)
  const pressStartRef = useRef<number | null>(null)
  const downActionRef = useRef<'start' | 'stop' | 'interrupt' | null>(null)
  const onCloseRef = useRef(onClose)

  useEffect(() => {
    onCloseRef.current = onClose
  }, [onClose])

  // Accessible focus trap + Esc closes (returning focus to small orb button)
  useEffect(() => {
    const root = overlayRef.current
    if (!root) {
      return undefined
    }
    const orbBtn = root.querySelector<HTMLElement>('.voice-orb-button')
    ;(orbBtn ?? root).focus()

    function handleKeyDown(e: KeyboardEvent) {
      if (e.key === 'Escape') {
        e.preventDefault()
        e.stopPropagation()
        onCloseRef.current('orb')
        return
      }
      if (e.key !== 'Tab' || !overlayRef.current) {
        return
      }
      const focusables = Array.from(
        overlayRef.current.querySelectorAll<HTMLElement>(FOCUSABLE_SELECTOR),
      )
      if (focusables.length === 0) {
        e.preventDefault()
        overlayRef.current.focus()
        return
      }
      const first = focusables[0]
      const last = focusables[focusables.length - 1]
      if (e.shiftKey) {
        if (document.activeElement === first || !overlayRef.current.contains(document.activeElement)) {
          e.preventDefault()
          last.focus()
        }
      } else if (
        document.activeElement === last ||
        !overlayRef.current.contains(document.activeElement)
      ) {
        e.preventDefault()
        first.focus()
      }
    }

    document.addEventListener('keydown', handleKeyDown, true)
    return () => {
      document.removeEventListener('keydown', handleKeyDown, true)
    }
  }, [])

  function handleOrbPointerDown() {
    if (orbState === 'listening') {
      downActionRef.current = 'stop'
      pressStartRef.current = null
    } else if (orbState === 'speaking') {
      downActionRef.current = 'interrupt'
      pressStartRef.current = null
    } else if (orbState === 'idle' || orbState === 'error') {
      downActionRef.current = 'start'
      pressStartRef.current = Date.now()
      onVoiceHoldChange(true)
      onVoiceStart()
    } else {
      downActionRef.current = null
      pressStartRef.current = null
      return
    }

    function handleWindowUp() {
      window.removeEventListener('pointerup', handleWindowUp)
      window.removeEventListener('pointercancel', handleWindowUp)
      onVoiceHoldChange(false)
      const action = downActionRef.current
      downActionRef.current = null
      if (action === 'stop') {
        onVoiceStop()
      } else if (action === 'interrupt') {
        onStopAudio()
      } else if (action === 'start' && pressStartRef.current !== null) {
        const heldMs = Date.now() - pressStartRef.current
        pressStartRef.current = null
        if (heldMs >= 260) {
          onVoiceStop()
        }
      }
    }

    window.addEventListener('pointerup', handleWindowUp)
    window.addEventListener('pointercancel', handleWindowUp)
  }

  function handleOrbPointerUp() {
    // Handled reliably by window pointerup listener above
  }

  function handleOrbClick(e: MouseEvent<HTMLButtonElement>) {
    // Pointer interactions are handled on pointerdown/window pointerup;
    // keep onClick for keyboard activation (Enter / Space, where e.detail === 0).
    if (e.detail !== 0) {
      return
    }
    if (orbState === 'listening') {
      onVoiceStop()
    } else if (orbState === 'speaking') {
      onStopAudio()
    } else if (orbState === 'idle' || orbState === 'error') {
      onVoiceStart()
    }
  }

  const unclearSpeech = isUnclearSpeechError(voiceError)
  const statusText =
    orbState === 'listening'
      ? 'Listening… tap to send'
      : orbState === 'error' && unclearSpeech
        ? "Didn't catch that"
        : getVoiceOverlayStatusText(orbState, activeToolName)
  const captionText = getVoiceOverlayCaption({
    orbState,
    liveTranscript,
    spokenCaption,
    refusalCaption,
  })

  return (
    <div
      ref={overlayRef}
      className="voice-overlay"
      role="dialog"
      aria-modal="true"
      aria-labelledby="voice-overlay-title"
      tabIndex={-1}
    >
      <div className="voice-overlay-top">
        <h2 id="voice-overlay-title" className="voice-overlay-title">
          Voice conversation
        </h2>
        <button
          type="button"
          className="voice-overlay-close-btn"
          aria-label="Close voice conversation"
          title="Close"
          onClick={() => onClose('orb')}
        >
          <svg
            width="16"
            height="16"
            viewBox="0 0 16 16"
            fill="none"
            aria-hidden="true"
          >
            <path
              d="M4 4L12 12M12 4L4 12"
              stroke="currentColor"
              strokeWidth="1.8"
              strokeLinecap="round"
            />
          </svg>
        </button>
      </div>

      <div className="voice-overlay-center">
        <VoiceOrb
          orbState={orbState}
          getInputLevel={getInputLevel}
          getOutputLevel={getOutputLevel}
          activeToolName={activeToolName}
          statusTextOverride={statusText}
          captionTextOverride={captionText}
          liveTranscript={liveTranscript}
          spokenCaption={spokenCaption}
          readbackWarning={readbackWarning}
          voiceError={voiceError}
          hideControlsAndBanners
          onOrbPointerDown={handleOrbPointerDown}
          onOrbPointerUp={handleOrbPointerUp}
          onOrbClick={handleOrbClick}
          onStopAudio={onStopAudio}
          onRetryVoice={onVoiceStart}
          onDismissVoiceError={onDismissVoiceError}
        />

        {groupedToolChips.length > 0 && (
          <div className="voice-overlay-tools" aria-label="ADK tool calls">
            {groupedToolChips.map((chip) => (
              <span key={`ov-${chip.key}`} className="tool-chip">
                {chip.label}
              </span>
            ))}
          </div>
        )}

        {readbackWarning && (
          <div className="voice-warning-banner" role="alert">
            <span>{readbackWarning}</span>
          </div>
        )}

        {voiceError && (
          <div
            className={`voice-error-banner ${unclearSpeech ? 'voice-error-banner-unclear' : 'voice-error-banner-hard'}`}
            role="alert"
          >
            <div className="voice-error-icon" aria-hidden="true">
              <svg
                width="18"
                height="18"
                viewBox="0 0 24 24"
                fill="none"
                stroke="currentColor"
                strokeWidth="2"
                strokeLinecap="round"
                strokeLinejoin="round"
              >
                <path d="M12 2a3 3 0 0 0-3 3v7a3 3 0 0 0 6 0V5a3 3 0 0 0-3-3Z" />
                <path d="M19 10v2a7 7 0 0 1-14 0v-2" />
                <line x1="12" y1="19" x2="12" y2="22" />
              </svg>
            </div>
            <div className="voice-error-copy">
              <div className="voice-error-title">
                {unclearSpeech ? "Didn't catch that" : 'Voice connection issue'}
              </div>
              <div className="voice-error-detail">
                {unclearSpeech && voiceError.toLowerCase().startsWith("didn't catch")
                  ? 'Tap the orb or Try again and speak clearly close to the mic.'
                  : voiceError}
              </div>
            </div>
            <button
              type="button"
              className="voice-retry-btn"
              onClick={() => {
                onDismissVoiceError()
                onVoiceStart()
              }}
            >
              Try again
            </button>
          </div>
        )}
      </div>

      <div className="voice-overlay-actions">
        {orbState === 'speaking' ? (
          <button
            type="button"
            className="voice-overlay-pill-btn voice-overlay-pill-btn-accent"
            onClick={onStopAudio}
          >
            Stop audio
          </button>
        ) : (
          <button
            type="button"
            className="voice-overlay-pill-btn voice-overlay-pill-btn-accent"
            disabled={!canRepeatAudio || orbState === 'listening' || orbState === 'thinking'}
            title={canRepeatAudio ? 'Repeat last spoken response' : 'No spoken response to repeat yet'}
            onClick={onRepeat}
          >
            Repeat
          </button>
        )}
        <button
          type="button"
          className="voice-overlay-pill-btn"
          onClick={() => onClose('input')}
        >
          Type instead
        </button>
      </div>
    </div>
  )
}
