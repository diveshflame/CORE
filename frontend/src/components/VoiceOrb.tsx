import { type MouseEvent, useEffect, useRef } from 'react'
import {
  BLOB_LAYERS,
  BLOB_POINTS,
  buildBlobPoints,
  getOrbMotionTargets,
  smoothTowards,
} from '../orbBlob'
import { getOrbAriaLabel, getOrbStatusText, type OrbState } from '../orbState'

interface VoiceOrbProps {
  orbState: OrbState
  /** Read-only level getters (0..1) backed by voiceClient callbacks / analyser tap. */
  getInputLevel: () => number
  getOutputLevel: () => number
  activeToolName?: string | null
  statusTextOverride?: string
  captionTextOverride?: string | null
  liveTranscript: string | null
  spokenCaption: string | null
  readbackWarning: string | null
  voiceError: string | null
  hideControlsAndBanners?: boolean
  onOrbClick: (e: MouseEvent<HTMLButtonElement>) => void
  onOrbPointerDown?: () => void
  onOrbPointerUp?: () => void
  onStopAudio: () => void
  onRetryVoice: () => void
  onDismissVoiceError: () => void
}

const MAX_DPR = 2
// Base radius as a fraction of the canvas size; leaves room for the 1.32x outer layer + wobble.
const BASE_RADIUS_FRACTION = 0.27

function prefersReducedMotion(): boolean {
  return typeof window !== 'undefined' && window.matchMedia?.('(prefers-reduced-motion: reduce)').matches
}

