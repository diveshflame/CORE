import type { AlarmInfo } from '../types'

interface FaultEvidenceProps {
  alarm: AlarmInfo | null
  embedded?: boolean
}

interface BarSpec {
  key: string
  label: string
  thresholdLabel: string
  maxScale: number
}

const SENSOR_BARS: BarSpec[] = [
  { key: 'current_a', label: 'Spindle current', thresholdLabel: 'limit', maxScale: 100 },
  { key: 'rms_vibration_mms', label: 'RMS vibration', thresholdLabel: 'limit', maxScale: 10 },
  { key: 'bearing_temp_c', label: 'Bearing temperature', thresholdLabel: 'nominal', maxScale: 140 },
]

export function FaultEvidence({ alarm, embedded = false }: FaultEvidenceProps) {
  if (!alarm) {
    return (
      <section className={embedded ? 'panel-embedded' : 'panel'} aria-label="Fault evidence">
        <div className="panel-header">
          <h2 className="panel-title">Fault evidence</h2>
        </div>
        <p className="muted-text">No active alarm telemetry for this machine.</p>
      </section>
    )
  }

  return (
    <section className={embedded ? 'panel-embedded' : 'panel'} aria-label="Fault evidence">
      <div className="panel-header">
        <div>
          <h2 className="panel-title">Fault evidence · Alarm {alarm.alarm_code}</h2>
          <p className="panel-caption">{alarm.description}</p>
        </div>
        <span className="loto-chip">LOTO #{alarm.loto_procedure_id}</span>
      </div>

      <div className="evidence-bars">
        {SENSOR_BARS.map((spec) => {
          const metric = alarm.sensor_readings[spec.key]
          if (!metric) {
            return null
          }
          const threshold = metric.limit ?? metric.nominal ?? 50
          const exceeded = metric.value > threshold
          const valuePct = Math.min(100, Math.round((metric.value / spec.maxScale) * 100))
          const thresholdPct = Math.min(100, Math.round((threshold / spec.maxScale) * 100))

          return (
            <div key={spec.key} className="sensor-row">
              <div className="sensor-row-top">
                <span className="sensor-label">{spec.label}</span>
                <span className="sensor-values mono">
                  <strong className={exceeded ? 'danger-text' : 'ok-text'}>
                    {metric.value} {metric.unit}
                  </strong>
                  <span className="threshold-text">
                    {' '}
                    / {threshold} {metric.unit} {spec.thresholdLabel}
                  </span>
                </span>
              </div>
              <div className="sensor-track" role="meter" aria-valuenow={metric.value} aria-valuemax={spec.maxScale}>
                <div
                  className={`sensor-fill ${exceeded ? 'fill-danger' : 'fill-ok'}`}
                  style={{ width: `${valuePct}%` }}
                />
                <div
                  className="sensor-limit-marker"
                  style={{ left: `${thresholdPct}%` }}
                  title={`${threshold} ${metric.unit} ${spec.thresholdLabel}`}
                />
              </div>
            </div>
          )
        })}
      </div>
    </section>
  )
}
