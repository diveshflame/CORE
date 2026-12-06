import { useState } from 'react'
import type { AlarmInfo, RecoveryOption, RecoveryPlan } from '../types'
import { ExecutionSteps } from './ExecutionSteps'
import { FaultEvidence } from './FaultEvidence'
import { RecommendedPlan } from './RecommendedPlan'

export type CaseFileTab = 'plan' | 'evidence' | 'steps'

interface CaseFileProps {
  plan: RecoveryPlan | null
  sources: string[]
  alarm: AlarmInfo | null
  downtimeCostPerMin: number
  isApproved: boolean
  isSelectingOption: boolean
  hasLiveWorkspace: boolean
  onSelectOption: (option: RecoveryOption) => Promise<void>
  onToggleStep: (stepNumber: number, completed: boolean) => void
}

export function CaseFile({
  plan,
  sources,
  alarm,
  downtimeCostPerMin,
  isApproved,
  isSelectingOption,
  hasLiveWorkspace,
  onSelectOption,
  onToggleStep,
}: CaseFileProps) {
  const [activeTab, setActiveTab] = useState<CaseFileTab>('plan')

  return (
    <section className="panel case-file-panel" aria-label="Case file">
      <div className="case-file-header">
        <div className="case-file-title-row">
          <h2 className="panel-title">Case file</h2>
          <span className="meta-pill">Simulated plant data</span>
        </div>

        {hasLiveWorkspace && plan ? (
          <div className="case-finding-summary" aria-label="C.O.R.E. finding">
            <span className="finding-tag">C.O.R.E. finding</span>
            <p className="finding-text">{plan.finding}</p>
          </div>
        ) : (
          <div className="case-empty-intro">
            <p className="case-empty-desc">
              Voice-first AI recovery agent for industrial machine breakdowns. Diagnoses faults from
              manuals, maintenance history and spare-part inventory, then stages a DRAFT work order
              for human approval.
            </p>
            <div className="how-it-works-strip" aria-label="How it works">
              <div className="how-step">
                <span className="how-step-num">1</span>
                <div>
                  <strong>Report the fault</strong>
                  <p>Tap the orb, hold Space or type a breakdown report.</p>
                </div>
              </div>
              <div className="how-step">
                <span className="how-step-num">2</span>
                <div>
                  <strong>Grounded ADK diagnosis</strong>
                  <p>Searches manuals, history, stock and approved alternates.</p>
                </div>
              </div>
              <div className="how-step">
                <span className="how-step-num">3</span>
                <div>
                  <strong>Human approval gate</strong>
                  <p>Review the DRAFT work order and approve on screen.</p>
                </div>
              </div>
            </div>
          </div>
        )}

        <div className="case-tabs" role="tablist" aria-label="Case file sections">
          <button
            type="button"
            role="tab"
            id="tab-plan"
            aria-selected={activeTab === 'plan'}
            aria-controls="panel-plan"
            className={`case-tab-btn ${activeTab === 'plan' ? 'case-tab-active' : ''}`}
            onClick={() => setActiveTab('plan')}
          >
            Plan
          </button>
          <button
            type="button"
            role="tab"
            id="tab-evidence"
            aria-selected={activeTab === 'evidence'}
            aria-controls="panel-evidence"
            className={`case-tab-btn ${activeTab === 'evidence' ? 'case-tab-active' : ''}`}
            onClick={() => setActiveTab('evidence')}
          >
            Evidence
          </button>
          <button
            type="button"
            role="tab"
            id="tab-steps"
            aria-selected={activeTab === 'steps'}
            aria-controls="panel-steps"
            className={`case-tab-btn ${activeTab === 'steps' ? 'case-tab-active' : ''}`}
            onClick={() => setActiveTab('steps')}
          >
            Steps
            {hasLiveWorkspace && plan ? ` (${plan.steps.length})` : ''}
          </button>
        </div>
      </div>

      <div className="case-file-body">
        {activeTab === 'plan' && (
          <div id="panel-plan" role="tabpanel" aria-labelledby="tab-plan">
            {hasLiveWorkspace && plan ? (
              <RecommendedPlan
                plan={plan}
                sources={sources}
                downtimeCostPerMin={downtimeCostPerMin}
                isSelectingOption={isSelectingOption}
                hideFindingBanner
                onSelectOption={onSelectOption}
              />
            ) : (
              <div className="case-tab-empty">
                <p>
                  No live recovery plan yet. Start a voice report or click a K-402 demo card in the
                  conversation column to generate a source-backed plan.
                </p>
              </div>
            )}
          </div>
        )}

        {activeTab === 'evidence' && (
          <div id="panel-evidence" role="tabpanel" aria-labelledby="tab-evidence">
            <FaultEvidence alarm={alarm} embedded />
          </div>
        )}

        {activeTab === 'steps' && (
          <div id="panel-steps" role="tabpanel" aria-labelledby="tab-steps">
            {hasLiveWorkspace && plan ? (
              <ExecutionSteps
                steps={plan.steps}
                lotoProcedureId={plan.loto_procedure_id}
                matchedIncidentNumber={plan.matched_incident_number}
                isApproved={isApproved}
                embedded
                onToggleStep={onToggleStep}
              />
            ) : (
              <div className="case-tab-empty">
                <p>
                  Execution steps appear here once C.O.R.E. drafts a recovery plan. Steps remain
                  read-only until the work order is approved and LOTO #E-12 is verified first.
                </p>
              </div>
            )}
          </div>
        )}
      </div>
    </section>
  )
}
