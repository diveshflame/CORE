import type { ChatMessage, IncidentChatResponse, WorkOrderInfo } from './types'

export type VoiceStatus = 'idle' | 'connecting' | 'listening' | 'processing' | 'speaking'

export interface VoiceConfirmationPayload {
  work_order_id: string
  spoken_phrase: string
  status: string
  work_order: WorkOrderInfo | null
  messages?: ChatMessage[]
}

export interface VoiceClientCallbacks {
  onStatusChange: (status: VoiceStatus) => void
  onTranscript: (text: string, isFinal: boolean) => void
  onOutputTranscript?: (text: string) => void
  onInputLevel?: (level: number) => void
  onOutputLevel?: (level: number) => void
  onIncidentUpdate: (payload: IncidentChatResponse) => void
  onVoiceConfirmation: (payload: VoiceConfirmationPayload) => void
  onReadbackMismatch: (warning: string) => void
  onError: (message: string) => void
  onSessionReady?: (sessionId: string) => void
  onRepeatableAudioChange?: (available: boolean) => void
}

/** Compute a normalized 0..1 RMS audio level from Float32 PCM samples (read-only visualization helper). */
export function computePcmRmsLevel(samples: Float32Array): number {
  if (samples.length === 0) {
    return 0
  }
  let sumSq = 0
  for (let i = 0; i < samples.length; i += 1) {
    const s = samples[i]
    sumSq += s * s
  }
  const rms = Math.sqrt(sumSq / samples.length)
  // Scale typical speech RMS (~0.02–0.25) smoothly into 0..1
  return Math.max(0, Math.min(1, rms * 4.5))
}

function downsampleToInt16(input: Float32Array, inputSampleRate: number, targetRate = 16000): Int16Array {
  if (inputSampleRate === targetRate) {
    const out = new Int16Array(input.length)
    for (let i = 0; i < input.length; i += 1) {
      const s = Math.max(-1, Math.min(1, input[i]))
      out[i] = s < 0 ? s * 0x8000 : s * 0x7fff
    }
    return out
  }
  const ratio = inputSampleRate / targetRate
  const newLength = Math.max(1, Math.round(input.length / ratio))
  const result = new Int16Array(newLength)
  for (let i = 0; i < newLength; i += 1) {
    const start = Math.floor(i * ratio)
    const end = Math.min(input.length, Math.floor((i + 1) * ratio))
    let sum = 0
    let count = 0
    for (let j = start; j < end; j += 1) {
      sum += input[j]
      count += 1
    }
    const sample = count > 0 ? sum / count : 0
    const clamped = Math.max(-1, Math.min(1, sample))
    result[i] = clamped < 0 ? clamped * 0x8000 : clamped * 0x7fff
  }
  return result
}

function int16ToBase64(pcm: Int16Array): string {
  const bytes = new Uint8Array(pcm.buffer, pcm.byteOffset, pcm.byteLength)
  let binary = ''
  const chunkSize = 0x8000
  for (let i = 0; i < bytes.length; i += chunkSize) {
    binary += String.fromCharCode(...bytes.subarray(i, i + chunkSize))
  }
  return window.btoa(binary)
}

function base64ToFloat32Pcm24k(base64: string): Float32Array {
  const binary = window.atob(base64)
  const bytes = new Uint8Array(binary.length)
  for (let i = 0; i < binary.length; i += 1) {
    bytes[i] = binary.charCodeAt(i)
  }
  const view = new DataView(bytes.buffer)
  const samples = Math.floor(bytes.byteLength / 2)
  const float32 = new Float32Array(samples)
  for (let i = 0; i < samples; i += 1) {
    float32[i] = view.getInt16(i * 2, true) / 0x8000
  }
  return float32
}

