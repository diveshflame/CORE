/**
 * Real-time browser neural speech enhancement (GTCRN / RNNoise via AudioWorklet + WASM).
 *
 * Kept in a dedicated module so Node-based unit tests importing voiceClient.ts do not
 * evaluate Vite's `?url` static asset imports.
 */

import {
  GtcrnWorkletNode,
  RnnoiseWorkletNode,
  loadGtcrn,
  loadRnnoise,
} from '@sapphi-red/web-noise-suppressor'
import gtcrnWasmUrl from '@sapphi-red/web-noise-suppressor/gtcrn.wasm?url'
import gtcrnWorkletUrl from '@sapphi-red/web-noise-suppressor/gtcrnWorklet.js?url'
import rnnoiseWasmUrl from '@sapphi-red/web-noise-suppressor/rnnoise.wasm?url'
import rnnoiseWorkletUrl from '@sapphi-red/web-noise-suppressor/rnnoiseWorklet.js?url'
import rnnoiseSimdWasmUrl from '@sapphi-red/web-noise-suppressor/rnnoise_simd.wasm?url'

export interface NeuralDenoiserHandle {
  node: AudioNode
  engine: 'gtcrn' | 'rnnoise'
  destroy: () => void
}

let cachedGtcrnWasm: Promise<ArrayBuffer> | null = null
let cachedRnnoiseWasm: Promise<ArrayBuffer> | null = null

function getGtcrnWasm(): Promise<ArrayBuffer> {
  if (!cachedGtcrnWasm) {
    cachedGtcrnWasm = loadGtcrn({ url: gtcrnWasmUrl }).catch((err) => {
      cachedGtcrnWasm = null
      throw err
    })
  }
  return cachedGtcrnWasm
}

function getRnnoiseWasm(): Promise<ArrayBuffer> {
  if (!cachedRnnoiseWasm) {
    cachedRnnoiseWasm = loadRnnoise({
      url: rnnoiseWasmUrl,
      simdUrl: rnnoiseSimdWasmUrl,
    }).catch((err) => {
      cachedRnnoiseWasm = null
      throw err
    })
  }
  return cachedRnnoiseWasm
}

/**
 * Create a real-time neural noise suppression AudioWorkletNode for the given AudioContext.
 * Prefers GTCRN (handles music + non-stationary factory noise at 16 kHz / 48 kHz) and
 * falls back to RNNoise (48 kHz) if needed. Returns null if AudioWorklet is unavailable.
 */
export async function createNeuralDenoiserNode(
  ctx: AudioContext,
): Promise<NeuralDenoiserHandle | null> {
  if (!ctx.audioWorklet) {
    return null
  }

  // 1. Prefer GTCRN (supports 16 kHz and 48 kHz; strong music + non-stationary noise rejection)
  if (ctx.sampleRate === 48000 || ctx.sampleRate === 16000) {
    try {
      const [wasmBinary] = await Promise.all([
        getGtcrnWasm(),
        ctx.audioWorklet.addModule(gtcrnWorkletUrl),
      ])
      const node = new GtcrnWorkletNode(ctx, {
        maxChannels: 1,
        wasmBinary: wasmBinary.slice(0),
      })
      return {
        node,
        engine: 'gtcrn',
        destroy: () => {
          try {
            node.destroy()
          } catch {
            // Ignore cleanup error on closed context
          }
          try {
            node.disconnect()
          } catch {
            // Ignore already disconnected node
          }
        },
      }
    } catch {
      // Fall through to RNNoise
    }
  }

  // 2. Fallback: RNNoise (48 kHz)
  if (ctx.sampleRate === 48000) {
    try {
      const [wasmBinary] = await Promise.all([
        getRnnoiseWasm(),
        ctx.audioWorklet.addModule(rnnoiseWorkletUrl),
      ])
      const node = new RnnoiseWorkletNode(ctx, {
        maxChannels: 1,
        wasmBinary: wasmBinary.slice(0),
      })
      return {
        node,
        engine: 'rnnoise',
        destroy: () => {
          try {
            node.destroy()
          } catch {
            // Ignore cleanup error on closed context
          }
          try {
            node.disconnect()
          } catch {
            // Ignore already disconnected node
          }
        },
      }
    } catch {
      return null
    }
  }

  return null
}
