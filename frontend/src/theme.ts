export type ThemeMode = 'dark' | 'light'

export const THEME_STORAGE_KEY = 'core.theme'

export function parseThemeMode(
  raw: string | null | undefined,
  fallback: ThemeMode = 'dark',
): ThemeMode {
  if (raw === 'light' || raw === 'dark') {
    return raw
  }
  return fallback
}

export function toggleThemeMode(current: ThemeMode): ThemeMode {
  return current === 'dark' ? 'light' : 'dark'
}

export function getSystemTheme(): ThemeMode {
  if (typeof window === 'undefined' || typeof window.matchMedia !== 'function') {
    return 'dark'
  }
  return window.matchMedia('(prefers-color-scheme: light)').matches ? 'light' : 'dark'
}

export function hasStoredTheme(): boolean {
  if (typeof window === 'undefined') {
    return false
  }
  try {
    const raw = window.localStorage.getItem(THEME_STORAGE_KEY)
    return raw === 'light' || raw === 'dark'
  } catch {
    return false
  }
}

export function readStoredTheme(): ThemeMode {
  if (typeof window === 'undefined') {
    return 'dark'
  }
  try {
    return parseThemeMode(window.localStorage.getItem(THEME_STORAGE_KEY), getSystemTheme())
  } catch {
    return getSystemTheme()
  }
}

export function applyThemeMode(theme: ThemeMode, persist = false): void {
  if (typeof document !== 'undefined') {
    document.documentElement.dataset.theme = theme
    document.documentElement.style.colorScheme = theme
  }
  if (persist && typeof window !== 'undefined') {
    try {
      window.localStorage.setItem(THEME_STORAGE_KEY, theme)
    } catch {
      // Ignore storage quota or private browsing errors
    }
  }
}
