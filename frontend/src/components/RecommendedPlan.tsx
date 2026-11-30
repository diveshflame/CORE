import { useState } from 'react'
import type { RecoveryPlan } from '../types'

interface RecommendedPlanProps {
  plan: RecoveryPlan
  sources: string[]
  downtimeCostPerMin: number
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
}: RecommendedPlanProps) {
  const [showCompare, setShowCompare] = useState(false)

  const allInStock = plan.parts.length > 0 && plan.parts.every((p) => p.in_stock)
  const mergedSources = Array.from(new Set([...plan.sources, ...sources]))
  const baselineRebuildMin = 240
  const minutesSaved = Math.max(0, baselineRebuildMin - plan.estimated_recovery_min)
  const dollarsSaved = minutesSaved * downtimeCostPerMin

  const primaryOption =
    plan.options_compared.find((opt) => opt.recommended) ?? plan.options_compared[0]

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
          </div>
          <div className="kpi-card">
            <span className="kpi-label">Confidence</span>
            <span className="kpi-value mono ok-text">{plan.confidence_pct}%</span>
          </div>
          <div className="kpi-card">
            <span className="kpi-label">Parts Status</span>
            <span className={`kpi-value ${allInStock ? 'ok-text' : 'warn-text'}`}>
              {allInStock ? 'In stock' : 'Check alternate'}
            </span>
          </div>
          <div className="kpi-card">
            <span className="kpi-label">Est. Downtime Saved</span>
            <span className="kpi-value mono accent-text">${dollarsSaved.toLocaleString()}</span>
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
              </div>
            ))}
          </div>
        )}

        <div className="sources-section" aria-label="Grounded sources">
          <div className="sources-label">Based on verified sources</div>
          <div className="sources-row">
            {mergedSources.map((src) => {
              const info = describeSource(src)
              return (
                <span key={src} className="source-badge" title={info.label}>
                  <span className="source-kind">{info.kind}</span>
                  <span className="mono">{src}</span>
                </span>
              )
            })}
          </div>
        </div>
      </section>
    </div>
  )
}
