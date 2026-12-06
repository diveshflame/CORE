import type { VoiceStatus } from './voiceClient'

export type OrbState = 'idle' | 'listening' | 'thinking' | 'speaking' | 'error'

export interface OrbStateInput {
  voiceStatus: VoiceStatus
  isSending: boolean
  hasError: boolean
}

export function deriveOrbState({ voiceStatus, isSending, hasError }: OrbStateInput): OrbState {
  if (hasError && voiceStatus === 'idle' && !isSending) {
    return 'error'
  }
  if (voiceStatus === 'listening' || voiceStatus === 'connecting') {
    return 'listening'
  }
  if (voiceStatus === 'speaking') {
    return 'speaking'
  }
  if (voiceStatus === 'processing' || isSending) {
    return 'thinking'
  }
  return 'idle'
}

export function getOrbStatusText(orbState: OrbState, activeToolName?: string | null): string {
  switch (orbState) {
    case 'listening':
      return 'Listening…'
    case 'thinking':
      return activeToolName
        ? `Running ${activeToolName}…`
        : 'Checking history, manuals and stock…'
    case 'speaking':
      return 'Speaking summary…'
    case 'error':
      return 'Voice unavailable — typed input still works'
    case 'idle':
    default:
      return 'Tap to talk or hold Space'
  }
}

export function getOrbAriaLabel(orbState: OrbState): string {
  switch (orbState) {
    case 'listening':
      return 'Stop listening and send voice report'
    case 'speaking':
      return 'Stop spoken audio'
    case 'thinking':
      return 'C.O.R.E. is checking history, manuals and stock'
    case 'error':
      return 'Retry voice capture (typed input remains available)'
    case 'idle':
    default:
      return 'Tap to talk or hold Space to report a breakdown'
  }
}

const BAR_ENVELOPE = [0.35, 0.55, 0.78, 0.92, 1.0, 0.95, 1.0, 0.92, 0.78, 0.55, 0.35]

/**
 * Pure bar-height scale mapping (0.18..1.0) for CSS transform: scaleY(...) waveform bars.
 */
export function computeWaveformScales(level: number, active: boolean): number[] {
  const clamped = Math.max(0, Math.min(1, Number.isFinite(level) ? level : 0))
  return BAR_ENVELOPE.map((weight, idx) => {
    if (!active) {
      return 0.18
    }
    const ripple = 0.85 + 0.15 * Math.sin(idx * 1.15 + clamped * 6.28)
    const raw = 0.22 + clamped * 0.78 * weight * ripple
    return Number(Math.max(0.18, Math.min(1, raw)).toFixed(3))
  })
}
