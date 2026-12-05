import type { OrbState } from './orbState'

/** Number of points used to trace the closed blob outline. */
export const BLOB_POINTS = 96

/** Three flat layers (outer soft edge -> solid core). */
export const BLOB_LAYERS: ReadonlyArray<{ scale: number; alpha: number; phaseOffset: number }> = [
  { scale: 1.32, alpha: 0.14, phaseOffset: 2.1 },
  { scale: 1.16, alpha: 0.28, phaseOffset: 1.05 },
  { scale: 1.0, alpha: 1, phaseOffset: 0 },
]

export interface OrbMotionTargets {
  /** Relative radius wobble (0.03 = 3%). */
  amplitude: number
  /** Overall size multiplier. */
  scale: number
  /** Phase rotation speed in radians per second. */
  speed: number
  /** Whether the shape should animate at all. */
  animate: boolean
  /** Overall opacity multiplier (dimmed for error). */
  dim: number
}

function clamp01(v: number): number {
  if (!Number.isFinite(v)) {
    return 0
  }
  return Math.max(0, Math.min(1, v))
}

/**
 * Map an orb state plus the current (smoothed) audio level to motion targets.
 * Levels come only from read-only voice client callbacks.
 */
export function getOrbMotionTargets(state: OrbState, level: number, timeSec: number): OrbMotionTargets {
  const lvl = clamp01(level)
  switch (state) {
    case 'listening':
      return { amplitude: 0.05 + 0.2 * lvl, scale: 1 + 0.08 * lvl, speed: 1.2, animate: true, dim: 1 }
    case 'thinking':
      return { amplitude: 0.06, scale: 1, speed: 3.2, animate: true, dim: 1 }
    case 'speaking':
      return { amplitude: 0.07 + 0.23 * lvl, scale: 1 + 0.1 * lvl, speed: 1.4, animate: true, dim: 1 }
    case 'error':
      return { amplitude: 0, scale: 0.94, speed: 0, animate: false, dim: 0.4 }
    case 'idle':
    default:
      return {
        amplitude: 0.03,
        scale: 1 + 0.025 * Math.sin(timeSec * 1.1),
        speed: 0.45,
        animate: true,
        dim: 1,
      }
  }
}

/** Exponential smoothing step toward a target (k in 0..1 per frame). */
export function smoothTowards(current: number, target: number, k: number): number {
  const factor = Math.max(0, Math.min(1, k))
  return current + (target - current) * factor
}

/**
 * Radius multiplier at angle theta: 1 + amplitude * (weighted sum of 3 sines).
 * Weights sum to 1, so the result always stays within [1 - amplitude, 1 + amplitude].
 */
export function blobRadiusFactor(theta: number, phase: number, amplitude: number): number {
  const wave =
    0.55 * Math.sin(3 * theta + phase) +
    0.3 * Math.sin(5 * theta - phase * 1.3) +
    0.15 * Math.sin(2 * theta + phase * 0.7)
  return 1 + amplitude * wave
}

/** Build the closed outline as a flat [x0, y0, x1, y1, ...] array centred on (cx, cy). */
export function buildBlobPoints(
  cx: number,
  cy: number,
  baseRadius: number,
  phase: number,
  amplitude: number,
  points = BLOB_POINTS,
): number[] {
  const out: number[] = []
  for (let i = 0; i < points; i += 1) {
    const theta = (i / points) * Math.PI * 2
    const r = baseRadius * blobRadiusFactor(theta, phase, amplitude)
    out.push(cx + r * Math.cos(theta), cy + r * Math.sin(theta))
  }
  return out
}
