import type {
  AlarmInfo,
  ChatMessage,
  MachineInfo,
  RecoveryPlan,
  WorkOrderInfo,
} from './types'

export const INITIAL_MACHINE: MachineInfo = {
  id: 'K-402',
  name: 'CNC K-402',
  machine_type: 'CNC Turning Center',
  model: 'K-Series 4000 Precision Lathe',
  location: 'Bay 08-B',
  status: 'DOWN',
  downtime_cost_per_min: 4200,
  loto_procedure_id: 'E-12',
  spindle_specs: {
    max_rpm: 12000,
    current_limit_a: 48,
    vibration_limit_mms: 4.5,
    bearing_temp_nominal_c: 65,
    cartridge_torque_nm: 72,
    puller_tool: 'PUL-402',
  },
}

export const INITIAL_ALARM: AlarmInfo = {
  alarm_code: 'E-914',
  machine_id: 'K-402',
  title: 'Spindle drive failure — inverter overcurrent',
  description: 'Spindle inverter tripped on instantaneous overcurrent; bearings locked.',
  severity: 'P1',
  loto_procedure_id: 'E-12',
  is_active: true,
  sensor_readings: {
    current_a: { value: 84.2, limit: 48.0, unit: 'A' },
    rms_vibration_mms: { value: 8.4, limit: 4.5, unit: 'mm/s' },
    bearing_temp_c: { value: 112.0, nominal: 65.0, unit: '°C' },
  },
}

export const INITIAL_MESSAGES: ChatMessage[] = [
  {
    role: 'user',
    sender: 'M. Vasquez (Lead technician)',
    text: 'Spindle drive on CNC K-402 tripped with Alarm E-914. Bearings locked.',
    timestamp: '2026-12-01T00:00:00Z',
  },
  {
    role: 'agent',
    sender: 'C.O.R.E.',
    text: 'This matches past incident #8821 (spindle front ceramic bearing seizure). A fast-path SKF-7014 bearing pack (3 in stock) and SR-402 Viton seal (12 in stock) are ready at Warehouse Bay 14-B. Send a message below to run a live ADK investigation and draft a work order for approval.',
    timestamp: '2026-12-01T00:00:04Z',
  },
]

export const INITIAL_PLAN: RecoveryPlan = {
  machine_id: 'K-402',
  alarm_code: 'E-914',
  finding:
    'This matches past incident #8821. A fast-path bearing kit is in stock at Warehouse Bay 14-B.',
  matched_incident_number: 8821,
  recommended_option:
    'Option A: Express bearing assembly replacement & inverter gate reset',
  estimated_recovery_min: 35,
  confidence_pct: 94,
  loto_procedure_id: 'E-12',
  parts: [
    {
      part_number: 'SKF-7014',
      name: 'Pre-Calibrated Ceramic Spindle Bearing Pack',
      quantity: 1,
      in_stock: true,
      available_quantity: 3,
      warehouse_location: 'Warehouse Bay 14-B',
      is_alternate: false,
    },
    {
      part_number: 'SR-402',
      name: 'Viton Spindle Shaft Seal',
      quantity: 1,
      in_stock: true,
      available_quantity: 12,
      warehouse_location: 'Warehouse Bay 14-B',
      is_alternate: false,
    },
  ],
  options_compared: [
    {
      name: 'Option A: Express bearing assembly replacement & inverter gate reset',
      summary:
        'Modular swap of the front bearing pack without dismounting the spindle frame; clears E-914 fault registers in the PLC and validates thermal dissipation.',
      estimated_recovery_min: 35,
      safety_notes: 'Requires LOTO procedure E-12 zero-energy verification.',
      compatibility_notes: 'OEM primary bearing SKF-7014 + Viton seal SR-402.',
      availability_status: 'In stock at Warehouse Bay 14-B (3 SKF-7014, 12 SR-402)',
      recommended: true,
    },
    {
      name: 'Option B: Approved alternate ceramic bearing swap (FAG-B7014-C)',
      summary:
        'Swap front bearing pack using engineering-approved alternate FAG-B7014-C with 5-minute preload shim check.',
      estimated_recovery_min: 40,
      safety_notes: 'Requires LOTO procedure E-12.',
      compatibility_notes: 'Approved Ref ENG-ALT-2025-11.',
      availability_status: '2 in stock at Warehouse Bay 14-C',
      recommended: false,
    },
    {
      name: 'Option C: Full spindle frame dismount & bench rebuild',
      summary:
        'Complete spindle frame removal and bench overhaul; only required if housing bore is scored.',
      estimated_recovery_min: 240,
      safety_notes: 'Requires LOTO E-12 + overhead hoist rigging.',
      compatibility_notes: 'Full rebuild kit.',
      availability_status: 'High downtime impact ($1,008,000 lost)',
      recommended: false,
    },
  ],
  steps: [
    {
      step: 1,
      instruction: 'Zero-energy verification (LOTO #E-12)',
      completed: true,
    },
    {
      step: 2,
      instruction: 'Extract quick-release cartridge. Torque 72 Nm, Tool #PUL-402',
      tool: 'PUL-402',
      torque_nm: 72,
      completed: false,
    },
    {
      step: 3,
      instruction: 'Seat pre-calibrated ceramic bearing pack (SKF-7014) & Viton seal (SR-402)',
      completed: false,
    },
    {
      step: 4,
      instruction: 'Inverter gate reset & 1,000 RPM test sweep',
      completed: false,
    },
  ],
  sources: ['INC-8821', 'LOTO-E-12', 'MAN-K402-E914', 'SOP-BRG-7014', 'INV-SKF-7014'],
  draft_work_order_id: null,
  requires_human_approval: true,
}

