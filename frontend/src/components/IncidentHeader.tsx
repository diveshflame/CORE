import type { ThemeMode } from '../theme'
import type { AlarmInfo, AuthUser, MachineInfo } from '../types'
import { ThemeToggle } from './ThemeToggle'

interface IncidentHeaderProps {
  machine: MachineInfo
  alarm: AlarmInfo | null
  downtimeSeconds: number
  backendConnected: boolean
  usingMockData: boolean
  authUser?: AuthUser | null
  theme?: ThemeMode
  onToggleTheme?: () => void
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
  theme = 'dark',
  onToggleTheme,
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
          <div>
            <div className="brand-title">C.O.R.E</div>
            <div className="brand-sub">Contextual Operations and Recovery Engine</div>
          </div>
        </div>

        <div className="downtime-widget" aria-label="Live downtime metrics">
          <div className="downtime-metric">
            <span className="metric-label">Downtime</span>
            <span className="metric-value mono danger-text">{formatClock(downtimeSeconds)}</span>
          </div>
          <div className="downtime-metric">
            <span className="metric-label">Cost rate</span>
            <span className="metric-value mono">₹{costPerMin.toLocaleString()} /min</span>
          </div>
          <div className="downtime-metric">
            <span className="metric-label">Accrued loss</span>
            <span className="metric-value mono warn-text">₹{totalLoss.toLocaleString()}</span>
          </div>
        </div>

        <span
          className={`conn-pill ${backendConnected ? 'conn-ok' : 'conn-off'}`}
          title={usingMockData ? 'Simulated plant data (offline fallback)' : 'Simulated plant data'}
        >
          <span className="conn-indicator" />
          {backendConnected ? 'Connected to plant systems' : 'Backend offline'}
        </span>
      </div>

      <div className="header-right">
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

        <div className="incident-identity">
          <div className="incident-title-row">
            <span className="meta-pill">{machine.location}</span>
            <span className={`severity-badge severity-${severity.toLowerCase()}`}>
              {severity} {severity === 'P1' ? 'Critical' : 'Warning'}
            </span>
          </div>
          <div className="incident-subtitle">
            {alarm ? `Alarm ${alarm.alarm_code} · ${alarm.title}` : machine.model}
          </div>
        </div>

        {onToggleTheme && <ThemeToggle theme={theme} onToggle={onToggleTheme} />}

        {authUser && onSignOut && (
          <div className="header-user-block">
            <div className="header-user-meta">
              <span className="header-user-name">{authUser.display_name}</span>
              <span className="header-user-role">{authUser.role}</span>
            </div>
            <button
              type="button"
              className="btn-icon-signout"
              onClick={onSignOut}
              aria-label="Sign out"
              title="Sign out"
            >
              <svg
                width="16"
                height="16"
                viewBox="0 0 24 24"
                fill="none"
                stroke="currentColor"
                strokeWidth="1.8"
                strokeLinecap="round"
                strokeLinejoin="round"
                aria-hidden="true"
              >
                <path d="M9 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h4" />
                <polyline points="16 17 21 12 16 7" />
                <line x1="21" y1="12" x2="9" y2="12" />
              </svg>
            </button>
          </div>
        )}
      </div>
    </header>
  )
}
