import assert from 'node:assert/strict'
import test from 'node:test'

import {
  canApproveWorkOrder,
  shouldShowApprovalGate,
  shouldShowRecoveryWorkspace,
} from '../src/displayState.ts'
import { INITIAL_PLAN, INITIAL_PREVIEW_WORK_ORDER } from '../src/mockData.ts'

test('initial empty state hides recovery workspace and approval gate', () => {
  const initial = { plan: null, workOrder: null, isLiveDraft: false }
  assert.equal(shouldShowRecoveryWorkspace(initial), false)
  assert.equal(shouldShowApprovalGate(initial), false)
  assert.equal(canApproveWorkOrder(initial), false)
})

test('non-live or PREVIEW work order never enables approval gate', () => {
  const preview = {
    plan: null,
    workOrder: INITIAL_PREVIEW_WORK_ORDER,
    isLiveDraft: false,
  }
  assert.equal(shouldShowRecoveryWorkspace(preview), false)
  assert.equal(shouldShowApprovalGate(preview), false)
  assert.equal(canApproveWorkOrder(preview), false)

  const previewFlaggedLive = {
    plan: null,
    workOrder: INITIAL_PREVIEW_WORK_ORDER,
    isLiveDraft: true,
  }
  assert.equal(shouldShowApprovalGate(previewFlaggedLive), false)
  assert.equal(canApproveWorkOrder(previewFlaggedLive), false)
})

test('live agent plan and DRAFT work order show workspace and enable approval', () => {
  const liveDraft = {
    plan: INITIAL_PLAN,
    workOrder: { ...INITIAL_PREVIEW_WORK_ORDER, status: 'DRAFT' },
    isLiveDraft: true,
  }
  assert.equal(shouldShowRecoveryWorkspace(liveDraft), true)
  assert.equal(shouldShowApprovalGate(liveDraft), true)
  assert.equal(canApproveWorkOrder(liveDraft), true)
})

test('persisted APPROVED work order shows workspace and gate but disables approve button', () => {
  const approved = {
    plan: INITIAL_PLAN,
    workOrder: { ...INITIAL_PREVIEW_WORK_ORDER, status: 'APPROVED' },
    isLiveDraft: true,
  }
  assert.equal(shouldShowRecoveryWorkspace(approved), true)
  assert.equal(shouldShowApprovalGate(approved), true)
  assert.equal(canApproveWorkOrder(approved), false)
})
