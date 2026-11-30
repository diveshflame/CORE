import type {
  AlarmInfo,
  ApproveResponse,
  IncidentChatResponse,
  MachineInfo,
  WorkOrderInfo,
} from './types'

async function requestJson<T>(url: string, init?: RequestInit): Promise<T> {
  const response = await fetch(url, {
    headers: { 'Content-Type': 'application/json', ...(init?.headers ?? {}) },
    ...init,
  })
  if (!response.ok) {
    let detail = `HTTP ${response.status}`
    try {
      const errBody = (await response.json()) as { detail?: string }
      if (errBody.detail) {
        detail = errBody.detail
      }
    } catch {
      // Ignore JSON parse errors for non-JSON error responses
    }
    throw new Error(detail)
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

export async function fetchMachineContext(
  machineId: string,
): Promise<{ machine: MachineInfo; alarm: AlarmInfo | null }> {
  return requestJson<{ machine: MachineInfo; alarm: AlarmInfo | null }>(
    `/api/machines/${encodeURIComponent(machineId)}`,
  )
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

export async function listWorkOrders(status?: string): Promise<WorkOrderInfo[]> {
  const qs = status ? `?status=${encodeURIComponent(status)}` : ''
  const data = await requestJson<{ work_orders: WorkOrderInfo[] }>(`/api/work-orders${qs}`)
  return data.work_orders
}

export async function approveWorkOrder(
  workOrderId: string,
  approvedBy: string,
): Promise<ApproveResponse> {
  return requestJson<ApproveResponse>(
    `/api/work-orders/${encodeURIComponent(workOrderId)}/approve`,
    {
      method: 'POST',
      body: JSON.stringify({ approved_by: approvedBy }),
    },
  )
}

export async function requestWorkOrderChanges(
  workOrderId: string,
  requestedBy: string,
  comment: string,
): Promise<{ work_order: WorkOrderInfo }> {
  return requestJson<{ work_order: WorkOrderInfo }>(
    `/api/work-orders/${encodeURIComponent(workOrderId)}/request-changes`,
    {
      method: 'POST',
      body: JSON.stringify({ requested_by: requestedBy, comment }),
    },
  )
}
