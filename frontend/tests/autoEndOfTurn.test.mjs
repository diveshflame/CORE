import assert from 'node:assert/strict'
import test from 'node:test'

import {
  createAutoEndOfTurnState,
  MAX_TURN_MS,
  NO_SPEECH_TIMEOUT_MS,
  SILENCE_END_MS,
  stepAutoEndOfTurn,
} from '../src/autoEndOfTurn.ts'

function runSequence(segments, stepMs = 100) {
  let state = createAutoEndOfTurnState()
  let lastAction = 'continue'
  for (const seg of segments) {
    const steps = Math.ceil(seg.durationMs / stepMs)
    for (let i = 0; i < steps; i += 1) {
      const res = stepAutoEndOfTurn(state, {
        level: seg.level,
        dtMs: stepMs,
        holdMode: Boolean(seg.holdMode),
      })
      state = res.state
      lastAction = res.action
      if (lastAction !== 'continue') {
        return { action: lastAction, state }
      }
    }
  }
  return { action: lastAction, state }
}

test('normal speech followed by 1200ms silence ends turn automatically', () => {
  const res = runSequence([
    { level: 0.01, durationMs: 300 }, // ambient calibration
    { level: 0.25, durationMs: 1200 }, // speech
    { level: 0.01, durationMs: SILENCE_END_MS }, // trailing silence
  ])
  assert.equal(res.action, 'auto_send')
})

test('short mid-sentence pause under 1200ms does not cut off', () => {
  const mid = runSequence([
    { level: 0.01, durationMs: 300 },
    { level: 0.25, durationMs: 800 },
    { level: 0.01, durationMs: 1000 }, // 1s pause (< 1200ms)
    { level: 0.22, durationMs: 600 }, // resumed speech
  ])
  assert.equal(mid.action, 'continue')
  assert.equal(mid.state.speechStarted, true)
})

test('steady background noise never triggers speech and cancels at no-speech timeout', () => {
  const res = runSequence([
    { level: 0.14, durationMs: 300 }, // steady fan/music noise floor
    { level: 0.15, durationMs: NO_SPEECH_TIMEOUT_MS }, // steady noise stays below startThreshold (0.20)
  ])
  assert.equal(res.action, 'cancel_no_speech')
  assert.equal(res.state.speechStarted, false)
})

test('continuous loud sound above threshold never ends before 30s hard cap', () => {
  const beforeCap = runSequence([
    { level: 0.01, durationMs: 300 },
    { level: 0.3, durationMs: MAX_TURN_MS - 1000 },
  ])
  assert.equal(beforeCap.action, 'continue')

  const atCap = runSequence([
    { level: 0.01, durationMs: 300 },
    { level: 0.3, durationMs: MAX_TURN_MS },
  ])
  assert.equal(atCap.action, 'auto_send')
})

test('silence only gives cancel_no_speech and <400ms blip gives cancel_too_short', () => {
  const silent = runSequence([{ level: 0.005, durationMs: NO_SPEECH_TIMEOUT_MS + 200 }])
  assert.equal(silent.action, 'cancel_no_speech')

  const blip = runSequence([
    { level: 0.01, durationMs: 300 },
    { level: 0.3, durationMs: 200 }, // < 400ms
    { level: 0.01, durationMs: SILENCE_END_MS },
  ])
  assert.equal(blip.action, 'cancel_too_short')
})

test('hold-to-talk mode never auto-ends while held', () => {
  const res = runSequence([
    { level: 0.01, durationMs: 300, holdMode: true },
    { level: 0.25, durationMs: 1000, holdMode: true },
    { level: 0.01, durationMs: 5000, holdMode: true },
  ])
  assert.equal(res.action, 'continue')
})
