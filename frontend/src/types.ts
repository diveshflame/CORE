export interface AuthUser {
  username: string
  display_name: string
  role: string
  can_approve: boolean
  auth_mode: 'password' | 'judge_one_tap'
}

export interface SensorMetric {
  value: number
  limit?: number
  nominal?: number
  unit: string
}

export interface MachineInfo {
  id: string
  name: string
  machine_type: string
  model: string
  location: string
  status: string
  downtime_cost_per_min: number
  loto_procedure_id: string
  spindle_specs: Record<string, unknown>
}

export interface AlarmInfo {
  alarm_code: string
  machine_id: string
  title: string
  description: string
  severity: string
  loto_procedure_id: string
  is_active: boolean
  sensor_readings: Record<string, SensorMetric>
}

export interface ChatMessage {
  role: 'user' | 'agent'
  sender: string
  text: string
  timestamp: string
}

export interface ToolCallRecord {
  name: string
  args: Record<string, unknown>
  response?: Record<string, unknown> | null
}

export interface RecoveryPart {
  part_number: string
  name: string
  quantity: number
  in_stock: boolean
  available_quantity?: number | null
  warehouse_location?: string | null
  is_alternate?: boolean
  approval_ref?: string | null
}

export interface RecoveryOption {
  name: string
  summary: string
  estimated_recovery_min: number
  safety_notes?: string
  compatibility_notes?: string
  availability_status?: string
  recommended: boolean
}

export interface ExecutionStep {
  step: number
  instruction: string
  tool?: string | null
  torque_nm?: number | null
  completed: boolean
}

export interface RecoveryPlan {
  machine_id: string
  alarm_code: string
  finding: string
  matched_incident_number?: number | null
  recommended_option: string
  estimated_recovery_min: number
  confidence_pct: number
  loto_procedure_id: string
  parts: RecoveryPart[]
  options_compared: RecoveryOption[]
  steps: ExecutionStep[]
  sources: string[]
  considered_sources?: string[]
  draft_work_order_id?: string | null
  requires_human_approval: boolean
}

export interface WorkOrderPart {
  part_number: string
  name: string
  quantity: number
  quantity_in_stock: number
  quantity_reserved: number
  available_quantity: number
  warehouse_location?: string | null
}

export interface PartReservationItem {
  id?: number
  reservation_id?: number
  part_number: string
  quantity: number
  status: string
  warehouse_location?: string
  remaining_available?: number
  reserved_by?: string
  reserved_at?: string
}

export interface WorkOrderInfo {
  id: string
  machine_id: string
  alarm_code: string
  title: string
  priority: string
  status: string
  assignee?: string | null
  recommended_option: string
  estimated_recovery_min: number
  loto_procedure_id: string
  parts_requested: WorkOrderPart[]
  execution_steps: ExecutionStep[]
  sources: string[]
  created_at: string
  approved_at?: string | null
  approved_by?: string | null
  review_notes?: string | null
  reservations?: PartReservationItem[]
}

export interface IncidentChatResponse {
  session_id: string
  started_at: string
  reply: string
  needs_clarification: boolean
  refused_unsafe_action: boolean
  elapsed_ms: number
  messages: ChatMessage[]
  plan: RecoveryPlan | null
  sources: string[]
  tool_calls: ToolCallRecord[]
  machine: MachineInfo | null
  alarm: AlarmInfo | null
  draft_work_order: WorkOrderInfo | null
}

export interface ApproveResponse {
  work_order_id: string
  status: string
  approved_by: string
  approved_at: string | null
  reservations: PartReservationItem[]
  work_order: WorkOrderInfo
}

export interface SourceDetail {
  source_id: string
  kind: string
  title: string
  passage: string
  location?: string | null
}
