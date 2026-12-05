import assert from 'node:assert/strict'
import test from 'node:test'

import {
  getOverlayCloseEffects,
  getVoiceOverlayCaption,
  getVoiceOverlayStatusText,
} from '../src/voiceOverlayState.ts'

test('getVoiceOverlayStatusText maps all five overlay orb states', () => {
  assert.equal(getVoiceOverlayStatusText('idle'), 'Tap or hold to talk')
  assert.equal(getVoiceOverlayStatusText('listening'), 'Listening…')
  assert.equal(getVoiceOverlayStatusText('thinking'), 'Checking history, manuals and stock…')
  assert.equal(getVoiceOverlayStatusText('thinking', 'Manual search'), 'Running Manual search…')
  assert.equal(getVoiceOverlayStatusText('speaking'), 'Speaking summary…')
  assert.equal(getVoiceOverlayStatusText('error'), 'Voice unavailable — type instead')
})

test('getVoiceOverlayCaption shows transcript when listening, spoken text or refusal when speaking', () => {
  assert.equal(
    getVoiceOverlayCaption({
      orbState: 'listening',
      liveTranscript: 'CNC K-402 alarm E-914…',
      spokenCaption: null,
      refusalCaption: null,
    }),
    'CNC K-402 alarm E-914…',
  )
  assert.equal(
    getVoiceOverlayCaption({
      orbState: 'speaking',
      liveTranscript: null,
      spokenCaption: 'Matched incident 8821.',
      refusalCaption: null,
    }),
    'Matched incident 8821.',
  )
  const refusal =
    "I can't approve work orders by voice. Please review the plan and approve on the screen."
  assert.equal(
    getVoiceOverlayCaption({
      orbState: 'speaking',
      liveTranscript: null,
      spokenCaption: null,
      refusalCaption: refusal,
    }),
    refusal,
  )
  assert.equal(
    getVoiceOverlayCaption({
      orbState: 'idle',
      liveTranscript: null,
      spokenCaption: null,
      refusalCaption: refusal,
    }),
    refusal,
  )
})

test('getOverlayCloseEffects stops audio/listening on close and picks focus target', () => {
  assert.deepEqual(getOverlayCloseEffects('speaking', 'orb'), {
    stopAudio: true,
    stopListening: false,
    focusTarget: 'orb',
  })
  assert.deepEqual(getOverlayCloseEffects('listening', 'input'), {
    stopAudio: false,
    stopListening: true,
    focusTarget: 'input',
  })
  assert.deepEqual(getOverlayCloseEffects('idle', 'input'), {
    stopAudio: false,
    stopListening: false,
    focusTarget: 'input',
  })
})
