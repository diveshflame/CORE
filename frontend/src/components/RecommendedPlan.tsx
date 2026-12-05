import { useState } from 'react'
import { fetchSourceDetail } from '../api'
import type { RecoveryOption, RecoveryPlan, SourceDetail } from '../types'

interface RecommendedPlanProps {
  plan: RecoveryPlan
  sources: string[]
  downtimeCostPerMin: number
  isSelectingOption?: boolean
  onSelectOption?: (option: RecoveryOption) => Promise<void>
}

function describeSource(sourceId: string): { kind: string; label: string } {
  if (sourceId.startsWith('INC-')) {
    return { kind: 'History', label: `Past Incident #${sourceId.replace('INC-', '')}` }
  }
  if (sourceId.startsWith('LOTO-')) {
    return { kind: 'Safety SOP', label: `LOTO Procedure ${sourceId.replace('LOTO-', '')}` }
  }
  if (sourceId.startsWith('MAN-')) {
    return { kind: 'Manual', label: `Maintenance Manual (${sourceId})` }
  }
  if (sourceId.startsWith('SOP-')) {
    return { kind: 'SOP', label: `Repair SOP (${sourceId})` }
  }
  if (sourceId.startsWith('INV-')) {
    return { kind: 'Inventory', label: `Inventory ${sourceId.replace('INV-', '')}` }
  }
  if (sourceId.startsWith('ENG-ALT-')) {
    return { kind: 'Approved Alt', label: `Engineering Approval ${sourceId}` }
  }
  if (sourceId.startsWith('SUP-')) {
    return { kind: 'Supplier', label: `Supplier Lead Time (${sourceId})` }
  }
  return { kind: 'Record', label: sourceId }
}

