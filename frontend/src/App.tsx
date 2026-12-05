import { useCallback, useEffect, useRef, useState } from 'react'
import {
  approveWorkOrder,
  BACKEND_UNREACHABLE_MESSAGE,
  checkBackendHealth,
  fetchMachineContext,
  listWorkOrders,
  requestWorkOrderChanges,
  selectRecoveryOption,
  sendIncidentChat,
  toggleExecutionStep,
  toggleWorkOrderStep,
} from './api'
import { ApprovalBar } from './components/ApprovalBar'
import { ExecutionSteps } from './components/ExecutionSteps'
import { FaultEvidence } from './components/FaultEvidence'
import { IncidentHeader } from './components/IncidentHeader'
import { RecommendedPlan } from './components/RecommendedPlan'
import { VoicePanel } from './components/VoicePanel'
import {
  shouldShowApprovalGate,
  shouldShowRecoveryWorkspace,
} from './displayState'
import {
  INITIAL_ALARM,
  INITIAL_MACHINE,
  QUICK_PROMPTS,
} from './mockData'
import type {
  AlarmInfo,
  ChatMessage,
  MachineInfo,
  RecoveryOption,
  RecoveryPlan,
  ToolCallRecord,
  WorkOrderInfo,
} from './types'
import { VoicePttClient, type VoiceStatus } from './voiceClient'

function computeElapsedSeconds(
  startedAtIso: string | null,
  nowMs: number,
  endedAtIso?: string | null,
): number {
  if (!startedAtIso) {
    return 0
  }
  const startMs = Date.parse(startedAtIso)
  if (Number.isNaN(startMs)) {
    return 0
  }
  const endMs = endedAtIso ? Date.parse(endedAtIso) : nowMs
  if (Number.isNaN(endMs)) {
    return 0
  }
  return Math.max(0, Math.floor((endMs - startMs) / 1000))
}

