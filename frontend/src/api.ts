import type {
  AlarmInfo,
  ApproveResponse,
  AuthUser,
  IncidentChatResponse,
  MachineInfo,
  SourceDetail,
  WorkOrderInfo,
} from './types'

export const BACKEND_UNREACHABLE_MESSAGE =
  'Cannot reach the C.O.R.E. backend server. Check that the API server is running and click Retry.'

async function requestJson<T>(url: string, init?: RequestInit): Promise<T> {
  let response: Response
  try {
    response = await fetch(url, {
      credentials: 'same-origin',
      headers: { 'Content-Type': 'application/json', ...(init?.headers ?? {}) },
      ...init,
    })
  } catch {
    throw new Error(BACKEND_UNREACHABLE_MESSAGE)
  }
  if (!response.ok) {
    let detail: string | null = null
    try {
      const errBody = (await response.json()) as { detail?: string }
      if (errBody.detail) {
        detail = errBody.detail
      }
    } catch {
      // Ignore JSON parse errors for non-JSON error responses
    }
    if (detail) {
      throw new Error(detail)
    }
    if (response.status === 502 || response.status === 503 || response.status === 504) {
      throw new Error(BACKEND_UNREACHABLE_MESSAGE)
    }
    throw new Error(`Request failed (${response.status})`)
  }
  return (await response.json()) as T
}

export async function checkBackendHealth(): Promise<boolean> {
  try {
    const data = await requestJson<{ status?: string }>('/api/health')
    return data.status === 'ok'
  } catch {
    return false
  }
}

export async function fetchAuthSession(): Promise<{
  authenticated: boolean
  user: AuthUser | null
  judge_one_tap_enabled: boolean
}> {
  return requestJson('/api/auth/me')
}

export async function loginWithPassword(
  username: string,
  password: string,
): Promise<{ authenticated: boolean; user: AuthUser }> {
  return requestJson('/api/auth/login', {
    method: 'POST',
    body: JSON.stringify({ username, password }),
  })
}

export async function loginAsJudge(): Promise<{ authenticated: boolean; user: AuthUser }> {
  return requestJson('/api/auth/judge-login', {
    method: 'POST',
  })
}

export async function logoutSession(): Promise<void> {
  await requestJson('/api/auth/logout', { method: 'POST' })
}

export async function fetchMachineContext(machineId: string): Promise<{
  machine: MachineInfo
  alarm: AlarmInfo | null
  incident_started_at?: string | null
}> {
  return requestJson<{
    machine: MachineInfo
    alarm: AlarmInfo | null
    incident_started_at?: string | null
  }>(`/api/machines/${encodeURIComponent(machineId)}`)
}

export async function fetchSourceDetail(sourceId: string): Promise<SourceDetail> {
  return requestJson<SourceDetail>(`/api/sources/${encodeURIComponent(sourceId)}`)
}

export async function selectRecoveryOption(
  machineId: string,
  payload: {
    option_name: string
    summary: string
    estimated_recovery_min: number
    alarm_code: string
    loto_procedure_id: string
    parts_requested: Record<string, unknown>[]
    execution_steps: Record<string, unknown>[]
    sources: string[]
    session_id?: string | null
  },
): Promise<{
  work_order_id: string
  status: string
  confirmation_token?: string | null
  work_order: WorkOrderInfo
}> {
  return requestJson(`/api/incidents/${encodeURIComponent(machineId)}/select-option`, {
    method: 'POST',
    body: JSON.stringify(payload),
  })
}

export async function sendIncidentChat(payload: {
  message: string
  session_id?: string | null
  machine_id?: string | null
  technician?: string
}): Promise<IncidentChatResponse> {
  return requestJson<IncidentChatResponse>('/api/incidents/chat', {
    method: 'POST',
    body: JSON.stringify(payload),
  })
}

export async function toggleExecutionStep(
  sessionId: string,
  stepNumber: number,
  completed: boolean,
): Promise<void> {
  await requestJson(`/api/incidents/${encodeURIComponent(sessionId)}/steps/${stepNumber}`, {
    method: 'POST',
    body: JSON.stringify({ completed }),
  })
}

export async function toggleWorkOrderStep(
  workOrderId: string,
  stepNumber: number,
  completed: boolean,
): Promise<{ work_order: WorkOrderInfo }> {
  return requestJson<{ work_order: WorkOrderInfo }>(
    `/api/work-orders/${encodeURIComponent(workOrderId)}/steps/${stepNumber}`,
    {
      method: 'POST',
      body: JSON.stringify({ completed }),
    },
  )
}

export async function listWorkOrders(
  status?: string,
  machineId?: string,
): Promise<WorkOrderInfo[]> {
  const params = new URLSearchParams()
  if (status) {
    params.set('status', status)
  }
  if (machineId) {
    params.set('machine_id', machineId)
  }
  const qs = params.toString() ? `?${params.toString()}` : ''
  const data = await requestJson<{ work_orders: WorkOrderInfo[] }>(`/api/work-orders${qs}`)
  return data.work_orders
}

export async function approveWorkOrder(
  workOrderId: string,
  approvedBy: string,
  sessionId?: string | null,
): Promise<ApproveResponse> {
  return requestJson<ApproveResponse>(
    `/api/work-orders/${encodeURIComponent(workOrderId)}/approve`,
    {
      method: 'POST',
      body: JSON.stringify({ approved_by: approvedBy, session_id: sessionId ?? undefined }),
    },
  )
}

export async function requestWorkOrderChanges(
  workOrderId: string,
  requestedBy: string,
  comment: string,
  sessionId?: string | null,
): Promise<{ work_order: WorkOrderInfo }> {
  return requestJson<{ work_order: WorkOrderInfo }>(
    `/api/work-orders/${encodeURIComponent(workOrderId)}/request-changes`,
    {
      method: 'POST',
      body: JSON.stringify({
        requested_by: requestedBy,
        comment,
        session_id: sessionId ?? undefined,
      }),
    },
  )
}