export function buildVoiceWsUrl(
  location: Pick<Location, 'protocol' | 'host'>,
  sessionId: string,
  machineId: string,
  technician: string,
): string {
  const protocol = location.protocol === 'https:' ? 'wss:' : 'ws:'
  const params = new URLSearchParams({
    machine_id: machineId,
    technician,
  })
  return `${protocol}//${location.host}/api/voice/${encodeURIComponent(sessionId)}?${params.toString()}`
}

export class VoicePttClient {
  private ws: WebSocket | null = null
  private captureCtx: AudioContext | null = null
  private mediaStream: MediaStream | null = null
  private processorNode: ScriptProcessorNode | null = null
  private sourceNode: MediaStreamAudioSourceNode | null = null
  private highpassNode: BiquadFilterNode | null = null
  private lowpassNode: BiquadFilterNode | null = null
  private silentGainNode: GainNode | null = null
  private denoiserHandle: { node: AudioNode; destroy: () => void } | null = null

  private playbackCtx: AudioContext | null = null
  // Read-only level tap for the voice orb (fan-out branch, never routed to the speakers)
  private playbackAnalyser: AnalyserNode | null = null
  private playbackAnalyserCtx: AudioContext | null = null
  private analyserBuffer: Float32Array<ArrayBuffer> | null = null
  private activePlaybackNodes = new Set<AudioBufferSourceNode>()
  private lastSpokenChunks: Float32Array[] = []
  private capturingNewAudioTurn = false
  private nextPlayTime = 0
  private serverAudioTurnComplete = false
  private processingTimer: number | null = null
  private readbackWaitTimer: number | null = null

  private isHolding = false
  private turnStarted = false
  private intentionalClose = false
  private callbacks: VoiceClientCallbacks

  constructor(callbacks: VoiceClientCallbacks) {
    this.callbacks = callbacks
  }

  private clearTimers(): void {
    if (this.processingTimer !== null) {
      window.clearTimeout(this.processingTimer)
      this.processingTimer = null
    }
    if (this.readbackWaitTimer !== null) {
      window.clearTimeout(this.readbackWaitTimer)
      this.readbackWaitTimer = null
    }
  }

  private primePlaybackContext(): void {
    // D23: Create/resume playback AudioContext inside the user gesture so autoplay policy never blocks audio
    const AudioCtx =
      window.AudioContext ||
      (window as unknown as { webkitAudioContext: typeof AudioContext }).webkitAudioContext
    if (!this.playbackCtx || this.playbackCtx.state === 'closed') {
      this.playbackCtx = new AudioCtx({ sampleRate: 24000 })
      this.nextPlayTime = this.playbackCtx.currentTime
    }
    if (this.playbackCtx.state === 'suspended') {
      void this.playbackCtx.resume()
    }
  }

  private buildWsUrl(sessionId: string, machineId: string, technician: string): string {
    return buildVoiceWsUrl(window.location, sessionId, machineId, technician)
  }

  async ensureConnected(sessionId: string, machineId: string, technician: string): Promise<void> {
    if (this.ws && this.ws.readyState === WebSocket.OPEN) {
      return
    }
    this.intentionalClose = false
    this.callbacks.onStatusChange('connecting')

    await new Promise<void>((resolve, reject) => {
      const ws = new WebSocket(this.buildWsUrl(sessionId, machineId, technician))
      this.ws = ws

      const timeoutId = window.setTimeout(() => {
        if (ws.readyState !== WebSocket.OPEN) {
          ws.close()
          reject(new Error('Voice WebSocket connection timed out. Typed input remains available.'))
        }
      }, 10000)

      ws.onopen = () => {
        window.clearTimeout(timeoutId)
        this.callbacks.onStatusChange('idle')
        resolve()
      }

      ws.onerror = () => {
        window.clearTimeout(timeoutId)
        reject(new Error('Voice WebSocket failed to connect. Check backend status or use typed input.'))
      }

      ws.onclose = (ev) => {
        window.clearTimeout(timeoutId)
        this.clearTimers()
        this.stopMicCapture()
        this.flushPlayback()
        this.ws = null
        this.callbacks.onStatusChange('idle')
        if (!this.intentionalClose && ev.code !== 1000) {
          this.callbacks.onError(
            'Voice connection closed unexpectedly. Hold Space to reconnect or continue with typed input.',
          )
        }
      }

      ws.onmessage = (event) => {
        try {
          const msg = JSON.parse(String(event.data)) as Record<string, unknown>
          this.handleServerMessage(msg)
        } catch {
          // Ignore malformed frames
        }
      }
    })
  }