function App() {
  const [backendConnected, setBackendConnected] = useState(false)
  const [usingMockData, setUsingMockData] = useState(true)
  const [incidentStartedAt, setIncidentStartedAt] = useState<string | null>(null)
  const [nowMs, setNowMs] = useState(() => Date.now())
  const [sessionId, setSessionId] = useState<string | null>(null)

  const [machine, setMachine] = useState<MachineInfo>(INITIAL_MACHINE)
  const [alarm, setAlarm] = useState<AlarmInfo | null>(INITIAL_ALARM)
  const [messages, setMessages] = useState<ChatMessage[]>([])
  const [plan, setPlan] = useState<RecoveryPlan | null>(null)
  const [sources, setSources] = useState<string[]>([])
  const [toolCalls, setToolCalls] = useState<ToolCallRecord[]>([])
  const [workOrder, setWorkOrder] = useState<WorkOrderInfo | null>(null)
  const [isLiveDraft, setIsLiveDraft] = useState(false)

  const [isSending, setIsSending] = useState(false)
  const [isSelectingOption, setIsSelectingOption] = useState(false)
  const [elapsedMs, setElapsedMs] = useState<number | null>(null)
  const [chatError, setChatError] = useState<string | null>(null)
  const [lastFailedChat, setLastFailedChat] = useState<{
    text: string
    options?: { resetSession?: boolean; machineIdOverride?: string }
  } | null>(null)
  const [isApproving, setIsApproving] = useState(false)
  const [approvalFeedback, setApprovalFeedback] = useState<string | null>(null)

  // M8 push-to-talk voice state (approval is UI-only; voice confirmation state disabled)
  const [voiceStatus, setVoiceStatus] = useState<VoiceStatus>('idle')
  const [liveTranscript, setLiveTranscript] = useState<string | null>(null)
  const [readbackWarning, setReadbackWarning] = useState<string | null>(null)
  const [voiceError, setVoiceError] = useState<string | null>(null)
  const voiceClientRef = useRef<VoicePttClient | null>(null)

  useEffect(() => {
    const client = new VoicePttClient({
      onStatusChange: (st) => setVoiceStatus(st),
      onSessionReady: (sid) => setSessionId((prev) => prev ?? sid),
      onTranscript: (text, isFinal) => {
        setLiveTranscript(isFinal ? text : `${text}...`)
      },
      onIncidentUpdate: (response) => {
        setBackendConnected(true)
        setUsingMockData(false)
        setVoiceError(null)
        setReadbackWarning(null)
        setLiveTranscript(null)
        setSessionId(response.session_id)
        if (response.started_at) {
          setIncidentStartedAt(response.started_at)
        }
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
      },
      onVoiceConfirmation: () => {
        // Disabled by design: work order approval is UI-only
      },
      onReadbackMismatch: (warning) => {
        setReadbackWarning(warning)
      },
      onError: (message) => {
        setVoiceError(message)
      },
    })
    voiceClientRef.current = client
    return () => {
      client.disconnect()
      voiceClientRef.current = null
    }
  }, [])

  const handleVoiceStart = useCallback(() => {
    setVoiceError(null)
    setReadbackWarning(null)
    const activeSid = sessionId ?? `inc-${Math.random().toString(16).slice(2, 10)}`
    if (!sessionId) {
      setSessionId(activeSid)
    }
    void voiceClientRef.current?.startPushToTalk(
      activeSid,
      machine.id,
      'M. Vasquez (Lead technician)',
    )
  }, [sessionId, machine.id])

  const handleVoiceStop = useCallback(() => {
    voiceClientRef.current?.stopPushToTalk()
  }, [])

  const handleVoiceInterrupt = useCallback(() => {
    voiceClientRef.current?.interrupt()
  }, [])

  // D4: Derive downtime clock from actual incident start timestamp in data (freezes on APPROVED)
  useEffect(() => {
    if (!incidentStartedAt || workOrder?.status === 'APPROVED') {
      return undefined
    }
    const timer = window.setInterval(() => {
      setNowMs(Date.now())
    }, 1000)
    return () => window.clearInterval(timer)
  }, [incidentStartedAt, workOrder?.status])

  const downtimeSeconds = computeElapsedSeconds(
    incidentStartedAt,
    nowMs,
    workOrder?.status === 'APPROVED' ? workOrder.approved_at : null,
  )

  const hydrateMachineAndWorkOrder = useCallback(async (machineId: string) => {
    try {
      const ctx = await fetchMachineContext(machineId)
      setBackendConnected(true)
      setUsingMockData(false)
      setMachine(ctx.machine)
      setAlarm(ctx.alarm)
      setIncidentStartedAt(ctx.incident_started_at ?? null)
    } catch {
      setBackendConnected(false)
    }

    try {
      const allOrders = await listWorkOrders(undefined, machineId)
      setBackendConnected(true)
      const activeOrder = allOrders.find((wo) =>
        ['DRAFT', 'CHANGES_REQUESTED', 'APPROVED'].includes(wo.status),
      )
      if (activeOrder) {
        setUsingMockData(false)
        setWorkOrder(activeOrder)
        setIsLiveDraft(true)
        if (activeOrder.created_at) {
          setIncidentStartedAt((prev) => prev ?? activeOrder.created_at)
        }
        if (activeOrder.execution_steps && activeOrder.execution_steps.length > 0) {
          setPlan((prev) => ({
            machine_id: activeOrder.machine_id,
            alarm_code: activeOrder.alarm_code,
            finding: prev?.finding ?? activeOrder.title,
            matched_incident_number: prev?.matched_incident_number ?? null,
            recommended_option: activeOrder.recommended_option || prev?.recommended_option || activeOrder.title,
            estimated_recovery_min: activeOrder.estimated_recovery_min || prev?.estimated_recovery_min || 0,
            confidence_pct: prev?.confidence_pct ?? 0,
            loto_procedure_id: activeOrder.loto_procedure_id || prev?.loto_procedure_id || 'E-12',
            parts:
              prev?.parts ??
              activeOrder.parts_requested.map((p) => ({
                part_number: p.part_number,
                name: p.name ?? p.part_number,
                quantity: p.quantity,
                in_stock: p.available_quantity >= p.quantity,
                available_quantity: p.available_quantity,
                warehouse_location: p.warehouse_location ?? null,
              })),
            options_compared: prev?.options_compared ?? [],
            steps: activeOrder.execution_steps.map((s) => ({
              step: s.step,
              instruction: s.instruction,
              tool: s.tool ?? null,
              torque_nm: s.torque_nm ?? null,
              completed: Boolean(s.completed),
            })),
            sources: activeOrder.sources.length > 0 ? activeOrder.sources : (prev?.sources ?? []),
            considered_sources: prev?.considered_sources ?? [],
            draft_work_order_id: activeOrder.id,
            requires_human_approval: prev?.requires_human_approval ?? true,
          }))
        }
        if (activeOrder.sources.length > 0) {
          setSources(activeOrder.sources)
        }
      } else {
        setWorkOrder(null)
        setIsLiveDraft(false)
      }
    } catch {
      // Keep current work order bar on transient failure
    }
  }, [])

  // Initial hydration + periodic health polling (D3)
  useEffect(() => {
    let cancelled = false

    async function checkAndHydrate() {
      const ok = await checkBackendHealth()
      if (cancelled) {
        return
      }
      setBackendConnected(ok)
      if (ok) {
        await hydrateMachineAndWorkOrder('K-402')
      }
    }

    void checkAndHydrate()

    const healthTimer = window.setInterval(() => {
      void checkBackendHealth().then((ok) => {
        if (!cancelled) {
          setBackendConnected(ok)
        }
      })
    }, 15000)

    return () => {
      cancelled = true
      window.clearInterval(healthTimer)
    }
  }, [hydrateMachineAndWorkOrder])

  async function handleSelectMachine(machineId: string) {
    await hydrateMachineAndWorkOrder(machineId)
  }

  async function handleSendMessage(
    text: string,
    options?: { resetSession?: boolean; machineIdOverride?: string },
  ) {
    setIsSending(true)
    setChatError(null)
    setApprovalFeedback(null)
    const activeSessionId = options?.resetSession ? null : sessionId
    const activeMachineId = options?.machineIdOverride ?? machine.id
    if (options?.resetSession) {
      setSessionId(null)
    }
    try {
      const response = await sendIncidentChat({
        message: text,
        session_id: activeSessionId,
        machine_id: activeMachineId,
        technician: 'M. Vasquez (Lead technician)',
      })
      setBackendConnected(true)
      setUsingMockData(false)
      setLastFailedChat(null)
      setSessionId(response.session_id)
      if (response.started_at) {
        setIncidentStartedAt(response.started_at)
      }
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
      const msg = err instanceof Error ? err.message : BACKEND_UNREACHABLE_MESSAGE
      if (
        msg === BACKEND_UNREACHABLE_MESSAGE ||
        msg.includes('Failed to fetch') ||
        msg.includes('HTTP 502') ||
        msg.includes('HTTP 503')
      ) {
        setBackendConnected(false)
      }
      setLastFailedChat({ text, options })
      setChatError(msg)
    } finally {
      setIsSending(false)
    }
  }

  function handleRetryLastMessage() {
    if (lastFailedChat) {
      void handleSendMessage(lastFailedChat.text, lastFailedChat.options)
    } else {
      void hydrateMachineAndWorkOrder(machine.id)
    }
  }

  async function handleSelectOption(option: RecoveryOption) {
    if (!plan) {
      return
    }
    setIsSelectingOption(true)
    setApprovalFeedback(null)
    try {
      const partsPayload = plan.parts.map((p) => ({
        part_number: p.part_number,
        quantity: p.quantity,
        name: p.name,
        in_stock: p.in_stock,
        available_quantity: p.available_quantity ?? null,
        warehouse_location: p.warehouse_location ?? null,
        is_alternate: Boolean(p.is_alternate),
        approval_ref: p.approval_ref ?? null,
      }))
      const stepsPayload = plan.steps.map((s) => ({
        step: s.step,
        instruction: s.instruction,
        tool: s.tool ?? null,
        torque_nm: s.torque_nm ?? null,
        completed: false,
      }))
      const activeSources = Array.from(new Set([...plan.sources, ...sources]))
      const res = await selectRecoveryOption(machine.id, {
        option_name: option.name,
        summary: option.summary,
        estimated_recovery_min: option.estimated_recovery_min,
        alarm_code: alarm?.alarm_code ?? plan.alarm_code,
        loto_procedure_id: plan.loto_procedure_id,
        parts_requested: partsPayload,
        execution_steps: stepsPayload,
        sources: activeSources.length > 0 ? activeSources : ['MAN-K402-E914'],
        session_id: sessionId,
      })
      setBackendConnected(true)
      setUsingMockData(false)
      setWorkOrder(res.work_order)
      setIsLiveDraft(true)
      setPlan((prev) =>
        prev
          ? {
              ...prev,
              recommended_option: option.name,
              estimated_recovery_min: option.estimated_recovery_min,
              draft_work_order_id: res.work_order_id,
              options_compared: prev.options_compared.map((opt) => ({
                ...opt,
                recommended: opt.name === option.name,
              })),
            }
          : prev,
      )
      setApprovalFeedback(
        `Draft work order ${res.work_order_id} created for "${option.name}". Review and approve to reserve parts.`,
      )
    } catch (err) {
      const msg = err instanceof Error ? err.message : BACKEND_UNREACHABLE_MESSAGE
      if (msg === BACKEND_UNREACHABLE_MESSAGE) {
        setBackendConnected(false)
      }
      setApprovalFeedback(`Error: ${msg}`)
    } finally {
      setIsSelectingOption(false)
    }
  }

  function handleToggleStep(stepNumber: number, completed: boolean) {
    // D21: Execution step checkboxes are read-only until the work order is APPROVED
    if (!workOrder || workOrder.status !== 'APPROVED') {
      return
    }
    setPlan((prev) => {
      if (!prev) {
        return prev
      }
      const lotoStep =
        prev.steps.find((s) => /loto|zero[- ]energy/i.test(s.instruction)) ?? prev.steps[0]
      if (completed && lotoStep && stepNumber > lotoStep.step && !lotoStep.completed) {
        return prev
      }
      return {
        ...prev,
        steps: prev.steps.map((s) => {
          if (s.step === stepNumber) {
            return { ...s, completed }
          }
          if (!completed && s.step > stepNumber) {
            return { ...s, completed: false }
          }
          return s
        }),
      }
    })
    if (isLiveDraft) {
      void toggleWorkOrderStep(workOrder.id, stepNumber, completed)
        .then((res) => {
          setBackendConnected(true)
          setWorkOrder(res.work_order)
        })
        .catch(() => {
          // Optimistic update remains visible on transient error
        })
    }
    if (sessionId) {
      void toggleExecutionStep(sessionId, stepNumber, completed).catch(() => {
        // Optimistic update remains visible even if backend session expired
      })
    }
  }

  async function handleApprove(approvedBy: string) {
    if (!workOrder || !isLiveDraft) {
      return
    }
    setIsApproving(true)
    setApprovalFeedback(null)
    try {
      const res = await approveWorkOrder(workOrder.id, approvedBy, sessionId)
      setBackendConnected(true)
      setUsingMockData(false)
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
    if (!workOrder || !isLiveDraft) {
      return
    }
    const targetWoId = workOrder.id
    setIsApproving(true)
    setApprovalFeedback(null)
    let requestedOk = false
    try {
      const res = await requestWorkOrderChanges(targetWoId, requestedBy, comment, sessionId)
      setBackendConnected(true)
      setUsingMockData(false)
      setWorkOrder(res.work_order)
      setApprovalFeedback(
        `Changes requested on ${targetWoId}. Sending notes to C.O.R.E. to revise ${targetWoId} back to DRAFT...`,
      )
      requestedOk = true
    } catch (err) {
      const msg = err instanceof Error ? err.message : 'Change request failed'
      setApprovalFeedback(`Error: ${msg}`)
    } finally {
      setIsApproving(false)
    }

    if (requestedOk) {
      const revisionPrompt =
        `Revision requested on ${targetWoId} by ${requestedBy}: ${comment}\n` +
        `Please revise work order ${targetWoId} in place (keeping work_order_id="${targetWoId}") ` +
        `as a DRAFT to address these notes and summarize what changed.`
      await handleSendMessage(revisionPrompt)
    }
  }

  return (
    <div className="dashboard-shell">
      <IncidentHeader
        machine={machine}
        alarm={alarm}
        downtimeSeconds={downtimeSeconds}
        backendConnected={backendConnected}
        usingMockData={usingMockData}
        onSelectMachine={(id) => void handleSelectMachine(id)}
      />

      {!backendConnected && (
        <div className="offline-banner" role="alert">
          <span>{BACKEND_UNREACHABLE_MESSAGE}</span>
          <button
            type="button"
            className="btn-secondary btn-compact"
            onClick={() => void hydrateMachineAndWorkOrder(machine.id)}
          >
            Retry connection
          </button>
        </div>
      )}

      <main className="dashboard-grid">
        <div className="col-left">
          <VoicePanel
            messages={messages}
            toolCalls={toolCalls}
            isSending={isSending}
            elapsedMs={elapsedMs}
            errorMessage={chatError}
            voiceStatus={voiceStatus}
            liveTranscript={liveTranscript}
            readbackWarning={readbackWarning}
            voiceError={voiceError}
            onVoiceStart={handleVoiceStart}
            onVoiceStop={handleVoiceStop}
            onVoiceInterrupt={handleVoiceInterrupt}
            onDismissVoiceError={() => setVoiceError(null)}
            onRetryLastMessage={handleRetryLastMessage}
            onSendMessage={handleSendMessage}
          />
          <FaultEvidence alarm={alarm} />
        </div>

        <div className="col-right">
          {shouldShowRecoveryWorkspace({ plan, workOrder, isLiveDraft }) && plan ? (
            <>
              <RecommendedPlan
                plan={plan}
                sources={sources}
                downtimeCostPerMin={machine.downtime_cost_per_min}
                isSelectingOption={isSelectingOption}
                onSelectOption={handleSelectOption}
              />
              <ExecutionSteps
                steps={plan.steps}
                lotoProcedureId={plan.loto_procedure_id}
                matchedIncidentNumber={plan.matched_incident_number}
                isApproved={workOrder?.status === 'APPROVED'}
                onToggleStep={handleToggleStep}
              />
            </>
          ) : (
            <section className="panel empty-workspace-panel" aria-label="Getting started with C.O.R.E.">
              <div className="panel-header">
                <div>
                  <h2 className="panel-title">C.O.R.E. — Contextual Operations &amp; Recovery Engine</h2>
                  <p className="panel-caption">
                    Voice-first AI recovery agent for industrial machine breakdowns. Diagnoses faults
                    from manuals, maintenance history, and spare-part inventory, then stages a DRAFT
                    work order for human approval.
                  </p>
                </div>
                <span className="meta-pill">Simulated plant data</span>
              </div>

              <div className="how-it-works-strip" aria-label="How it works">
                <div className="how-step">
                  <span className="how-step-num">1</span>
                  <div>
                    <strong>Report the breakdown</strong>
                    <p>Hold Space / tap to speak, or send a typed fault report.</p>
                  </div>
                </div>
                <div className="how-step">
                  <span className="how-step-num">2</span>
                  <div>
                    <strong>Grounded ADK diagnosis</strong>
                    <p>C.O.R.E. searches manuals, past incidents, stock &amp; approved alternates.</p>
                  </div>
                </div>
                <div className="how-step">
                  <span className="how-step-num">3</span>
                  <div>
                    <strong>Human UI approval gate</strong>
                    <p>Review the staged DRAFT work order and click Approve to reserve parts.</p>
                  </div>
                </div>
              </div>

              <div className="try-demo-box">
                <div className="try-demo-title">Try the demo</div>
                <p className="try-demo-hint">
                  No live run yet — recovery plan, execution steps, and the approval gate appear
                  here after a real agent response or a persisted work order. Click a scenario chip
                  below or hold <strong>Space</strong> to report CNC K-402 Alarm E-914:
                </p>
                <div className="quick-prompts" aria-label="Try the demo presets">
                  {QUICK_PROMPTS.map((item) => (
                    <button
                      key={item.label}
                      type="button"
                      className="chip-button"
                      disabled={isSending}
                      onClick={() =>
                        void handleSendMessage(item.prompt, {
                          resetSession: true,
                          machineIdOverride: item.machineId,
                        })
                      }
                    >
                      {item.label}
                    </button>
                  ))}
                </div>
              </div>
            </section>
          )}
        </div>
      </main>

      {shouldShowApprovalGate({ workOrder, isLiveDraft }) && workOrder && (
        <ApprovalBar
          workOrder={workOrder}
          planParts={plan?.parts ?? []}
          isLiveDraft={isLiveDraft}
          isSubmitting={isApproving}
          isRevising={isSending && workOrder.status === 'CHANGES_REQUESTED'}
          feedbackMessage={approvalFeedback}
          onApprove={handleApprove}
          onRequestChanges={handleRequestChanges}
        />
      )}
    </div>
  )
}

export default App