export const INITIAL_PREVIEW_WORK_ORDER: WorkOrderInfo = {
  id: 'WO-9042',
  machine_id: 'K-402',
  alarm_code: 'E-914',
  title: 'Express bearing assembly replacement & inverter gate reset',
  priority: 'P1',
  status: 'PREVIEW',
  assignee: 'M. Vasquez (#4091)',
  recommended_option: INITIAL_PLAN.recommended_option,
  estimated_recovery_min: 35,
  loto_procedure_id: 'E-12',
  parts_requested: [
    {
      part_number: 'SKF-7014',
      name: 'SKF-7014 bearing',
      quantity: 1,
      quantity_in_stock: 3,
      quantity_reserved: 0,
      available_quantity: 3,
      warehouse_location: 'Warehouse Bay 14-B',
    },
    {
      part_number: 'SR-402',
      name: 'SR-402 Viton seal',
      quantity: 1,
      quantity_in_stock: 12,
      quantity_reserved: 0,
      available_quantity: 12,
      warehouse_location: 'Warehouse Bay 14-B',
    },
  ],
  execution_steps: INITIAL_PLAN.steps,
  sources: INITIAL_PLAN.sources,
  created_at: '2026-12-01T00:00:00Z',
  reservations: [],
}

export const QUICK_PROMPTS = [
  {
    label: 'CNC K-402 · Alarm E-914 (Locked bearings)',
    machineId: 'K-402',
    prompt:
      'Spindle drive on CNC K-402 tripped with Alarm E-914. Bearings locked. Current 84.2 A, vibration 8.4 mm/s, bearing temp 112 C. Recommend the best recovery plan and draft a work order for review.',
  },
  {
    label: 'CNC K-405 · Out-of-stock approved alternate',
    machineId: 'K-405',
    prompt:
      'CNC K-405 tripped with Alarm E-914 during a 15,000 RPM finishing pass. Vibration 7.9 mm/s, bearing temp 106 C, current 79.5 A. Check stock for SKF-7014-HV, recommend the fastest approved alternate, and draft a work order.',
  },
  {
    label: 'CNC K-402 · Alarm E-912 (Thermal warning)',
    machineId: 'K-402',
    prompt:
      'CNC K-402 raised Alarm E-912 thermal warning. Bearing temp 88 C, current 41 A, vibration 2.4 mm/s. Recommend the fix and draft a work order.',
  },
]
