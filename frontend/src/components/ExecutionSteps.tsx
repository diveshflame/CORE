import type { ExecutionStep } from '../types'

interface ExecutionStepsProps {
  steps: ExecutionStep[]
  lotoProcedureId: string
  matchedIncidentNumber?: number | null
  isApproved: boolean
  embedded?: boolean
  onToggleStep: (stepNumber: number, completed: boolean) => void
}

function findLotoStep(steps: ExecutionStep[]): ExecutionStep | undefined {
  return (
    steps.find((s) => /loto|zero[- ]energy/i.test(s.instruction)) ?? steps[0]
  )
}

export function ExecutionSteps({
  steps,
  lotoProcedureId,
  matchedIncidentNumber,
  isApproved,
  embedded = false,
  onToggleStep,
}: ExecutionStepsProps) {
  const completedCount = steps.filter((s) => s.completed).length
  const progressPct = steps.length > 0 ? Math.round((completedCount / steps.length) * 100) : 0
  const lotoStep = findLotoStep(steps)
  const lotoDone = lotoStep ? lotoStep.completed : true
  const nextStepNumber = steps.find((s) => !s.completed)?.step ?? null

  return (
    <section className={embedded ? 'panel-embedded' : 'panel'} aria-label="Execution steps">
      <div className="panel-header">
        <div>
          <h2 className="panel-title">Execution steps</h2>
          <p className="panel-caption">
            Guided recovery checklist · Mandatory prerequisite: LOTO #{lotoProcedureId}
          </p>
        </div>
        <span className="progress-pill mono">
          {completedCount} / {steps.length} done ({progressPct}%)
        </span>
      </div>

      <div className="steps-progress-track">
        <div className="steps-progress-fill" style={{ width: `${progressPct}%` }} />
      </div>

      {!isApproved && (
        <div className="steps-readonly-banner">
          Read-only until work order is APPROVED. Approve work order and reserve parts first before
          ticking execution steps.
        </div>
      )}

      <ol className="steps-list">
        {steps.map((step) => {
          const isLocked = lotoStep !== undefined && step.step > lotoStep.step && !lotoDone
          const isDisabled = !isApproved || isLocked
          const isNext = isApproved && step.step === nextStepNumber && !isLocked
          return (
            <li
              key={step.step}
              className={`step-item ${step.completed ? 'step-done' : ''} ${isNext ? 'step-next' : ''} ${isDisabled ? 'step-locked' : ''}`}
            >
              <label className="step-label">
                <input
                  type="checkbox"
                  checked={step.completed}
                  disabled={isDisabled}
                  onChange={(e) => onToggleStep(step.step, e.target.checked)}
                />
                <span className="step-num mono">0{step.step}</span>
                <span className="step-body">
                  <span className="step-instruction">{step.instruction}</span>
                  <span className="step-tags">
                    {step.torque_nm ? <span className="step-tag">Torque {step.torque_nm} Nm</span> : null}
                    {step.tool ? <span className="step-tag">Tool #{step.tool}</span> : null}
                    {(step.torque_nm || step.tool) && matchedIncidentNumber ? (
                      <span
                        className="step-tag provenance-tag"
                        title="Field-recorded value from maintenance history, not manual-certified"
                      >
                        Based on past incident INC-{matchedIncidentNumber}
                      </span>
                    ) : null}
                    {isLocked && lotoStep && (
                      <span className="step-tag locked-tag">
                        Locked until Step 0{lotoStep.step} (LOTO)
                      </span>
                    )}
                    {isNext && <span className="step-tag next-tag">Next step</span>}
                  </span>
                </span>
              </label>
            </li>
          )
        })}
      </ol>
    </section>
  )
}