  private handleServerMessage(msg: Record<string, unknown>): void {
    const type = String(msg.type ?? '')
    switch (type) {
      case 'session_ready':
        if (typeof msg.session_id === 'string') {
          this.callbacks.onSessionReady?.(msg.session_id)
        }
        break
      case 'ptt_started':
        if (this.isHolding) {
          this.callbacks.onStatusChange('listening')
        }
        break
      case 'input_transcript':
        if (typeof msg.text === 'string') {
          this.callbacks.onTranscript(msg.text, Boolean(msg.is_final))
        }
        break
      case 'output_transcript':
        if (typeof msg.text === 'string') {
          this.callbacks.onOutputTranscript?.(msg.text)
        }
        break
      case 'incident_update':
        this.clearTimers()
        this.serverAudioTurnComplete = false
        this.capturingNewAudioTurn = true
        this.callbacks.onIncidentUpdate(msg as unknown as IncidentChatResponse)
        // D24: If no audio_chunk arrives shortly after answer is shown, return to idle automatically
        this.readbackWaitTimer = window.setTimeout(() => {
          this.readbackWaitTimer = null
          if (this.activePlaybackNodes.size === 0) {
            this.callbacks.onStatusChange('idle')
          }
        }, 4000)
        break
      case 'voice_confirmation_received':
        this.clearTimers()
        this.serverAudioTurnComplete = false
        this.capturingNewAudioTurn = true
        this.callbacks.onVoiceConfirmation(msg as unknown as VoiceConfirmationPayload)
        this.readbackWaitTimer = window.setTimeout(() => {
          this.readbackWaitTimer = null
          if (this.activePlaybackNodes.size === 0) {
            this.callbacks.onStatusChange('idle')
          }
        }, 4000)
        break
      case 'readback_mismatch':
        this.callbacks.onReadbackMismatch(
          typeof msg.warning === 'string'
            ? msg.warning
            : 'Spoken text differed from the written plan, rely on the screen',
        )
        break
      case 'audio_chunk':
        this.clearTimers()
        if (typeof msg.data === 'string') {
          this.callbacks.onStatusChange('speaking')
          this.enqueuePcm24k(msg.data)
        }
        break
      case 'audio_turn_complete':
        this.clearTimers()
        this.serverAudioTurnComplete = true
        if (this.activePlaybackNodes.size === 0) {
          this.callbacks.onStatusChange('idle')
        }
        break
      case 'interrupted':
        this.clearTimers()
        this.flushPlayback()
        this.callbacks.onStatusChange('idle')
        break
      case 'error':
        this.clearTimers()
        this.callbacks.onStatusChange('idle')
        this.callbacks.onError(
          typeof msg.message === 'string'
            ? msg.message
            : 'Voice error occurred. Typed chat fallback remains active.',
        )
        break
      default:
        break
    }
  }