export function RecommendedPlan({
  plan,
  sources,
  downtimeCostPerMin,
  isSelectingOption = false,
  onSelectOption,
}: RecommendedPlanProps) {
  const [showCompare, setShowCompare] = useState(false)
  const [selectedSourceId, setSelectedSourceId] = useState<string | null>(null)
  const [sourceDetail, setSourceDetail] = useState<SourceDetail | null>(null)
  const [sourceLoading, setSourceLoading] = useState(false)
  const [sourceError, setSourceError] = useState<string | null>(null)

  const allInStock = plan.parts.length > 0 && plan.parts.every((p) => p.in_stock)
  const consideredSources = Array.from(new Set(plan.considered_sources ?? []))
  const consideredSet = new Set(consideredSources)
  const mergedSources = Array.from(
    new Set([...plan.sources, ...sources].filter((s) => !consideredSet.has(s))),
  )

  // D4: Compute savings from actual compared alternative (not a hardcoded 240-min baseline)
  const alternativeOptions = plan.options_compared.filter((opt) => !opt.recommended)
  const baselineOption =
    alternativeOptions.length > 0
      ? alternativeOptions.reduce((longest, curr) =>
          curr.estimated_recovery_min > longest.estimated_recovery_min ? curr : longest,
        )
      : null
  const minutesSaved = baselineOption
    ? Math.max(0, baselineOption.estimated_recovery_min - plan.estimated_recovery_min)
    : null
  const dollarsSaved = minutesSaved !== null ? minutesSaved * downtimeCostPerMin : null

  const primaryOption =
    plan.options_compared.find((opt) => opt.recommended) ?? plan.options_compared[0]

  async function handleInspectSource(sourceId: string) {
    if (selectedSourceId === sourceId) {
      setSelectedSourceId(null)
      setSourceDetail(null)
      setSourceError(null)
      return
    }
    setSelectedSourceId(sourceId)
    setSourceLoading(true)
    setSourceError(null)
    setSourceDetail(null)
    try {
      const detail = await fetchSourceDetail(sourceId)
      setSourceDetail(detail)
    } catch (err) {
      const info = describeSource(sourceId)
      setSourceError(
        err instanceof Error ? err.message : `Could not load details for ${info.label}.`,
      )
    } finally {
      setSourceLoading(false)
    }
  }

  return (
    <div className="plan-stack">
      <section className="finding-banner" aria-label="C.O.R.E. finding">
        <div className="finding-tag">C.O.R.E. FINDING</div>
        <p className="finding-text">{plan.finding}</p>
      </section>

      <section className="panel plan-panel" aria-label="Recommended recovery plan">
        <div className="panel-header">
          <div>
            <div className="eyebrow">RECOMMENDED RECOVERY PLAN</div>
            <h2 className="plan-headline">{plan.recommended_option}</h2>
          </div>
          {plan.options_compared.length > 1 && (
            <button
              type="button"
              className="btn-secondary"
              onClick={() => setShowCompare((prev) => !prev)}
            >
              {showCompare ? 'Hide comparison' : `Compare other options (${plan.options_compared.length})`}
            </button>
          )}
        </div>

        <div className="kpi-grid">
          <div className="kpi-card">
            <span className="kpi-label">Est. Recovery Time</span>
            <span className="kpi-value mono">{plan.estimated_recovery_min} min</span>
            {plan.matched_incident_number ? (
              <span className="kpi-sub">
                Based on past incident INC-{plan.matched_incident_number}
              </span>
            ) : null}
          </div>
          <div
            className="kpi-card"
            title="Model-estimated confidence score (LLM estimate, not statistically calibrated)"
          >
            <span className="kpi-label">Model-estimated</span>
            <span className="kpi-value mono ok-text">{plan.confidence_pct}%</span>
            <span className="kpi-sub">LLM estimate</span>
          </div>
          <div className="kpi-card">
            <span className="kpi-label">Parts Status</span>
            <span className={`kpi-value ${allInStock ? 'ok-text' : 'warn-text'}`}>
              {allInStock ? 'In stock' : 'Check alternate'}
            </span>
          </div>
          <div className="kpi-card">
            <span className="kpi-label">Est. Downtime Saved</span>
            <span className="kpi-value mono accent-text">
              {dollarsSaved !== null ? `$${dollarsSaved.toLocaleString()}` : '—'}
            </span>
            <span className="kpi-sub">
              {baselineOption && minutesSaved !== null
                ? `Saves ${minutesSaved} min vs ${baselineOption.estimated_recovery_min} min alt`
                : 'No compared baseline'}
            </span>
          </div>
        </div>

        {primaryOption && <p className="plan-summary">{primaryOption.summary}</p>}

        {plan.parts.length > 0 && (
          <div className="parts-list">
            {plan.parts.map((part) => (
              <div key={part.part_number} className="part-pill">
                <div>
                  <strong className="mono">{part.part_number}</strong>
                  {part.is_alternate && <span className="alt-badge">Approved Alternate</span>}
                  <span className="part-name"> · {part.name || 'Spare part'}</span>
                </div>
                <span className="part-stock">
                  {part.available_quantity !== null && part.available_quantity !== undefined
                    ? `${part.available_quantity} in stock`
                    : part.in_stock
                      ? 'In stock'
                      : 'Out of stock'}
                  {part.warehouse_location ? ` · ${part.warehouse_location}` : ''}
                </span>
              </div>
            ))}
          </div>
        )}

        {showCompare && plan.options_compared.length > 0 && (
          <div className="compare-grid" aria-label="Recovery options comparison">
            {plan.options_compared.map((opt) => (
              <div
                key={opt.name}
                className={`compare-card ${opt.recommended ? 'compare-recommended' : ''}`}
              >
                <div className="compare-card-top">
                  <strong>{opt.name}</strong>
                  <span className="mono">{opt.estimated_recovery_min} min</span>
                </div>
                <p className="compare-summary">{opt.summary}</p>
                {opt.availability_status && (
                  <div className="compare-meta">Availability: {opt.availability_status}</div>
                )}
                {opt.safety_notes && <div className="compare-meta">Safety: {opt.safety_notes}</div>}
                {opt.compatibility_notes && (
                  <div className="compare-meta">Compatibility: {opt.compatibility_notes}</div>
                )}
                <div className="compare-actions">
                  {opt.recommended ? (
                    <span className="compare-selected-badge">Selected option</span>
                  ) : (
                    onSelectOption && (
                      <button
                        type="button"
                        className="btn-secondary btn-compact"
                        disabled={isSelectingOption}
                        onClick={() => void onSelectOption(opt)}
                      >
                        {isSelectingOption ? 'Creating draft...' : 'Select & Draft Option'}
                      </button>
                    )
                  )}
                </div>
              </div>
            ))}
          </div>
        )}

        <div className="sources-section" aria-label="Grounded sources">
          <div className="sources-label">Supporting sources (click to inspect)</div>
          <div className="sources-row">
            {mergedSources.map((src) => {
              const info = describeSource(src)
              const isActive = selectedSourceId === src
              return (
                <button
                  key={src}
                  type="button"
                  className={`source-badge source-badge-btn ${isActive ? 'source-badge-active' : ''}`}
                  title={`Inspect ${info.label}`}
                  onClick={() => void handleInspectSource(src)}
                >
                  <span className="source-kind">{info.kind}</span>
                  <span className="mono">{src}</span>
                </button>
              )
            })}
          </div>
          {consideredSources.length > 0 && (
            <div className="considered-sources-block">
              <div className="sources-label">Considered, ruled out</div>
              <div className="sources-row">
                {consideredSources.map((src) => {
                  const info = describeSource(src)
                  const isActive = selectedSourceId === src
                  return (
                    <button
                      key={src}
                      type="button"
                      className={`source-badge source-badge-btn source-ruled-out ${isActive ? 'source-badge-active' : ''}`}
                      title={`Inspect ${info.label}`}
                      onClick={() => void handleInspectSource(src)}
                    >
                      <span className="source-kind">{info.kind}</span>
                      <span className="mono">{src}</span>
                    </button>
                  )
                })}
              </div>
            </div>
          )}

          {selectedSourceId && (
            <div className="source-drawer" role="region" aria-label={`Source details for ${selectedSourceId}`}>
              <div className="source-drawer-header">
                <div>
                  <span className="source-kind">{sourceDetail?.kind ?? describeSource(selectedSourceId).kind}</span>{' '}
                  <strong className="mono">{selectedSourceId}</strong>
                  {sourceDetail?.title && <div className="source-drawer-title">{sourceDetail.title}</div>}
                </div>
                <button
                  type="button"
                  className="btn-secondary btn-compact"
                  onClick={() => {
                    setSelectedSourceId(null)
                    setSourceDetail(null)
                    setSourceError(null)
                  }}
                >
                  Close
                </button>
              </div>
              {sourceLoading && <div className="source-drawer-meta">Loading source passage...</div>}
              {sourceError && <div className="source-drawer-error">{sourceError}</div>}
              {sourceDetail && (
                <>
                  {sourceDetail.location && (
                    <div className="source-drawer-meta">{sourceDetail.location}</div>
                  )}
                  <pre className="source-drawer-passage">{sourceDetail.passage}</pre>
                </>
              )}
            </div>
          )}
        </div>
      </section>
    </div>
  )
}
