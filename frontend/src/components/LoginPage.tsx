import { type FormEvent, useEffect, useRef, useState } from 'react'
import { BACKEND_UNREACHABLE_MESSAGE, loginAsJudge, loginWithPassword } from '../api'
import {
  BLOB_LAYERS,
  BLOB_POINTS,
  buildBlobPoints,
  getOrbMotionTargets,
} from '../orbBlob'
import type { ThemeMode } from '../theme'
import type { AuthUser } from '../types'
import { ThemeToggle } from './ThemeToggle'

interface LoginPageProps {
  judgeOneTapEnabled: boolean
  theme?: ThemeMode
  onToggleTheme?: () => void
  onAuthenticated: (user: AuthUser) => void
}

const MAX_DPR = 2
const BASE_RADIUS_FRACTION = 0.27

function prefersReducedMotion(): boolean {
  return (
    typeof window !== 'undefined' &&
    window.matchMedia?.('(prefers-reduced-motion: reduce)').matches
  )
}

function BrandOrbCanvas() {
  const canvasRef = useRef<HTMLCanvasElement | null>(null)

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

    function draw(scale: number, amplitude: number) {
      if (!canvas || !ctx) {
        return
      }
      const color = getComputedStyle(canvas).color
      ctx.clearRect(0, 0, cssSize, cssSize)
      const c = cssSize / 2
      const base = cssSize * BASE_RADIUS_FRACTION * scale
      ctx.fillStyle = color
      for (const layer of BLOB_LAYERS) {
        const pts = buildBlobPoints(
          c,
          c,
          base * layer.scale,
          phase + layer.phaseOffset,
          amplitude,
          BLOB_POINTS,
        )
        ctx.globalAlpha = layer.alpha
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
      const targets = getOrbMotionTargets('idle', 0, ts / 1000)
      phase += targets.speed * dt
      draw(targets.scale, targets.amplitude)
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
    if (reducedMotion) {
      draw(1, 0.03)
    } else {
      schedule()
    }

    const resizeObserver =
      typeof ResizeObserver !== 'undefined'
        ? new ResizeObserver(() => {
            resize()
            if (reducedMotion) {
              draw(1, 0.03)
            }
          })
        : null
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
      resizeObserver?.disconnect()
      intersectionObserver?.disconnect()
      document.removeEventListener('visibilitychange', handleVisibility)
    }
  }, [])

  return (
    <div className="login-orb-wrap" aria-hidden="true">
      <canvas ref={canvasRef} className="orb-canvas" />
    </div>
  )
}

