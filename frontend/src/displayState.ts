import type { RecoveryPlan, WorkOrderInfo } from './types'

export interface WorkspaceDisplayInput {
  plan: RecoveryPlan | null
  workOrder: WorkOrderInfo | null
  isLiveDraft: boolean
}

/**
 * Recovery plan and execution steps appear only after a real agent response
 * or a persisted work order from PostgreSQL — never from static preview mocks.
 */
export function shouldShowRecoveryWorkspace(input: WorkspaceDisplayInput): boolean {
  return input.plan !== null || (input.workOrder !== null && input.isLiveDraft)
}

/**
 * The human approval gate appears only for a live/persisted work order.
 */
export function shouldShowApprovalGate(
  input: Pick<WorkspaceDisplayInput, 'workOrder' | 'isLiveDraft'>,
): boolean {
  return input.workOrder !== null && input.isLiveDraft && input.workOrder.status !== 'PREVIEW'
}

/**
 * Approval buttons are enabled only for a live DRAFT work order.
 */
export function canApproveWorkOrder(
  input: Pick<WorkspaceDisplayInput, 'workOrder' | 'isLiveDraft'>,
): boolean {
  return shouldShowApprovalGate(input) && input.workOrder?.status === 'DRAFT'
}
