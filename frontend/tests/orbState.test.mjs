import assert from 'node:assert/strict'
import test from 'node:test'

import {
  computeWaveformScales,
  deriveOrbState,
  getOrbAriaLabel,
  getOrbStatusText,
} from '../src/orbState.ts'
import { computePcmRmsLevel } from '../src/voiceClient.ts'

test('deriveOrbState maps real voice and chat states accurately', () => {
  assert.equal(deriveOrbState({ voiceStatus: 'idle', isSending: false, hasError: false }), 'idle')
  assert.equal(
    deriveOrbState({ voiceStatus: 'listening', isSending: false, hasError: false }),
    'listening',
  )
  assert.equal(
    deriveOrbState({ voiceStatus: 'connecting', isSending: false, hasError: false }),
    'listening',
  )
  assert.equal(
    deriveOrbState({ voiceStatus: 'processing', isSending: false, hasError: false }),
    'thinking',
  )
  assert.equal(
    deriveOrbState({ voiceStatus: 'idle', isSending: true, hasError: false }),
    'thinking',
  )
  assert.equal(
    deriveOrbState({ voiceStatus: 'speaking', isSending: false, hasError: false }),
    'speaking',
  )
  assert.equal(
    deriveOrbState({ voiceStatus: 'idle', isSending: false, hasError: true }),
    'error',
  )
})

test('getOrbStatusText and getOrbAriaLabel return clear sentence-case copy', () => {
  assert.equal(getOrbStatusText('idle'), 'Tap to talk or hold Space')
  assert.equal(getOrbStatusText('listening'), 'Listening…')
  assert.equal(getOrbStatusText('thinking'), 'Checking history, manuals and stock…')
  assert.equal(getOrbStatusText('thinking', 'search_manuals'), 'Running search_manuals…')
  assert.equal(getOrbStatusText('speaking'), 'Speaking summary…')
  assert.match(getOrbStatusText('error'), /typed input still works/i)
  assert.match(getOrbAriaLabel('idle'), /Tap to talk/i)
  assert.match(getOrbAriaLabel('speaking'), /Stop spoken audio/i)
})

test('computeWaveformScales stays flat when inactive and reacts in [0.18, 1] when active', () => {
  const idleBars = computeWaveformScales(0.8, false)
  assert.equal(idleBars.length, 11)
  assert.ok(idleBars.every((v) => v === 0.18))

  const activeBars = computeWaveformScales(0.7, true)
  assert.equal(activeBars.length, 11)
  assert.ok(activeBars.every((v) => v >= 0.18 && v <= 1))
  assert.ok(Math.max(...activeBars) > 0.6)
})

test('computePcmRmsLevel returns 0 for silence and positive clamped level for speech', () => {
  assert.equal(computePcmRmsLevel(new Float32Array(0)), 0)
  assert.equal(computePcmRmsLevel(new Float32Array([0, 0, 0, 0])), 0)
  const speech = new Float32Array([0.1, -0.1, 0.1, -0.1])
  const lvl = computePcmRmsLevel(speech)
  assert.ok(lvl > 0.4 && lvl <= 1)
  const loud = new Float32Array([1, -1, 1, -1])
  assert.equal(computePcmRmsLevel(loud), 1)
})
