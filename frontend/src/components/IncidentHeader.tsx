import type { AlarmInfo, AuthUser, MachineInfo } from '../types'

interface IncidentHeaderProps {
  machine: MachineInfo
  alarm: AlarmInfo | null
  downtimeSeconds: number
  backendConnected: boolean
  usingMockData: boolean
  authUser?: AuthUser | null
  onSignOut?: () => void
  onSelectMachine: (machineId: string) => void
}

function formatClock(totalSeconds: number): string {
  const hrs = Math.floor(totalSeconds / 3600)
  const mins = Math.floor((totalSeconds % 3600) / 60)
  const secs = totalSeconds % 60
  return [hrs, mins, secs].map((n) => String(n).padStart(2, '0')).join(':')
}

export function IncidentHeader({
  machine,
  alarm,
  downtimeSeconds,
  backendConnected,
  usingMockData,
  authUser,
  onSignOut,
  onSelectMachine,
}: IncidentHeaderProps) {
  const costPerMin = machine.downtime_cost_per_min
  const totalLoss = Math.round((downtimeSeconds / 60) * costPerMin)
  const severity = alarm?.severity ?? 'P1'

  return (
    <header className="incident-header">
      <div className="header-left">
        <div className="brand-block">
          <span className="brand-dot" aria-hidden="true" />
          <div>
            <div className="brand-title">C.O.R.E.</div>
            <div className="brand-sub">Contextual Operations and Recovery Engine</div>
          </div>
        </div>

        <div className="header-divider" />

        <div className="incident-identity">
          <div className="incident-title-row">
            <select
              aria-label="Select machine"
              className="machine-select"
              value={machine.id}
              onChange={(e) => onSelectMachine(e.target.value)}
            >
              <option value="K-402">CNC K-402</option>
              <option value="K-405">CNC K-405</option>
              <option value="M-201">CNC Mill M-201</option>
            </select>
            <span className="meta-pill">{machine.location}</span>
            <span className={`severity-badge severity-${severity.toLowerCase()}`}>
              {severity} {severity === 'P1' ? 'Critical' : 'Warning'}
            </span>
          </div>
          <div className="incident-subtitle">
            {alarm ? `Alarm ${alarm.alarm_code} · ${alarm.title}` : machine.model}
          </div>
        </div>
      </div>

      <div className="header-right">
        <div className="downtime-widget" aria-label="Live downtime metrics">
          <div className="downtime-metric">
            <span className="metric-label">Downtime</span>
            <span className="metric-value mono danger-text">{formatClock(downtimeSeconds)}</span>
          </div>
          <div className="downtime-metric">
            <span className="metric-label">Cost rate</span>
            <span className="metric-value mono">${costPerMin.toLocaleString()} / min</span>
          </div>
          <div className="downtime-metric">
            <span className="metric-label">Accrued loss</span>
            <span className="metric-value mono warn-text">${totalLoss.toLocaleString()}</span>
          </div>
        </div>

        <div className="status-stack">
          <span className={`conn-pill ${backendConnected ? 'conn-ok' : 'conn-off'}`}>
            <span className="conn-indicator" />
            {backendConnected ? 'Connected to plant systems' : 'Backend offline'}
          </span>
          <span className="sim-note">
            {usingMockData ? 'Simulated plant data (offline fallback)' : 'Simulated plant data'}
          </span>
        </div>

        {authUser && onSignOut && (
          <div className="header-user-block">
            <span className="header-user-name" title={`${authUser.display_name} (${authUser.role})`}>
              {authUser.display_name}
            </span>
            <button type="button" className="btn-secondary btn-compact" onClick={onSignOut}>
              Sign out
            </button>
          </div>
        )}
      </div>
    </header>
  )
}