export function VoiceOrb({
  orbState,
  getInputLevel,
  getOutputLevel,
  activeToolName,
  statusTextOverride,
  captionTextOverride,
  liveTranscript,
  spokenCaption,
  readbackWarning,
  voiceError,
  hideControlsAndBanners = false,
  onOrbClick,
  onOrbPointerDown,
  onOrbPointerUp,
  onStopAudio,
  onRetryVoice,
  onDismissVoiceError,
}: VoiceOrbProps) {
  const canvasRef = useRef<HTMLCanvasElement | null>(null)
  const captionRef = useRef<HTMLDivElement | null>(null)
  const stateRef = useRef<OrbState>(orbState)
  const levelGettersRef = useRef({ getInputLevel, getOutputLevel })

  useEffect(() => {
    stateRef.current = orbState
  }, [orbState])

  useEffect(() => {
    levelGettersRef.current = { getInputLevel, getOutputLevel }
  }, [getInputLevel, getOutputLevel])

  useEffect(() => {
    const canvas = canvasRef.current
    if (!canvas) {
      return undefined
    }
    const ctx = canvas.getContext('2d')
    if (!ctx) {
      return undefined
    }

    let rafId: number | null = null
    let lastTs: number | null = null
    let phase = 0
    let level = 0
    let amplitude = 0.03
    let scale = 1
    let dim = 1
    let onScreen = true
    let cssSize = 0
    const reducedMotion = prefersReducedMotion()

    function resize() {
      if (!canvas || !ctx) {
        return
      }
      const rect = canvas.getBoundingClientRect()
      cssSize = Math.max(1, Math.min(rect.width, rect.height))
      const dpr = Math.min(window.devicePixelRatio || 1, MAX_DPR)
      canvas.width = Math.round(cssSize * dpr)
      canvas.height = Math.round(cssSize * dpr)
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0)
    }

    function draw() {
      if (!canvas || !ctx) {
        return
      }
      const color = getComputedStyle(canvas).color
      ctx.clearRect(0, 0, cssSize, cssSize)
      const c = cssSize / 2
      const base = cssSize * BASE_RADIUS_FRACTION * scale
      ctx.fillStyle = color
      for (const layer of BLOB_LAYERS) {
        const pts = buildBlobPoints(c, c, base * layer.scale, phase + layer.phaseOffset, amplitude, BLOB_POINTS)
        ctx.globalAlpha = layer.alpha * dim
        ctx.beginPath()
        ctx.moveTo(pts[0], pts[1])
        for (let i = 2; i < pts.length; i += 2) {
          ctx.lineTo(pts[i], pts[i + 1])
        }
        ctx.closePath()
        ctx.fill()
      }
      ctx.globalAlpha = 1
    }

    function frame(ts: number) {
      rafId = null
      const dt = lastTs === null ? 0.016 : Math.min(0.1, (ts - lastTs) / 1000)
      lastTs = ts
      const state = stateRef.current
      const rawLevel =
        state === 'listening'
          ? levelGettersRef.current.getInputLevel()
          : state === 'speaking'
            ? levelGettersRef.current.getOutputLevel()
            : 0
      level = smoothTowards(level, rawLevel, 0.2)
      const targets = getOrbMotionTargets(state, level, ts / 1000)
      amplitude = smoothTowards(amplitude, targets.amplitude, 0.12)
      scale = smoothTowards(scale, targets.scale, 0.15)
      dim = smoothTowards(dim, targets.dim, 0.15)
      phase += targets.speed * dt
      draw()
      schedule()
    }

    function schedule() {
      if (reducedMotion || rafId !== null || document.hidden || !onScreen) {
        return
      }
      rafId = window.requestAnimationFrame(frame)
    }

    function stop() {
      if (rafId !== null) {
        window.cancelAnimationFrame(rafId)
        rafId = null
      }
      lastTs = null
    }

    function handleVisibility() {
      if (document.hidden) {
        stop()
      } else {
        schedule()
      }
    }

    resize()
    function drawStatic() {
      const targets = getOrbMotionTargets(stateRef.current, 0, 0)
      amplitude = targets.animate ? 0.03 : 0
      scale = 1
      dim = targets.dim
      draw()
    }
    if (reducedMotion) {
      // Static orb; state is conveyed by the text status line.
      drawStatic()
    } else {
      schedule()
    }
    canvas.addEventListener('orb-redraw', drawStatic)

    const resizeObserver = typeof ResizeObserver !== 'undefined' ? new ResizeObserver(() => {
      resize()
      draw()
    }) : null
    resizeObserver?.observe(canvas)

    const intersectionObserver =
      typeof IntersectionObserver !== 'undefined'
        ? new IntersectionObserver((entries) => {
            onScreen = entries.some((e) => e.isIntersecting)
            if (onScreen) {
              schedule()
            } else {
              stop()
            }
          })
        : null
    intersectionObserver?.observe(canvas)
    document.addEventListener('visibilitychange', handleVisibility)

    return () => {
      stop()
      canvas.removeEventListener('orb-redraw', drawStatic)
      resizeObserver?.disconnect()
      intersectionObserver?.disconnect()
      document.removeEventListener('visibilitychange', handleVisibility)
    }
  }, [])

  // Redraw static orb on state change when reduced motion is on
  useEffect(() => {
    if (!prefersReducedMotion()) {
      return
    }
    const canvas = canvasRef.current
    canvas?.dispatchEvent(new Event('orb-redraw'))
  }, [orbState])

  const statusText = statusTextOverride ?? getOrbStatusText(orbState, activeToolName)
  const captionText =
    captionTextOverride !== undefined
      ? captionTextOverride
      : orbState === 'listening'
        ? liveTranscript
        : orbState === 'speaking'
          ? spokenCaption
          : null

  // Smoothly roll the 3-line caption upward so older lines fade out at the top as newer text enters
  useEffect(() => {
    const el = captionRef.current
    if (!el || !captionText) {
      return undefined
    }
    const maxScroll = el.scrollHeight - el.clientHeight
    if (maxScroll <= 2) {
      el.scrollTop = 0
      return undefined
    }
    if (prefersReducedMotion()) {
      el.scrollTop = maxScroll
      return undefined
    }
    // If speaking and caption arrived as a multi-line block, glide smoothly from top to bottom;
    // otherwise smoothly advance to the latest lines as transcript streams in.
    const startScroll = orbState === 'speaking' && el.scrollTop < 4 ? 0 : el.scrollTop
    const distance = maxScroll - startScroll
    if (distance <= 1) {
      return undefined
    }
    const durationMs =
      orbState === 'speaking' && startScroll === 0
        ? Math.max(2400, Math.min(12000, captionText.length * 48))
        : 320
    let rafId: number | null = null
    let startTs: number | null = null

    const tick = (ts: number) => {
      if (startTs === null) {
        startTs = ts
      }
      const progress = Math.min(1, (ts - startTs) / durationMs)
      el.scrollTop = startScroll + distance * progress
      if (progress < 1) {
        rafId = window.requestAnimationFrame(tick)
      }
    }

    rafId = window.requestAnimationFrame(tick)
    return () => {
      if (rafId !== null) {
        window.cancelAnimationFrame(rafId)
      }
    }
  }, [captionText, orbState])

  return (
    <div className="voice-orb-section" data-orb-state={orbState}>
      <div className="voice-orb-stage">
        <button
          type="button"
          className={`voice-orb-button orb-${orbState}`}
          aria-label={getOrbAriaLabel(orbState)}
          aria-pressed={orbState === 'listening'}
          disabled={orbState === 'thinking'}
          onPointerDown={onOrbPointerDown}
          onPointerUp={onOrbPointerUp}
          onClick={onOrbClick}
        >
          <canvas ref={canvasRef} className="orb-canvas" aria-hidden="true" />
        </button>
      </div>

      <div className="orb-status-block">
        <div className="orb-status-line" role="status" aria-live="polite">
          {statusText}
        </div>
        {captionText && (
          <div ref={captionRef} className="orb-caption-line" aria-live="polite">
            <span className="orb-caption-inner">{captionText}</span>
          </div>
        )}
        {!hideControlsAndBanners && orbState === 'speaking' && (
          <button type="button" className="btn-secondary btn-compact orb-stop-btn" onClick={onStopAudio}>
            Stop audio
          </button>
        )}
      </div>

      {!hideControlsAndBanners && readbackWarning && (
        <div className="voice-warning-banner" role="alert">
          <span>{readbackWarning}</span>
        </div>
      )}

      {!hideControlsAndBanners && voiceError && (
        <div className="voice-error-banner" role="alert">
          <span>{voiceError} Typed input below remains active.</span>
          <div className="voice-error-actions">
            <button type="button" className="btn-secondary btn-compact" onClick={onRetryVoice}>
              Retry
            </button>
            <button type="button" className="btn-secondary btn-compact" onClick={onDismissVoiceError}>
              Dismiss
            </button>
          </div>
        </div>
      )}
    </div>
  )
}
