import type { ExecutionStep } from '../types'

interface ExecutionStepsProps {
  steps: ExecutionStep[]
  lotoProcedureId: string
  onToggleStep: (stepNumber: number, completed: boolean) => void
}

export function ExecutionSteps({
  steps,
  lotoProcedureId,
  onToggleStep,
}: ExecutionStepsProps) {
  const completedCount = steps.filter((s) => s.completed).length
  const progressPct = steps.length > 0 ? Math.round((completedCount / steps.length) * 100) : 0
  const nextStepNumber = steps.find((s) => !s.completed)?.step ?? null

  return (
    <section className="panel" aria-label="Execution steps">
      <div className="panel-header">
        <div>
          <h2 className="panel-title">Execution Steps</h2>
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

      <ol className="steps-list">
        {steps.map((step) => {
          const isNext = step.step === nextStepNumber
          return (
            <li
              key={step.step}
              className={`step-item ${step.completed ? 'step-done' : ''} ${isNext ? 'step-next' : ''}`}
            >
              <label className="step-label">
                <input
                  type="checkbox"
                  checked={step.completed}
                  onChange={(e) => onToggleStep(step.step, e.target.checked)}
                />
                <span className="step-num mono">0{step.step}</span>
                <span className="step-body">
                  <span className="step-instruction">{step.instruction}</span>
                  <span className="step-tags">
                    {step.torque_nm ? <span className="step-tag">Torque {step.torque_nm} Nm</span> : null}
                    {step.tool ? <span className="step-tag">Tool #{step.tool}</span> : null}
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
