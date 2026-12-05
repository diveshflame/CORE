import assert from 'node:assert/strict'
import test from 'node:test'

import { getToolDisplayLabel, summarizeToolCalls } from '../src/toolLabels.ts'

test('getToolDisplayLabel maps all known ADK tools to human-readable labels', () => {
  assert.equal(getToolDisplayLabel('get_maintenance_history'), 'Maintenance history')
  assert.equal(getToolDisplayLabel('search_manuals'), 'Manual search')
  assert.equal(getToolDisplayLabel('check_inventory'), 'Inventory check')
  assert.equal(getToolDisplayLabel('find_approved_alternates'), 'Approved alternatives')
  assert.equal(getToolDisplayLabel('get_supplier_lead_time'), 'Supplier lead time')
  assert.equal(getToolDisplayLabel('draft_work_order'), 'Work order drafted')
  assert.equal(getToolDisplayLabel('custom_check'), 'custom check')
})

test('summarizeToolCalls groups repeated calls in order of first appearance', () => {
  const chips = summarizeToolCalls([
    { name: 'get_maintenance_history', args: { machine_id: 'K-402' } },
    { name: 'search_manuals', args: { query: 'E-914' } },
    { name: 'check_inventory', args: { part_number: 'SKF-7014' } },
    { name: 'check_inventory', args: { part_number: 'SR-402' } },
    { name: 'draft_work_order', args: { machine_id: 'K-402' } },
  ])
  assert.deepEqual(
    chips.map((c) => c.label),
    ['Maintenance history', 'Manual search', 'Inventory check x2', 'Work order drafted'],
  )
})