  async startPushToTalk(sessionId: string, machineId: string, technician: string): Promise<void> {
    if (this.isHolding) {
      return
    }
    this.isHolding = true
    this.turnStarted = false
    this.serverAudioTurnComplete = false
    this.clearTimers()
    this.flushPlayback()
    this.primePlaybackContext()

    if (!navigator.mediaDevices?.getUserMedia) {
      this.isHolding = false
      this.callbacks.onError(
        'Microphone capture is not supported in this browser. Typed chat fallback remains active.',
      )
      return
    }

    let stream: MediaStream
    try {
      stream = await navigator.mediaDevices.getUserMedia({
        audio: {
          channelCount: 1,
          echoCancellation: true,
          noiseSuppression: true,
          autoGainControl: true,
        },
      })
    } catch {
      this.isHolding = false
      this.callbacks.onError(
        'Microphone permission denied or unavailable. Typed chat fallback remains active.',
      )
      return
    }

    try {
      await this.ensureConnected(sessionId, machineId, technician)
    } catch (err) {
      stream.getTracks().forEach((t) => t.stop())
      this.isHolding = false
      this.callbacks.onStatusChange('idle')
      this.callbacks.onError(
        err instanceof Error
          ? err.message
          : 'Could not connect to voice server. Typed chat fallback remains active.',
      )
      return
    }

    if (!this.isHolding || !this.ws || this.ws.readyState !== WebSocket.OPEN) {
      stream.getTracks().forEach((t) => t.stop())
      return
    }

    this.mediaStream = stream
    const AudioCtx = window.AudioContext || (window as unknown as { webkitAudioContext: typeof AudioContext }).webkitAudioContext
    // Request 48 kHz so GTCRN / RNNoise neural denoiser worklets run at their native rate
    let ctx: AudioContext
    try {
      ctx = new AudioCtx({ sampleRate: 48000 })
    } catch {
      ctx = new AudioCtx()
    }
    if (ctx.state === 'suspended') {
      void ctx.resume().catch(() => {
        // Ignore autoplay resume rejection
      })
    }
    if (!this.isHolding || !this.ws || this.ws.readyState !== WebSocket.OPEN) {
      stream.getTracks().forEach((t) => t.stop())
      void ctx.close()
      return
    }
    this.captureCtx = ctx
    const source = ctx.createMediaStreamSource(stream)
    const highpass = ctx.createBiquadFilter()
    highpass.type = 'highpass'
    highpass.frequency.value = 100
    highpass.Q.value = 0.7

    const lowpass = ctx.createBiquadFilter()
    lowpass.type = 'lowpass'
    lowpass.frequency.value = 4200
    lowpass.Q.value = 0.7

    const silentGain = ctx.createGain()
    silentGain.gain.value = 0

    // Load real-time neural speech enhancement (GTCRN / RNNoise) before starting the turn
    let denoiser: { node: AudioNode; destroy: () => void } | null = null
    try {
      const mod = await import('./audioDenoiser')
      denoiser = await mod.createNeuralDenoiserNode(ctx)
    } catch {
      denoiser = null
    }

    if (!this.isHolding || !this.ws || this.ws.readyState !== WebSocket.OPEN) {
      denoiser?.destroy()
      stream.getTracks().forEach((t) => t.stop())
      void ctx.close()
      this.captureCtx = null
      return
    }

    const processor = ctx.createScriptProcessor(4096, 1, 1)
    this.sourceNode = source
    this.highpassNode = highpass
    this.lowpassNode = lowpass
    this.silentGainNode = silentGain
    this.denoiserHandle = denoiser
    this.processorNode = processor

    this.turnStarted = true
    this.ws.send(JSON.stringify({ type: 'activity_start' }))
    this.callbacks.onStatusChange('listening')

    processor.onaudioprocess = (e) => {
      if (!this.isHolding || !this.ws || this.ws.readyState !== WebSocket.OPEN) {
        return
      }
      const input = e.inputBuffer.getChannelData(0)
      this.callbacks.onInputLevel?.(computePcmRmsLevel(input))
      const pcm16k = downsampleToInt16(input, ctx.sampleRate, 16000)
      const b64 = int16ToBase64(pcm16k)
      this.ws.send(JSON.stringify({ type: 'audio_chunk', data: b64 }))
    }

    // Audio chain: Mic -> HighPass (100Hz) -> Neural Denoiser (GTCRN/RNNoise) -> LowPass (4.2kHz) -> Processor -> SilentGain -> Destination
    source.connect(highpass)
    if (denoiser) {
      highpass.connect(denoiser.node)
      denoiser.node.connect(lowpass)
    } else {
      highpass.connect(lowpass)
    }
    lowpass.connect(processor)
    processor.connect(silentGain)
    silentGain.connect(ctx.destination)
  }