export function LoginPage({
  judgeOneTapEnabled,
  theme = 'dark',
  onToggleTheme,
  onAuthenticated,
}: LoginPageProps) {
  const [username, setUsername] = useState('')
  const [password, setPassword] = useState('')
  const [showPassword, setShowPassword] = useState(false)
  const [pendingAction, setPendingAction] = useState<'judge' | 'password' | null>(null)
  const [lastAttempt, setLastAttempt] = useState<'judge' | 'password' | null>(null)
  const [fieldError, setFieldError] = useState<string | null>(null)
  const [offlineError, setOfflineError] = useState<string | null>(null)

  const isSubmitting = pendingAction !== null

  function isUnreachableError(msg: string): boolean {
    return (
      msg === BACKEND_UNREACHABLE_MESSAGE ||
      msg.includes('Failed to fetch') ||
      msg.includes('Cannot reach')
    )
  }

  async function runPasswordLogin() {
    if (!username.trim() || !password || isSubmitting) {
      return
    }
    setPendingAction('password')
    setLastAttempt('password')
    setFieldError(null)
    setOfflineError(null)
    try {
      const res = await loginWithPassword(username.trim(), password)
      onAuthenticated(res.user)
    } catch (err) {
      const msg = err instanceof Error ? err.message : 'Sign in failed.'
      if (isUnreachableError(msg)) {
        setOfflineError(BACKEND_UNREACHABLE_MESSAGE)
      } else {
        setFieldError(msg)
      }
    } finally {
      setPendingAction(null)
    }
  }

  async function runJudgeLogin() {
    if (isSubmitting) {
      return
    }
    setPendingAction('judge')
    setLastAttempt('judge')
    setFieldError(null)
    setOfflineError(null)
    try {
      const res = await loginAsJudge()
      onAuthenticated(res.user)
    } catch (err) {
      const msg = err instanceof Error ? err.message : 'Demo sign in failed.'
      if (isUnreachableError(msg)) {
        setOfflineError(BACKEND_UNREACHABLE_MESSAGE)
      } else {
        setFieldError(msg)
      }
    } finally {
      setPendingAction(null)
    }
  }

  function handleSubmit(e: FormEvent) {
    e.preventDefault()
    void runPasswordLogin()
  }

  function handleRetry() {
    if (lastAttempt === 'judge') {
      void runJudgeLogin()
    } else if (lastAttempt === 'password') {
      void runPasswordLogin()
    }
  }

  return (
    <div className="login-shell">
      {onToggleTheme && (
        <ThemeToggle theme={theme} onToggle={onToggleTheme} className="login-theme-toggle" />
      )}
      <div className="login-split-card">
        <aside className="login-brand-panel" aria-label="About C.O.R.E.">
          <div className="login-brand-hero">
            <BrandOrbCanvas />
            <h1 className="login-brand-name">C.O.R.E.</h1>
            <p className="login-brand-tagline">Contextual operations and recovery engine</p>
          </div>

          <ol className="login-steps-list">
            <li className="login-step-row">
              <span className="login-step-num" aria-hidden="true">
                1
              </span>
              <span>Report the fault by voice or text</span>
            </li>
            <li className="login-step-row">
              <span className="login-step-num" aria-hidden="true">
                2
              </span>
              <span>The agent checks history, manuals and stock</span>
            </li>
            <li className="login-step-row">
              <span className="login-step-num" aria-hidden="true">
                3
              </span>
              <span>A supervisor approves before parts are reserved</span>
            </li>
          </ol>
        </aside>

        <main className="login-form-panel" aria-labelledby="login-heading">
          <div className="login-form-header">
            <span className="login-sim-badge">Simulated plant data</span>
            <h2 id="login-heading" className="login-heading">
              Sign in
            </h2>
            <p className="login-subtitle">Open the recovery cockpit and approval gate.</p>
          </div>

          {judgeOneTapEnabled && (
            <section className="judge-access-box" aria-label="Judge access">
              <div className="judge-access-title">Judge access</div>
              <p className="judge-access-desc">
                Explore the demo as the shift supervisor. No password needed.
              </p>
              <button
                type="button"
                className="btn-primary judge-enter-btn"
                disabled={isSubmitting}
                onClick={() => void runJudgeLogin()}
              >
                {pendingAction === 'judge' ? 'Signing in…' : 'Enter the demo'}
              </button>
            </section>
          )}

          {judgeOneTapEnabled && (
            <div className="login-divider" aria-hidden="true">
              <span>or sign in with an account</span>
            </div>
          )}

          {offlineError && (
            <div className="login-offline-box" aria-live="polite">
              <span>{offlineError}</span>
              <button
                type="button"
                className="btn-secondary btn-compact"
                disabled={isSubmitting}
                onClick={handleRetry}
              >
                Retry
              </button>
            </div>
          )}

          <form className="login-form" onSubmit={handleSubmit} noValidate>
            <div className="login-field">
              <label htmlFor="login-username" className="login-label">
                Username
              </label>
              <input
                id="login-username"
                type="text"
                name="username"
                autoComplete="username"
                className={`login-input ${fieldError ? 'login-input-invalid' : ''}`}
                value={username}
                onChange={(e) => {
                  setUsername(e.target.value)
                  if (fieldError) {
                    setFieldError(null)
                  }
                }}
                placeholder="supervisor or technician"
                aria-invalid={Boolean(fieldError)}
                aria-describedby={fieldError ? 'login-field-error' : undefined}
                disabled={isSubmitting}
                required
              />
            </div>

            <div className="login-field">
              <label htmlFor="login-password" className="login-label">
                Password
              </label>
              <div className="password-input-wrap">
                <input
                  id="login-password"
                  type={showPassword ? 'text' : 'password'}
                  name="password"
                  autoComplete="current-password"
                  className={`login-input password-input ${fieldError ? 'login-input-invalid' : ''}`}
                  value={password}
                  onChange={(e) => {
                    setPassword(e.target.value)
                    if (fieldError) {
                      setFieldError(null)
                    }
                  }}
                  placeholder="Enter your password"
                  aria-invalid={Boolean(fieldError)}
                  aria-describedby={fieldError ? 'login-field-error' : undefined}
                  disabled={isSubmitting}
                  required
                />
                <button
                  type="button"
                  className="password-toggle-btn"
                  aria-label={showPassword ? 'Hide password' : 'Show password'}
                  aria-pressed={showPassword}
                  disabled={isSubmitting}
                  onClick={() => setShowPassword((prev) => !prev)}
                >
                  {showPassword ? 'Hide' : 'Show'}
                </button>
              </div>
              <div id="login-field-error" className="login-inline-error" aria-live="polite">
                {fieldError ?? ''}
              </div>
            </div>

            <button
              type="submit"
              className="btn-secondary login-submit-btn"
              disabled={isSubmitting || !username.trim() || !password}
            >
              {pendingAction === 'password' ? 'Signing in…' : 'Sign in'}
            </button>
          </form>

          <p className="login-footnote">
            Prototype sign-in with signed session cookies. All plant data is simulated.
          </p>
        </main>
      </div>
    </div>
  )
}
