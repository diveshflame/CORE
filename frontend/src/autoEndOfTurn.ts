/**
 * Client-side auto end-of-turn speech detector using read-only mic RMS levels (0..1).
 * Does NOT enable server-side VAD and does NOT alter the voice WebSocket protocol.
 */

// --- Tunable thresholds and timings ---
export const NOISE_FLOOR_CALIBRATION_MS = 300
export const MAX_CALIBRATED_NOISE_FLOOR = 0.18
export const SPEECH_START_MARGIN = 0.06
export const SPEECH_START_MIN_LEVEL = 0.08
export const SPEECH_CONTINUE_MARGIN = 0.03
export const SPEECH_CONTINUE_MIN_LEVEL = 0.045
export const SILENCE_END_MS = 1200
export const MIN_SPEECH_MS = 400
export const NO_SPEECH_TIMEOUT_MS = 6000
export const MAX_TURN_MS = 30000
export const DIDNT_CATCH_MESSAGE = "Didn't catch that. Tap to try again"

export type AutoEndAction = 'continue' | 'auto_send' | 'cancel_no_speech' | 'cancel_too_short'

export interface AutoEndOfTurnState {
  elapsedMs: number
  calibrationSamples: number
  calibrationSum: number
  noiseFloor: number
  speechStarted: boolean
  inSpeech: boolean
  speechMs: number
  silenceMs: number
}

export interface AutoEndStepInput {
  level: number
  dtMs: number
  /** While holding a push-to-talk button/Space key, auto-end never fires. */
  holdMode: boolean
}

export interface AutoEndStepResult {
  state: AutoEndOfTurnState
  action: AutoEndAction
}

export function createAutoEndOfTurnState(): AutoEndOfTurnState {
  return {
    elapsedMs: 0,
    calibrationSamples: 0,
    calibrationSum: 0,
    noiseFloor: 0,
    speechStarted: false,
    inSpeech: false,
    speechMs: 0,
    silenceMs: 0,
  }
}

export function stepAutoEndOfTurn(
  prev: AutoEndOfTurnState,
  input: AutoEndStepInput,
): AutoEndStepResult {
  const dtMs = Math.max(0, Number.isFinite(input.dtMs) ? input.dtMs : 0)
  const level = Math.max(0, Math.min(1, Number.isFinite(input.level) ? input.level : 0))
  const next: AutoEndOfTurnState = { ...prev, elapsedMs: prev.elapsedMs + dtMs }

  // Hold-to-talk mode never auto-ends while the button/key is held
  if (input.holdMode) {
    return { state: next, action: 'continue' }
  }

  // Ambient noise floor calibration (~300 ms), capped so speaking immediately never masks your voice
  if (prev.elapsedMs < NOISE_FLOOR_CALIBRATION_MS) {
    next.calibrationSamples += 1
    next.calibrationSum += Math.min(level, MAX_CALIBRATED_NOISE_FLOOR)
    next.noiseFloor = next.calibrationSum / next.calibrationSamples
    return { state: next, action: 'continue' }
  }

  const startThreshold = Math.max(SPEECH_START_MIN_LEVEL, next.noiseFloor + SPEECH_START_MARGIN)
  const continueThreshold = Math.max(
    SPEECH_CONTINUE_MIN_LEVEL,
    next.noiseFloor + SPEECH_CONTINUE_MARGIN,
  )

  if (!next.speechStarted) {
    if (level >= startThreshold) {
      next.speechStarted = true
      next.inSpeech = true
      next.speechMs += dtMs
      next.silenceMs = 0
    } else if (next.elapsedMs >= NO_SPEECH_TIMEOUT_MS) {
      return { state: next, action: 'cancel_no_speech' }
    }
  } else {
    if (next.inSpeech) {
      if (level >= continueThreshold) {
        next.speechMs += dtMs
        next.silenceMs = 0
      } else {
        next.inSpeech = false
        next.silenceMs += dtMs
      }
    } else if (level >= startThreshold) {
      next.inSpeech = true
      next.speechMs += dtMs
      next.silenceMs = 0
    } else {
      next.silenceMs += dtMs
    }

    if (next.silenceMs >= SILENCE_END_MS) {
      if (next.speechMs < MIN_SPEECH_MS) {
        return { state: next, action: 'cancel_too_short' }
      }
      return { state: next, action: 'auto_send' }
    }
  }

  // Hard cap of 30 s per turn
  if (next.elapsedMs >= MAX_TURN_MS) {
    return {
      state: next,
      action: next.speechMs >= MIN_SPEECH_MS ? 'auto_send' : 'cancel_no_speech',
    }
  }

  return { state: next, action: 'continue' }
}
