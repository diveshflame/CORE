import { useState } from 'react'
import type { WorkOrderInfo } from '../types'

interface ApprovalBarProps {
  workOrder: WorkOrderInfo
  isLiveDraft: boolean
  isSubmitting: boolean
  feedbackMessage: string | null
  onApprove: (approvedBy: string) => Promise<void>
  onRequestChanges: (requestedBy: string, comment: string) => Promise<void>
}

export function ApprovalBar({
  workOrder,
  isLiveDraft,
  isSubmitting,
  feedbackMessage,
  onApprove,
  onRequestChanges,
}: ApprovalBarProps) {
  const [approver, setApprover] = useState('K. Nakamura (Shift Supervisor)')

  const isDraft = workOrder.status === 'DRAFT'
  const isApproved = workOrder.status === 'APPROVED'
  const isPreview = !isLiveDraft || workOrder.status === 'PREVIEW'

  return (
    <footer className="approval-bar" aria-label="Human approval gate">
      <div className="approval-info">
        <div className="approval-title-row">
          <span className="approval-gate-tag">HUMAN APPROVAL GATE</span>
          <strong className="mono">{workOrder.id}</strong>
          <span className="meta-pill">{workOrder.priority}</span>
          <span className={`wo-status-badge status-${workOrder.status.toLowerCase()}`}>
            {workOrder.status}
          </span>
          {workOrder.assignee && (
            <span className="approval-assignee">Assignee: {workOrder.assignee}</span>
          )}
        </div>

        <div className="approval-parts">
          <span className="parts-prefix">
            {isApproved ? 'Reserved parts:' : 'Parts to reserve on approval:'}
          </span>
          {workOrder.parts_requested.map((p) => (
            <span key={p.part_number} className="reserve-chip">
              <strong className="mono">{p.part_number}</strong> (qty {p.quantity} ·{' '}
              {p.available_quantity} avail)
            </span>
          ))}
        </div>

        {feedbackMessage && <div className="approval-feedback">{feedbackMessage}</div>}
        {isApproved && workOrder.approved_by && (
          <div className="approval-confirmed">
            Approved by {workOrder.approved_by} — parts reserved in plant inventory.
          </div>
        )}
        {isPreview && (
          <div className="approval-hint">
            Nothing is booked until the agent creates a DRAFT work order and an authorized person
            clicks Approve. Run a breakdown prompt above to generate a live DRAFT.
          </div>
        )}
      </div>

      <div className="approval-actions">
        <label className="approver-field">
          <span>Approver</span>
          <input
            type="text"
            value={approver}
            onChange={(e) => setApprover(e.target.value)}
            disabled={!isDraft || isSubmitting}
          />
        </label>

        <button
          type="button"
          className="btn-secondary"
          disabled={!isDraft || isSubmitting}
          onClick={() =>
            void onRequestChanges(approver, 'Requested revision of recovery plan before approval.')
          }
        >
          Request changes
        </button>

        <button
          type="button"
          className="btn-approve"
          disabled={!isDraft || isSubmitting || !approver.trim()}
          onClick={() => void onApprove(approver)}
        >
          {isApproved
            ? 'Approved & Reserved'
            : isSubmitting
              ? 'Processing...'
              : 'Approve & reserve parts'}
        </button>
      </div>
    </footer>
  )
}
