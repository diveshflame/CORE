import type { OrbState } from './orbState'
import type { VoiceStatus } from './voiceClient'

export type VoiceOverlayCloseTarget = 'orb' | 'input'

export interface VoiceOverlayCloseEffects {
  stopAudio: boolean
  stopListening: boolean
  focusTarget: VoiceOverlayCloseTarget
}

export function getVoiceOverlayStatusText(
  orbState: OrbState,
  activeToolName?: string | null,
): string {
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
      return 'Voice unavailable — type instead'
    case 'idle':
    default:
      return 'Tap or hold to talk'
  }
}

export function stripMarkdownForCaption(text: string): string {
  return text
    .replace(/\[([^\]]+)\]\([^)]+\)/g, '$1')
    .replace(/(^|\n)\s*#{1,6}\s+/g, '$1')
    .replace(/[*`#_]/g, '')
    .replace(/\s+/g, ' ')
    .trim()
}

export function getVoiceOverlayCaption(input: {
  orbState: OrbState
  liveTranscript: string | null
  spokenCaption: string | null
  refusalCaption?: string | null
}): string | null {
  let raw: string | null = null
  if (input.orbState === 'listening') {
    raw = input.liveTranscript
  } else if (input.orbState === 'speaking') {
    raw = input.spokenCaption || input.refusalCaption || null
  } else if (input.refusalCaption) {
    raw = input.refusalCaption
  }
  if (!raw) {
    return null
  }
  const cleaned = stripMarkdownForCaption(raw)
  return cleaned || null
}

/**
 * Pure side-effect decision when closing the voice overlay via Close/Esc ("orb")
 * or "Type instead" ("input"). Closing while audio plays always stops audio.
 */
export function getOverlayCloseEffects(
  voiceStatus: VoiceStatus,
  target: VoiceOverlayCloseTarget,
): VoiceOverlayCloseEffects {
  return {
    stopAudio: voiceStatus === 'speaking',
    stopListening: voiceStatus === 'listening' || voiceStatus === 'connecting',
    focusTarget: target,
  }
}
