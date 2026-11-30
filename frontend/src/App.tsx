import { useEffect, useState } from 'react'
import {
  approveWorkOrder,
  checkBackendHealth,
  fetchMachineContext,
  listWorkOrders,
  requestWorkOrderChanges,
  sendIncidentChat,
  toggleExecutionStep,
} from './api'
import { ApprovalBar } from './components/ApprovalBar'
import { ExecutionSteps } from './components/ExecutionSteps'
import { FaultEvidence } from './components/FaultEvidence'
import { IncidentHeader } from './components/IncidentHeader'
import { RecommendedPlan } from './components/RecommendedPlan'
import { VoicePanel } from './components/VoicePanel'
import {
  INITIAL_ALARM,
  INITIAL_MACHINE,
  INITIAL_MESSAGES,
  INITIAL_PLAN,
  INITIAL_PREVIEW_WORK_ORDER,
} from './mockData'
import type {
  AlarmInfo,
  ChatMessage,
  MachineInfo,
  RecoveryPlan,
  ToolCallRecord,
  WorkOrderInfo,
} from './types'

// Matches the wireframe's starting downtime clock (00:34:12 = 2052s)
const INITIAL_DOWNTIME_SECONDS = 34 * 60 + 12

function App() {
  const [backendConnected, setBackendConnected] = useState(false)
  const [downtimeSeconds, setDowntimeSeconds] = useState(INITIAL_DOWNTIME_SECONDS)
  const [sessionId, setSessionId] = useState<string | null>(null)

  const [machine, setMachine] = useState<MachineInfo>(INITIAL_MACHINE)
  const [alarm, setAlarm] = useState<AlarmInfo | null>(INITIAL_ALARM)
  const [messages, setMessages] = useState<ChatMessage[]>(INITIAL_MESSAGES)
  const [plan, setPlan] = useState<RecoveryPlan>(INITIAL_PLAN)
  const [sources, setSources] = useState<string[]>(INITIAL_PLAN.sources)
  const [toolCalls, setToolCalls] = useState<ToolCallRecord[]>([])
  const [workOrder, setWorkOrder] = useState<WorkOrderInfo>(INITIAL_PREVIEW_WORK_ORDER)
  const [isLiveDraft, setIsLiveDraft] = useState(false)

  const [isSending, setIsSending] = useState(false)
  const [elapsedMs, setElapsedMs] = useState<number | null>(null)
  const [chatError, setChatError] = useState<string | null>(null)
  const [isApproving, setIsApproving] = useState(false)
  const [approvalFeedback, setApprovalFeedback] = useState<string | null>(null)

  // Live ticking downtime clock (stops once the work order is approved)
  useEffect(() => {
    if (workOrder.status === 'APPROVED') {
      return undefined
    }
    const timer = window.setInterval(() => {
      setDowntimeSeconds((prev) => prev + 1)
    }, 1000)
    return () => window.clearInterval(timer)
  }, [workOrder.status])

  // Initial hydration from M6 backend
  useEffect(() => {
    let cancelled = false

    async function hydrate() {
      const ok = await checkBackendHealth()
      if (cancelled) {
        return
      }
      setBackendConnected(ok)
      if (!ok) {
        return
      }

      try {
        const ctx = await fetchMachineContext('K-402')
        if (!cancelled) {
          setMachine(ctx.machine)
          setAlarm(ctx.alarm)
        }
      } catch {
        // Keep fallback mock telemetry if backend query fails
      }

      try {
        const drafts = await listWorkOrders('DRAFT')
        if (!cancelled && drafts.length > 0) {
          setWorkOrder(drafts[0])
          setIsLiveDraft(true)
        }
      } catch {
        // Keep preview work order bar
      }
    }

    void hydrate()
    return () => {
      cancelled = true
    }
  }, [])

  async function handleSelectMachine(machineId: string) {
    if (!backendConnected) {
      return
    }
    try {
      const ctx = await fetchMachineContext(machineId)
      setMachine(ctx.machine)
      setAlarm(ctx.alarm)
    } catch {
      // Ignore selection error when offline
    }
  }

  async function handleSendMessage(text: string) {
    setIsSending(true)
    setChatError(null)
    setApprovalFeedback(null)
    try {
      const response = await sendIncidentChat({
        message: text,
        session_id: sessionId,
        machine_id: machine.id,
        technician: 'M. Vasquez (Lead technician)',
      })
      setSessionId(response.session_id)
      setMessages(response.messages)
      setToolCalls(response.tool_calls)
      setElapsedMs(response.elapsed_ms)
      if (response.sources.length > 0) {
        setSources(response.sources)
      }
      if (response.machine) {
        setMachine(response.machine)
      }
      if (response.alarm) {
        setAlarm(response.alarm)
      }
      if (response.plan) {
        setPlan(response.plan)
      }
      if (response.draft_work_order) {
        setWorkOrder(response.draft_work_order)
        setIsLiveDraft(true)
      }
    } catch (err) {
      const msg = err instanceof Error ? err.message : 'Failed to contact C.O.R.E. backend'
      setChatError(msg)
    } finally {
      setIsSending(false)
    }
  }

  function handleToggleStep(stepNumber: number, completed: boolean) {
    setPlan((prev) => ({
      ...prev,
      steps: prev.steps.map((s) => (s.step === stepNumber ? { ...s, completed } : s)),
    }))
    if (sessionId) {
      void toggleExecutionStep(sessionId, stepNumber, completed).catch(() => {
        // Optimistic update remains visible even if backend session expired
      })
    }
  }

  async function handleApprove(approvedBy: string) {
    if (!isLiveDraft) {
      return
    }
    setIsApproving(true)
    setApprovalFeedback(null)
    try {
      const res = await approveWorkOrder(workOrder.id, approvedBy)
      setWorkOrder(res.work_order)
      setApprovalFeedback(
        `Work order ${res.work_order_id} approved. ${res.reservations.length} part reservation(s) created in inventory.`,
      )
    } catch (err) {
      const msg = err instanceof Error ? err.message : 'Approval request failed'
      setApprovalFeedback(`Error: ${msg}`)
    } finally {
      setIsApproving(false)
    }
  }

  async function handleRequestChanges(requestedBy: string, comment: string) {
    if (!isLiveDraft) {
      return
    }
    setIsApproving(true)
    setApprovalFeedback(null)
    try {
      const res = await requestWorkOrderChanges(workOrder.id, requestedBy, comment)
      setWorkOrder(res.work_order)
      setApprovalFeedback(
        `Changes requested on ${workOrder.id}. No parts were reserved; send revision notes in the chat panel.`,
      )
    } catch (err) {
      const msg = err instanceof Error ? err.message : 'Change request failed'
      setApprovalFeedback(`Error: ${msg}`)
    } finally {
      setIsApproving(false)
    }
  }

  return (
    <div className="dashboard-shell">
      <IncidentHeader
        machine={machine}
        alarm={alarm}
        downtimeSeconds={downtimeSeconds}
        backendConnected={backendConnected}
        onSelectMachine={(id) => void handleSelectMachine(id)}
      />

      <main className="dashboard-grid">
        <div className="col-left">
          <VoicePanel
            messages={messages}
            toolCalls={toolCalls}
            isSending={isSending}
            elapsedMs={elapsedMs}
            errorMessage={chatError}
            onSendMessage={handleSendMessage}
          />
          <FaultEvidence alarm={alarm} />
        </div>

        <div className="col-right">
          <RecommendedPlan
            plan={plan}
            sources={sources}
            downtimeCostPerMin={machine.downtime_cost_per_min}
          />
          <ExecutionSteps
            steps={plan.steps}
            lotoProcedureId={plan.loto_procedure_id}
            onToggleStep={handleToggleStep}
          />
        </div>
      </main>

      <ApprovalBar
        workOrder={workOrder}
        isLiveDraft={isLiveDraft}
        isSubmitting={isApproving}
        feedbackMessage={approvalFeedback}
        onApprove={handleApprove}
        onRequestChanges={handleRequestChanges}
      />
    </div>
  )
}

export default App