  stopPushToTalk(): void {
    if (!this.isHolding) {
      this.callbacks.onStatusChange('idle')
      this.stopMicCapture()
      return
    }
    this.isHolding = false
    const hadStarted = this.turnStarted
    this.turnStarted = false
    if (hadStarted && this.ws && this.ws.readyState === WebSocket.OPEN) {
      this.callbacks.onStatusChange('processing')
      this.stopMicCapture()
      this.ws.send(JSON.stringify({ type: 'activity_end' }))
      // D24: Guarantee UI never stays stuck on "Processing speech..." on timeout
      this.clearTimers()
      this.processingTimer = window.setTimeout(() => {
        this.processingTimer = null
        this.callbacks.onStatusChange('idle')
        this.callbacks.onError(
          'Voice response timed out. Tap to talk or Hold Space to try again, or use typed input.',
        )
      }, 25000)
    } else {
      this.callbacks.onStatusChange('idle')
      this.stopMicCapture()
    }
  }

  /** Cancel a listening turn locally without sending activity_end (used for silent/<400ms turns). */
  cancelPushToTalk(): void {
    this.isHolding = false
    this.turnStarted = false
    this.clearTimers()
    this.callbacks.onStatusChange('idle')
    this.stopMicCapture()
    // Close the WebSocket cleanly so no dangling ActivityStart remains on the Live session
    if (this.ws) {
      this.intentionalClose = true
      this.ws.close(1000, 'turn_cancelled')
      this.ws = null
    }
  }

  interrupt(): void {
    this.clearTimers()
    this.flushPlayback()
    if (this.ws && this.ws.readyState === WebSocket.OPEN) {
      this.ws.send(JSON.stringify({ type: 'interrupt' }))
    }
    this.callbacks.onStatusChange('idle')
  }

  disconnect(): void {
    this.intentionalClose = true
    this.isHolding = false
    this.clearTimers()
    this.stopMicCapture()
    this.flushPlayback()
    if (this.ws) {
      this.ws.close(1000, 'client_disconnect')
      this.ws = null
    }
    if (this.playbackCtx) {
      void this.playbackCtx.close()
      this.playbackCtx = null
    }
    this.playbackAnalyser = null
    this.playbackAnalyserCtx = null
    this.analyserBuffer = null
  }

  private stopMicCapture(): void {
    this.callbacks.onInputLevel?.(0)
    if (this.processorNode) {
      this.processorNode.disconnect()
      this.processorNode.onaudioprocess = null
      this.processorNode = null
    }
    if (this.denoiserHandle) {
      this.denoiserHandle.destroy()
      this.denoiserHandle = null
    }
    if (this.highpassNode) {
      this.highpassNode.disconnect()
      this.highpassNode = null
    }
    if (this.lowpassNode) {
      this.lowpassNode.disconnect()
      this.lowpassNode = null
    }
    if (this.silentGainNode) {
      this.silentGainNode.disconnect()
      this.silentGainNode = null
    }
    if (this.sourceNode) {
      this.sourceNode.disconnect()
      this.sourceNode = null
    }
    if (this.mediaStream) {
      this.mediaStream.getTracks().forEach((t) => t.stop())
      this.mediaStream = null
    }
    if (this.captureCtx) {
      void this.captureCtx.close()
      this.captureCtx = null
    }
  }

  clearLastSpokenAudio(): void {
    this.lastSpokenChunks = []
    this.capturingNewAudioTurn = false
    this.callbacks.onRepeatableAudioChange?.(false)
  }

