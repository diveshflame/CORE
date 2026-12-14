import { useCallback, useEffect, useRef, useState } from 'react'
import {
  approveWorkOrder,
  BACKEND_UNREACHABLE_MESSAGE,
  checkBackendHealth,
  fetchAuthSession,
  fetchMachineContext,
  logoutSession,
  requestWorkOrderChanges,
  selectRecoveryOption,
  sendIncidentChat,
  toggleExecutionStep,
  toggleWorkOrderStep,
} from './api'
import {
  createAutoEndOfTurnState,
  DIDNT_CATCH_MESSAGE,
  stepAutoEndOfTurn,
} from './autoEndOfTurn'
import { ApprovalBar } from './components/ApprovalBar'
import { CaseFile } from './components/CaseFile'
import { IncidentHeader } from './components/IncidentHeader'
import { LoginPage } from './components/LoginPage'
import { VoicePanel } from './components/VoicePanel'
import {
  shouldShowApprovalGate,
  shouldShowRecoveryWorkspace,
} from './displayState'
import {
  INITIAL_ALARM,
  INITIAL_MACHINE,
} from './mockData'
import {
  applyThemeMode,
  getSystemTheme,
  hasStoredTheme,
  readStoredTheme,
  toggleThemeMode,
  type ThemeMode,
} from './theme'
import type {
  AlarmInfo,
  AuthUser,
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
  const [theme, setTheme] = useState<ThemeMode>(() => readStoredTheme())
  const [authChecking, setAuthChecking] = useState(true)

  useEffect(() => {
    applyThemeMode(theme)
  }, [theme])

  useEffect(() => {
    if (typeof window === 'undefined' || typeof window.matchMedia !== 'function') {
      return undefined
    }
    const mq = window.matchMedia('(prefers-color-scheme: light)')
    const handleSystemChange = () => {
      if (!hasStoredTheme()) {
        setTheme(getSystemTheme())
      }
    }
    mq.addEventListener?.('change', handleSystemChange)
    return () => {
      mq.removeEventListener?.('change', handleSystemChange)
    }
  }, [])

  const handleToggleTheme = useCallback(() => {
    setTheme((prev) => {
      const next = toggleThemeMode(prev)
      applyThemeMode(next, true)
      return next
    })
  }, [])
  const [authUser, setAuthUser] = useState<AuthUser | null>(null)
  const [judgeOneTapEnabled, setJudgeOneTapEnabled] = useState(true)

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
  const voiceStatusRef = useRef<VoiceStatus>('idle')
  // Read-only audio levels for the orb + client-side auto end-of-turn (no re-render per audio frame)
  const inputLevelRef = useRef(0)
  const outputLevelRef = useRef(0)
  const holdModeRef = useRef(false)
  const autoEndStateRef = useRef(createAutoEndOfTurnState())
  const lastLevelTsRef = useRef<number | null>(null)
  const [liveTranscript, setLiveTranscript] = useState<string | null>(null)
  const [spokenCaption, setSpokenCaption] = useState<string | null>(null)
  const [refusalCaption, setRefusalCaption] = useState<string | null>(null)
  const [readbackWarning, setReadbackWarning] = useState<string | null>(null)
  const [voiceError, setVoiceError] = useState<string | null>(null)
  const [canRepeatAudio, setCanRepeatAudio] = useState(false)
  const voiceClientRef = useRef<VoicePttClient | null>(null)

  useEffect(() => {
    const client = new VoicePttClient({
      onStatusChange: (st) => {
        const prev = voiceStatusRef.current
        voiceStatusRef.current = st
        setVoiceStatus(st)
        if (st === 'listening' && prev !== 'listening') {
          autoEndStateRef.current = createAutoEndOfTurnState()
          lastLevelTsRef.current = performance.now()
        } else if (st !== 'listening') {
          lastLevelTsRef.current = null
        }
        if (st === 'idle') {
          setSpokenCaption(null)
        }
      },
      onSessionReady: (sid) => setSessionId((prev) => prev ?? sid),
      onTranscript: (text, isFinal) => {
        setLiveTranscript(isFinal ? text : `${text}…`)
        // If Gemini Live already transcribed real words, never discard the turn as silence
        if (text.trim().length > 0 && voiceStatusRef.current === 'listening') {
          autoEndStateRef.current = {
            ...autoEndStateRef.current,
            speechStarted: true,
            speechMs: Math.max(autoEndStateRef.current.speechMs, 500),
          }
        }
      },
      onOutputTranscript: (text) => {
        setSpokenCaption((prev) => (prev ? `${prev} ${text}`.trim() : text.trim()))
      },
      onInputLevel: (lvl) => {
        inputLevelRef.current = lvl
        if (voiceStatusRef.current !== 'listening') {
          return
        }
        const now = performance.now()
        const dtMs = lastLevelTsRef.current === null ? 85 : Math.min(250, now - lastLevelTsRef.current)
        lastLevelTsRef.current = now
        const res = stepAutoEndOfTurn(autoEndStateRef.current, {
          level: lvl,
          dtMs,
          holdMode: holdModeRef.current,
        })
        autoEndStateRef.current = res.state
        if (res.action === 'auto_send') {
          voiceStatusRef.current = 'processing'
          voiceClientRef.current?.stopPushToTalk()
        } else if (res.action === 'cancel_no_speech' || res.action === 'cancel_too_short') {
          voiceStatusRef.current = 'idle'
          voiceClientRef.current?.cancelPushToTalk()
          setVoiceError(DIDNT_CATCH_MESSAGE)
        }
      },
      onOutputLevel: (lvl) => {
        outputLevelRef.current = lvl
      },
      onIncidentUpdate: (response) => {
        setBackendConnected(true)
        setUsingMockData(false)
        setVoiceError(null)
        setReadbackWarning(null)
        setLiveTranscript(null)
        setSpokenCaption(null)
        setRefusalCaption(response.refused_unsafe_action ? response.reply : null)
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
      onRepeatableAudioChange: (available) => {
        setCanRepeatAudio(available)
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
    setRefusalCaption(null)
    autoEndStateRef.current = createAutoEndOfTurnState()
    lastLevelTsRef.current = performance.now()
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
    holdModeRef.current = false
    voiceClientRef.current?.stopPushToTalk()
  }, [])

  const handleVoiceInterrupt = useCallback(() => {
    holdModeRef.current = false
    voiceClientRef.current?.interrupt()
  }, [])

  const handleVoiceHoldChange = useCallback((held: boolean) => {
    holdModeRef.current = held
  }, [])

  const handleVoiceDisconnect = useCallback(() => {
    holdModeRef.current = false
    voiceStatusRef.current = 'idle'
    voiceClientRef.current?.disconnect()
    setVoiceStatus('idle')
  }, [])

  const getInputLevel = useCallback(() => inputLevelRef.current, [])
  const getOutputLevel = useCallback(() => {
    // Prefer the analyser tap on the actual playback output; fall back to per-chunk RMS.
    const analysed = voiceClientRef.current?.readPlaybackLevel() ?? 0
    return analysed > 0 ? analysed : outputLevelRef.current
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
    setSessionId(null)
    setMessages([])
    setToolCalls([])
    setSources([])
    setPlan(null)
    setWorkOrder(null)
    setIsLiveDraft(false)
    setApprovalFeedback(null)
    setElapsedMs(null)
    setIncidentStartedAt(null)
    try {
      const ctx = await fetchMachineContext(machineId)
      setBackendConnected(true)
      setUsingMockData(false)
      setMachine(ctx.machine)
      setAlarm(ctx.alarm)
    } catch {
      setBackendConnected(false)
    }
  }, [])

  // Check existing signed HttpOnly session cookie on load
  useEffect(() => {
    let cancelled = false
    void fetchAuthSession()
      .then((res) => {
        if (!cancelled) {
          setAuthUser(res.authenticated ? res.user : null)
          setJudgeOneTapEnabled(res.judge_one_tap_enabled)
        }
      })
      .catch(() => {
        if (!cancelled) {
          setAuthUser(null)
        }
      })
      .finally(() => {
        if (!cancelled) {
          setAuthChecking(false)
        }
      })
    return () => {
      cancelled = true
    }
  }, [])

  const handleVoiceRepeat = useCallback(() => {
    setVoiceError(null)
    voiceClientRef.current?.replayLastResponse()
  }, [])

  const handleSignOut = useCallback(() => {
    voiceClientRef.current?.clearLastSpokenAudio()
    voiceClientRef.current?.disconnect()
    void logoutSession().finally(() => {
      setAuthUser(null)
      setSessionId(null)
      setMessages([])
      setToolCalls([])
      setSources([])
      setPlan(null)
      setWorkOrder(null)
      setIsLiveDraft(false)
      setApprovalFeedback(null)
      setIncidentStartedAt(null)
    })
  }, [])

  // Initial hydration + periodic health polling (D3)
  useEffect(() => {
    if (!authUser) {
      return undefined
    }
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
  }, [authUser, hydrateMachineAndWorkOrder])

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

  if (authChecking) {
    return (
      <div className="login-shell">
        <div className="login-loading" role="status">
          Checking session…
        </div>
      </div>
    )
  }

  if (!authUser) {
    return (
      <LoginPage
        judgeOneTapEnabled={judgeOneTapEnabled}
        theme={theme}
        onToggleTheme={handleToggleTheme}
        onAuthenticated={(user) => setAuthUser(user)}
      />
    )
  }

  const hasLiveWorkspace = shouldShowRecoveryWorkspace({ plan, workOrder, isLiveDraft })
  const isWorkspaceActive = messages.length > 0 || isSending || hasLiveWorkspace

  return (
    <div className={`dashboard-shell ${isWorkspaceActive ? 'shell-split' : 'shell-landing'}`}>
      <IncidentHeader
        machine={machine}
        alarm={alarm}
        downtimeSeconds={downtimeSeconds}
        backendConnected={backendConnected}
        usingMockData={usingMockData}
        authUser={authUser}
        theme={theme}
        onToggleTheme={handleToggleTheme}
        onSignOut={handleSignOut}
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

      <main
        className={`dashboard-grid cockpit-grid ${
          isWorkspaceActive ? 'cockpit-split' : 'cockpit-landing'
        }`}
      >
        <div className="col-center">
          <VoicePanel
            messages={messages}
            toolCalls={toolCalls}
            isSending={isSending}
            elapsedMs={elapsedMs}
            errorMessage={chatError}
            voiceStatus={voiceStatus}
            getInputLevel={getInputLevel}
            getOutputLevel={getOutputLevel}
            liveTranscript={liveTranscript}
            spokenCaption={spokenCaption}
            refusalCaption={refusalCaption}
            readbackWarning={readbackWarning}
            voiceError={voiceError}
            canRepeatAudio={canRepeatAudio}
            onVoiceStart={handleVoiceStart}
            onVoiceStop={handleVoiceStop}
            onVoiceInterrupt={handleVoiceInterrupt}
            onVoiceRepeat={handleVoiceRepeat}
            onVoiceHoldChange={handleVoiceHoldChange}
            onVoiceDisconnect={handleVoiceDisconnect}
            onDismissVoiceError={() => setVoiceError(null)}
            onClearRefusalCaption={() => setRefusalCaption(null)}
            onRetryLastMessage={handleRetryLastMessage}
            onSendMessage={handleSendMessage}
          />
        </div>

        {isWorkspaceActive && (
          <div className="col-right">
            <CaseFile
              plan={plan}
              sources={sources}
              alarm={alarm}
              downtimeCostPerMin={machine.downtime_cost_per_min}
              isApproved={workOrder?.status === 'APPROVED'}
              isSelectingOption={isSelectingOption}
              hasLiveWorkspace={hasLiveWorkspace}
              onSelectOption={handleSelectOption}
              onToggleStep={handleToggleStep}
            />

            {shouldShowApprovalGate({ workOrder, isLiveDraft }) && workOrder ? (
              <ApprovalBar
                workOrder={workOrder}
                planParts={plan?.parts ?? []}
                defaultApprover={authUser.display_name}
                isLiveDraft={isLiveDraft}
                isSubmitting={isApproving}
                isRevising={isSending && workOrder.status === 'CHANGES_REQUESTED'}
                feedbackMessage={approvalFeedback}
                onApprove={handleApprove}
                onRequestChanges={handleRequestChanges}
              />
            ) : (
              <footer className="approval-bar approval-bar-idle" aria-label="Human approval required">
                <div className="approval-info">
                  <div className="approval-title-row">
                    <span className="approval-gate-tag">Approval details</span>
                    <span className="meta-pill">Waiting for DRAFT work order</span>
                  </div>
                  <div className="approval-hint">
                    Nothing is booked or reserved until C.O.R.E. stages a DRAFT work order and an
                    authorized person clicks Approve on screen.
                  </div>
                </div>
                <div className="approval-actions">
                  <button type="button" className="btn-secondary" disabled>
                    Request changes
                  </button>
                  <button type="button" className="btn-approve" disabled>
                    Approve work order
                  </button>
                </div>
              </footer>
            )}
          </div>
        )}
      </main>
    </div>
  )
}

export default App
