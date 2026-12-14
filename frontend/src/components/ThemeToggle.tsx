import type { ThemeMode } from '../theme'

interface ThemeToggleProps {
  theme: ThemeMode
  onToggle: () => void
  className?: string
}

export function ThemeToggle({ theme, onToggle, className }: ThemeToggleProps) {
  const isLight = theme === 'light'
  const nextLabel = isLight ? 'Switch to night mode' : 'Switch to day mode'

  return (
    <button
      type="button"
      className={`btn-theme-toggle${className ? ` ${className}` : ''}`}
      onClick={onToggle}
      aria-label={nextLabel}
      aria-pressed={isLight}
      title={nextLabel}
    >
      {isLight ? (
        <svg
          width="15"
          height="15"
          viewBox="0 0 24 24"
          fill="none"
          stroke="currentColor"
          strokeWidth="1.9"
          strokeLinecap="round"
          strokeLinejoin="round"
          aria-hidden="true"
        >
          <path d="M21 12.79A9 9 0 1 1 11.21 3 7 7 0 0 0 21 12.79z" />
        </svg>
      ) : (
        <svg
          width="15"
          height="15"
          viewBox="0 0 24 24"
          fill="none"
          stroke="currentColor"
          strokeWidth="1.9"
          strokeLinecap="round"
          strokeLinejoin="round"
          aria-hidden="true"
        >
          <circle cx="12" cy="12" r="4" />
          <path d="M12 2v2" />
          <path d="M12 20v2" />
          <path d="m4.93 4.93 1.41 1.41" />
          <path d="m17.66 17.66 1.41 1.41" />
          <path d="M2 12h2" />
          <path d="M20 12h2" />
          <path d="m6.34 17.66-1.41 1.41" />
          <path d="m19.07 4.93-1.41 1.41" />
        </svg>
      )}
      <span className="theme-toggle-label">{isLight ? 'Night' : 'Day'}</span>
    </button>
  )
}