  replayLastResponse(): boolean {
    if (this.lastSpokenChunks.length === 0) {
      return false
    }
    this.clearTimers()
    this.flushPlayback()
    this.primePlaybackContext()
    this.serverAudioTurnComplete = true
    this.callbacks.onStatusChange('speaking')
    for (const chunk of this.lastSpokenChunks) {
      this.enqueueFloat32Pcm24k(chunk)
    }
    return true
  }

  private enqueuePcm24k(base64Chunk: string): void {
    const samples = base64ToFloat32Pcm24k(base64Chunk)
    if (samples.length === 0) {
      return
    }
    if (this.capturingNewAudioTurn) {
      this.lastSpokenChunks = []
      this.capturingNewAudioTurn = false
    }
    this.lastSpokenChunks.push(samples)
    if (this.lastSpokenChunks.length === 1) {
      this.callbacks.onRepeatableAudioChange?.(true)
    }
    this.enqueueFloat32Pcm24k(samples)
  }

  private enqueueFloat32Pcm24k(samples: Float32Array): void {
    const AudioCtx = window.AudioContext || (window as unknown as { webkitAudioContext: typeof AudioContext }).webkitAudioContext
    if (!this.playbackCtx || this.playbackCtx.state === 'closed') {
      this.playbackCtx = new AudioCtx({ sampleRate: 24000 })
      this.nextPlayTime = this.playbackCtx.currentTime
    }
    if (this.playbackCtx.state === 'suspended') {
      void this.playbackCtx.resume()
    }
    if (samples.length === 0) {
      return
    }
    this.callbacks.onOutputLevel?.(computePcmRmsLevel(samples))
    const buffer = this.playbackCtx.createBuffer(1, samples.length, 24000)
    buffer.copyToChannel(new Float32Array(samples), 0)

    const node = this.playbackCtx.createBufferSource()
    node.buffer = buffer
    node.connect(this.playbackCtx.destination)
    const analyser = this.getPlaybackAnalyser(this.playbackCtx)
    if (analyser) {
      node.connect(analyser)
    }

    const now = this.playbackCtx.currentTime
    const startAt = Math.max(now, this.nextPlayTime)
    this.nextPlayTime = startAt + buffer.duration
    this.activePlaybackNodes.add(node)
    node.onended = () => {
      this.activePlaybackNodes.delete(node)
      if (this.activePlaybackNodes.size === 0) {
        this.callbacks.onOutputLevel?.(0)
      }
      if (this.serverAudioTurnComplete && this.activePlaybackNodes.size === 0) {
        this.callbacks.onStatusChange('idle')
      }
    }
    node.start(startAt)
  }

  private getPlaybackAnalyser(ctx: AudioContext): AnalyserNode | null {
    if (this.playbackAnalyser && this.playbackAnalyserCtx === ctx) {
      return this.playbackAnalyser
    }
    try {
      const analyser = ctx.createAnalyser()
      analyser.fftSize = 1024
      this.playbackAnalyser = analyser
      this.playbackAnalyserCtx = ctx
      this.analyserBuffer = new Float32Array(new ArrayBuffer(analyser.fftSize * 4))
      return analyser
    } catch {
      return null
    }
  }

  /** Read-only playback output level (0..1) for visualization; does not affect audio. */
  readPlaybackLevel(): number {
    if (!this.playbackAnalyser || !this.analyserBuffer || this.activePlaybackNodes.size === 0) {
      return 0
    }
    this.playbackAnalyser.getFloatTimeDomainData(this.analyserBuffer)
    return computePcmRmsLevel(this.analyserBuffer)
  }

  flushPlayback(): void {
    this.callbacks.onOutputLevel?.(0)
    for (const node of this.activePlaybackNodes) {
      try {
        node.stop()
      } catch {
        // Ignore already-stopped nodes
      }
    }
    this.activePlaybackNodes.clear()
    if (this.playbackCtx) {
      this.nextPlayTime = this.playbackCtx.currentTime
    } else {
      this.nextPlayTime = 0
    }
  }
}
