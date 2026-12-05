/**
 * Human-readable duration for downtime figures: minutes below 90 min,
 * hours below 48 h, otherwise days. Display only; does not change any calculation.
 */
export function formatDowntimeDuration(totalMinutes: number): string {
  if (!Number.isFinite(totalMinutes) || totalMinutes <= 0) {
    return '0 min'
  }
  if (totalMinutes < 90) {
    return `${Math.round(totalMinutes)} min`
  }
  const hours = totalMinutes / 60
  if (hours < 48) {
    const rounded = Math.round(hours * 10) / 10
    return `${Number.isInteger(rounded) ? rounded.toFixed(0) : rounded.toFixed(1)} h`
  }
  const days = hours / 24
  const roundedDays = Math.round(days * 10) / 10
  const text = Number.isInteger(roundedDays) ? roundedDays.toFixed(0) : roundedDays.toFixed(1)
  return `${text} ${roundedDays === 1 ? 'day' : 'days'}`
}

/** Strip a leading "Option X:" prefix so the comparison reads naturally. */
export function describeComparedOption(name: string): string {
  const stripped = name.replace(/^\s*option\s+[a-z0-9]+\s*[:.-]\s*/i, '').trim()
  if (!stripped) {
    return name.trim()
  }
  const second = stripped.charAt(1)
  if (second && second === second.toUpperCase() && second !== second.toLowerCase()) {
    // Keep acronyms such as "OEM ..." intact
    return stripped
  }
  return stripped.charAt(0).toLowerCase() + stripped.slice(1)
}
