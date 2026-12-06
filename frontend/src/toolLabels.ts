import type { ToolCallRecord } from './types'

export const TOOL_DISPLAY_LABELS: Readonly<Record<string, string>> = {
  get_maintenance_history: 'Maintenance history',
  search_manuals: 'Manual search',
  check_inventory: 'Inventory check',
  find_approved_alternates: 'Approved alternatives',
  get_supplier_lead_time: 'Supplier lead time',
  draft_work_order: 'Work order drafted',
}

export interface GroupedToolChip {
  key: string
  label: string
  count: number
}

export function getToolDisplayLabel(toolName: string): string {
  return TOOL_DISPLAY_LABELS[toolName] ?? toolName.replace(/_/g, ' ')
}

/**
 * Group repeated tool calls in order of first appearance, formatting repeats as "<Label> x<N>".
 */
export function summarizeToolCalls(toolCalls: readonly ToolCallRecord[]): GroupedToolChip[] {
  const counts = new Map<string, number>()
  for (const tc of toolCalls) {
    counts.set(tc.name, (counts.get(tc.name) ?? 0) + 1)
  }
  const chips: GroupedToolChip[] = []
  for (const [name, count] of counts.entries()) {
    const base = getToolDisplayLabel(name)
    chips.push({
      key: name,
      label: count > 1 ? `${base} x${count}` : base,
      count,
    })
  }
  return chips
}
