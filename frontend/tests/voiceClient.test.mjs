import assert from 'node:assert/strict'
import test from 'node:test'

import { buildVoiceWsUrl } from '../src/voiceClient.ts'

test('uses wss:// with window.location.host over https and never localhost', () => {
  const url = buildVoiceWsUrl(
    { protocol: 'https:', host: 'core-app-abc123-el.a.run.app' },
    'sess-42',
    'K-402',
    'M. Vasquez',
  )
  assert.equal(
    url,
    'wss://core-app-abc123-el.a.run.app/api/voice/sess-42?machine_id=K-402&technician=M.+Vasquez',
  )
  assert.ok(!url.includes('localhost'))
})

test('uses ws:// with window.location.host over http', () => {
  const url = buildVoiceWsUrl(
    { protocol: 'http:', host: '127.0.0.1:8080' },
    'sess-1',
    'K-402',
    'Tech',
  )
  assert.equal(url, 'ws://127.0.0.1:8080/api/voice/sess-1?machine_id=K-402&technician=Tech')
})
