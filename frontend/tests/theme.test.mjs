import assert from 'node:assert/strict'
import test from 'node:test'

import { parseThemeMode, toggleThemeMode } from '../src/theme.ts'

test('parseThemeMode falls back to provided system theme for unknown or missing values', () => {
  assert.equal(parseThemeMode(null, 'light'), 'light')
  assert.equal(parseThemeMode(undefined, 'light'), 'light')
  assert.equal(parseThemeMode('', 'dark'), 'dark')
  assert.equal(parseThemeMode('auto', 'light'), 'light')
})

test('parseThemeMode respects explicit stored dark or light preference over fallback', () => {
  assert.equal(parseThemeMode('light', 'dark'), 'light')
  assert.equal(parseThemeMode('dark', 'light'), 'dark')
})

test('toggleThemeMode alternates cleanly between dark and light', () => {
  assert.equal(toggleThemeMode('dark'), 'light')
  assert.equal(toggleThemeMode('light'), 'dark')
})
