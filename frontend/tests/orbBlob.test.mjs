import assert from 'node:assert/strict'
import test from 'node:test'

import { describeComparedOption, formatDowntimeDuration } from '../src/formatDuration.ts'
import {
  BLOB_LAYERS,
  BLOB_POINTS,
  blobRadiusFactor,
  buildBlobPoints,
  getOrbMotionTargets,
  smoothTowards,
} from '../src/orbBlob.ts'

test('BLOB_LAYERS defines three flat concentric layers with exact scale/alpha progression', () => {
  assert.equal(BLOB_LAYERS.length, 3)
  assert.deepEqual(
    BLOB_LAYERS.map((l) => [l.scale, l.alpha]),
    [
      [1.32, 0.14],
      [1.16, 0.28],
      [1.0, 1],
    ],
  )
  assert.equal(new Set(BLOB_LAYERS.map((l) => l.phaseOffset)).size, 3)
})

test('buildBlobPoints generates 96 closed contour points bounded by amplitude', () => {
  const amp = 0.15
  const pts = buildBlobPoints(75, 75, 40, 1.2, amp)
  assert.equal(pts.length, BLOB_POINTS * 2)
  assert.equal(BLOB_POINTS, 96)
  for (let i = 0; i < pts.length; i += 2) {
    const dist = Math.hypot(pts[i] - 75, pts[i + 1] - 75)
    assert.ok(dist >= 40 * (1 - amp) - 1e-6 && dist <= 40 * (1 + amp) + 1e-6)
  }
  const f = blobRadiusFactor(0.5, 0.2, 0.1)
  assert.ok(f >= 0.9 && f <= 1.1)
})

test('getOrbMotionTargets matches idle, listening, thinking, speaking, and error ranges', () => {
  const idle = getOrbMotionTargets('idle', 0.9, 0)
  assert.equal(idle.amplitude, 0.03)
  assert.equal(idle.dim, 1)

  const listenLow = getOrbMotionTargets('listening', 0, 0)
  const listenHigh = getOrbMotionTargets('listening', 1, 0)
  assert.ok(Math.abs(listenLow.amplitude - 0.05) < 1e-6)
  assert.ok(Math.abs(listenHigh.amplitude - 0.25) < 1e-6)
  assert.ok(listenHigh.scale > listenLow.scale)

  const thinking = getOrbMotionTargets('thinking', 0, 0)
  assert.ok(thinking.speed > idle.speed)

  const speakLow = getOrbMotionTargets('speaking', 0, 0)
  const speakHigh = getOrbMotionTargets('speaking', 1, 0)
  assert.ok(Math.abs(speakLow.amplitude - 0.07) < 1e-6)
  assert.ok(Math.abs(speakHigh.amplitude - 0.3) < 1e-6)
  assert.ok(speakHigh.scale > speakLow.scale)

  const err = getOrbMotionTargets('error', 1, 0)
  assert.equal(err.animate, false)
  assert.equal(err.amplitude, 0)
  assert.ok(err.dim < 1)

  assert.equal(smoothTowards(0, 1, 0.25), 0.25)
})

test('formatDowntimeDuration formats minutes, hours, and days cleanly', () => {
  assert.equal(formatDowntimeDuration(0), '0 min')
  assert.equal(formatDowntimeDuration(35), '35 min')
  assert.equal(formatDowntimeDuration(205), '3.4 h')
  assert.equal(formatDowntimeDuration(240), '4 h')
  assert.equal(formatDowntimeDuration(7200), '5 days')
  assert.equal(formatDowntimeDuration(2880), '2 days')
  assert.equal(
    describeComparedOption('Option C: Full spindle frame dismount & bench rebuild'),
    'full spindle frame dismount & bench rebuild',
  )
  assert.equal(
    describeComparedOption('Option B: OEM primary part (5-day lead time)'),
    'OEM primary part (5-day lead time)',
  )
})
