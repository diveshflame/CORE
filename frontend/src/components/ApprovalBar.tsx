import { useRef, useState } from 'react'
import type { RecoveryPart, WorkOrderInfo } from '../types'
import { OverlayDialog, type OverlayCloseReason } from './OverlayDialog'

interface ApprovalBarProps {
  workOrder: WorkOrderInfo
  planParts?: RecoveryPart[]
  defaultApprover?: string
  isLiveDraft: boolean
  isSubmitting: boolean
  isRevising?: boolean
  feedbackMessage: string | null
  onApprove: (approvedBy: string) => Promise<void>
  onRequestChanges: (requestedBy: string, comment: string) => Promise<void>
}

export function ApprovalBar({
  workOrder,
  planParts = [],
  defaultApprover = 'K. Nakamura (Shift Supervisor)',
  isLiveDraft,
  isSubmitting,
  isRevising = false,
  feedbackMessage,
  onApprove,
  onRequestChanges,
}: ApprovalBarProps) {
  const [approver, setApprover] = useState(defaultApprover)
  const [showChangeModal, setShowChangeModal] = useState(false)
  const [changeNotes, setChangeNotes] = useState('')
  const [confirmDiscard, setConfirmDiscard] = useState(false)
  const notesTextareaRef = useRef<HTMLTextAreaElement | null>(null)

  const isDraft = workOrder.status === 'DRAFT'
  const isApproved = workOrder.status === 'APPROVED'
  const isPreview = !isLiveDraft || workOrder.status === 'PREVIEW'
  const hasOutOfStockPart = workOrder.parts_requested.some(
    (p) => p.available_quantity < p.quantity,
  )
  const alternateMap = new Map(
    planParts.filter((p) => p.is_alternate).map((p) => [p.part_number.toUpperCase(), p]),
  )

  function handleCloseChangeModal(reason: OverlayCloseReason) {
    if (reason === 'backdrop' && changeNotes.trim().length > 0) {
      setConfirmDiscard(true)
      return
    }
    // Keep draft text if closed by accident (Esc / Cancel)
    setConfirmDiscard(false)
    setShowChangeModal(false)
  }

  function handleDiscardAndClose() {
    setChangeNotes('')
    setConfirmDiscard(false)
    setShowChangeModal(false)
  }

  async function handleSubmitChangeRequest() {
    const trimmed = changeNotes.trim()
    if (!trimmed || isSubmitting) {
      return
    }
    setConfirmDiscard(false)
    setShowChangeModal(false)
    setChangeNotes('')
    await onRequestChanges(approver, trimmed)
  }

  return (
    <footer className="approval-bar" aria-label="Human approval gate">
      <div className="approval-info">
        <div className="approval-title-row">
          <span className="approval-gate-tag">Human approval required</span>
          <strong className="mono">{workOrder.id}</strong>
          <span className="meta-pill">{workOrder.priority}</span>
          <span className={`wo-status-badge status-${workOrder.status.toLowerCase()}`}>
            {workOrder.status.replace(/_/g, ' ')}
          </span>
          {hasOutOfStockPart && !isApproved && (
            <span className="wo-status-badge status-out_of_stock">OUT OF STOCK</span>
          )}
          {workOrder.assignee && (
            <span className="approval-assignee">Assignee: {workOrder.assignee}</span>
          )}
        </div>

        <div className="approval-parts">
          <span className="parts-prefix">
            {isApproved ? 'Reserved parts:' : 'Parts to reserve on approval:'}
          </span>
          {workOrder.parts_requested.map((p) => {
            const isOos = p.available_quantity < p.quantity
            const altMeta = alternateMap.get(p.part_number.toUpperCase())
            return (
              <span
                key={p.part_number}
                className={`reserve-chip ${isOos ? 'reserve-chip-oos' : ''}`}
              >
                <strong className="mono">{p.part_number}</strong> (qty {p.quantity} ·{' '}
                {isOos ? 'OUT OF STOCK' : `${p.available_quantity} avail`})
                {altMeta && (
                  <span className="alt-badge">
                    Approved Alt{altMeta.approval_ref ? ` · ${altMeta.approval_ref}` : ''}
                  </span>
                )}
              </span>
            )
          })}
        </div>

        {hasOutOfStockPart && isDraft && (
          <div className="approval-oos-warning">
            One or more requested parts are out of stock. Request changes or use an approved
            in-stock alternate before approving.
          </div>
        )}

        {feedbackMessage && <div className="approval-feedback">{feedbackMessage}</div>}
        {workOrder.status === 'CHANGES_REQUESTED' && workOrder.review_notes && (
          <div className="approval-feedback">
            <strong>Requested changes:</strong> {workOrder.review_notes}
            {isRevising
              ? ` — C.O.R.E. is revising ${workOrder.id} back to DRAFT…`
              : ` — awaiting revised DRAFT for ${workOrder.id}.`}
          </div>
        )}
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
          onClick={() => {
            setConfirmDiscard(false)
            setShowChangeModal(true)
          }}
        >
          Request changes
        </button>

        <button
          type="button"
          className="btn-approve"
          disabled={!isDraft || isSubmitting || !approver.trim() || hasOutOfStockPart}
          onClick={() => void onApprove(approver)}
        >
          {isApproved
            ? 'Approved and reserved'
            : isSubmitting
              ? 'Processing…'
              : 'Approve work order and reserve parts'}
        </button>
      </div>

      <OverlayDialog
        open={showChangeModal && isDraft}
        variant="modal"
        titleId="request-changes-modal-title"
        initialFocusRef={notesTextareaRef}
        onRequestClose={handleCloseChangeModal}
      >
        <div className="overlay-header">
          <h2 id="request-changes-modal-title" className="overlay-title">
            Request changes to {workOrder.id}
          </h2>
          <button
            type="button"
            className="btn-secondary btn-compact"
            onClick={() => handleCloseChangeModal('button')}
          >
            Close
          </button>
        </div>

        <label className="change-notes-label">
          <span>Review notes (required)</span>
          <textarea
            ref={notesTextareaRef}
            className="change-notes-input"
            rows={4}
            value={changeNotes}
            onChange={(e) => {
              setChangeNotes(e.target.value)
              if (confirmDiscard) {
                setConfirmDiscard(false)
              }
            }}
            placeholder="Describe what C.O.R.E. should revise (e.g., use approved alternate FAG-B7014-C)…"
            disabled={isSubmitting}
          />
        </label>

        {confirmDiscard && (
          <div className="discard-confirm-bar" role="alert">
            <span>You have unsaved review notes. Discard your draft or keep editing?</span>
            <div className="discard-confirm-actions">
              <button
                type="button"
                className="btn-secondary btn-compact"
                onClick={() => {
                  setConfirmDiscard(false)
                  notesTextareaRef.current?.focus()
                }}
              >
                Keep editing
              </button>
              <button
                type="button"
                className="btn-danger btn-compact"
                onClick={handleDiscardAndClose}
              >
                Discard draft
              </button>
            </div>
          </div>
        )}

        <div className="overlay-footer">
          <button
            type="button"
            className="btn-secondary"
            disabled={isSubmitting}
            onClick={() => handleCloseChangeModal('button')}
          >
            Cancel
          </button>
          <button
            type="button"
            className="btn-primary"
            disabled={isSubmitting || !changeNotes.trim()}
            onClick={() => void handleSubmitChangeRequest()}
          >
            Send
          </button>
        </div>
      </OverlayDialog>
    </footer>
  )
}
